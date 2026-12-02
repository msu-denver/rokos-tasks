"""
File: runner_transport.py
Description: Sends runner requests over HTTP or through a Compose exec
    in the runner container.
Author(s): Tyler Black
"""

import http.client
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from typing import Protocol

# Runs inside the runner container, where the internal API is reachable.
# It also times the request, so the validator's time budget measures the
# runner and not `docker compose exec` starting up.
CLIENT = """
import json, sys, time, urllib.error, urllib.request
request = urllib.request.Request(
    "http://127.0.0.1:9000" + sys.argv[1],
    data=sys.stdin.buffer.read(),
    headers={"Content-Type": "application/json"},
)
started = time.monotonic()
try:
    response = urllib.request.urlopen(request, timeout=60)
except urllib.error.HTTPError as error:
    response = error
with response:
    body = response.read().decode("latin-1")
    print(json.dumps({
        "status": response.code,
        "body": body,
        "elapsed": time.monotonic() - started,
    }))
"""
EXEC_TIMEOUT_SECONDS = 90.0


class RunnerUnavailableError(Exception):
    """The runner is unreachable, busy, or failed itself."""


class RunnerTransport(Protocol):
    """Sends requests to the runner.

    ``last_elapsed`` is how long the runner itself took to answer the last
    request, in seconds, or None if it isn't known.
    """

    last_elapsed: float | None

    def post(self, path: str, payload: dict) -> tuple[int, bytes]:
        """Return the HTTP status code and response body."""


class HttpRunnerTransport:
    """Connects directly to the runner over HTTP."""

    def __init__(self, base_url: str, timeout: float) -> None:
        """Target the runner at ``base_url`` with a timeout in seconds."""
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self.last_elapsed: float | None = None

    def post(self, path: str, payload: dict) -> tuple[int, bytes]:
        """POST JSON and return the status and body, including HTTP errors."""
        request = urllib.request.Request(
            self._base_url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        started = time.monotonic()
        try:
            try:
                response = urllib.request.urlopen(
                    request, timeout=self._timeout
                )
            except urllib.error.HTTPError as error:
                response = error
            with response as reply:
                result = reply.code, reply.read()
                self.last_elapsed = time.monotonic() - started
                return result
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
            http.client.HTTPException,
        ) as error:
            raise RunnerUnavailableError(str(error)) from error


class ComposeExecRunnerTransport:
    """Reaches the internal runner API from the Compose host."""

    def __init__(
        self, service: str = "runner", timeout: float = EXEC_TIMEOUT_SECONDS
    ) -> None:
        """Use the given Compose service and exec timeout in seconds."""
        self._service = service
        self._timeout = timeout
        self.last_elapsed: float | None = None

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

    def _decode_reply(self, output: bytes) -> tuple[int, bytes]:
        """Decode the JSON wrapper around the HTTP status and raw body."""
        try:
            reply = json.loads(output)
            status, body = reply["status"], reply["body"]
            if type(status) is not int or not isinstance(body, str):
                raise TypeError
            elapsed = reply.get("elapsed")
            is_number = isinstance(elapsed, int | float) and not isinstance(
                elapsed, bool
            )
            self.last_elapsed = float(elapsed) if is_number else None
            # Latin-1 round-trips every byte through the JSON wrapper.
            return status, body.encode("latin-1")
        except (ValueError, KeyError, TypeError) as error:
            raise RunnerUnavailableError(
                "invalid reply from docker compose exec"
            ) from error


def default_runner_transport(
    timeout: float = EXEC_TIMEOUT_SECONDS,
) -> RunnerTransport:
    """Return the way to reach the runner from wherever this runs.

    Inside Compose (the web container), RUNNER_URL is set and the runner is
    reached over HTTP. On the host it isn't, so requests go through
    ``docker compose exec`` into the runner container.

    Args:
        timeout: Seconds to allow one request.

    Returns:
        The transport.
    """
    url = os.getenv("RUNNER_URL")
    if url:
        return HttpRunnerTransport(url, timeout)
    return ComposeExecRunnerTransport(timeout=timeout)
