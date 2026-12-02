"""
File: test_runner_transport.py
Description: Tests direct HTTP and Compose exec runner transports.
Author(s): Tyler Black
"""

import io
import subprocess
import urllib.error
import urllib.request
from unittest.mock import Mock

import pytest

from src.business.runner_transport import (
    CLIENT,
    ComposeExecRunnerTransport,
    HttpRunnerTransport,
    RunnerUnavailableError,
)


def test_http_post(monkeypatch: pytest.MonkeyPatch) -> None:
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
    body = b'{"status": "check_error"}'
    error = urllib.error.HTTPError(
        "http://runner:9000/grade", 500, "Internal error", {}, io.BytesIO(body)
    )
    monkeypatch.setattr(urllib.request, "urlopen", Mock(side_effect=error))
    transport = HttpRunnerTransport("http://runner:9000", timeout=5)
    assert transport.post("/grade", {}) == (500, body)


def test_http_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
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
    run = Mock(return_value=subprocess.CompletedProcess([], 0, output))
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RunnerUnavailableError, match="invalid reply"):
        ComposeExecRunnerTransport().post("/run", {})
