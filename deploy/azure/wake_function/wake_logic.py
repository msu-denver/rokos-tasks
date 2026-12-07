"""
File: wake_logic.py
Description: The wake Function's decisions, kept free of Azure and HTTP
    so they can be unit-tested: what the VM's status codes mean, when to
    start it, and how long an ARM token stays usable.
Author(s): Tyler Black
"""

import urllib.error
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# States the loading page shows. "asleep" covers hibernated, deallocated,
# and stopped: each means "press start".
ASLEEP = "asleep"
STARTING = "starting"
RUNNING = "running"
STOPPING = "stopping"
UNKNOWN = "unknown"
_POWER = {
    "PowerState/deallocated": ASLEEP,
    "PowerState/stopped": ASLEEP,
    "PowerState/starting": STARTING,
    "PowerState/running": RUNNING,
    "PowerState/deallocating": STOPPING,
    "PowerState/stopping": STOPPING,
}
# The game counts as ready only on a normal answer. urllib follows
# redirects itself, so a 3xx never reaches the error branch.
HTTP_ERROR = 400
# Refresh a token this many seconds before it expires.
TOKEN_MARGIN_SECONDS = 300.0


@dataclass(frozen=True)
class WakeStatus:
    """What the loading page needs, and whether to start the VM."""

    vm: str
    app: bool
    should_start: bool = False


def power_state(codes: list[str]) -> str:
    """Return the loading page's name for the VM's power state.

    Args:
        codes: The ``code`` of every status in the VM's instance view.

    Returns:
        One of asleep, starting, running, stopping, or unknown.
    """
    for code in codes:
        if code in _POWER:
            return _POWER[code]
    return UNKNOWN


def decide(codes: list[str], site_answers: Callable[[], bool]) -> WakeStatus:
    """Decide what to report and whether to start the VM.

    The site is probed only while the VM runs, so a sleeping VM costs no
    probe timeout. A VM that is still going to sleep is left alone: the
    page asks again, and the next call finds it asleep and starts it.

    Args:
        codes: The VM's instance-view status codes.
        site_answers: Probes the game; True when it answers.

    Returns:
        The status, with ``should_start`` set when the VM is asleep.
    """
    state = power_state(codes)
    if state == RUNNING:
        return WakeStatus(vm=state, app=site_answers())
    return WakeStatus(vm=state, app=False, should_start=state == ASLEEP)


def site_answers(open_url: Callable[[], Any]) -> bool:
    """Return True if the game's page answers with a status below 400.

    Args:
        open_url: Opens the page (``urllib.request.urlopen`` bound to the
            request and timeout); its result is used as a context manager.

    Returns:
        True for a normal answer; False for an error status, a refused
        connection, or a timeout.
    """
    try:
        with open_url():
            return True
    except urllib.error.HTTPError as error:
        return error.code < HTTP_ERROR
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


class TokenCache:
    """Keep one bearer token until shortly before it expires."""

    def __init__(self) -> None:
        """Start empty."""
        self._token = ""
        self._expires_on = 0.0

    def get(self, fetch: Callable[[], tuple[str, float]], now: float) -> str:
        """Return a usable token, fetching a new one when needed.

        Args:
            fetch: Returns a new ``(token, expires_on)`` pair, where
                ``expires_on`` is in Unix seconds.
            now: The current Unix time.

        Returns:
            The bearer token.
        """
        if not self._token or now >= self._expires_on - TOKEN_MARGIN_SECONDS:
            self._token, self._expires_on = fetch()
        return self._token
