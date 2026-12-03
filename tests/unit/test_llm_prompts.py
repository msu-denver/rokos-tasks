"""
File: test_llm_prompts.py
Description: Tests the generator and player-visible solver prompts.
Author(s): Tyler Black
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from src.business.config_files import (
    DEFAULT_CONFIG_DIR,
    REPO_ROOT,
    ConfigError,
)
from src.business.difficulty import Difficulty, keys_turns_per_second
from src.business.llm.prompts import PromptBuilder
from src.business.llm.settings import (
    GenerationSettings,
    load_generation_settings,
)

TIER = Difficulty.EASY


@pytest.fixture
def generation_settings(monkeypatch: pytest.MonkeyPatch) -> GenerationSettings:
    """Use the checked-in templates and example references."""
    monkeypatch.delenv("ROKOS_CONFIG_DIR", raising=False)
    return load_generation_settings()


def _seed_prompt(reference: str) -> str:
    path, number = reference.split("#")
    data = json.loads((REPO_ROOT / path).read_text(encoding="utf-8"))
    return next(
        stage["prompt"]
        for stage in data["stages"]
        if stage["stage"] == int(number)
    )


def test_plan_prompt(generation_settings: GenerationSettings) -> None:
    """Include the topic, program kind, tier rules, and key rate.

    The seed campaigns' prompts are deliberately left out: models copy
    example prompts, and every campaign would come out the same.
    """
    prompt = PromptBuilder(generation_settings).plan(
        TIER, "Paper Airplanes", "a turn-based game against the computer"
    )
    assert "Topic: **Paper Airplanes**" in prompt
    assert "a turn-based game against the computer" in prompt
    assert f"exactly {TIER.stages} stages" in prompt
    styles = ", ".join(generation_settings.tiers[TIER].input_styles)
    assert f"Allowed input styles for this tier: {styles}." in prompt
    assert f"at {keys_turns_per_second():g} turns per second" in prompt
    for example in generation_settings.voice_examples:
        assert _seed_prompt(example) not in prompt


def _stage(style: str) -> dict[str, Any]:
    return {
        "stage": 2,
        "input": style,
        "goal": "Show a folded airplane.",
        "prompt": "Print a paper airplane.",
        "check_plan": "Check the printed airplane.",
    }


def _plan(stage: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "Paper Airplanes",
        "project": "Display a fleet of paper airplanes.",
        "core_state": "The number of airplanes on display.",
        "stages": [stage],
    }


@pytest.mark.parametrize("style", ["none", "lines", "keys"])
@pytest.mark.parametrize("has_previous", [False, True])
def test_build_prompt(
    generation_settings: GenerationSettings, style: str, has_previous: bool
) -> None:
    """Show the plan, matching example, and any prior code."""
    stage = _stage(style)
    reference = "print('previous airplane')"
    previous = (
        {"stage": 1, "reference_program": reference} if has_previous else None
    )
    plan = _plan(stage)

    prompt = PromptBuilder(generation_settings).build(
        TIER, plan, stage, previous
    )
    assert plan["project"] in prompt
    assert f"Core state: {plan['core_state']}" in prompt
    assert f"Goal: {stage['goal']}" in prompt
    assert stage["prompt"] in prompt
    assert stage["check_plan"] in prompt
    assert f"Prompt (input: {style}):" in prompt
    assert _seed_prompt(generation_settings.examples[style]) in prompt
    assert (reference in prompt) is has_previous
    assert ("Stage 1's reference program" in prompt) is has_previous


@pytest.mark.parametrize("with_context", [True, False])
def test_retry_prompt(
    generation_settings: GenerationSettings, with_context: bool
) -> None:
    """List every problem and show available solver and prior code."""
    stage = _stage("lines")
    plan = _plan(stage)
    problems = ["The output is wrong.", "The broken example passes."]
    attempt = {
        "reference_program": "print('reference')",
        "broken_program": "print('broken')",
        "check_script": "# check the output",
    }
    solver = "print('solver plane')"
    prior_reference = "print('previous plane')"
    previous = (
        {"stage": 1, "reference_program": prior_reference}
        if with_context
        else None
    )
    prompt = PromptBuilder(generation_settings).retry(
        TIER,
        plan,
        stage,
        previous,
        attempt,
        problems,
        solver if with_context else None,
    )
    assert f"The project: {plan['project']}" in prompt
    for problem in problems:
        assert f"- {problem}" in prompt
    assert (solver in prompt) is with_context
    assert (prior_reference in prompt) is with_context


@pytest.mark.parametrize("previous", [None, "print('my airplane')"])
def test_solver_prompt_is_player_visible(
    generation_settings: GenerationSettings, previous: str | None
) -> None:
    """Show the task and optional player code without validator fields."""
    prompt = PromptBuilder(generation_settings).solver(
        "Print an airplane.", previous
    )
    assert "Print an airplane." in prompt
    if previous:
        assert previous in prompt
    else:
        assert "Your program from the previous stage" not in prompt
    for hidden in ("check_script", "reference_program", "broken_program"):
        assert hidden not in prompt


def test_solver_preserves_player_visible_text(
    generation_settings: GenerationSettings,
) -> None:
    """Preserve supplied player text verbatim, even with field-like names."""
    task = "Print the literal text check_script."
    previous = "print('reference_program and broken_program')"
    prompt = PromptBuilder(generation_settings).solver(task, previous)
    assert task in prompt
    assert previous in prompt


@pytest.fixture
def copied_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use a private copy of the templates and generation guidance."""
    config = shutil.copytree(DEFAULT_CONFIG_DIR, tmp_path / "config")
    monkeypatch.setenv("ROKOS_CONFIG_DIR", str(config))
    return config


def test_invalid_template(copied_config: Path) -> None:
    """Wrap a strict Jinja rendering error with the template filename."""
    (copied_config / "prompts" / "system.md").write_text(
        "{{ missing }}", encoding="utf-8"
    )
    with pytest.raises(
        ConfigError, match="prompt template system.md: 'missing' is undefined"
    ):
        PromptBuilder(load_generation_settings()).system()


def test_invalid_example(copied_config: Path) -> None:
    """Name the configured seed example when its stage does not exist."""
    path = copied_config / "generation.toml"
    old = "content/campaigns/seed/beginner/traffic_light.json#1"
    bad = old.replace("#1", "#99")
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, bad), encoding="utf-8"
    )
    stage = _stage("none")

    with pytest.raises(ConfigError) as caught:
        PromptBuilder(load_generation_settings()).build(
            TIER,
            _plan(stage),
            stage,
            None,
        )
    assert (
        str(caught.value)
        == f"generation.toml example {bad!r} isn't a seed stage"
    )
