"""
File: runner_player.py
Description: Plays campaign programs and check scripts in the runner
    container for validation.
Author(s): Tyler Black
"""

from src.business.campaigns.check_runner import CheckRunError
from src.business.runner_client import (
    CheckScriptBrokenError,
    RunnerClient,
    RunnerRejectedError,
)


class RunnerCheckPlayer:
    """Implements CheckPlayer through the sandbox runner API."""

    def __init__(self, client: RunnerClient) -> None:
        """Use ``client`` for both grading and screen capture."""
        self._client = client

    def grade(self, code: str, check_script: str) -> dict:
        """Return the verdict or report a broken check as a campaign error."""
        try:
            return self._client.grade(code, check_script)
        except CheckScriptBrokenError as error:
            raise CheckRunError(str(error)) from error
        except RunnerRejectedError as error:
            # Too big or malformed: a campaign problem, not an outage.
            raise CheckRunError(
                "the runner refused the program (too large or invalid)"
            ) from error

    def screens(self, code: str, inputs: list[str]) -> list[str]:
        """Return the screens or raise CheckRunError for a program failure."""
        try:
            reply = self._client.run(code, inputs)
        except RunnerRejectedError as error:
            raise CheckRunError(
                "the runner refused the program (too large or invalid)"
            ) from error
        status = reply["status"]
        # A clean exit is completed unless another input was sent.
        if status == "completed":
            return reply["screens"]
        raise CheckRunError(f"the program failed: {status}. {reply['stderr']}")
