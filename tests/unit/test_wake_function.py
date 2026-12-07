"""
File: test_wake_function.py
Description: Unit tests for the wake Function's handler and the VM's
    hibernate call: the Azure Resource Manager URLs they build, the start
    call, the 2-second status cache, and the 502 reply when Azure fails.
    azure.functions is replaced by a small stand-in and every HTTP call by
    a fake, so nothing reaches Azure.
Author(s): Tyler Black
"""

import importlib.util
import io
import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
AZURE = ROOT / "deploy" / "azure"
VM_ID = (
    "/subscriptions/sub-1/resourceGroups/rokos-hosting-rg"
    "/providers/Microsoft.Compute/virtualMachines/rokos-vm"
)
SITE = "https://game.example"
IDENTITY = "http://identity.local/msi/token"
ARM = "https://management.azure.com"


class _Response:
    """What azure.functions.HttpResponse keeps: body, status, headers."""

    def __init__(
        self,
        body: str,
        status_code: int = 200,
        mimetype: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.body = body
        self.status_code = status_code
        self.mimetype = mimetype
        self.headers = headers or {}


def _functions_stub() -> ModuleType:
    """Return a stand-in for the azure.functions package."""
    module = ModuleType("azure.functions")

    class FunctionApp:
        def __init__(self, **_: Any) -> None:
            pass

        def route(self, **_: Any) -> Callable:
            return lambda handler: handler

    module.FunctionApp = FunctionApp
    module.AuthLevel = SimpleNamespace(ANONYMOUS="anonymous")
    module.HttpRequest = object
    module.HttpResponse = _Response
    return module


def _load(
    name: str, path: Path, monkeypatch: pytest.MonkeyPatch
) -> ModuleType:
    """Import a deploy script by path for one test.

    deploy/ isn't a package. monkeypatch puts back whatever module held
    the name before, so other test files keep their own copies.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def function_app(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load function_app.py fresh, with its settings and no cache."""
    azure = ModuleType("azure")
    azure.functions = _functions_stub()
    monkeypatch.setitem(sys.modules, "azure", azure)
    monkeypatch.setitem(sys.modules, "azure.functions", azure.functions)
    function_dir = AZURE / "wake_function"
    _load("wake_logic", function_dir / "wake_logic.py", monkeypatch)
    module = _load(
        "function_app", function_dir / "function_app.py", monkeypatch
    )
    monkeypatch.setenv("IDENTITY_ENDPOINT", IDENTITY)
    monkeypatch.setenv("IDENTITY_HEADER", "header-secret")
    monkeypatch.setenv("VM_RESOURCE_ID", VM_ID)
    monkeypatch.setenv("SITE_URL", SITE)
    return module


class _Azure:
    """A fake urlopen that plays the identity endpoint, ARM, and the site."""

    def __init__(self, power: str, site_up: bool = True) -> None:
        self.power = power
        self.site_up = site_up
        self.calls: list[urllib.request.Request] = []
        self.fail_arm = False

    def urls(self, part: str) -> list[str]:
        """Return the URLs called that contain ``part``."""
        return [call.full_url for call in self.calls if part in call.full_url]

    def __call__(
        self, request: urllib.request.Request, timeout: float
    ) -> io.BytesIO:
        self.calls.append(request)
        url = request.full_url
        if url.startswith(IDENTITY):
            token = {"access_token": "arm-token", "expires_on": "4102444800"}
            return io.BytesIO(json.dumps(token).encode())
        if url.startswith(ARM):
            if self.fail_arm:
                raise urllib.error.URLError("Azure is down")
            if "/instanceView" in url:
                view = {"statuses": [{"code": f"PowerState/{self.power}"}]}
                return io.BytesIO(json.dumps(view).encode())
            return io.BytesIO(b"")
        if url == f"{SITE}/":
            if not self.site_up:
                raise urllib.error.URLError("refused")
            return io.BytesIO(b"<html></html>")
        raise AssertionError(f"unexpected URL {url}")


def _reply(response: _Response) -> dict[str, Any]:
    return json.loads(response.body)


def test_wake_starts_an_asleep_vm_once(
    function_app: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    azure = _Azure("deallocated")
    monkeypatch.setattr(function_app.urllib.request, "urlopen", azure)

    response = function_app.wake(None)

    assert response.status_code == 200
    assert _reply(response) == {"vm": "asleep", "app": False}
    assert azure.urls("/start") == [
        f"{ARM}{VM_ID}/start?api-version={function_app.COMPUTE_API}"
    ]
    start = next(call for call in azure.calls if "/start" in call.full_url)
    assert start.get_method() == "POST"
    assert start.get_header("Authorization") == "Bearer arm-token"
    assert azure.urls(SITE) == []


def test_wake_reports_the_game_ready_without_starting_it(
    function_app: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    azure = _Azure("running")
    monkeypatch.setattr(function_app.urllib.request, "urlopen", azure)

    response = function_app.wake(None)

    assert _reply(response) == {"vm": "running", "app": True}
    assert response.headers == {"Cache-Control": "no-store"}
    assert azure.urls("/start") == []
    assert azure.urls("/instanceView") == [
        f"{ARM}{VM_ID}/instanceView?api-version={function_app.COMPUTE_API}"
    ]


def test_wake_asks_for_a_token_with_the_identity_header(
    function_app: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    azure = _Azure("running", site_up=False)
    monkeypatch.setattr(function_app.urllib.request, "urlopen", azure)

    assert _reply(function_app.wake(None)) == {"vm": "running", "app": False}

    token = azure.calls[0]
    assert token.full_url == (
        f"{IDENTITY}?resource={ARM}/&api-version={function_app.TOKEN_API}"
    )
    assert token.get_header("X-identity-header") == "header-secret"


def test_wake_returns_502_when_azure_fails(
    function_app: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    azure = _Azure("deallocated")
    azure.fail_arm = True
    monkeypatch.setattr(function_app.urllib.request, "urlopen", azure)

    response = function_app.wake(None)

    assert response.status_code == 502
    assert _reply(response) == {"vm": "unknown", "app": False}


def test_wake_returns_502_without_its_settings(
    function_app: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VM_RESOURCE_ID")
    monkeypatch.setattr(
        function_app.urllib.request, "urlopen", _Azure("running")
    )

    assert function_app.wake(None).status_code == 502


def test_wake_reuses_its_status_for_two_seconds(
    function_app: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    azure = _Azure("starting")
    clock = iter([100.0, 101.9, 102.0])
    monkeypatch.setattr(function_app.urllib.request, "urlopen", azure)
    monkeypatch.setattr(function_app.time, "monotonic", lambda: next(clock))

    reads = []
    for _ in range(3):
        assert _reply(function_app.wake(None)) == {
            "vm": "starting",
            "app": False,
        }
        reads.append(len(azure.urls("/instanceView")))

    assert reads == [1, 1, 2]


def test_wake_starts_the_vm_once_for_a_crowd_of_pollers(
    function_app: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    azure = _Azure("deallocated")
    clock = iter([100.0, 100.5, 101.0])
    monkeypatch.setattr(function_app.urllib.request, "urlopen", azure)
    monkeypatch.setattr(function_app.time, "monotonic", lambda: next(clock))

    for _ in range(3):
        assert _reply(function_app.wake(None))["vm"] == "asleep"

    assert len(azure.urls("/start")) == 1


# --- the VM's hibernate call ---------------------------------------------


def test_hibernate_deallocates_this_vm_with_hibernation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    idle = _load("idle_check", AZURE / "vm" / "idle_check.py", monkeypatch)
    calls: list[urllib.request.Request] = []
    compute = {
        "subscriptionId": "sub-1",
        "resourceGroupName": "rokos-hosting-rg",
        "name": "rokos-vm",
    }

    def urlopen(request: urllib.request.Request, timeout: float) -> Any:
        calls.append(request)
        if "instance/compute" in request.full_url:
            return io.BytesIO(json.dumps(compute).encode())
        if "identity/oauth2/token" in request.full_url:
            return io.BytesIO(b'{"access_token": "vm-token"}')
        return io.BytesIO(b"")

    monkeypatch.setattr(idle.urllib.request, "urlopen", urlopen)

    idle.hibernate()

    metadata, token, deallocate = calls
    for call in (metadata, token):
        assert call.full_url.startswith(idle.IMDS)
        assert call.get_header("Metadata") == "true"
    assert f"resource={ARM}/" in token.full_url
    assert deallocate.full_url == (
        f"{ARM}{VM_ID}/deallocate?hibernate=true"
        f"&api-version={idle.COMPUTE_API}"
    )
    assert deallocate.get_method() == "POST"
    assert deallocate.get_header("Authorization") == "Bearer vm-token"
