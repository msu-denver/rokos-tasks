"""
File: conftest.py
Description: Fixtures for the hostile-code suite. Each test posts a run
    to the real runner container (started by `make runner`) from inside
    the container, so the runner stays on its internal-only network.
Author(s): Richard Hall, Tyler Black
"""

import json
from collections.abc import Callable

import pytest

from src.business.runner_transport import ComposeExecRunnerTransport

RunInSandbox = Callable[..., dict]
GradeInSandbox = Callable[[str, str], dict]


def post_in_container(path: str, payload: dict) -> dict:
    """POST ``payload`` to the runner from inside its container."""
    _, body = ComposeExecRunnerTransport().post(path, payload)
    return json.loads(body)


@pytest.fixture(scope="session")
def run_in_sandbox() -> RunInSandbox:
    """Return a function that plays ``code`` in the runner container.

    The returned function takes the program source and the input lines
    (none by default) and returns the runner's JSON reply.
    """

    def run(code: str, inputs: list[str] | None = None) -> dict:
        return post_in_container(
            "/run", {"code": code, "inputs": inputs or []}
        )

    return run


@pytest.fixture(scope="session")
def grade_in_sandbox() -> GradeInSandbox:
    """Return a function that grades ``code`` with a check script."""

    def grade(code: str, check_script: str) -> dict:
        return post_in_container(
            "/grade", {"code": code, "check_script": check_script}
        )

    return grade
