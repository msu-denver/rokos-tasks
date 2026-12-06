"""
File: test_dialogue_service.py
Description: Tests dialogue selection, validation, and non-repetition.
Author(s): Steph Rivera
"""

from pathlib import Path

import pytest
import yaml

from scripts.validate_dialogue import main
from src.business.dialogue_service import (
    DEFAULT_DIALOGUE_PATH,
    DialogueHistory,
    DialogueService,
    DialogueValidationError,
    event_for_verdict,
)
from src.business.game_service import STAGE_TIMEOUT
from src.business.grading_service import (
    FAIL,
    PASS,
    REASON_TEXT,
    UNKNOWN_REASON,
)

EVENTS = (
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
)


@pytest.mark.parametrize("event", EVENTS)
def test_every_event_has_multiple_lines(event: str) -> None:
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))

    assert event in data
    assert len(set(data[event])) >= 2


@pytest.mark.parametrize("event", EVENTS)
def test_line_for_does_not_repeat(event: str) -> None:
    service = DialogueService()
    last_line = service.line_for(event)

    for _ in range(50):
        line = service.line_for(event, last_line)
        assert line != last_line
        last_line = line


@pytest.mark.parametrize("event", EVENTS)
def test_line_for_returns_event_content(event: str) -> None:
    service = DialogueService()
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))

    assert service.line_for(event) in data[event]


def test_unknown_event_raises_error() -> None:
    service = DialogueService()

    with pytest.raises(KeyError):
        service.line_for("unknown_event")


def test_unrecognized_last_line_is_ignored() -> None:
    service = DialogueService()

    assert service.line_for("pass", "Not a dialogue line.")


def test_dialogue_is_loaded_once(tmp_path: Path) -> None:
    path = tmp_path / "overlord.yaml"
    path.write_text(
        DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    service = DialogueService(path)
    path.unlink()

    assert service.line_for("stage_start")


def test_missing_dialogue_file(tmp_path: Path) -> None:
    with pytest.raises(DialogueValidationError):
        DialogueService(tmp_path / "missing.yaml")


@pytest.mark.parametrize(
    "content",
    [
        "stage_start: [",
        "",
        "[]",
        "stage_start: ['First', 'Second']",
    ],
)
def test_invalid_yaml(tmp_path: Path, content: str) -> None:
    path = tmp_path / "overlord.yaml"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(DialogueValidationError):
        DialogueService(path)


@pytest.mark.parametrize(
    "lines",
    [
        [],
        ["Only one line."],
        ["Repeated.", "Repeated."],
        ["Repeated.", " Repeated. "],
        ["Valid.", ""],
        ["Valid.", "   "],
        ["Valid.", 123],
        "Not a list.",
    ],
)
def test_invalid_event_lines(tmp_path: Path, lines: list | str) -> None:
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))
    data["stage_start"] = lines

    path = tmp_path / "overlord.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(DialogueValidationError):
        DialogueService(path)


def test_validation_command_accepts_valid_dialogue(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main() == 0
    assert "Overlord dialogue is valid." in capsys.readouterr().out


def test_validation_command_rejects_missing_dialogue(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(tmp_path / "missing.yaml") == 1
    assert "Dialogue validation failed" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("kind", "event"),
    [
        (None, "pass"),
        ("rule", "fail_rule"),
        ("crashed", "fail_crash"),
        ("turn_timeout", "fail_timeout"),
        ("run_timeout", "fail_timeout"),
        ("stage_timeout", "fail_timeout"),
        ("exited", "fail_rule"),
        ("output_limit", "fail_rule"),
    ],
)
def test_event_for_verdict(kind: str | None, event: str) -> None:
    assert event_for_verdict(kind) == event


def test_history_prevents_repeated_lines() -> None:
    history = DialogueHistory(DialogueService())
    previous = history.line_for("fail_rule")

    for _ in range(50):
        current = history.line_for("fail_rule")
        assert current != previous
        previous = current


def test_history_tracks_events_separately() -> None:
    history = DialogueHistory(DialogueService())
    first = history.line_for("fail_rule")

    history.line_for("pass")

    assert history.line_for("fail_rule") != first


def test_histories_are_independent() -> None:
    service = DialogueService()
    first = DialogueHistory(service)
    second = DialogueHistory(service)

    line = first.line_for("pass")

    assert first.state["last_lines"]["pass"] == line
    assert second.state == {}

    second.line_for("fail_rule")

    assert "fail_rule" not in first.state["last_lines"]


def test_stage_start_is_preserved_on_reload() -> None:
    service = DialogueService()
    history = DialogueHistory(service)
    first = history.stage_start(1)

    restored = DialogueHistory(service, history.state)

    assert restored.stage_start(1) == first


def test_next_stage_uses_different_line() -> None:
    history = DialogueHistory(DialogueService())
    first = history.stage_start(1)

    assert history.stage_start(2) != first


@pytest.mark.parametrize(
    ("status", "event"),
    [
        ("won", "victory"),
        ("lost", "defeat"),
    ],
)
def test_finish_preserves_terminal_dialogue(status: str, event: str) -> None:
    service = DialogueService()
    history = DialogueHistory(service)
    reaction = history.line_for("pass" if status == "won" else "fail_rule")

    lines = history.finish(status, [reaction])
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))

    assert len(lines) == 2
    assert lines[0] == reaction
    assert lines[1] in data[event]

    restored = DialogueHistory(service, history.state)

    assert restored.finish(status, []) == lines


def test_history_restores_previous_event_line() -> None:
    service = DialogueService()
    history = DialogueHistory(service)
    previous = history.line_for("fail_crash")

    restored = DialogueHistory(service, history.state)

    assert restored.line_for("fail_crash") != previous


def test_duplicate_event_keys_are_rejected(tmp_path: Path) -> None:
    content = DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8")
    path = tmp_path / "overlord.yaml"
    path.write_text(
        content + "\nstage_start: ['First.', 'Second.']\n",
        encoding="utf-8",
    )

    with pytest.raises(
        DialogueValidationError, match="duplicate mapping keys"
    ):
        DialogueService(path)


def test_escalation_lines_match_dialogue_content() -> None:
    """US10: browser timer events receive only validated dialogue."""
    service = DialogueService()
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))

    lines = service.escalation_lines()

    assert set(lines) == {"pressure", "critical"}
    assert lines["pressure"] == tuple(data["pressure"])
    assert lines["critical"] == tuple(data["critical"])

    for options in lines.values():
        assert len(options) >= 2
        assert len(set(options)) == len(options)


def test_escalation_lines_preserve_service_content() -> None:
    """Changing the returned mapping must not modify service content."""
    service = DialogueService()
    original = service.escalation_lines()

    lines = service.escalation_lines()
    lines["pressure"] = ("Replacement.",)

    assert service.escalation_lines() == original


def test_verdict_wording_matches_content() -> None:
    """Verify grading uses the configured YAML wording."""
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))
    wording = data["verdict_text"]
    service = DialogueService()

    for key, value in wording.items():
        assert service.verdict_text(key) == value

    assert PASS == wording["pass_heading"]
    assert FAIL == wording["fail_heading"]
    assert UNKNOWN_REASON == wording["unknown_reason"]
    assert STAGE_TIMEOUT.reason == wording["stage_timeout"]

    for kind, text in REASON_TEXT.items():
        assert text == wording[kind]


def test_missing_verdict_text(tmp_path: Path) -> None:
    """Reject dialogue without the required verdict wording."""
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))
    del data["verdict_text"]

    path = tmp_path / "overlord.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(DialogueValidationError, match="verdict_text"):
        DialogueService(path)


@pytest.mark.parametrize("value", ["", "   ", 123, None, ["Invalid."]])
def test_invalid_verdict_wording(tmp_path: Path, value: object) -> None:
    """Reject empty or non-string verdict wording."""
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))
    data["verdict_text"]["crashed"] = value

    path = tmp_path / "overlord.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(DialogueValidationError, match="verdict_text"):
        DialogueService(path)


@pytest.mark.parametrize("extra_key", [True, False])
def test_invalid_verdict_keys(tmp_path: Path, extra_key: bool) -> None:
    """Reject unexpected or missing verdict wording keys."""
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))

    if extra_key:
        data["verdict_text"]["unexpected"] = "Unexpected wording."
    else:
        del data["verdict_text"]["crashed"]

    path = tmp_path / "overlord.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(DialogueValidationError, match="verdict_text"):
        DialogueService(path)


def test_verdict_text_requires_mapping(tmp_path: Path) -> None:
    """Reject a verdict section that is not a mapping."""
    data = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))
    data["verdict_text"] = ["Invalid section."]

    path = tmp_path / "overlord.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(DialogueValidationError, match="verdict_text"):
        DialogueService(path)
