"""
File: runner_transport.py
Description: Sends runner requests over HTTP, through one Compose exec per
    request, or through a single long-lived Compose exec that relays every
    request into the runner container.
Author(s): Tyler Black, Richard Hall
"""

import contextlib
import http.client
import json
import os
import subprocess
import threading
import urllib.error
import urllib.request
import weakref
from typing import Protocol, Self

# Where the runner's API listens inside its own container.
INTERNAL_RUNNER_URL = "http://127.0.0.1:9000"
# Runs inside the runner container, where the internal API is reachable.
CLIENT = """
import json, sys, urllib.error, urllib.request
request = urllib.request.Request(
    "http://127.0.0.1:9000" + sys.argv[1],
    data=sys.stdin.buffer.read(),
    headers={"Content-Type": "application/json"},
)
try:
    response = urllib.request.urlopen(request, timeout=60)
except urllib.error.HTTPError as error:
    response = error
with response:
    print(json.dumps({
        "status": response.code,
        "body": response.read().decode("latin-1"),
    }))
"""
EXEC_TIMEOUT_SECONDS = 90.0
# Also runs inside the runner container, but for the life of the host
# process: it answers each request line on stdin with one reply line, in
# the same wrapper CLIENT prints. Its arguments are the API's base URL and
# the seconds to allow one request. Anything but an HTTP reply ends it, so
# the host starts a fresh one.
RELAY = """
import json, sys, urllib.error, urllib.request
base, timeout = sys.argv[1], float(sys.argv[2])
for line in sys.stdin:
    message = json.loads(line)
    request = urllib.request.Request(
        base + message["path"],
        data=message["body"].encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        response = urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        print(json.dumps({
            "status": response.code,
            "body": response.read().decode("latin-1"),
        }), flush=True)
"""
# The longest the relay waits on the runner for one request, as CLIENT does.
RELAY_REQUEST_SECONDS = 60.0
# How long an idle relay gets to exit once its input closes.
RELAY_STOP_SECONDS = 3.0


class RunnerUnavailableError(Exception):
    """The runner is unreachable, busy, or failed itself."""


class RunnerTransport(Protocol):
    """Sends requests to the runner."""

    def post(self, path: str, payload: dict) -> tuple[int, bytes]:
        """Return the HTTP status code and response body."""


class HttpRunnerTransport:
    """Connects directly to the runner over HTTP."""

    def __init__(self, base_url: str, timeout: float) -> None:
        """Target the runner at ``base_url`` with a timeout in seconds."""
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def post(self, path: str, payload: dict) -> tuple[int, bytes]:
        """POST JSON and return the status and body, including HTTP errors."""
        request = urllib.request.Request(
            self._base_url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            try:
                response = urllib.request.urlopen(
                    request, timeout=self._timeout
                )
            except urllib.error.HTTPError as error:
                response = error
            with response as reply:
                return reply.code, reply.read()
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
        ) as error:
            raise RunnerUnavailableError(str(error)) from error

    def close(self) -> None:
        """Do nothing: every request opens and closes its own connection."""


class ComposeExecRunnerTransport:
    """Reaches the internal runner API from the Compose host."""

    def __init__(
        self, service: str = "runner", timeout: float = EXEC_TIMEOUT_SECONDS
    ) -> None:
        """Use the given Compose service and exec timeout in seconds."""
        self._service = service
        self._timeout = timeout

    def post(self, path: str, payload: dict) -> tuple[int, bytes]:
        """POST JSON inside the runner container and return its HTTP reply."""
        try:
            completed = subprocess.run(
                [
                    "docker",
                    "compose",
                    "exec",
                    "-T",
                    self._service,
                    "python",
                    "-I",
                    "-c",
                    CLIENT,
                    path,
                ],
                input=json.dumps(payload).encode(),
                capture_output=True,
                timeout=self._timeout,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise RunnerUnavailableError(str(error)) from error
        return self._decode_reply(completed.stdout)

    @staticmethod
    def _decode_reply(output: bytes) -> tuple[int, bytes]:
        """Decode the JSON wrapper around the HTTP status and raw body."""
        try:
            reply = json.loads(output)
            status, body = reply["status"], reply["body"]
            if type(status) is not int or not isinstance(body, str):
                raise TypeError
            # Latin-1 round-trips every byte through the JSON wrapper.
            return status, body.encode("latin-1")
        except (ValueError, KeyError, TypeError) as error:
            raise RunnerUnavailableError(
                "invalid reply from docker compose exec"
            ) from error


def _stop_relay(process: subprocess.Popen[bytes]) -> None:
    """End a relay that is between requests, and reap its exec."""
    # End of input ends the relay's loop, and the exec with it.
    with contextlib.suppress(OSError):
        process.stdin.close()
    try:
        process.wait(RELAY_STOP_SECONDS)
    except subprocess.TimeoutExpired:
        # Its output pipe is left to the garbage collector: a reader may
        # still be blocked on it, and closing it here would wait on that.
        process.kill()
        process.wait()
        return
    process.stdout.close()


class ComposeRelayRunnerTransport:
    """Reaches the internal runner API through one long-lived exec.

    Starting ``docker compose exec`` costs far more than the request it
    carries, and validating the committed campaigns makes over a thousand
    requests. This transport starts the exec on the first request and
    sends every request down its pipe. Requests take turns, so code that
    needs overlapping requests uses ``ComposeExecRunnerTransport``.

    Close it when done, or use it as a context manager. A relay left open
    is still stopped when the transport is collected or Python exits.
    """

    def __init__(
        self, service: str = "runner", timeout: float = EXEC_TIMEOUT_SECONDS
    ) -> None:
        """Use the given Compose service and seconds to allow one request."""
        self._service = service
        self._timeout = timeout
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._stop: weakref.finalize | None = None

    def __enter__(self) -> Self:
        """Return the transport; the relay starts on the first request."""
        return self

    def __exit__(self, *_: object) -> None:
        """Stop the relay."""
        self.close()

    def post(self, path: str, payload: dict) -> tuple[int, bytes]:
        """POST JSON through the relay and return the runner's HTTP reply."""
        message = {"path": path, "body": json.dumps(payload)}
        request = json.dumps(message).encode() + b"\n"
        with self._lock:
            process = self._started()
            try:
                reply = self._exchange(process, request)
                return ComposeExecRunnerTransport._decode_reply(reply)
            except RunnerUnavailableError:
                # Whatever is left in the pipe belongs to this request, so
                # the next one gets a fresh relay.
                self._drop()
                raise

    def close(self) -> None:
        """Stop the relay. Safe to call twice, or before any request."""
        with self._lock:
            self._drop()

    def _command(self) -> list[str]:
        """Return the exec that starts the relay in the runner container."""
        return [
            "docker",
            "compose",
            "exec",
            "-T",
            self._service,
            "python",
            "-I",
            "-u",
            "-c",
            RELAY,
            INTERNAL_RUNNER_URL,
            str(min(self._timeout, RELAY_REQUEST_SECONDS)),
        ]

    def _started(self) -> subprocess.Popen[bytes]:
        """Return the running relay, starting one if there is none."""
        if self._process is not None and self._process.poll() is None:
            return self._process
        # A relay that died while idle (the runner restarted) is replaced.
        self._drop()
        try:
            process = subprocess.Popen(
                self._command(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            raise RunnerUnavailableError(str(error)) from error
        self._process = process
        self._stop = weakref.finalize(self, _stop_relay, process)
        return process

    def _exchange(
        self, process: subprocess.Popen[bytes], request: bytes
    ) -> bytes:
        """Send one request line and return the relay's reply line."""
        outcome: list[bytes | OSError] = []
        # A pipe read has no timeout of its own, so a thread does the
        # talking and this one stops waiting for it when time is up.
        thread = threading.Thread(
            target=self._talk, args=(process, request, outcome), daemon=True
        )
        thread.start()
        thread.join(self._timeout)
        if not outcome:
            # The talking thread is still blocked on the pipes, so closing
            # them from here could wait on it forever. Killing the exec is
            # what frees it.
            process.kill()
            process.wait()
            self._drop(forget=True)
            raise RunnerUnavailableError(
                f"no reply from the runner in {self._timeout:g} seconds"
            )
        reply = outcome[0]
        if isinstance(reply, OSError):
            raise RunnerUnavailableError(str(reply)) from reply
        if not reply:
            raise RunnerUnavailableError(
                "docker compose exec ended before replying"
            )
        return reply

    @staticmethod
    def _talk(
        process: subprocess.Popen[bytes],
        request: bytes,
        outcome: list[bytes | OSError],
    ) -> None:
        """Send ``request`` and store the reply line, or the error."""
        try:
            process.stdin.write(request)
            process.stdin.flush()
            outcome.append(process.stdout.readline())
        except OSError as error:
            outcome.append(error)

    def _drop(self, forget: bool = False) -> None:
        """Stop the relay, if one is running.

        Args:
            forget: Only let go of a relay that was already killed, without
                touching its pipes.
        """
        if self._stop is not None:
            if forget:
                self._stop.detach()
            else:
                self._stop()
        self._process = self._stop = None


def default_runner_transport(
    timeout: float = EXEC_TIMEOUT_SECONDS,
) -> HttpRunnerTransport | ComposeRelayRunnerTransport:
    """Return the way to reach the runner from wherever this runs.

    Inside Compose (the web container), RUNNER_URL is set and the runner is
    reached over HTTP. On the host it isn't, so requests go through one
    ``docker compose exec`` into the runner container. Close the transport
    when done (``contextlib.closing`` works for either kind).

    Args:
        timeout: Seconds to allow one request.

    Returns:
        The transport.
    """
    url = os.getenv("RUNNER_URL")
    if url:
        return HttpRunnerTransport(url, timeout)
    return ComposeRelayRunnerTransport(timeout=timeout)
