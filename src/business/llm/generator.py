"""
File: generator.py
Description: The campaign generation pipeline (game-design §4.3): one plan
    call, then for each stage a build call, an independent solver call
    that sees only the player's prompt, and our validator in the runner
    sandbox. A rejected stage gets one retry with the reasons; after that
    the campaign is discarded. The LLM never decides whether its own work
    passes.
Author(s): Tyler Black
"""

from dataclasses import dataclass, field
from typing import Any

from src.business.campaigns.check_runner import CheckPlayer
from src.business.campaigns.validator import CampaignValidator
from src.business.difficulty import Difficulty
from src.business.llm.client import LlmClient, LlmReplyError, LlmRequest
from src.business.llm.prompts import DEFAULT_SHAPE, PromptBuilder
from src.business.llm.schemas import (
    BUILD_SCHEMA,
    PLAN_SCHEMA,
    RETRY_SCHEMA,
    SOLVER_SCHEMA,
)
from src.business.llm.settings import GenerationSettings
from src.runner.limits import PRODUCTION_LIMITS

PROGRAM_FIELDS = ("check_script", "reference_program", "broken_program")
# Tries the solver gets when its reply has no usable program.
SOLVER_ATTEMPTS = 2
# A stage prompt may run this far over its tier's prompt_words before the
# plan is sent back (the budget is a guide; a much longer prompt is not).
PROMPT_WORDS_SLACK = 1.3
# Campaign titles are stored in a 255-character column; keep them short.
MAX_TITLE_CHARS = 80


class CampaignRejectedError(Exception):
    """A plan or stage failed every attempt, so the campaign is dropped."""


@dataclass
class GenerationResult:
    """What one attempt at a campaign produced."""

    tier: Difficulty
    topic: str
    campaign: dict[str, Any] | None = None
    rejection: str | None = None
    log: list[str] = field(default_factory=list)

    @property
    def accepted(self) -> bool:
        """Return True if the campaign passed every check."""
        return self.campaign is not None


@dataclass(frozen=True)
class _Stage:
    """One finished stage and the solver program that passed it."""

    data: dict[str, Any]
    solver_program: str


class CampaignGenerator:
    """Writes one campaign with the LLM and keeps it only if it passes."""

    def __init__(
        self,
        client: LlmClient,
        prompts: PromptBuilder,
        player: CheckPlayer,
        settings: GenerationSettings,
    ) -> None:
        """Generate with ``client``; validate by playing with ``player``.

        ``player`` must run programs in the runner sandbox, because
        everything the LLM writes is untrusted.
        """
        self._client = client
        self._prompts = prompts
        self._player = player
        self._settings = settings

    def generate(
        self, tier: Difficulty, topic: str, shape: str = DEFAULT_SHAPE
    ) -> GenerationResult:
        """Generate and validate one campaign for ``tier`` about ``topic``.

        Args:
            tier: The difficulty tier.
            topic: The topic our code picked.
            shape: The kind of program our code picked.

        Returns:
            The result: the campaign if accepted, or why it was rejected.

        Raises:
            LlmUnavailableError, BudgetExceededError, RunnerUnavailableError:
                Infrastructure failures; the caller stops generating.
        """
        result = GenerationResult(tier, topic)
        try:
            plan = self._plan(tier, topic, shape, result.log)
            stages = self._stages(tier, plan, result.log)
        except CampaignRejectedError as rejected:
            result.rejection = str(rejected)
            return result
        campaign = {
            "title": plan["title"],
            "difficulty": tier.value,
            "stages": stages,
        }
        problems = CampaignValidator.validate_structure(campaign, topic)
        if problems:
            result.rejection = "; ".join(problems)
            return result
        result.campaign = campaign
        return result

    def _ask(
        self,
        role: str,
        purpose: str,
        user: str,
        schema: dict[str, Any],
        system: str | None = None,
    ) -> dict[str, Any]:
        """Make one call and return its JSON reply."""
        request = LlmRequest(
            role=role,
            purpose=purpose,
            system=system or self._prompts.system(),
            user=user,
            schema_name=purpose,
            schema=schema,
        )
        return self._client.complete(request).data

    def _plan(
        self, tier: Difficulty, topic: str, shape: str, log: list[str]
    ) -> dict[str, Any]:
        """Return a plan that fits the tier, retrying with the reasons."""
        message = self._prompts.plan(tier, topic, shape)
        for attempt in range(self._settings.plan_retries + 1):
            try:
                plan = self._ask("plan", "plan", message, PLAN_SCHEMA)
                problems = self._plan_problems(tier, plan)
            except LlmReplyError as error:
                problems = [f"the reply wasn't usable: {error}"]
            if not problems:
                log.append(f"plan: {plan['title']!r} ({shape})")
                return plan
            log.append(f"plan attempt {attempt + 1} rejected: {problems}")
            message = self._prompts.plan(tier, topic, shape) + _feedback(
                problems
            )
        raise CampaignRejectedError(f"plan: {'; '.join(problems)}")

    def _plan_problems(
        self, tier: Difficulty, plan: dict[str, Any]
    ) -> list[str]:
        """Return how ``plan`` breaks the tier's rules."""
        stages = plan.get("stages")
        title = plan.get("title")
        if not isinstance(title, str) or not title.strip():
            return ["the plan needs a title"]
        if len(title) > MAX_TITLE_CHARS:
            return [f"the title must be at most {MAX_TITLE_CHARS} characters"]
        if not _text(plan.get("project")) or not _text(plan.get("core_state")):
            return ["the plan needs the project and its core_state"]
        if not isinstance(stages, list) or len(stages) != tier.stages:
            return [
                f"a {tier.label} campaign has exactly {tier.stages} stages"
            ]
        problems = []
        for number, stage in enumerate(stages, start=1):
            problems += self._stage_plan_problems(tier, number, stage)
        return problems

    def _stage_plan_problems(
        self, tier: Difficulty, number: int, stage: Any
    ) -> list[str]:
        """Return how one planned stage breaks the tier's rules."""
        guidance = self._settings.tiers[tier]
        # From Stage 2 on a stage must read input: a "none" stage's
        # output never changes, so printing it as fixed text would pass.
        allowed = (
            guidance.first_stage_styles
            if number == 1
            else tuple(s for s in guidance.input_styles if s != "none")
        )
        if not isinstance(stage, dict) or stage.get("stage") != number:
            return [f"stages must be numbered 1 to {tier.stages}"]
        if stage.get("input") not in allowed:
            return [
                f"Stage {number} uses input {stage.get('input')!r}; on "
                f"{tier.label} it may use only {', '.join(allowed)}"
            ]
        fields = ("goal", "prompt", "check_plan")
        if not all(_text(stage.get(name)) for name in fields):
            return [f"Stage {number} needs a goal, a prompt, and a check plan"]
        words = len(stage["prompt"].split())
        limit = round(guidance.prompt_words * PROMPT_WORDS_SLACK)
        if words > limit:
            return [
                f"Stage {number}'s prompt is {words} words; keep it under "
                f"about {guidance.prompt_words} (cut, or move an idea to "
                "another stage)"
            ]
        return []

    def _stages(
        self, tier: Difficulty, plan: dict[str, Any], log: list[str]
    ) -> list[dict[str, Any]]:
        """Build every stage in order, each extending the one before."""
        built: list[dict[str, Any]] = []
        previous: _Stage | None = None
        for planned in plan["stages"]:
            previous = self._stage(tier, plan, planned, previous, log)
            built.append(previous.data)
        return built

    def _stage(
        self,
        tier: Difficulty,
        plan: dict[str, Any],
        planned: dict[str, Any],
        previous: _Stage | None,
        log: list[str],
    ) -> _Stage:
        """Build, solve, and validate one stage, with retries."""
        number = planned["stage"]
        stage = {
            "stage": number,
            "prompt": planned["prompt"],
            "input": planned["input"],
        }
        previous_data = previous.data if previous else None
        attempt = self._build(tier, plan, stage, previous_data)
        for try_number in range(self._settings.stage_retries + 1):
            stage.update(attempt)
            solver = self._solve(stage["prompt"], previous)
            problems = self._problems(stage, previous_data, solver)
            if not problems:
                log.append(f"Stage {number}: accepted")
                return _Stage(_stage_record(stage), solver or "")
            log.append(f"Stage {number} try {try_number + 1}: {problems}")
            if try_number < self._settings.stage_retries:
                attempt = self._retry(
                    tier, plan, stage, previous_data, problems, solver
                )
        raise CampaignRejectedError(f"Stage {number}: {'; '.join(problems)}")

    def _build(
        self,
        tier: Difficulty,
        plan: dict[str, Any],
        stage: dict[str, Any],
        previous: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Ask for a stage's programs; an unusable reply leaves them empty."""
        message = self._prompts.build(tier, plan, stage, previous)
        try:
            reply = self._ask("build", "build", message, BUILD_SCHEMA)
            return _programs(reply)
        except LlmReplyError as error:
            return {**dict.fromkeys(PROGRAM_FIELDS, ""), "error": str(error)}

    def _retry(
        self,
        tier: Difficulty,
        plan: dict[str, Any],
        stage: dict[str, Any],
        previous: dict[str, Any] | None,
        problems: list[str],
        solver: str | None,
    ) -> dict[str, Any]:
        """Ask the generator to fix a rejected stage."""
        message = self._prompts.retry(
            tier, plan, stage, previous, stage, problems, solver
        )
        try:
            reply = self._ask("build", "retry", message, RETRY_SCHEMA)
            fixed = _programs(reply)
            if isinstance(reply.get("prompt"), str) and reply["prompt"]:
                fixed["prompt"] = reply["prompt"]
            return fixed
        except LlmReplyError as error:
            return {**dict.fromkeys(PROGRAM_FIELDS, ""), "error": str(error)}

    def _solve(self, prompt: str, previous: _Stage | None) -> str | None:
        """Return the solver's program, or None if it never gave one.

        An unusable solver reply isn't the generator's fault, so the solver
        gets another try before the stage counts as failed.
        """
        message = self._prompts.solver(
            prompt, previous.solver_program if previous else None
        )
        for _ in range(SOLVER_ATTEMPTS):
            try:
                reply = self._ask(
                    "solver",
                    "solver",
                    message,
                    SOLVER_SCHEMA,
                    system=self._prompts.solver_system(),
                )
            except LlmReplyError:
                continue
            program = reply.get("program")
            if isinstance(program, str) and program.strip():
                return program
        return None

    def _problems(
        self,
        stage: dict[str, Any],
        previous: dict[str, Any] | None,
        solver: str | None,
    ) -> list[str]:
        """Return everything wrong with a stage, our validator deciding."""
        if stage.get("error"):
            return [f"the reply wasn't usable: {stage.pop('error')}"]
        too_big = _oversized(stage, solver)
        if too_big:
            return too_big
        problems = CampaignValidator.stage_problems(
            _stage_record(stage),
            previous["reference_program"] if previous else None,
            player=self._player,
            solver_program=solver,
        )
        if solver is None and not problems:
            problems = ["the independent solver never gave a program"]
        return problems


def _programs(reply: dict[str, Any]) -> dict[str, Any]:
    """Return the three programs from a build or retry reply.

    Raises:
        LlmReplyError: If any is missing or empty.
    """
    missing = [
        name
        for name in PROGRAM_FIELDS
        if not isinstance(reply.get(name), str) or not reply[name].strip()
    ]
    if missing:
        raise LlmReplyError(f"missing {', '.join(missing)}")
    return {name: reply[name] for name in PROGRAM_FIELDS}


def _oversized(stage: dict[str, Any], solver: str | None) -> list[str]:
    """Return a problem for each program the runner would refuse as too big.

    The runner rejects oversized code as a bad request, which would look
    like a runner outage and stop generation, so it's caught here first.
    """
    programs = {
        "reference_program": stage["reference_program"],
        "broken_program": stage["broken_program"],
        "the solver's program": solver or "",
    }
    limit = PRODUCTION_LIMITS.code_bytes
    return [
        f"{name} is larger than {limit} bytes"
        for name, code in programs.items()
        if len(code.encode()) > limit
    ]


def _stage_record(stage: dict[str, Any]) -> dict[str, Any]:
    """Return a stage with exactly the campaign schema's fields."""
    return {
        key: stage[key]
        for key in ("stage", "prompt", "input", *PROGRAM_FIELDS)
    }


def _text(value: Any) -> bool:
    """Return True for a non-blank string."""
    return isinstance(value, str) and bool(value.strip())


def _feedback(problems: list[str]) -> str:
    """Return the note appended to a plan that was sent back."""
    lines = "\n".join(f"- {problem}" for problem in problems)
    return f"\n\n## Your previous plan was rejected\n\n{lines}\n"
