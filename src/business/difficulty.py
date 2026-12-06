"""
File: difficulty.py
Description: Difficulty tiers and their round rules for Roko's Tasks.
    The rules live in config/game.toml so humans can tune them.
Author(s): Tyler Black
"""

from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from typing import Any

from src.business.config_files import ConfigError, load_toml, require

GAME_CONFIG = "game.toml"


@dataclass(frozen=True)
class DifficultyRules:
    """Rules and parameters governing a difficulty tier."""

    stages: int
    minutes_per_stage: int
    starting_lives: int
    multiplier: float


class Difficulty(StrEnum):
    """The six game difficulty tiers."""

    BEGINNER = "beginner"
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    EXPERT = "expert"
    IMPOSSIBLE = "impossible"

    @property
    def label(self) -> str:
        """Display label for this difficulty tier."""
        return _TIER_LABELS[self]

    @property
    def rules(self) -> DifficultyRules:
        """Rule parameters for this difficulty tier."""
        return _tier_rules()[self]

    @property
    def stages(self) -> int:
        """Number of stages in this tier."""
        return self.rules.stages

    @property
    def minutes_per_stage(self) -> int:
        """Minutes allowed per stage in this tier."""
        return self.rules.minutes_per_stage

    @property
    def starting_lives(self) -> int:
        """Starting lives for runs in this tier."""
        return self.rules.starting_lives

    @property
    def multiplier(self) -> float:
        """Score multiplier for this tier."""
        return self.rules.multiplier


_TIER_LABELS: dict[Difficulty, str] = {
    Difficulty.BEGINNER: "Beginner",
    Difficulty.EASY: "Easy",
    Difficulty.MEDIUM: "Medium",
    Difficulty.HARD: "Hard",
    Difficulty.EXPERT: "Expert",
    Difficulty.IMPOSSIBLE: "Impossible",
}


def _positive(table: dict, key: str, kind: type, where: str) -> Any:
    """Return a required number from ``table`` that must be above zero."""
    value = require(table, key, kind, where)
    if value <= 0:
        raise ConfigError(f"{where}: '{key}' must be above 0")
    return value


def _load_rules() -> dict[Difficulty, DifficultyRules]:
    """Read every tier's rules from config/game.toml."""
    tiers = load_toml(GAME_CONFIG).get("tiers", {})
    rules = {}
    for difficulty in Difficulty:
        where = f"{GAME_CONFIG} [tiers.{difficulty.value}]"
        table = tiers.get(difficulty.value)
        if not isinstance(table, dict):
            raise ConfigError(f"{where} is missing")
        rules[difficulty] = DifficultyRules(
            stages=_positive(table, "stages", int, where),
            minutes_per_stage=_positive(
                table, "minutes_per_stage", int, where
            ),
            starting_lives=_positive(table, "starting_lives", int, where),
            multiplier=_positive(table, "multiplier", float, where),
        )
    return rules


@cache
def _tier_rules() -> dict[Difficulty, DifficultyRules]:
    """Return the tier rules, read once per process."""
    return _load_rules()


@cache
def keys_turns_per_second() -> float:
    """Return how many turns per second Run plays a ``keys`` stage."""
    return _positive(
        load_toml(GAME_CONFIG),
        "keys_turns_per_second",
        float,
        GAME_CONFIG,
    )


def reload_rules() -> None:
    """Forget the cached config so the next read sees the files again."""
    _tier_rules.cache_clear()
    keys_turns_per_second.cache_clear()
