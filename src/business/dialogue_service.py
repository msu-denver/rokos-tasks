"""
File: dialogue_service.py
Description: Loads, validates, selects, and tracks Overlord dialogue.
Author(s): Steph Rivera
"""

from pathlib import Path
from random import choice

import yaml

DEFAULT_DIALOGUE_PATH = (
    Path(__file__).resolve().parents[2]
    / "content"
    / "dialogue"
    / "overlord.yaml"
)

REQUIRED_EVENTS = frozenset(
    {
        "stage_start",
        "pressure",
        "critical",
        "fail_rule",
        "fail_crash",
        "fail_timeout",
        "pass",
        "victory",
        "defeat",
        "bonus_life",
    }
)


TIMEOUT_KINDS = frozenset({"turn_timeout", "run_timeout", "stage_timeout"})


def event_for_verdict(kind: str | None) -> str:
    """Map a submission verdict kind to its dialogue event."""
    if kind is None:
        return "pass"
    if kind == "crashed":
        return "fail_crash"
    if kind in TIMEOUT_KINDS:
        return "fail_timeout"
    return "fail_rule"


class DialogueValidationError(ValueError):
    """The Overlord dialogue file is missing or invalid."""


class _UniqueKeyLoader(yaml.SafeLoader):
    """Safely load YAML without accepting duplicate mapping keys."""

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict:
        """Reject duplicate keys instead of silently overwriting them."""
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise DialogueValidationError(
                "Dialogue contains duplicate mapping keys."
            )
        return mapping


class DialogueService:
    """Provide validated dialogue without consecutive repeated lines."""

    def __init__(self, path: Path = DEFAULT_DIALOGUE_PATH) -> None:
        """Load dialogue once from the supplied content file."""
        self._lines = self._load(path)

    @staticmethod
    def _load(path: Path) -> dict[str, tuple[str, ...]]:
        """Read and validate the dialogue file."""
        try:
            data = yaml.load(
                path.read_text(encoding="utf-8"),
                Loader=_UniqueKeyLoader,
            )
        except (OSError, UnicodeError, yaml.YAMLError) as error:
            raise DialogueValidationError(
                f"Cannot load dialogue file: {path}"
            ) from error

        if not isinstance(data, dict) or set(data) != REQUIRED_EVENTS:
            raise DialogueValidationError(
                "Dialogue must contain exactly the required event keys."
            )

        dialogue = {}
        for event, lines in data.items():
            if (
                not isinstance(lines, list)
                or len(lines) < 2
                or any(
                    not isinstance(line, str) or not line.strip()
                    for line in lines
                )
                or len({line.strip() for line in lines}) != len(lines)
            ):
                raise DialogueValidationError(
                    f"{event} requires at least two unique, non-empty lines."
                )
            dialogue[event] = tuple(lines)

        return dialogue

    def escalation_lines(self) -> dict[str, tuple[str, ...]]:
        """Return validated dialogue options for browser timer events."""
        return {
            "pressure": self._lines["pressure"],
            "critical": self._lines["critical"],
        }

    def line_for(self, event: str, last_line: str | None = None) -> str:
        """Select a line, excluding the previous line for this event.

        Args:
            event: The game event requesting dialogue.
            last_line: The previous line used for this event.

        Returns:
            A randomly selected line for the requested event.

        Raises:
            KeyError: If the event is not supported.
        """
        candidates = [line for line in self._lines[event] if line != last_line]
        return choice(candidates)


class DialogueHistory:
    """Track dialogue selections independently for one player's run."""

    def __init__(
        self,
        service: DialogueService,
        state: dict | None = None,
    ) -> None:
        """Configure the service and restore any previous selections."""
        self._service = service
        self.state = state if state is not None else {}

    def line_for(self, event: str) -> str:
        """Select and remember a non-repeating line for an event."""
        previous = self.state.setdefault("last_lines", {})
        line = self._service.line_for(event, previous.get(event))
        previous[event] = line
        return line

    def stage_start(self, stage: int) -> str:
        """Return the stage's opening line, including after a reload."""
        if self.state.get("stage") != stage:
            self.state["stage"] = stage
            self.state["stage_line"] = self.line_for("stage_start")
        return self.state["stage_line"]

    def finish(self, status: str, reactions: list[str]) -> list[str]:
        """Preserve final reactions across the result-page reload."""
        if "terminal_lines" not in self.state:
            event = "victory" if status == "won" else "defeat"
            self.state["terminal_lines"] = [
                *reactions,
                self.line_for(event),
            ]
        return self.state["terminal_lines"]
