"""
File: test_config_files.py
Description: Tests TOML loading and required config values.
Author(s): Tyler Black
"""

import shutil
from pathlib import Path

import pytest

from src.business.config_files import (
    DEFAULT_CONFIG_DIR,
    ConfigError,
    config_dir,
    load_toml,
    require,
)


def test_default_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Load the checked-in TOML when no config directory is set."""
    monkeypatch.delenv("ROKOS_CONFIG_DIR", raising=False)
    assert config_dir() == DEFAULT_CONFIG_DIR
    assert load_toml("game.toml")["keys_turns_per_second"] == 4


@pytest.mark.parametrize(
    ("name", "message"),
    [("absent.toml", "is missing"), ("game.toml", "is not valid TOML")],
)
def test_bad_toml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, message: str
) -> None:
    """Report the file path and distinguish missing from malformed TOML."""
    copied = shutil.copytree(DEFAULT_CONFIG_DIR, tmp_path / "config")
    monkeypatch.setenv("ROKOS_CONFIG_DIR", str(copied))
    (copied / "game.toml").write_text("[broken", encoding="utf-8")

    assert config_dir() == copied
    with pytest.raises(ConfigError) as caught:
        load_toml(name)
    assert str(caught.value).startswith(f"{copied / name} {message}")


@pytest.mark.parametrize(
    ("table", "kind", "message"),
    [
        ({}, int, "is missing"),
        ({"size": "3"}, int, "must be int, got '3'"),
        ({"size": True}, int, "must be int, got True"),
        ({"size": True}, float, "must be float, got True"),
    ],
)
def test_require_invalid_value(
    table: dict[str, object], kind: type, message: str
) -> None:
    """Include the table, key, and type error in the diagnostic."""
    with pytest.raises(ConfigError) as caught:
        require(table, "size", kind, "sample.toml [item]")
    assert str(caught.value) == f"sample.toml [item]: 'size' {message}"


def test_require_coerces_int_to_float() -> None:
    """Read an integer TOML value as a float when requested."""
    value = require({"rate": 4}, "rate", float, "game.toml")
    assert isinstance(value, float)
    assert value == 4.0
