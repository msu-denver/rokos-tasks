"""
File: test_deploy_hosting.py
Description: Unit tests for the Azure hosting pieces in deploy/azure: the
    wake Function's decisions, the VM's idle check, and the production
    Compose and bootstrap files' safety rules (only Caddy is public, the
    web app never runs live, and live mode starts off).
Author(s): Tyler Black
"""

import importlib.util
import json
import os
import sys
import urllib.error
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
AZURE = ROOT / "deploy" / "azure"


def _load(name: str, path: Path) -> ModuleType:
    """Import a deploy script by path (deploy/ isn't a package)."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


wake = _load("wake_logic", AZURE / "wake_function" / "wake_logic.py")
idle = _load("idle_check", AZURE / "vm" / "idle_check.py")

HOST = "rokos-tasks.northcentralus.cloudapp.azure.com"
NOW = 1_800_000_000.0


# --- wake Function -------------------------------------------------------


@pytest.mark.parametrize(
    ("codes", "state"),
    [
        (["ProvisioningState/succeeded", "PowerState/deallocated"], "asleep"),
        (["PowerState/stopped"], "asleep"),
        (["PowerState/starting"], "starting"),
        (["PowerState/running"], "running"),
        (["PowerState/deallocating"], "stopping"),
        (["ProvisioningState/updating"], "unknown"),
        ([], "unknown"),
    ],
)
def test_power_state_names_each_azure_state(
    codes: list[str], state: str
) -> None:
    assert wake.power_state(codes) == state


def test_decide_starts_an_asleep_vm_without_probing() -> None:
    def probe() -> bool:
        raise AssertionError("a sleeping VM must not be probed")

    status = wake.decide(["PowerState/deallocated"], probe)

    assert status == wake.WakeStatus(vm="asleep", app=False, should_start=True)


@pytest.mark.parametrize("answers", [True, False])
def test_decide_probes_the_game_only_while_running(answers: bool) -> None:
    status = wake.decide(["PowerState/running"], lambda: answers)

    assert status == wake.WakeStatus(vm="running", app=answers)


@pytest.mark.parametrize(
    "code", ["PowerState/starting", "PowerState/stopping"]
)
def test_decide_leaves_a_vm_in_transition_alone(code: int | str) -> None:
    status = wake.decide([code], lambda: True)

    assert status.should_start is False
    assert status.app is False


class _Page:
    """A stand-in for an open urllib response."""

    def __enter__(self) -> "_Page":
        return self

    def __exit__(self, *_: object) -> None:
        return None


def _raises(error: Exception) -> Callable[[], None]:
    def open_url() -> None:
        raise error

    return open_url


def test_site_answers_on_a_normal_page() -> None:
    assert wake.site_answers(lambda: _Page()) is True


@pytest.mark.parametrize("code", [400, 403, 429, 500, 502, 503])
def test_site_is_not_ready_on_an_error_status(code: int | str) -> None:
    error = urllib.error.HTTPError(HOST, code, "no", {}, None)

    assert wake.site_answers(_raises(error)) is False


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("refused"),
        TimeoutError("slow"),
        ConnectionResetError("reset"),
    ],
)
def test_site_is_not_ready_when_unreachable(error: Exception) -> None:
    assert wake.site_answers(_raises(error)) is False


def test_token_cache_reuses_a_fresh_token_and_refreshes_near_expiry() -> None:
    fetched = []

    def fetch() -> tuple[str, float]:
        fetched.append(1)
        return f"token-{len(fetched)}", NOW + 3600

    cache = wake.TokenCache()

    assert cache.get(fetch, NOW) == "token-1"
    assert cache.get(fetch, NOW + 3000) == "token-1"
    assert cache.get(fetch, NOW + 3600 - 299) == "token-2"
    assert len(fetched) == 2


# --- idle check ----------------------------------------------------------


def _line(host: str, stamp: float, cookie: bool = True) -> str:
    headers = {"User-Agent": ["test"]}
    if cookie:
        headers["Cookie"] = ["REDACTED"]
    return json.dumps(
        {"ts": stamp, "request": {"host": host, "headers": headers}}
    )


def test_last_visit_counts_only_cookie_requests_to_the_game_host() -> None:
    lines = [
        _line(HOST, NOW - 300),
        _line(HOST, NOW - 10, cookie=False),
        _line("20.1.2.3", NOW - 5),
        "not json",
        json.dumps({"ts": NOW, "request": {"host": HOST}}),
        _line(HOST, NOW - 600),
    ]

    assert idle.last_visit(lines, HOST) == NOW - 300


def test_last_visit_is_zero_without_visitors() -> None:
    assert idle.last_visit([], HOST) == 0.0


def test_awake_since_starts_a_new_period_after_a_sleep_gap() -> None:
    state = {"last_check": NOW - 3600, "awake_since": NOW - 7200}

    assert idle.awake_since(state, NOW) == NOW
    assert state == {"last_check": NOW, "awake_since": NOW}


def test_awake_since_keeps_the_period_between_regular_checks() -> None:
    state = {"last_check": NOW - 300, "awake_since": NOW - 1800}

    assert idle.awake_since(state, NOW) == NOW - 1800
    assert state["last_check"] == NOW


def test_awake_since_treats_a_first_run_as_a_wake() -> None:
    state = {}

    assert idle.awake_since(state, NOW) == NOW


def test_awake_since_starts_a_new_period_after_a_hibernate_request() -> None:
    # main() leaves only last_check when it asks Azure to hibernate.
    state = {"last_check": NOW - 300}

    assert idle.awake_since(state, NOW) == NOW
    assert state == {"last_check": NOW, "awake_since": NOW}


def test_main_hibernates_again_when_woken_soon_after_a_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Woken 5 minutes after a hibernate request, with no visitors: the
    # next idle hour must still end in a hibernate call.
    state_file = tmp_path / "idle.json"
    state_file.write_text(json.dumps({"last_check": NOW - 300}))
    clock = {"now": NOW}
    calls = []
    monkeypatch.setattr(idle, "ACCESS_LOG", tmp_path / "access.log")
    monkeypatch.setattr(idle, "STATE_FILE", state_file)
    monkeypatch.setattr(idle.time, "time", lambda: clock["now"])
    monkeypatch.setattr(idle, "hibernate", lambda: calls.append(clock["now"]))
    monkeypatch.setenv("SITE_HOST", HOST)
    monkeypatch.setenv("IDLE_MINUTES", "60")

    for check in range(13):
        clock["now"] = NOW + check * 300
        idle.main()

    assert calls == [NOW + 3600]


@pytest.mark.parametrize(
    ("visit", "since", "sleeps"),
    [
        (NOW - 3600, NOW - 7200, True),
        (NOW - 3599, NOW - 7200, False),
        (0.0, NOW - 3600, True),
        (0.0, NOW - 60, False),
        (NOW - 7200, NOW - 120, False),
    ],
)
def test_should_sleep_after_an_idle_hour(
    visit: float, since: float, sleeps: bool
) -> None:
    assert idle.should_sleep(visit, since, NOW, 60) is sleeps


def test_log_lines_include_the_newest_rolled_log(tmp_path: Path) -> None:
    current = tmp_path / "access.log"
    current.write_text("")
    old = tmp_path / "access-2026-12-06T10-00-00.000.log"
    old.write_text(_line(HOST, NOW - 9000) + "\n")
    newest = tmp_path / "access-2026-12-06T11-00-00.000.log"
    newest.write_text(_line(HOST, NOW - 120) + "\n")
    os.utime(old, (NOW - 9000, NOW - 9000))
    os.utime(newest, (NOW - 120, NOW - 120))

    lines = idle._log_lines(current)

    assert idle.last_visit(lines, HOST) == NOW - 120
    assert len(lines) == 1


def test_log_lines_without_any_log(tmp_path: Path) -> None:
    assert idle._log_lines(tmp_path / "access.log") == []


def test_main_hibernates_when_idle_and_marks_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "access.log"
    log.write_text(_line(HOST, NOW - 4000) + "\n")
    state_file = tmp_path / "idle.json"
    state_file.write_text(
        json.dumps({"last_check": NOW - 300, "awake_since": NOW - 9000})
    )
    calls = []
    monkeypatch.setattr(idle, "ACCESS_LOG", log)
    monkeypatch.setattr(idle, "STATE_FILE", state_file)
    monkeypatch.setattr(idle.time, "time", lambda: NOW)
    monkeypatch.setattr(idle, "hibernate", lambda: calls.append(1))
    monkeypatch.setenv("SITE_HOST", HOST)
    monkeypatch.setenv("IDLE_MINUTES", "60")

    assert idle.main() == 0

    assert calls == [1]
    assert json.loads(state_file.read_text()) == {"last_check": NOW}


def test_main_stays_awake_with_a_recent_visitor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "access.log"
    log.write_text(_line(HOST, NOW - 60) + "\n")
    monkeypatch.setattr(idle, "ACCESS_LOG", log)
    monkeypatch.setattr(idle, "STATE_FILE", tmp_path / "state" / "idle.json")
    monkeypatch.setattr(idle.time, "time", lambda: NOW)
    monkeypatch.setattr(idle, "hibernate", pytest.fail)
    monkeypatch.setenv("SITE_HOST", HOST)
    monkeypatch.setenv("IDLE_MINUTES", "60")

    assert idle.main() == 0


def test_main_restores_state_when_hibernate_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_file = tmp_path / "idle.json"
    before = {"last_check": NOW - 300, "awake_since": NOW - 9000}
    state_file.write_text(json.dumps(before))
    monkeypatch.setattr(idle, "ACCESS_LOG", tmp_path / "missing.log")
    monkeypatch.setattr(idle, "STATE_FILE", state_file)
    monkeypatch.setattr(idle.time, "time", lambda: NOW)

    def fail() -> None:
        raise OSError("Azure said no")

    monkeypatch.setattr(idle, "hibernate", fail)
    monkeypatch.setenv("SITE_HOST", HOST)
    monkeypatch.setenv("IDLE_MINUTES", "60")

    with pytest.raises(OSError):
        idle.main()

    assert json.loads(state_file.read_text()) == {
        "last_check": NOW,
        "awake_since": NOW - 9000,
    }


# --- production files ----------------------------------------------------


def _prod_compose() -> dict:
    return yaml.load(
        (AZURE / "compose.prod.yml").read_text(), Loader=_ResetLoader
    )


class _ResetLoader(yaml.SafeLoader):
    """SafeLoader that reads Compose's ``!reset`` tag as a marker."""


_ResetLoader.add_constructor("!reset", lambda loader, node: "!reset")


def test_only_caddy_publishes_ports_in_production() -> None:
    services = _prod_compose()["services"]

    assert services["caddy"]["ports"] == ["80:80", "443:443"]
    assert services["db"]["ports"] == "!reset"
    assert services["web"]["ports"] == "!reset"
    published = [
        name
        for name, service in services.items()
        if service.get("ports") not in (None, "!reset")
    ]
    assert published == ["caddy"]


def test_production_web_app_never_runs_live() -> None:
    web = _prod_compose()["services"]["web"]["environment"]

    assert web["LLM_MODE"] == "fake"


def test_no_production_file_turns_live_mode_on() -> None:
    files = [
        AZURE / "compose.prod.yml",
        AZURE / "vm" / "bootstrap.sh",
        AZURE / "cloud-init.yaml",
        AZURE / "provision.sh",
        AZURE / "update.sh",
    ]
    for path in files:
        text = path.read_text()
        assert "LLM_MODE=live" not in text, path
        assert "CONFIRM_LIVE=yes" not in text, path


def test_bootstrap_starts_with_live_mode_off_and_caps_set() -> None:
    text = (AZURE / "vm" / "bootstrap.sh").read_text()

    assert "\nLLM_MODE=fake\n" in text
    assert "\nCONFIRM_LIVE=\n" in text
    for name in (
        "LLM_TOTAL_BUDGET_USD",
        "LLM_DAILY_BUDGET_USD",
        "LLM_BUDGET_CEILING_USD",
    ):
        assert f"\n{name}=" in text
