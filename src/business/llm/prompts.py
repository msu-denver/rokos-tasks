"""
File: prompts.py
Description: Renders the generator's and solver's prompts from the Jinja
    templates in config/prompts/, filling in the tier rules, generation
    guidance, worked examples from the seed campaigns, and the plan and
    previous stage. The solver's prompt only ever gets what a player sees.
Author(s): Tyler Black
"""

import json
from pathlib import Path
from typing import Any

from jinja2 import (
    Environment,
    FileSystemLoader,
    StrictUndefined,
    TemplateError,
)

from src.business.config_files import REPO_ROOT, ConfigError, config_dir
from src.business.difficulty import Difficulty, keys_turns_per_second
from src.business.llm.settings import GenerationSettings

PROMPTS_FOLDER = "prompts"
# Used when no kind of program was picked (older callers and tests).
DEFAULT_SHAPE = "any kind of program that fits the topic"


class PromptBuilder:
    """Builds the text of every LLM call in the generation pipeline."""

    def __init__(
        self,
        settings: GenerationSettings,
        prompt_dir: Path | None = None,
        repo_root: Path = REPO_ROOT,
    ) -> None:
        """Use ``settings``; templates come from config/prompts/."""
        self._settings = settings
        self._repo_root = repo_root
        self._env = Environment(
            loader=FileSystemLoader(
                str(prompt_dir or config_dir() / PROMPTS_FOLDER)
            ),
            undefined=StrictUndefined,
            keep_trailing_newline=True,
            autoescape=False,  # noqa: S701 - plain text for an LLM, not HTML
        )

    def system(self) -> str:
        """Return the generator's system message."""
        return self._render("system.md")

    def solver_system(self) -> str:
        """Return the solver's system message (it plays a human player)."""
        return self._render("solver_system.md")

    def plan(
        self, tier: Difficulty, topic: str, shape: str = DEFAULT_SHAPE
    ) -> str:
        """Return the plan call's message for one campaign."""
        return self._render(
            "plan.md",
            **self._tier_context(tier),
            topic=topic,
            shape=shape,
            voice_examples=self._voice_examples(),
        )

    def build(
        self,
        tier: Difficulty,
        plan: dict[str, Any],
        stage: dict[str, Any],
        previous: dict[str, Any] | None,
    ) -> str:
        """Return the build call's message for one stage of ``plan``."""
        return self._render(
            "build.md",
            **self._tier_context(tier),
            plan=plan,
            stage=stage,
            previous=previous,
            example=self._example(stage["input"]),
        )

    def retry(
        self,
        tier: Difficulty,
        plan: dict[str, Any],
        stage: dict[str, Any],
        previous: dict[str, Any] | None,
        attempt: dict[str, Any],
        problems: list[str],
        solver_program: str | None,
    ) -> str:
        """Return the retry call's message for a rejected stage."""
        return self._render(
            "retry.md",
            **self._tier_context(tier),
            plan=plan,
            stage=stage,
            previous=previous,
            attempt=attempt,
            problems=problems,
            solver_program=solver_program,
            voice_examples=self._voice_examples(),
        )

    def solver(self, prompt: str, previous_program: str | None) -> str:
        """Return the solver's message: only what a player would see."""
        return self._render(
            "solver.md", prompt=prompt, previous_program=previous_program
        )

    def _tier_context(self, tier: Difficulty) -> dict[str, Any]:
        """Return the template values every generator prompt shares."""
        rules = tier.rules
        return {
            "tier": {
                "label": tier.label,
                "stages": rules.stages,
                "minutes_per_stage": rules.minutes_per_stage,
                "starting_lives": rules.starting_lives,
            },
            "gen": self._settings.tiers[tier],
            "keys_turns_per_second": f"{keys_turns_per_second():g}",
        }

    def _render(self, name: str, **context: Any) -> str:
        """Render one template, turning Jinja errors into ConfigError."""
        try:
            return self._env.get_template(name).render(**context).strip()
        except TemplateError as error:
            raise ConfigError(f"prompt template {name}: {error}") from error

    def _example(self, input_style: str) -> dict[str, Any]:
        """Return the seed stage shown as the example for a style."""
        return self._seed_stage(self._settings.examples[input_style])

    def _voice_examples(self) -> list[str]:
        """Return the seed prompts shown as voice examples."""
        return [
            self._seed_stage(reference)["prompt"]
            for reference in self._settings.voice_examples
        ]

    def _seed_stage(self, reference: str) -> dict[str, Any]:
        """Return the stage that ``"path#number"`` names.

        Raises:
            ConfigError: If the file or stage doesn't exist.
        """
        path, _, number = reference.partition("#")
        try:
            data = json.loads(
                (self._repo_root / path).read_text(encoding="utf-8")
            )
            stage_number = int(number)
            return next(
                stage
                for stage in data["stages"]
                if stage["stage"] == stage_number
            )
        except (OSError, ValueError, KeyError, StopIteration) as error:
            raise ConfigError(
                f"generation.toml example {reference!r} isn't a seed stage"
            ) from error
