"""
File: test_llm_settings.py
Description: Tests LLM settings, generation config, and strict schemas.
Author(s): Tyler Black
"""

import shutil
from pathlib import Path
from typing import Any

import pytest

from src.business.config_files import DEFAULT_CONFIG_DIR, ConfigError
from src.business.difficulty import Difficulty
from src.business.llm import schemas, settings
from src.business.llm.budget import ModelPrice

BUDGET_VARS = (
    "LLM_TOTAL_BUDGET_USD",
    "LLM_DAILY_BUDGET_USD",
    "LLM_BUDGET_CEILING_USD",
)


@pytest.fixture(autouse=True)
def clean_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use checked-in defaults unless a test supplies its own overrides."""
    for name in ("ROKOS_CONFIG_DIR", "LLM_COMMAND", *BUDGET_VARS):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def copied_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use a private copy of config for invalid values."""
    copied = shutil.copytree(DEFAULT_CONFIG_DIR, tmp_path / "config")
    monkeypatch.setenv("ROKOS_CONFIG_DIR", str(copied))
    return copied


def _replace(path: Path, old: str, new: str) -> None:
    original = path.read_text(encoding="utf-8")
    assert old in original
    path.write_text(original.replace(old, new, 1), encoding="utf-8")


def test_real_llm_settings() -> None:
    """Load the shipped role mappings, prices, caps, and timeouts."""
    config = settings.load_llm_settings()
    assert config.total_budget_usd == 85.0
    assert config.daily_budget_usd == 10.0
    assert config.ceiling_usd == 85.0
    assert config.live_timeout_seconds == 600.0
    assert config.command_timeout_seconds == 900.0
    assert config.command_settings.backend == "codex"
    assert {"{schema}", "{output}"} <= set(config.command)
    assert config.roles == {
        "plan": settings.RoleSettings(
            "rokos-terra", "gpt-5.6-terra", "medium", 16000
        ),
        "build": settings.RoleSettings(
            "rokos-terra", "gpt-5.6-terra", "medium", 32000
        ),
        "solver": settings.RoleSettings(
            "rokos-terra", "gpt-5.6-terra", "medium", 16000
        ),
        "smoke": settings.RoleSettings(
            "rokos-cheap", "gpt-5.4-nano", "minimal", 200
        ),
    }
    assert all(role.model in config.prices for role in config.roles.values())
    assert config.prices["gpt-5.4"] == ModelPrice(2.5, 15.0, 0.25)
    assert config.prices["gpt-5.6-terra"] == ModelPrice(2.5, 12.0, 0.2)
    assert config.prices["gpt-5.4-nano"] == ModelPrice(0.2, 1.25, 0.02)


def test_unknown_role() -> None:
    """Explain which role table is missing."""
    with pytest.raises(ConfigError, match=r"\[roles\.missing\] is missing"):
        settings.load_llm_settings().role("missing")


def test_llm_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read both budget overrides and respect shell quoting in argv."""
    monkeypatch.setenv(BUDGET_VARS[0], "9.25")
    monkeypatch.setenv(BUDGET_VARS[1], "1.5")
    monkeypatch.setenv("LLM_COMMAND", 'fake-command --label "two words"')
    config = settings.load_llm_settings()
    assert (config.total_budget_usd, config.daily_budget_usd) == (9.25, 1.5)
    assert config.command == ["fake-command", "--label", "two words"]
    assert config.command_settings.backend == settings.CUSTOM_BACKEND


@pytest.mark.parametrize(
    ("system", "line", "expected"),
    [
        ("posix", "C:\\Tools\\codex.exe exec", ["C:Toolscodex.exe", "exec"]),
        ("nt", "C:\\Tools\\codex.exe exec", ["C:\\Tools\\codex.exe", "exec"]),
        (
            "nt",
            '"C:\\Program Files\\codex.exe" --label "two words"',
            ["C:\\Program Files\\codex.exe", "--label", "two words"],
        ),
        (
            "nt",
            'tool --label="two words" "" say\\"hi "C:\\dir\\\\" end',
            ["tool", "--label=two words", "", 'say"hi', "C:\\dir\\", "end"],
        ),
    ],
)
def test_command_override_follows_the_os(
    monkeypatch: pytest.MonkeyPatch,
    system: str,
    line: str,
    expected: list[str],
) -> None:
    """On Windows, LLM_COMMAND keeps backslashes and drops path quotes."""
    monkeypatch.setattr(settings.os, "name", system)
    monkeypatch.setenv("LLM_COMMAND", line)
    assert settings.load_llm_settings().command == expected


@pytest.mark.parametrize("backend", ["claude", "gemini"])
def test_command_backends(
    monkeypatch: pytest.MonkeyPatch, backend: str
) -> None:
    """Pick a backend by argument or LLM_BACKEND, with its own models."""
    by_argument = settings.load_llm_settings(backend).command_settings
    monkeypatch.setenv("LLM_BACKEND", backend)
    by_environment = settings.load_llm_settings().command_settings
    assert by_argument == by_environment
    assert by_argument.backend == backend
    assert set(by_argument.roles) == {"plan", "build", "solver"}
    assert by_argument.reply_fields[0] == "structured_output"
    assert "{schema_json}" in by_argument.argv


@pytest.mark.parametrize("name", BUDGET_VARS)
def test_invalid_budget_override(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Name the invalid budget variable and its supplied value."""
    monkeypatch.setenv(name, "invalid")
    with pytest.raises(
        ConfigError, match=f"{name} must be a number, got 'invalid'"
    ):
        settings.load_llm_settings()


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            'reasoning_effort = "medium"',
            'reasoning_effort = "huge"',
            "unknown reasoning_effort 'huge'",
        ),
        ("argv = [", "argv = []\nunused = [", "argv must be a list"),
        ("argv = [", "argv = [17, ", "argv must be a list"),
        ("argv = [", "argv = false\nunused = [", "argv must be a list"),
        ("total_usd = 85.0", "total_usd = nan", "total_usd must be a number"),
        ("daily_usd = 10.0", "daily_usd = -1.0", "daily_usd must be a number"),
        ("input = 2.5", "input = -2.5", "input must be a number of dollars"),
        ("output = 12.0", "output = inf", "output must be a number"),
        (
            "cached_input = 0.2",
            "cached_input = nan",
            "cached_input must be a number",
        ),
        (
            'backend = "codex"',
            'backend = "nope"',
            "no backend named 'nope'; pick one of claude, codex, gemini",
        ),
        (
            'reply_fields = ["structured_output", "result"]',
            "reply_fields = [1]",
            "reply_fields must be a list of strings",
        ),
        (
            'plan = { model = "opus", effort = "medium" }',
            'plan = { model = "opus" }',
            "'effort'",
        ),
        (
            "[command.backends.claude.roles]",
            "[command.backends.claude.roles_unused]",
            None,
        ),
    ],
)
def test_invalid_llm_config(
    copied_config: Path, old: str, new: str, message: str | None
) -> None:
    """Reject invalid reasoning settings and command arguments."""
    _replace(copied_config / settings.LLM_CONFIG, old, new)
    if message is None:
        # A backend without its own roles falls back to [roles].
        assert (
            settings.load_llm_settings("claude").command_settings.roles == {}
        )
        return
    with pytest.raises(ConfigError, match=message):
        # The default backend (Codex) first, then Claude Code's.
        settings.load_llm_settings()
        settings.load_llm_settings("claude")


def test_price_without_discount(copied_config: Path) -> None:
    """Leave the cached-input price unset when it is omitted."""
    _replace(copied_config / settings.LLM_CONFIG, "cached_input = 0.25", "")
    price = settings.load_llm_settings().prices["gpt-5.4"]
    assert price == ModelPrice(2.5, 15.0, None)


def test_real_generation_settings() -> None:
    """Load the pool controls, tier guidance, topics, and examples."""
    config = settings.load_generation_settings()
    assert (
        config.stage_retries,
        config.plan_retries,
        config.avoid_recent,
    ) == (1, 1, 8)
    assert (
        config.fresh_per_tier,
        config.max_attempts_per_pass,
        config.interval_seconds,
    ) == (3, 4, 60)
    assert set(config.tiers) == set(Difficulty)
    beginner = config.tiers[Difficulty.BEGINNER]
    assert beginner.input_styles == ("none", "lines")
    assert beginner.first_stage_styles == ("none", "lines")
    assert beginner.prompt_words == 60
    assert beginner.new_lines_per_stage == 15
    assert beginner.rules_per_stage == "1 to 2"
    assert beginner.guidance.startswith("A first-week programmer")
    assert "Traffic Light" in beginner.topics
    assert set(config.examples) == set(settings.INPUT_STYLES)
    assert config.voice_examples == (
        config.examples["lines"],
        config.examples["keys"],
    )


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            'input_styles = ["none", "lines"]',
            'input_styles = ["mouse"]',
            "input_styles must be from",
        ),
        (
            'input_styles = ["none", "lines"]',
            "input_styles = []",
            "input_styles must be from",
        ),
        (
            'first_stage_styles = ["none", "lines"]',
            'first_stage_styles = ["lines", "keys"]',
            "first_stage_styles must be from input_styles",
        ),
        (
            "topics = [",
            "topics = []\nunused = [",
            "topics must be a list of names",
        ),
        ("topics = [", "topics = [17, ", "topics must be a list of names"),
        (
            "[tiers.beginner]",
            "[tiers.other]",
            r"\[tiers\.beginner\] is missing",
        ),
        (
            'keys = "content/campaigns/seed/medium/pong.json#2"',
            "",
            "'keys' is missing",
        ),
    ],
)
def test_invalid_generation_config(
    copied_config: Path, old: str, new: str, message: str
) -> None:
    """Report bad tier guidance inputs and missing example mappings."""
    _replace(copied_config / settings.GENERATION_CONFIG, old, new)
    with pytest.raises(ConfigError, match=message):
        settings.load_generation_settings()


def _assert_strict(schema: dict[str, Any]) -> None:
    if schema["type"] == "object":
        properties = schema["properties"]
        assert schema["additionalProperties"] is False
        assert sorted(schema["required"]) == sorted(properties)
        for child in properties.values():
            _assert_strict(child)
    elif schema["type"] == "array":
        _assert_strict(schema["items"])


@pytest.mark.parametrize(
    ("schema", "fields"),
    [
        (schemas.PLAN_SCHEMA, {"title", "project", "core_state", "stages"}),
        (
            schemas.BUILD_SCHEMA,
            {
                "check_script",
                "reference_program",
                "broken_program",
                "broken_bug",
            },
        ),
        (
            schemas.RETRY_SCHEMA,
            {
                "prompt",
                "check_script",
                "reference_program",
                "broken_program",
                "broken_bug",
            },
        ),
        (schemas.SOLVER_SCHEMA, {"program"}),
        (schemas.SMOKE_SCHEMA, {"reply"}),
    ],
)
def test_strict_schema(schema: dict[str, Any], fields: set[str]) -> None:
    """Require every field and disallow unknown fields at each object level."""
    assert set(schema["properties"]) == fields
    _assert_strict(schema)


def test_plan_schema_stage_fields() -> None:
    """Require the stage number, input style, goal, prompt, and check plan."""
    stage = schemas.PLAN_SCHEMA["properties"]["stages"]["items"]
    assert set(stage["properties"]) == {
        "stage",
        "input",
        "goal",
        "prompt",
        "check_plan",
    }
    assert stage["properties"]["input"]["enum"] == list(settings.INPUT_STYLES)


@pytest.mark.parametrize("value", ["nan", "inf", "-1"])
def test_budget_override_must_be_finite_dollars(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """A NaN, infinite, or negative cap would never stop spending."""
    monkeypatch.setenv("LLM_TOTAL_BUDGET_USD", value)
    with pytest.raises(ConfigError, match="number of dollars"):
        settings.load_llm_settings()


def test_budget_ceiling_clamps_both_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clamp both effective caps to the configured ceiling."""
    monkeypatch.setenv(BUDGET_VARS[0], "90")
    monkeypatch.setenv(BUDGET_VARS[1], "15")
    monkeypatch.setenv(BUDGET_VARS[2], "12.34")
    config = settings.load_llm_settings()
    assert config.ceiling_usd == 12.34
    assert config.total_budget_usd == config.daily_budget_usd == 12.34


def test_budget_ceiling_defaults_to_toml_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use the TOML total even when the total cap has an env override."""
    monkeypatch.setenv(BUDGET_VARS[0], "100")
    config = settings.load_llm_settings()
    assert config.total_budget_usd == config.ceiling_usd == 85.0


@pytest.mark.parametrize("raw", ["bad", "nan", "inf", "-1", "1000.01"])
def test_invalid_budget_ceiling(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    """Reject invalid ceiling values before constructing settings."""
    monkeypatch.setenv(BUDGET_VARS[2], raw)
    with pytest.raises(ConfigError, match=BUDGET_VARS[2]):
        settings.load_llm_settings()


@pytest.mark.parametrize(
    ("name", "current"), [("total_usd", 85.0), ("daily_usd", 10.0)]
)
def test_config_caps_above_maximum(
    copied_config: Path, name: str, current: float
) -> None:
    """Reject an oversized TOML cap even if it would be clamped."""
    _replace(
        copied_config / "llm.toml", f"{name} = {current}", f"{name} = 1000.01"
    )
    with pytest.raises(ConfigError, match=f"{name} must be at most 1000"):
        settings.load_llm_settings()
