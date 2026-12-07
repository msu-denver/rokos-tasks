"""
File: idle_check.py
Description: Runs on the game VM every few minutes (a systemd timer).
    When no visitor has used the game for IDLE_MINUTES, it hibernates
    the VM through Azure with the VM's own managed identity, so compute
    billing stops until the loading page wakes it again. A visitor is a
    request to the game's host name that carries a cookie, so bots and
    port scanners never keep the VM awake. Standard library only.
Author(s): Tyler Black
"""

import json
import logging
import os
import sys
import time
import urllib.request
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

IMDS = "http://169.254.169.254/metadata"
ARM = "https://management.azure.com"
COMPUTE_API = "2024-07-01"
ACCESS_LOG = Path("/var/log/rokos-caddy/access.log")
# Caddy rolls the log at 5 MiB and keeps two old files beside it.
ROLLED_LOGS = "access-*.log"
STATE_FILE = Path("/var/lib/rokos/idle.json")
# The timer runs every 5 minutes. A gap of more than this between two
# checks means the VM was asleep, so the wake counts as activity.
RESUME_GAP_SECONDS = 600
# Only the end of the log matters; older lines can't be recent.
TAIL_BYTES = 2_000_000

logger = logging.getLogger("idle")


def last_visit(lines: Iterable[str], host: str) -> float:
    """Return the Unix time of the newest visitor request, or 0.

    Args:
        lines: Caddy JSON access-log lines.
        host: The game's host name.

    Returns:
        The newest matching request's time, or 0.0 if there is none.
    """
    newest = 0.0
    for line in lines:
        try:
            entry = json.loads(line)
            request = entry["request"]
            stamp = float(entry["ts"])
        except (ValueError, KeyError, TypeError):
            continue
        if request.get("host") != host:
            continue
        if "Cookie" not in (request.get("headers") or {}):
            continue
        newest = max(newest, stamp)
    return newest


def awake_since(state: dict, now: float) -> float:
    """Return when this awake period began, updating ``state``.

    Args:
        state: The saved state (``last_check``, ``awake_since``).
        now: The current Unix time.

    Returns:
        The start of the current awake period.
    """
    last_check = float(state.get("last_check", 0))
    # A missing start means a hibernate request ran (or this is the first
    # check): either way a new awake period begins now.
    if "awake_since" not in state or now - last_check > RESUME_GAP_SECONDS:
        state["awake_since"] = now
    state["last_check"] = now
    return float(state.get("awake_since", now))


def should_sleep(
    visit: float, since: float, now: float, idle_minutes: float
) -> bool:
    """Return True once the game has been idle for ``idle_minutes``."""
    return now - max(visit, since) >= idle_minutes * 60


def _tail(path: Path) -> list[str]:
    """Return the last lines of one log file (none if it's missing)."""
    if not path.exists():
        return []
    with path.open("rb") as log:
        log.seek(max(0, path.stat().st_size - TAIL_BYTES))
        return log.read().decode("utf-8", "replace").splitlines()


def _log_lines(current: Path) -> list[str]:
    """Return lines from the current log and the newest rolled one.

    Right after a roll the current file can be empty, so the last
    visit is in the rolled file.
    """
    rolled = sorted(current.parent.glob(ROLLED_LOGS), key=_mtime)
    newest = rolled[-1:] if rolled else []
    return [line for path in [*newest, current] for line in _tail(path)]


def _mtime(path: Path) -> float:
    """Return a file's modification time."""
    return path.stat().st_mtime


def _imds(path: str) -> dict:
    """GET an instance-metadata path and return its JSON."""
    request = urllib.request.Request(
        f"{IMDS}/{path}", headers={"Metadata": "true"}
    )
    with urllib.request.urlopen(request, timeout=5) as reply:
        return json.load(reply)


def hibernate() -> None:
    """Ask Azure to hibernate this VM (deallocate with hibernation)."""
    compute = _imds("instance/compute?api-version=2021-02-01")
    token = _imds(
        f"identity/oauth2/token?api-version=2018-02-01&resource={ARM}/"
    )["access_token"]
    vm_id = (
        f"/subscriptions/{compute['subscriptionId']}"
        f"/resourceGroups/{compute['resourceGroupName']}"
        f"/providers/Microsoft.Compute/virtualMachines/{compute['name']}"
    )
    request = urllib.request.Request(
        f"{ARM}{vm_id}/deallocate?hibernate=true&api-version={COMPUTE_API}",
        method="POST",
        data=b"",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=30):
        pass


def main() -> int:
    """Check once; hibernate if idle. Return an exit code."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    host = os.environ["SITE_HOST"]
    idle_minutes = float(os.environ.get("IDLE_MINUTES", "60"))
    now = time.time()
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    since = awake_since(state, now)
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state))
    visit = last_visit(_log_lines(ACCESS_LOG), host)
    if not should_sleep(visit, since, now, idle_minutes):
        return 0
    stamp = datetime.fromtimestamp(max(visit, since)).isoformat()
    logger.info("idle since %s: hibernating", stamp)
    # The next check after waking must see a gap, not stale activity.
    # Written first: the VM can freeze as soon as Azure accepts the call.
    STATE_FILE.write_text(json.dumps({"last_check": now}))
    try:
        hibernate()
    except OSError:
        STATE_FILE.write_text(json.dumps(state))
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
