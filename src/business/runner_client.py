"""
File: runner_client.py
Description: Calls the runner's /run and /grade endpoints and maps
    infrastructure and check-script failures to business-layer errors.
Author(s): Richard Hall, Tyler Black
"""

import json
import logging
from http import HTTPStatus

from src.business.runner_transport import HttpRunnerTransport, RunnerTransport
from src.business.runner_transport import (
    RunnerUnavailableError as RunnerUnavailableError,
)

# The runner's worst case: up to 15 s waiting for two free slots, up to
# 12 s on the check script's clock, then reaping both slots (up to 5 s
# each). A margin on top keeps a slow verdict from showing as a 503.
# A unit test pins this to the runner's own constants; the web
# container's gunicorn timeout (Dockerfile) must stay above it.
WORST_CASE_SECONDS = 15.0 + 12.0 + 2 * 5.0
DEFAULT_TIMEOUT_SECONDS = WORST_CASE_SECONDS + 5.0

logger = logging.getLogger(__name__)


class CheckScriptBrokenError(Exception):
    """The stage's check script failed in the runner: a campaign bug."""


class RunnerRejectedError(RunnerUnavailableError):
    """The runner refused the request itself (HTTP 400), for example
    because the program is larger than it accepts.
    """


class RunnerClient:
    """Calls the runner's HTTP API."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: RunnerTransport | None = None,
    ) -> None:
        """Use a supplied transport or connect to ``base_url`` over HTTP."""
        if transport is None:
            if base_url is None:
                raise ValueError("a runner base URL or transport is required")
            transport = HttpRunnerTransport(base_url, timeout)
        self._transport = transport

    def grade(self, code: str, check_script: str) -> dict:
        """Have ``check_script`` play ``code`` and return the verdict.

        Args:
            code: The player's program.
            check_script: The current stage's check script.

        Returns:
            The runner's verdict, as documented in src/runner/AGENTS.md.

        Raises:
            RunnerUnavailableError: If the runner couldn't grade.
            CheckScriptBrokenError: If the check script itself failed.
        """
        verdict = self._post(
            "/grade", {"code": code, "check_script": check_script}
        )
        elapsed = getattr(self._transport, "last_elapsed", None)
        if elapsed is not None:
            # How long the runner took, without any transport overhead.
            verdict["elapsed_seconds"] = elapsed
        return verdict

    def run(self, code: str, inputs: list[str]) -> dict:
        """Play ``code`` through ``inputs`` and return the runner's reply."""
        return self._post("/run", {"code": code, "inputs": inputs})

    def _post(self, path: str, payload: dict) -> dict:
        """Decode a successful reply or raise the matching runner error."""
        code, body = self._transport.post(path, payload)
        try:
            reply = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            reply = None
        if not HTTPStatus.OK <= code < HTTPStatus.MULTIPLE_CHOICES:
            raise self._error_for(code, reply)
        if not isinstance(reply, dict):
            raise RunnerUnavailableError("the runner sent bad JSON")
        return reply

    @staticmethod
    def _error_for(code: int, reply: object) -> Exception:
        """Return the exception matching the runner's error reply."""
        status = reply.get("status") if isinstance(reply, dict) else None
        if code == HTTPStatus.INTERNAL_SERVER_ERROR and (
            status == "check_error"
        ):
            return CheckScriptBrokenError("the check script failed")
        if code == HTTPStatus.BAD_REQUEST:
            return RunnerRejectedError(f"runner replied {code}")
        logger.error("runner replied %s (%s)", code, status)
        return RunnerUnavailableError(f"runner replied {code}")
