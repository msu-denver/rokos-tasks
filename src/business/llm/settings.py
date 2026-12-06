"""
File: settings.py
Description: Typed views of config/llm.toml (models per job, prices,
    budget caps, the dry-run command) and config/generation.toml (tier
    guidance, topics, retries, pool size, worked examples).
Author(s): Tyler Black
"""

import math
import os
import shlex
from dataclasses import dataclass
from typing import Any

from src.business.config_files import ConfigError, load_toml, require
from src.business.difficulty import Difficulty
from src.business.llm.budget import ModelPrice

MAX_BUDGET_USD = 1000.00
LLM_CONFIG = "llm.toml"
GENERATION_CONFIG = "generation.toml"
INPUT_STYLES = ("none", "lines", "keys")
REASONING_EFFORTS = ("minimal", "low", "medium", "high")
# The backend name when LLM_COMMAND replaces the configured command.
CUSTOM_BACKEND = "custom"


@dataclass(frozen=True)
class RoleSettings:
    """The model one job (plan, build, solver, smoke) runs on."""

    deployment: str
    model: str
    reasoning_effort: str
    max_output_tokens: int


@dataclass(frozen=True)
class CommandRole:
    """The model and effort one job uses on a local command backend."""

    model: str
    effort: str


@dataclass(frozen=True)
class CommandSettings:
    """The local command that answers in LLM_MODE=command."""

    backend: str
    argv: list[str]
    timeout_seconds: float
    roles: dict[str, CommandRole]
    reply_fields: tuple[str, ...]


@dataclass(frozen=True)
class LlmSettings:
    """Everything in config/llm.toml, with environment overrides."""

    total_budget_usd: float
    daily_budget_usd: float
    ceiling_usd: float
    live_timeout_seconds: float
    roles: dict[str, RoleSettings]
    prices: dict[str, ModelPrice]
    command_settings: CommandSettings

    @property
    def command(self) -> list[str]:
        """Return the local command's argv, before placeholders."""
        return self.command_settings.argv

    @property
    def command_timeout_seconds(self) -> float:
        """Return how long one local command call may take."""
        return self.command_settings.timeout_seconds

    def role(self, name: str) -> RoleSettings:
        """Return the settings for job ``name``.

        Raises:
            ConfigError: If llm.toml has no ``[roles.<name>]``.
        """
        if name not in self.roles:
            raise ConfigError(f"{LLM_CONFIG}: [roles.{name}] is missing")
        return self.roles[name]


@dataclass(frozen=True)
class TierGeneration:
    """How the generator should write one tier's campaigns."""

    input_styles: tuple[str, ...]
    new_lines_per_stage: int
    rules_per_stage: str
    prompt_words: int
    first_stage_styles: tuple[str, ...]
    guidance: str
    topics: tuple[str, ...]
    shapes: tuple[str, ...]


@dataclass(frozen=True)
class GenerationSettings:
    """Everything in config/generation.toml."""

    stage_retries: int
    plan_retries: int
    avoid_recent: int
    fresh_per_tier: int
    max_attempts_per_pass: int
    interval_seconds: int
    tiers: dict[Difficulty, TierGeneration]
    examples: dict[str, str]
    voice_examples: tuple[str, ...]


def _money(value: float, where: str) -> float:
    """Return ``value`` if it is a finite, non-negative dollar amount.

    TOML accepts ``nan`` and ``inf``, and a cap of NaN would never be
    reached, so every cap and price passes through here.
    """
    if not math.isfinite(value) or value < 0:
        raise ConfigError(f"{where} must be a number of dollars, got {value}")
    return value


def _env_float(name: str, default: float) -> float:
    """Return a float from the environment, or ``default``."""
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from error
    if not math.isfinite(value) or value < 0:
        raise ConfigError(f"{name} must be a number of dollars, got {raw!r}")
    return value


def _role(name: str, table: dict[str, Any]) -> RoleSettings:
    """Parse one ``[roles.<name>]`` table."""
    where = f"{LLM_CONFIG} [roles.{name}]"
    effort = require(table, "reasoning_effort", str, where)
    if effort not in REASONING_EFFORTS:
        raise ConfigError(f"{where}: unknown reasoning_effort {effort!r}")
    return RoleSettings(
        deployment=require(table, "deployment", str, where),
        model=require(table, "model", str, where),
        reasoning_effort=effort,
        max_output_tokens=require(table, "max_output_tokens", int, where),
    )


def _price(name: str, table: dict[str, Any]) -> ModelPrice:
    """Parse one ``[prices."<model>"]`` table."""
    where = f'{LLM_CONFIG} [prices."{name}"]'
    cached = table.get("cached_input")
    return ModelPrice(
        input_per_million=_money(
            require(table, "input", float, where), f"{where} input"
        ),
        output_per_million=_money(
            require(table, "output", float, where), f"{where} output"
        ),
        cached_input_per_million=(
            None
            if cached is None
            else _money(float(cached), f"{where} cached_input")
        ),
    )


def _strings(value: Any, where: str, name: str) -> list[str]:
    """Return ``value`` if it is a non-empty list of strings."""
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(part, str) for part in value)
    ):
        raise ConfigError(f"{where}: {name} must be a list of strings")
    return value


def _command_roles(table: Any, where: str) -> dict[str, CommandRole]:
    """Parse a backend's ``roles`` table (model and effort per job)."""
    if table is None:
        return {}
    if not isinstance(table, dict):
        raise ConfigError(f"{where}: roles must be a table")
    return {
        name: CommandRole(
            model=require(role, "model", str, f"{where}.roles.{name}"),
            effort=require(role, "effort", str, f"{where}.roles.{name}"),
        )
        for name, role in table.items()
    }


def _split_command(line: str) -> list[str]:
    """Split a shell-style command line the way this OS's shell would."""
    if os.name != "nt":
        return shlex.split(line)
    return _split_windows(line)


def _split_windows(line: str) -> list[str]:
    r"""Split ``line`` by the Windows (CommandLineToArgvW) rules.

    Backslashes are literal unless they come before a quote; quotes
    group spaces and are removed, even inside an argument such as
    ``--label="two words"``; ``\"`` is a literal quote.
    """
    parts: list[str] = []
    current: list[str] = []
    started = quoted = False
    index = 0
    while index < len(line):
        char = line[index]
        if char == "\\":
            rest = line[index:]
            run = len(rest) - len(rest.lstrip("\\"))
            index += run
            if index < len(line) and line[index] == '"':
                current.append("\\" * (run // 2))
                if run % 2:
                    current.append('"')
                    index += 1
            else:
                current.append("\\" * run)
            started = True
            continue
        if char == '"':
            quoted = not quoted
            started = True
        elif char in " \t" and not quoted:
            if started:
                parts.append("".join(current))
                current, started = [], False
        else:
            current.append(char)
            started = True
        index += 1
    if started:
        parts.append("".join(current))
    return parts


def _command(table: dict[str, Any], backend: str | None) -> CommandSettings:
    """Return the local command for ``backend``.

    LLM_COMMAND (a shell-style string) replaces it for one run. Otherwise
    the backend is ``backend``, else LLM_BACKEND, else [command] backend.
    """
    timeout = float(table.get("timeout_seconds", 600))
    override = os.getenv("LLM_COMMAND")
    if override:
        argv = _split_command(override)
        return CommandSettings(CUSTOM_BACKEND, argv, timeout, {}, ())
    where = f"{LLM_CONFIG} [command]"
    name = (
        backend
        or os.getenv("LLM_BACKEND")
        or require(table, "backend", str, where)
    ).strip()
    backends = table.get("backends", {})
    if name not in backends:
        raise ConfigError(
            f"{where}: no backend named {name!r}; pick one of "
            f"{', '.join(sorted(backends)) or 'none'}"
        )
    where = f"{LLM_CONFIG} [command.backends.{name}]"
    chosen = backends[name]
    return CommandSettings(
        backend=name,
        argv=_strings(chosen.get("argv"), where, "argv"),
        timeout_seconds=timeout,
        roles=_command_roles(chosen.get("roles"), where),
        reply_fields=tuple(
            _strings(chosen["reply_fields"], where, "reply_fields")
            if "reply_fields" in chosen
            else ()
        ),
    )


def _budget_caps(budget: dict[str, Any]) -> tuple[float, float, float]:
    """Return the total cap, daily cap, and ceiling from config and env."""
    where = f"{LLM_CONFIG} [budget]"
    caps = {
        name: _money(require(budget, name, float, where), f"{where} {name}")
        for name in ("total_usd", "daily_usd")
    }
    for name, amount in caps.items():
        if amount > MAX_BUDGET_USD:
            raise ConfigError(f"{where} {name} must be at most 1000.00")
    ceiling = _env_float("LLM_BUDGET_CEILING_USD", caps["total_usd"])
    if ceiling > MAX_BUDGET_USD:
        raise ConfigError("LLM_BUDGET_CEILING_USD must be at most 1000.00")
    total = _env_float("LLM_TOTAL_BUDGET_USD", caps["total_usd"])
    daily = _env_float("LLM_DAILY_BUDGET_USD", caps["daily_usd"])
    return min(total, ceiling), min(daily, ceiling), ceiling


def load_llm_settings(backend: str | None = None) -> LlmSettings:
    """Read config/llm.toml, applying the budget overrides.

    Args:
        backend: The local command backend to use (LLM_MODE=command)
            instead of LLM_BACKEND or llm.toml's default.

    Returns:
        The parsed settings.

    Raises:
        ConfigError: If a value is missing or has the wrong type.
    """
    data = load_toml(LLM_CONFIG)
    total, daily, ceiling = _budget_caps(data.get("budget", {}))
    return LlmSettings(
        total_budget_usd=total,
        daily_budget_usd=daily,
        ceiling_usd=ceiling,
        live_timeout_seconds=require(
            data.get("live", {}), "timeout_seconds", float, LLM_CONFIG
        ),
        roles={
            name: _role(name, table)
            for name, table in data.get("roles", {}).items()
        },
        prices={
            name: _price(name, table)
            for name, table in data.get("prices", {}).items()
        },
        command_settings=_command(data.get("command", {}), backend),
    )


def _tier(difficulty: Difficulty, table: Any) -> TierGeneration:
    """Parse one ``[tiers.<tier>]`` table of generation.toml."""
    where = f"{GENERATION_CONFIG} [tiers.{difficulty.value}]"
    if not isinstance(table, dict):
        raise ConfigError(f"{where} is missing")
    styles = tuple(require(table, "input_styles", list, where))
    first = tuple(require(table, "first_stage_styles", list, where))
    topics = tuple(require(table, "topics", list, where))
    if not styles or any(style not in INPUT_STYLES for style in styles):
        raise ConfigError(f"{where}: input_styles must be from {INPUT_STYLES}")
    if not first or any(style not in styles for style in first):
        raise ConfigError(
            f"{where}: first_stage_styles must be from input_styles"
        )
    shapes = tuple(require(table, "shapes", list, where))
    for name, values in (("topics", topics), ("shapes", shapes)):
        if not values or not all(isinstance(value, str) for value in values):
            raise ConfigError(f"{where}: {name} must be a list of names")
    return TierGeneration(
        input_styles=styles,
        new_lines_per_stage=require(table, "new_lines_per_stage", int, where),
        rules_per_stage=str(require(table, "rules_per_stage", str, where)),
        prompt_words=require(table, "prompt_words", int, where),
        first_stage_styles=first,
        guidance=require(table, "guidance", str, where).strip(),
        topics=topics,
        shapes=shapes,
    )


def load_generation_settings() -> GenerationSettings:
    """Read config/generation.toml.

    Returns:
        The parsed settings.

    Raises:
        ConfigError: If a value is missing or has the wrong type.
    """
    data = load_toml(GENERATION_CONFIG)
    pipeline = data.get("pipeline", {})
    pool = data.get("pool", {})
    examples = dict(data.get("examples", {}))
    voice = tuple(examples.pop("voice", ()))
    where_pipeline = f"{GENERATION_CONFIG} [pipeline]"
    where_pool = f"{GENERATION_CONFIG} [pool]"
    for style in INPUT_STYLES:
        require(examples, style, str, f"{GENERATION_CONFIG} [examples]")
    for table, keys, where in (
        (
            pipeline,
            ("stage_retries", "plan_retries", "avoid_recent"),
            where_pipeline,
        ),
        (pool, ("fresh_per_tier", "max_attempts_per_pass"), where_pool),
    ):
        for key in keys:
            if require(table, key, int, where) < 0:
                raise ConfigError(f"{where}: '{key}' can't be negative")
    if require(pool, "interval_seconds", int, where_pool) <= 0:
        raise ConfigError(f"{where_pool}: 'interval_seconds' must be above 0")
    return GenerationSettings(
        stage_retries=require(pipeline, "stage_retries", int, where_pipeline),
        plan_retries=require(pipeline, "plan_retries", int, where_pipeline),
        avoid_recent=require(pipeline, "avoid_recent", int, where_pipeline),
        fresh_per_tier=require(pool, "fresh_per_tier", int, where_pool),
        max_attempts_per_pass=require(
            pool, "max_attempts_per_pass", int, where_pool
        ),
        interval_seconds=require(pool, "interval_seconds", int, where_pool),
        tiers={
            difficulty: _tier(
                difficulty, data.get("tiers", {}).get(difficulty.value)
            )
            for difficulty in Difficulty
        },
        examples=examples,
        voice_examples=voice,
    )
