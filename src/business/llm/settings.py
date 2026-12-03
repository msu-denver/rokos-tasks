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

LLM_CONFIG = "llm.toml"
GENERATION_CONFIG = "generation.toml"
INPUT_STYLES = ("none", "lines", "keys")
REASONING_EFFORTS = ("minimal", "low", "medium", "high")


@dataclass(frozen=True)
class RoleSettings:
    """The model one job (plan, build, solver, smoke) runs on."""

    deployment: str
    model: str
    reasoning_effort: str
    max_output_tokens: int


@dataclass(frozen=True)
class LlmSettings:
    """Everything in config/llm.toml, with environment overrides."""

    total_budget_usd: float
    daily_budget_usd: float
    live_timeout_seconds: float
    roles: dict[str, RoleSettings]
    prices: dict[str, ModelPrice]
    command: list[str]
    command_timeout_seconds: float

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
        input_per_million=require(table, "input", float, where),
        output_per_million=require(table, "output", float, where),
        cached_input_per_million=(None if cached is None else float(cached)),
    )


def _command() -> list[str]:
    """Return the dry-run command: LLM_COMMAND, or llm.toml's argv."""
    override = os.getenv("LLM_COMMAND")
    if override:
        return shlex.split(override)
    table = load_toml(LLM_CONFIG).get("command", {})
    argv = require(table, "argv", list, f"{LLM_CONFIG} [command]")
    if not argv or not all(isinstance(part, str) for part in argv):
        raise ConfigError(f"{LLM_CONFIG} [command]: argv must be strings")
    return argv


def load_llm_settings() -> LlmSettings:
    """Read config/llm.toml, applying the budget overrides.

    Returns:
        The parsed settings.

    Raises:
        ConfigError: If a value is missing or has the wrong type.
    """
    data = load_toml(LLM_CONFIG)
    budget = data.get("budget", {})
    where = f"{LLM_CONFIG} [budget]"
    command = data.get("command", {})
    return LlmSettings(
        total_budget_usd=_env_float(
            "LLM_TOTAL_BUDGET_USD", require(budget, "total_usd", float, where)
        ),
        daily_budget_usd=_env_float(
            "LLM_DAILY_BUDGET_USD", require(budget, "daily_usd", float, where)
        ),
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
        command=_command(),
        command_timeout_seconds=float(command.get("timeout_seconds", 600)),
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
