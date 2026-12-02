"""
File: test_runner_transport.py
Description: Tests direct HTTP and Compose exec runner transports.
Author(s): Tyler Black
"""

import io
import json
import subprocess
import urllib.error
import urllib.request
from unittest.mock import Mock

import pytest

from src.business import runner_transport
from src.business.runner_client import RunnerClient
from src.business.runner_transport import (
    CLIENT,
    ComposeExecRunnerTransport,
    HttpRunnerTransport,
    RunnerUnavailableError,
    default_runner_transport,
)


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


@pytest.mark.parametrize(
    "output",
    [
        b"garbage",
        b'{"status": 200}',
        b'{"status": true, "body": "reply"}',
        b'{"status": 200, "body": 42}',
        rb'{"status": 200, "body": "\u2603"}',
    ],
)
def test_compose_exec_rejects_garbage_output(
    monkeypatch: pytest.MonkeyPatch, output: bytes
) -> None:
    """Reject malformed Compose wrappers and invalid field types."""
    run = Mock(return_value=subprocess.CompletedProcess([], 0, output))
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RunnerUnavailableError, match="invalid reply"):
        ComposeExecRunnerTransport().post("/run", {})


@pytest.mark.parametrize("status", [200, 500])
def test_http_post_records_elapsed(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
) -> None:
    """Measure runner HTTP time for successful and HTTP-error replies."""
    body = b'{"status": "completed"}'
    response = io.BytesIO(body)
    response.code = status
    opener = Mock(return_value=response)
    if status == 500:
        opener.side_effect = urllib.error.HTTPError(
            "http://runner:9000/grade", status, "Internal error", {}, response
        )
    monkeypatch.setattr(urllib.request, "urlopen", opener)
    clock = Mock()
    clock.monotonic.side_effect = [10.0, 10.25]
    monkeypatch.setattr(runner_transport, "time", clock)

    transport = HttpRunnerTransport("http://runner:9000", timeout=5)
    assert transport.last_elapsed is None
    assert transport.post("/grade", {}) == (status, body)
    assert transport.last_elapsed == 0.25


@pytest.mark.parametrize(
    ("wrapper", "expected"),
    [
        ({"elapsed": 0.125}, 0.125),
        ({"elapsed": 2}, 2.0),
        ({}, None),
        ({"elapsed": None}, None),
        ({"elapsed": "0.125"}, None),
        ({"elapsed": True}, None),
    ],
)
def test_compose_exec_updates_elapsed(
    monkeypatch: pytest.MonkeyPatch,
    wrapper: dict[str, object],
    expected: float | None,
) -> None:
    """Read wrapper timing and clear previous timing when unavailable."""
    first = b'{"status": 200, "body": "first", "elapsed": 0.5}'
    second = json.dumps({"status": 200, "body": "second", **wrapper}).encode()
    run = Mock(
        side_effect=[
            subprocess.CompletedProcess([], 0, first),
            subprocess.CompletedProcess([], 0, second),
        ]
    )
    monkeypatch.setattr(subprocess, "run", run)
    transport = ComposeExecRunnerTransport()

    assert transport.post("/grade", {}) == (200, b"first")
    assert transport.last_elapsed == 0.5
    assert transport.post("/grade", {}) == (200, b"second")
    if expected is None:
        assert transport.last_elapsed is None
    else:
        assert isinstance(transport.last_elapsed, float)
        assert transport.last_elapsed == expected


@pytest.mark.parametrize("elapsed", [0.0, 0.125, None])
def test_runner_grade_forwards_available_elapsed(
    elapsed: float | None,
) -> None:
    """Include timing in the grading verdict whenever it is known."""
    transport = Mock(last_elapsed=elapsed)
    transport.post.return_value = (200, b'{"status": "completed"}')
    expected: dict[str, str | float] = {"status": "completed"}
    if elapsed is not None:
        expected["elapsed_seconds"] = elapsed

    assert (
        RunnerClient(transport=transport).grade("player", "check") == expected
    )
    transport.post.assert_called_once_with(
        "/grade", {"code": "player", "check_script": "check"}
    )


def test_default_runner_transport_with_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use HTTP when the runner URL is configured."""
    monkeypatch.setenv("RUNNER_URL", "http://runner:9000")
    assert isinstance(default_runner_transport(), HttpRunnerTransport)


def test_default_runner_transport_without_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use Compose exec when the runner URL is absent."""
    monkeypatch.delenv("RUNNER_URL", raising=False)
    assert isinstance(default_runner_transport(), ComposeExecRunnerTransport)
