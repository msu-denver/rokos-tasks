"""
File: test_runner_client.py
Description: Integration tests for RunnerClient over real HTTP against
    the runner server (host mode) and with an injected transport. Runner
    failures become errors that are never the player's fault.
Author(s): Richard Hall, Tyler Black
"""

import http.client
import json
import re
import socket
import threading
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import pytest

from src.business.campaigns.runner_player import RunnerCheckPlayer
from src.business.campaigns.validator import CampaignValidator
from src.business.runner_client import (
    DEFAULT_TIMEOUT_SECONDS,
    WORST_CASE_SECONDS,
    CheckScriptBrokenError,
    RunnerClient,
    RunnerRejectedError,
    RunnerUnavailableError,
)
from src.business.runner_transport import HttpRunnerTransport, RunnerTransport
from src.runner.grading import CHECK_RUN_MARGIN_SECONDS
from src.runner.limits import PRODUCTION_LIMITS, SandboxLimits
from src.runner.server import RunnerHTTPServer
from src.runner.service import SLOT_WAIT_SECONDS, RunnerService
from src.runner.session import REAP_TIMEOUT_SECONDS
from src.runner.slots import SlotPool
from tests.conftest import requires_host_play

ROOT = Path(__file__).resolve().parents[2]

ECHO = "while True:\n    print(input())\n"
ECHO_CHECK = (
    "def check(game):\n    game.check(game.send('q') == 'q', 'echo')\n"
)


@requires_host_play
def test_pass_and_fail_verdicts(local_runner: str) -> None:
    client = RunnerClient(local_runner)
    assert client.grade(ECHO, ECHO_CHECK)["verdict"] == "pass"
    failing = client.grade("input()\nprint('x')\ninput()\n", ECHO_CHECK)
    assert (failing["verdict"], failing["rule"]) == ("fail", "echo")


@requires_host_play
def test_broken_check_script(local_runner: str) -> None:
    with pytest.raises(CheckScriptBrokenError):
        RunnerClient(local_runner).grade(ECHO, "def check(game):\n    1 / 0\n")


@requires_host_play
def test_beginner_seed_validates_through_runner(local_runner: str) -> None:
    """Play the committed beginner campaign through the runner HTTP API."""
    path = ROOT / "content/campaigns/seed/beginner/traffic_light.json"
    campaign = json.loads(path.read_text(encoding="utf-8"))
    transport = HttpRunnerTransport(local_runner, DEFAULT_TIMEOUT_SECONDS)
    player = RunnerCheckPlayer(RunnerClient(transport=transport))
    assert CampaignValidator.validate(campaign, player=player) == []


@pytest.fixture
def busy_runner(tmp_path: Path) -> Iterator[str]:
    service = RunnerService(
        SlotPool([]), SandboxLimits(memory_bytes=None), slot_wait_seconds=0
    )
    server = RunnerHTTPServer(("127.0.0.1", 0), service, check_peers=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()
    thread.join()


def test_busy_runner_is_unavailable(busy_runner: str) -> None:
    with mock.patch("src.business.runner_client.logger") as logger:
        with pytest.raises(RunnerUnavailableError, match="503"):
            RunnerClient(busy_runner).grade(ECHO, ECHO_CHECK)
    logger.error.assert_called_once()


def test_unreachable_runner_is_unavailable() -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    with pytest.raises(RunnerUnavailableError):
        RunnerClient(f"http://127.0.0.1:{free_port}").grade(ECHO, ECHO_CHECK)


def test_timeout_is_unavailable() -> None:
    with mock.patch(
        "urllib.request.urlopen",
        side_effect=TimeoutError("timed out"),
    ):
        with pytest.raises(RunnerUnavailableError, match="timed out"):
            RunnerClient("http://runner:9000").grade(ECHO, ECHO_CHECK)


def test_bad_json_reply_is_unavailable() -> None:
    response = mock.MagicMock()
    response.__enter__.return_value.code = 200
    response.__enter__.return_value.read.return_value = b"<html>"
    with mock.patch(
        "urllib.request.urlopen",
        return_value=response,
    ):
        with pytest.raises(RunnerUnavailableError, match="bad JSON"):
            RunnerClient("http://runner:9000").grade(ECHO, ECHO_CHECK)


def test_error_reply_without_json_is_unavailable() -> None:
    transport = mock.Mock()
    transport.post.return_value = (502, b"Bad gateway")
    with mock.patch("src.business.runner_client.logger"):
        with pytest.raises(RunnerUnavailableError, match="502"):
            RunnerClient(transport=transport).grade(ECHO, ECHO_CHECK)


@pytest.fixture
def hang_up_server() -> Iterator[str]:
    """A server that accepts each connection and closes it unanswered."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    stop = threading.Event()

    def serve() -> None:
        while not stop.is_set():
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            connection.recv(65536)
            connection.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    stop.set()
    listener.close()
    thread.join(timeout=5)


def test_dropped_connection_is_unavailable(hang_up_server: str) -> None:
    """A runner that hangs up mid-request is never the player's fault."""
    with pytest.raises(RunnerUnavailableError):
        RunnerClient(hang_up_server).grade(ECHO, ECHO_CHECK)


@pytest.mark.parametrize(
    "error",
    [
        http.client.IncompleteRead(b"partial"),
        http.client.RemoteDisconnected("gone"),
        ConnectionResetError("reset"),
    ],
)
def test_broken_reply_is_unavailable(error: Exception) -> None:
    with mock.patch(
        "urllib.request.urlopen",
        side_effect=error,
    ):
        with pytest.raises(RunnerUnavailableError):
            RunnerClient("http://runner:9000").grade(ECHO, ECHO_CHECK)


def test_client_timeout_covers_the_runner_worst_case() -> None:
    """A slow but valid verdict must arrive before the client gives up.

    The worst case is a full wait for two slots, the check script's whole
    clock, and two reaps. The web server's own timeout must be longer.
    """
    worst_case = (
        SLOT_WAIT_SECONDS
        + PRODUCTION_LIMITS.run_seconds
        + CHECK_RUN_MARGIN_SECONDS
        + 2 * REAP_TIMEOUT_SECONDS
    )
    assert WORST_CASE_SECONDS == worst_case
    assert DEFAULT_TIMEOUT_SECONDS > worst_case
    dockerfile = (ROOT / "Dockerfile").read_text("utf-8")
    gunicorn_timeout = int(
        re.search(r'"--timeout", "(\d+)"', dockerfile).group(1)
    )
    assert gunicorn_timeout > DEFAULT_TIMEOUT_SECONDS


def test_run_returns_reply() -> None:
    transport = mock.Mock(spec=RunnerTransport)
    reply = {
        "status": "completed",
        "screens": ["start", "answer"],
        "finished": True,
        "stderr": "",
        "exit_code": None,
    }
    transport.post.return_value = (200, json.dumps(reply).encode())
    assert RunnerClient(transport=transport).run("program", ["a"]) == reply
    transport.post.assert_called_once_with(
        "/run", {"code": "program", "inputs": ["a"]}
    )


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (400, b'{"error": "bad request"}'),
        (500, b'{"status": "runner_error"}'),
        (503, b'{"error": "busy"}'),
    ],
)
def test_run_http_errors_are_unavailable(status: int, body: bytes) -> None:
    transport = mock.Mock(spec=RunnerTransport)
    transport.post.return_value = (status, body)
    with pytest.raises(RunnerUnavailableError, match=str(status)):
        RunnerClient(transport=transport).run("program", [])


@pytest.mark.parametrize("body", [b"<html>", b"[]", b"\xff"])
def test_run_rejects_bad_replies(body: bytes) -> None:
    transport = mock.Mock(spec=RunnerTransport)
    transport.post.return_value = (200, body)
    with pytest.raises(RunnerUnavailableError, match="bad JSON"):
        RunnerClient(transport=transport).run("program", [])


def test_grade_returns_verdict() -> None:
    transport = mock.Mock(spec=RunnerTransport)
    transport.post.return_value = (200, b'{"verdict": "pass"}')
    assert RunnerClient(transport=transport).grade("program", "check") == {
        "verdict": "pass"
    }
    transport.post.assert_called_once_with(
        "/grade", {"code": "program", "check_script": "check"}
    )


def test_grade_reports_a_broken_check_script() -> None:
    transport = mock.Mock(spec=RunnerTransport)
    transport.post.return_value = (500, b'{"status": "check_error"}')
    with pytest.raises(
        CheckScriptBrokenError, match="the check script failed"
    ):
        RunnerClient(transport=transport).grade("program", "check")


def test_client_requires_a_connection() -> None:
    with pytest.raises(ValueError, match="base URL or transport"):
        RunnerClient()


def test_a_bad_request_is_a_rejection() -> None:
    """A 400 is the runner refusing the request, not an outage."""
    transport = mock.Mock(spec=RunnerTransport)
    transport.post.return_value = (400, b'{"error": "too big"}')
    with pytest.raises(RunnerRejectedError, match="400"):
        RunnerClient(transport=transport).grade("program", "check")
