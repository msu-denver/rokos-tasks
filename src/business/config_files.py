"""
File: config_files.py
Description: Reads the human-editable TOML files in config/ (tier rules,
    generation guidance, LLM models and budget). ROKOS_CONFIG_DIR points
    somewhere else, for tests.
Author(s): Tyler Black
"""

import os
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_DIR = REPO_ROOT / "config"


class ConfigError(Exception):
    """A config file is missing, unreadable, or holds a bad value."""


def config_dir() -> Path:
    """Return the config directory (ROKOS_CONFIG_DIR, or config/)."""
    override = os.getenv("ROKOS_CONFIG_DIR")
    return Path(override) if override else DEFAULT_CONFIG_DIR


def load_toml(name: str) -> dict[str, Any]:
    """Read one TOML file from the config directory.

    Args:
        name: The file name, for example ``"game.toml"``.

    Returns:
        The parsed file.

    Raises:
        ConfigError: If the file is missing or isn't valid TOML.
    """
    path = config_dir() / name
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError as error:
        raise ConfigError(f"{path} is missing") from error
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from error


def require(table: dict[str, Any], key: str, kind: type, where: str) -> Any:
    """Return ``table[key]`` if it exists and has type ``kind``.

    Args:
        table: A parsed TOML table.
        key: The key to read.
        kind: The type the value must have (int also accepts no bool).
        where: Where the table lives, for the error message.

    Returns:
        The value.

    Raises:
        ConfigError: If the key is missing or has the wrong type.
    """
    if key not in table:
        raise ConfigError(f"{where}: '{key}' is missing")
    value = table[key]
    if (
        kind is float
        and isinstance(value, int)
        and not isinstance(value, bool)
    ):
        return float(value)
    if not isinstance(value, kind) or (
        kind is int and isinstance(value, bool)
    ):
        raise ConfigError(
            f"{where}: '{key}' must be {kind.__name__}, got {value!r}"
        )
    return value
