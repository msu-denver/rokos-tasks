"""
File: test_runner_player.py
Description: Tests campaign grading and screen capture through a runner
    client.
Author(s): Tyler Black
"""

import re
from unittest.mock import Mock

import pytest

from src.business.campaigns.check_runner import CheckRunError
from src.business.campaigns.runner_player import RunnerCheckPlayer
from src.business.runner_client import (
    CheckScriptBrokenError,
    RunnerClient,
    RunnerRejectedError,
    RunnerUnavailableError,
)


def test_grade_returns_the_client_verdict() -> None:
    client = Mock(spec=RunnerClient)
    client.grade.return_value = {"verdict": "fail", "reason": "rule"}
    assert RunnerCheckPlayer(client).grade("program", "check") == {
        "verdict": "fail",
        "reason": "rule",
    }
    client.grade.assert_called_once_with("program", "check")


def test_grade_converts_a_broken_check_to_a_campaign_problem() -> None:
    client = Mock(spec=RunnerClient)
    error = CheckScriptBrokenError("the check script failed")
    client.grade.side_effect = error
    with pytest.raises(CheckRunError, match="the check script failed"):
        RunnerCheckPlayer(client).grade("program", "check")


def test_unavailable_runner_errors_propagate() -> None:
    client = Mock(spec=RunnerClient)
    error = RunnerUnavailableError("runner replied 503")
    client.grade.side_effect = error
    client.run.side_effect = error
    player = RunnerCheckPlayer(client)
    with pytest.raises(RunnerUnavailableError) as grade_error:
        player.grade("program", "check")
    with pytest.raises(RunnerUnavailableError) as run_error:
        player.screens("program", [])
    assert grade_error.value is run_error.value is error


@pytest.mark.parametrize(
    ("inputs", "screens", "finished"),
    [([], ["hello"], True), (["input"], ["", "input"], False)],
)
def test_completed_runs_return_the_screens(
    inputs: list[str], screens: list[str], finished: bool
) -> None:
    client = Mock(spec=RunnerClient)
    client.run.return_value = {
        "status": "completed",
        "screens": screens,
        "finished": finished,
        "stderr": "",
        "exit_code": None,
    }
    assert RunnerCheckPlayer(client).screens("program", inputs) == screens
    client.run.assert_called_once_with("program", inputs)


@pytest.mark.parametrize(
    ("status", "stderr"),
    [
        ("crashed", "Traceback"),
        ("exited", ""),
        ("turn_timeout", ""),
        ("run_timeout", ""),
        ("output_limit", ""),
    ],
)
def test_failed_runs_are_campaign_problems(status: str, stderr: str) -> None:
    client = Mock(spec=RunnerClient)
    client.run.return_value = {"status": status, "stderr": stderr}
    message = re.escape(f"the program failed: {status}. {stderr}")
    with pytest.raises(CheckRunError, match=f"^{message}$"):
        RunnerCheckPlayer(client).screens("program", ["input"])


def test_a_refused_program_is_a_campaign_problem() -> None:
    """A 400 (say, a program too big for the runner) rejects the stage."""
    client = Mock(spec=RunnerClient)
    client.grade.side_effect = RunnerRejectedError("runner replied 400")
    client.run.side_effect = RunnerRejectedError("runner replied 400")
    player = RunnerCheckPlayer(client)
    with pytest.raises(CheckRunError, match="refused the program"):
        player.grade("x" * 70_000, "check")
    with pytest.raises(CheckRunError, match="refused the program"):
        player.screens("x" * 70_000, [])
