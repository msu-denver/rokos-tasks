"""
File: test_difficulty_config.py
Description: Tests difficulty config validation and cache reloading.
Author(s): Tyler Black
"""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.business import difficulty
from src.business.config_files import DEFAULT_CONFIG_DIR, ConfigError
from src.business.difficulty import Difficulty


@pytest.fixture
def game_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """Yield a private game config and reset both caches around the test."""
    copied = shutil.copytree(DEFAULT_CONFIG_DIR, tmp_path / "config")
    with monkeypatch.context() as env:
        env.setenv("ROKOS_CONFIG_DIR", str(copied))
        difficulty.reload_rules()
        yield copied / difficulty.GAME_CONFIG
    difficulty.reload_rules()


def test_default_game_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Read the shipped Beginner rules and keys turn rate."""
    with monkeypatch.context() as env:
        env.delenv("ROKOS_CONFIG_DIR", raising=False)
        difficulty.reload_rules()
        try:
            tier = Difficulty.BEGINNER
            assert tier.stages == 2
            assert tier.minutes_per_stage == 4
            assert tier.starting_lives == 4
            assert tier.multiplier == 1.0
            assert difficulty.keys_turns_per_second() == 4.0
        finally:
            difficulty.reload_rules()


def test_reload_rules(game_config: Path) -> None:
    """Cache the stage count and float turn rate until explicitly reloaded."""
    tier = Difficulty.BEGINNER
    assert tier.stages == 2
    assert isinstance(difficulty.keys_turns_per_second(), float)
    assert difficulty.keys_turns_per_second() == 4.0
    original = game_config.read_text(encoding="utf-8")
    game_config.write_text(
        original.replace("stages = 2", "stages = 3").replace(
            "keys_turns_per_second = 4", "keys_turns_per_second = 2.5"
        ),
        encoding="utf-8",
    )

    assert tier.stages == 2
    assert difficulty.keys_turns_per_second() == 4.0
    difficulty.reload_rules()
    assert tier.stages == 3
    assert difficulty.keys_turns_per_second() == 2.5


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("[tiers.beginner]", "[tiers.other]", "[tiers.beginner] is missing"),
        ("stages = 2", "", "'stages' is missing"),
        ("stages = 2", 'stages = "2"', "'stages' must be int, got '2'"),
        ("stages = 2", "stages = 0", "'stages' must be above 0"),
        (
            "multiplier = 1.0",
            "multiplier = -1.0",
            "'multiplier' must be above 0",
        ),
    ],
)
def test_invalid_tier_rules(
    game_config: Path, old: str, new: str, message: str
) -> None:
    """Reject invalid tier data with a diagnostic naming the problem."""
    game_config.write_text(
        game_config.read_text(encoding="utf-8").replace(old, new, 1),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError) as caught:
        _ = Difficulty.BEGINNER.rules
    assert str(caught.value).startswith("game.toml [tiers.beginner]")
    assert str(caught.value).endswith(message)


@pytest.mark.parametrize("value", [0, -1])
def test_nonpositive_turn_rate(game_config: Path, value: int) -> None:
    """Reject a zero or negative keys turn rate."""
    game_config.write_text(
        game_config.read_text(encoding="utf-8").replace(
            "keys_turns_per_second = 4", f"keys_turns_per_second = {value}"
        ),
        encoding="utf-8",
    )
    with pytest.raises(
        ConfigError, match="'keys_turns_per_second' must be above 0"
    ):
        difficulty.keys_turns_per_second()
