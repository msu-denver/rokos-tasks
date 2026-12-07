"""
File: test_runner_transport.py
Description: Tests the runner transports: direct HTTP, one Compose exec
    per request, and the long-lived Compose relay (with a stand-in for the
    exec, and the real relay script over real pipes).
Author(s): Tyler Black, Richard Hall
"""

import gc
import io
import json
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from contextlib import closing
from unittest.mock import Mock

import pytest

from src.business.runner_client import RunnerClient
from src.business.runner_transport import (
    CLIENT,
    RELAY,
    ComposeExecRunnerTransport,
    ComposeRelayRunnerTransport,
    HttpRunnerTransport,
    RunnerUnavailableError,
    default_runner_transport,
)
from tests.conftest import requires_host_play

REPLY = b'{"status": 200, "body": "reply"}\n'
# Replies no transport may accept: not JSON, a missing field, and fields
# of the wrong type or outside Latin-1.
GARBAGE_OUTPUT = [
    b"garbage",
    b'{"status": 200}',
    b'{"status": true, "body": "reply"}',
    b'{"status": 200, "body": 42}',
    rb'{"status": 200, "body": "\u2603"}',
]


def test_http_post(monkeypatch: pytest.MonkeyPatch) -> None:
    """Send JSON to the runner endpoint and return its status and body."""

    def urlopen(request: urllib.request.Request, timeout: float) -> object:
        assert request.full_url == "http://runner:9000/run"
        assert request.get_method() == "POST"
        assert request.get_header("Content-type") == "application/json"
        assert request.data == b'{"code": "print(1)"}'
        assert timeout == 5
        response = io.BytesIO(b'{"status": "completed"}')
        response.code = 200
        return response

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    transport = HttpRunnerTransport("http://runner:9000/", timeout=5)
    assert transport.post("/run", {"code": "print(1)"}) == (
        200,
        b'{"status": "completed"}',
    )


def test_http_error_returns_status_and_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Return the HTTP error body so the runner client can interpret it."""
    body = b'{"status": "check_error"}'
    error = urllib.error.HTTPError(
        "http://runner:9000/grade", 500, "Internal error", {}, io.BytesIO(body)
    )
    monkeypatch.setattr(urllib.request, "urlopen", Mock(side_effect=error))
    transport = HttpRunnerTransport("http://runner:9000", timeout=5)
    assert transport.post("/grade", {}) == (500, body)


def test_http_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Report connection failures as runner unavailability."""
    error = urllib.error.URLError("connection refused")
    monkeypatch.setattr(urllib.request, "urlopen", Mock(side_effect=error))
    transport = HttpRunnerTransport("http://runner:9000", timeout=5)
    with pytest.raises(RunnerUnavailableError, match="connection refused"):
        transport.post("/run", {})


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        (b'{"status": 200, "body": "reply"}\n', (200, b"reply")),
        (rb'{"status": 500, "body": "\u00ff"}', (500, b"\xff")),
    ],
)
def test_compose_exec_returns_status_and_body(
    monkeypatch: pytest.MonkeyPatch,
    output: bytes,
    expected: tuple[int, bytes],
) -> None:
    """Post via the configured Compose service and preserve raw reply bytes."""
    run = Mock(return_value=subprocess.CompletedProcess([], 0, output))
    monkeypatch.setattr(subprocess, "run", run)
    transport = ComposeExecRunnerTransport("other-runner", timeout=12)
    assert transport.post("/grade", {"code": "print(1)"}) == expected
    run.assert_called_once_with(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "other-runner",
            "python",
            "-I",
            "-c",
            CLIENT,
            "/grade",
        ],
        input=b'{"code": "print(1)"}',
        capture_output=True,
        timeout=12,
        check=True,
    )


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("docker"),
        subprocess.TimeoutExpired("docker", 90),
        subprocess.CalledProcessError(1, "docker"),
    ],
)
def test_compose_exec_failure(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """Preserve the cause when Compose exec fails."""
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=error))
    with pytest.raises(RunnerUnavailableError) as caught:
        ComposeExecRunnerTransport().post("/run", {})
    assert caught.value.__cause__ is error


@pytest.mark.parametrize("output", GARBAGE_OUTPUT)
def test_compose_exec_rejects_garbage_output(
    monkeypatch: pytest.MonkeyPatch, output: bytes
) -> None:
    """Reject malformed Compose wrappers and invalid field types."""
    run = Mock(return_value=subprocess.CompletedProcess([], 0, output))
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RunnerUnavailableError, match="invalid reply"):
        ComposeExecRunnerTransport().post("/run", {})


def test_default_runner_transport_with_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use HTTP when the runner URL is configured."""
    monkeypatch.setenv("RUNNER_URL", "http://runner:9000")
    assert isinstance(default_runner_transport(), HttpRunnerTransport)


def test_default_runner_transport_without_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use the Compose relay when the runner URL is absent."""
    monkeypatch.delenv("RUNNER_URL", raising=False)
    assert isinstance(default_runner_transport(), ComposeRelayRunnerTransport)


class FakeRelay:
    """Stands in for the relay's exec: scripted replies, recorded requests."""

    def __init__(self, *replies: bytes) -> None:
        """Answer the requests, in order, with ``replies``."""
        self.stdin = Mock()
        self.stdout = Mock()
        self.stdout.readline.side_effect = replies
        self.returncode: int | None = None
        self.kill = Mock(side_effect=self._end)
        self.wait = Mock(side_effect=self._end)

    def _end(self, *_: object) -> int:
        """Exit, as the exec does once it is killed or its input closes."""
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def poll(self) -> int | None:
        """Return the exit status, or None while running."""
        return self.returncode

    def requests(self) -> list[dict]:
        """Return the request lines written so far, decoded."""
        return [
            json.loads(call.args[0])
            for call in self.stdin.write.call_args_list
        ]


@pytest.fixture
def start_exec(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Replace subprocess.Popen; a test sets what it returns or raises."""
    popen = Mock()
    monkeypatch.setattr(subprocess, "Popen", popen)
    return popen


def test_relay_starts_nothing_until_the_first_request(
    start_exec: Mock,
) -> None:
    """Building or closing an unused relay never runs docker."""
    with ComposeRelayRunnerTransport():
        pass
    start_exec.assert_not_called()


def test_relay_sends_every_request_down_one_exec(start_exec: Mock) -> None:
    """Start one exec, then write a line per request and read one back."""
    relay = FakeRelay(REPLY, rb'{"status": 500, "body": "\u00ff"}' + b"\n")
    start_exec.return_value = relay
    transport = ComposeRelayRunnerTransport("other-runner", timeout=12)

    assert transport.post("/grade", {"code": "print(1)"}) == (200, b"reply")
    assert transport.post("/run", {"inputs": ["a\nb"]}) == (500, b"\xff")

    start_exec.assert_called_once_with(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "other-runner",
            "python",
            "-I",
            "-u",
            "-c",
            RELAY,
            "http://127.0.0.1:9000",
            "12",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    assert relay.requests() == [
        {"path": "/grade", "body": '{"code": "print(1)"}'},
        {"path": "/run", "body": '{"inputs": ["a\\nb"]}'},
    ]
    # One line each: a newline inside a request would split it in two.
    for call in relay.stdin.write.call_args_list:
        assert call.args[0].count(b"\n") == 1
        assert call.args[0].endswith(b"\n")


def test_relay_caps_its_wait_inside_the_container(start_exec: Mock) -> None:
    """The relay waits on the runner no longer than the one-shot client."""
    start_exec.return_value = FakeRelay(REPLY)
    ComposeRelayRunnerTransport().post("/run", {})
    assert start_exec.call_args.args[0][-1] == "60.0"


def test_relay_is_replaced_after_dying_while_idle(start_exec: Mock) -> None:
    """A relay that exited between requests (a runner restart) is replaced."""
    first, second = FakeRelay(REPLY), FakeRelay(REPLY)
    first.stdin.close.side_effect = BrokenPipeError("gone")
    start_exec.side_effect = [first, second]
    transport = ComposeRelayRunnerTransport()

    transport.post("/run", {})
    first.returncode = 137
    assert transport.post("/run", {}) == (200, b"reply")

    assert start_exec.call_count == 2
    assert len(second.requests()) == 1


def test_relay_that_cannot_start(start_exec: Mock) -> None:
    """A missing docker is an unavailable runner, with the cause kept."""
    error = FileNotFoundError("docker")
    start_exec.side_effect = error
    with pytest.raises(RunnerUnavailableError) as caught:
        ComposeRelayRunnerTransport().post("/run", {})
    assert caught.value.__cause__ is error


def test_relay_write_failure(start_exec: Mock) -> None:
    """A broken pipe is reported with its cause, and the relay replaced."""
    broken, fresh = FakeRelay(), FakeRelay(REPLY)
    error = BrokenPipeError("relay gone")
    broken.stdin.write.side_effect = error
    start_exec.side_effect = [broken, fresh]
    transport = ComposeRelayRunnerTransport()

    with pytest.raises(RunnerUnavailableError) as caught:
        transport.post("/run", {})

    assert caught.value.__cause__ is error
    assert transport.post("/run", {}) == (200, b"reply")


def test_relay_that_ends_without_replying(start_exec: Mock) -> None:
    """End of output means the exec stopped: say so and start another."""
    ended, fresh = FakeRelay(b""), FakeRelay(REPLY)
    start_exec.side_effect = [ended, fresh]
    transport = ComposeRelayRunnerTransport()

    with pytest.raises(RunnerUnavailableError, match="ended before replying"):
        transport.post("/run", {})

    assert transport.post("/run", {}) == (200, b"reply")
    assert start_exec.call_count == 2


@pytest.mark.parametrize("output", GARBAGE_OUTPUT)
def test_relay_rejects_garbage_output(start_exec: Mock, output: bytes) -> None:
    """Reject a malformed reply and never reuse the relay that sent it."""
    garbled, fresh = FakeRelay(output + b"\n"), FakeRelay(REPLY)
    start_exec.side_effect = [garbled, fresh]
    transport = ComposeRelayRunnerTransport()

    with pytest.raises(RunnerUnavailableError, match="invalid reply"):
        transport.post("/run", {})

    garbled.stdin.close.assert_called_once_with()
    assert transport.post("/run", {}) == (200, b"reply")


def test_relay_gives_up_on_a_reply_that_never_comes(start_exec: Mock) -> None:
    """Stop waiting at the timeout, kill the exec, and start another."""
    release = threading.Event()

    def never_replies() -> bytes:
        release.wait(10)
        return b""

    stuck, fresh = FakeRelay(), FakeRelay(REPLY)
    stuck.stdout.readline.side_effect = never_replies
    start_exec.side_effect = [stuck, fresh]
    # Short enough to keep the test quick, with room for a slow machine
    # to still answer the second request in time.
    transport = ComposeRelayRunnerTransport(timeout=1.0)

    try:
        with pytest.raises(RunnerUnavailableError, match="no reply"):
            transport.post("/run", {})
        stuck.kill.assert_called_once_with()
        # Its pipes are left alone: the blocked reader still holds them.
        stuck.stdin.close.assert_not_called()
        stuck.stdout.close.assert_not_called()
        assert transport.post("/run", {}) == (200, b"reply")
    finally:
        release.set()


def test_closing_twice_stops_the_relay_once(start_exec: Mock) -> None:
    """Leaving the with block stops the relay; closing again does nothing."""
    relay = FakeRelay(REPLY)
    start_exec.return_value = relay
    with ComposeRelayRunnerTransport() as transport:
        transport.post("/run", {})

    transport.close()

    relay.stdin.close.assert_called_once_with()
    relay.stdout.close.assert_called_once_with()


def test_closing_kills_an_exec_that_will_not_exit(start_exec: Mock) -> None:
    """An exec still running after its input closes is killed."""
    relay = FakeRelay(REPLY)
    relay.wait.side_effect = [subprocess.TimeoutExpired("docker", 3), -9]
    start_exec.return_value = relay
    transport = ComposeRelayRunnerTransport()
    transport.post("/run", {})

    transport.close()

    relay.stdin.close.assert_called_once_with()
    relay.kill.assert_called_once_with()
    relay.stdout.close.assert_not_called()


def test_forgotten_relay_stops_with_its_transport(start_exec: Mock) -> None:
    """A transport nobody closed still ends its exec when it is collected."""
    relay = FakeRelay(REPLY)
    start_exec.return_value = relay
    transport = ComposeRelayRunnerTransport()
    transport.post("/run", {})

    del transport
    gc.collect()

    relay.stdin.close.assert_called_once_with()


@pytest.mark.parametrize("url", ["http://runner:9000", None])
def test_default_transport_closes_cleanly_unused(
    monkeypatch: pytest.MonkeyPatch, start_exec: Mock, url: str | None
) -> None:
    """Callers close whichever transport they were given, used or not."""
    if url:
        monkeypatch.setenv("RUNNER_URL", url)
    else:
        monkeypatch.delenv("RUNNER_URL", raising=False)
    with closing(default_runner_transport()):
        pass
    start_exec.assert_not_called()


def host_relay(
    monkeypatch: pytest.MonkeyPatch, base_url: str
) -> ComposeRelayRunnerTransport:
    """Return a relay transport that runs the real script on this machine.

    Only the exec is swapped (this Python for the container's). The relay
    script, the pipes, and the transport are the real ones.
    """
    command = [sys.executable, "-I", "-u", "-c", RELAY, base_url, "30"]
    monkeypatch.setattr(
        ComposeRelayRunnerTransport, "_command", lambda self: command
    )
    return ComposeRelayRunnerTransport()


@requires_host_play
def test_real_relay_serves_every_request_from_one_process(
    monkeypatch: pytest.MonkeyPatch, local_runner: str
) -> None:
    """Two programs and an HTTP error all go through one relay process."""
    with host_relay(monkeypatch, local_runner) as transport:
        client = RunnerClient(transport=transport)
        first = client.run("print('one')", [])
        relay = transport._process
        status, body = transport.post("/missing", {})
        second = client.run("print('two')", [])
        assert transport._process is relay
        assert relay.poll() is None

    # Closing its input ended it cleanly.
    assert relay.returncode == 0
    assert (first["screens"], second["screens"]) == (["one"], ["two"])
    assert (status, json.loads(body)) == (404, {"error": "not found"})


def test_real_relay_ends_when_the_runner_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A relay that cannot reach the runner ends, and the host says so."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    base_url = f"http://127.0.0.1:{free_port}"

    with host_relay(monkeypatch, base_url) as transport:
        with pytest.raises(
            RunnerUnavailableError, match="ended before replying"
        ):
            transport.post("/run", {})
