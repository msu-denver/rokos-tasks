"""
File: function_app.py
Description: The wake Function behind the loading page. POST /api/wake
    reports the game VM's power state and whether the game answers, and
    starts the VM when it is hibernated or stopped. It can only read and
    start that one VM: its managed identity holds nothing else.
Author(s): Tyler Black
"""

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any

import azure.functions as func
from wake_logic import TokenCache, WakeStatus, decide

ARM = "https://management.azure.com"
COMPUTE_API = "2024-07-01"
TOKEN_API = "2019-08-01"
# Several visitors poll at once; one ARM read every few seconds is enough.
STATUS_CACHE_SECONDS = 2.0
PROBE_TIMEOUT_SECONDS = 3.0
ARM_TIMEOUT_SECONDS = 10.0
# urllib follows redirects, so a 3xx never gets here; 4xx or 5xx isn't ready.
HTTP_ERROR = 400

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
_tokens = TokenCache()
_lock = threading.Lock()
_cached: tuple[float, WakeStatus] | None = None


def _setting(name: str) -> str:
    """Return a required app setting."""
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"app setting {name} is missing")
    return value


def _fetch_token() -> tuple[str, float]:
    """Return an ARM token and its expiry from the managed identity."""
    url = (
        f"{_setting('IDENTITY_ENDPOINT')}?resource={ARM}/"
        f"&api-version={TOKEN_API}"
    )
    request = urllib.request.Request(
        url, headers={"X-IDENTITY-HEADER": _setting("IDENTITY_HEADER")}
    )
    with urllib.request.urlopen(request, timeout=ARM_TIMEOUT_SECONDS) as reply:
        body = json.load(reply)
    return body["access_token"], float(body["expires_on"])


def _arm(method: str, path: str) -> dict[str, Any]:
    """Call ARM on the VM and return the JSON reply (or {})."""
    token = _tokens.get(_fetch_token, time.time())
    request = urllib.request.Request(
        f"{ARM}{_setting('VM_RESOURCE_ID')}{path}"
        f"{'&' if '?' in path else '?'}api-version={COMPUTE_API}",
        method=method,
        data=b"" if method == "POST" else None,
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=ARM_TIMEOUT_SECONDS) as reply:
        raw = reply.read()
    return json.loads(raw) if raw else {}


def _site_answers() -> bool:
    """Return True if the game's front page answers normally (< 400)."""
    request = urllib.request.Request(
        f"{_setting('SITE_URL')}/", headers={"User-Agent": "rokos-wake"}
    )
    try:
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT_SECONDS):
            return True
    except urllib.error.HTTPError as error:
        return error.code < HTTP_ERROR
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _status() -> WakeStatus:
    """Read the VM, probe the site, and start the VM if it's asleep."""
    view = _arm("GET", "/instanceView")
    codes = [status.get("code", "") for status in view.get("statuses", [])]
    status = decide(codes, _site_answers)
    if status.should_start:
        _arm("POST", "/start")
        logging.info("wake: started the VM from %s", status.vm)
    return status


def _cached_status() -> WakeStatus:
    """Return a recent status, so a crowd of pollers costs one ARM read."""
    global _cached
    with _lock:
        now = time.monotonic()
        if _cached and now - _cached[0] < STATUS_CACHE_SECONDS:
            return _cached[1]
        status = _status()
        _cached = (now, status)
        return status


@app.route(route="wake", methods=["POST"])
def wake(req: func.HttpRequest) -> func.HttpResponse:
    """Report the game's state and wake its VM when needed."""
    try:
        status = _cached_status()
    except (urllib.error.URLError, OSError, KeyError, RuntimeError) as err:
        logging.error("wake failed: %s", err)
        return func.HttpResponse(
            json.dumps({"vm": "unknown", "app": False}),
            status_code=502,
            mimetype="application/json",
        )
    return func.HttpResponse(
        json.dumps({"vm": status.vm, "app": status.app}),
        mimetype="application/json",
        headers={"Cache-Control": "no-store"},
    )
