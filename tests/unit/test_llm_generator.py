"""
File: test_llm_generator.py
Description: Tests campaign generation with scripted replies and a fake player.
Author(s): Tyler Black
"""

from dataclasses import replace
from typing import Any
from unittest.mock import Mock, call

import pytest

from src.business.campaigns.check_runner import CheckPlayer
from src.business.campaigns.validator import CampaignValidator
from src.business.difficulty import Difficulty
from src.business.llm.budget import BudgetExceededError
from src.business.llm.client import LlmReply, LlmReplyError, LlmRequest
from src.business.llm.generator import (
    MAX_TITLE_CHARS,
    PROGRAM_FIELDS,
    PROMPT_WORDS_SLACK,
    SOLVER_ATTEMPTS,
    CampaignGenerator,
    GenerationResult,
)
from src.business.llm.prompts import DEFAULT_SHAPE, PromptBuilder
from src.business.llm.schemas import (
    BUILD_SCHEMA,
    PLAN_SCHEMA,
    RETRY_SCHEMA,
    SOLVER_SCHEMA,
)
from src.business.llm.settings import (
    GenerationSettings,
    load_generation_settings,
)
from src.runner.limits import PRODUCTION_LIMITS

TIER = Difficulty.BEGINNER
TOPIC = "Paper Airplanes"
FIRST_SOLVER = "print('my first airplane')"
SECOND_SOLVER = "print('my second airplane')"
FIRST_PROMPT = "Print an airplane."
SECOND_PROMPT = "Print two airplanes."


class ScriptedClient:
    """Return fake replies in order, checking each request's purpose."""

    def __init__(
        self, script: list[tuple[str, dict[str, Any] | Exception]]
    ) -> None:
        """Start a fresh script and request history."""
        self.remaining = list(script)
        self.requests: list[LlmRequest] = []

    def complete(self, request: LlmRequest) -> LlmReply:
        """Record the request and return or raise the next scripted reply."""
        self.requests.append(request)
        assert self.remaining, f"unexpected request for {request.purpose}"
        purpose, reply = self.remaining.pop(0)
        assert request.purpose == purpose
        if isinstance(reply, Exception):
            raise reply
        return LlmReply(reply)


def _plan() -> dict[str, Any]:
    return {
        "title": "Paper Airplanes",
        "project": "Display a fleet of paper airplanes.",
        "core_state": "The number of airplanes on display.",
        "stages": [
            {
                "stage": 1,
                "input": "none",
                "goal": "Display the first airplane.",
                "prompt": FIRST_PROMPT,
                "check_plan": "Count one airplane.",
            },
            {
                "stage": 2,
                "input": "lines",
                "goal": "Add a second airplane to the display.",
                "prompt": SECOND_PROMPT,
                "check_plan": "Count two airplanes.",
            },
        ],
    }


def _programs(number: int) -> dict[str, str]:
    return {
        "check_script": f"# airplane check {number}",
        "reference_program": f"print('reference airplane {number}')",
        "broken_program": f"print('broken airplane {number}')",
        "broken_bug": "Prints the wrong text.",
    }


def _build_script() -> list[tuple[str, dict[str, Any] | Exception]]:
    return [
        ("build", _programs(1)),
        ("solver", {"program": FIRST_SOLVER}),
        ("build", _programs(2)),
        ("solver", {"program": SECOND_SOLVER}),
    ]


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> GenerationSettings:
    """Load generation guidance and templates from the checked-in config."""
    monkeypatch.delenv("ROKOS_CONFIG_DIR", raising=False)
    return load_generation_settings()


@pytest.fixture
def validators(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Control validation outcomes without running any stage programs."""
    validator = Mock(spec=CampaignValidator)
    validator.stage_problems.return_value = []
    validator.validate_structure.return_value = []
    monkeypatch.setattr(
        CampaignValidator, "stage_problems", validator.stage_problems
    )
    monkeypatch.setattr(
        CampaignValidator, "validate_structure", validator.validate_structure
    )
    return validator


@pytest.fixture
def player() -> Mock:
    """Fail immediately if any test tries to execute a program."""
    player = Mock(spec=CheckPlayer)
    player.grade.side_effect = AssertionError("unexpected grade")
    player.screens.side_effect = AssertionError("unexpected screens")
    return player


def _generate(
    script: ScriptedClient,
    player: CheckPlayer,
    settings: GenerationSettings,
) -> GenerationResult:
    generator = CampaignGenerator(
        script, PromptBuilder(settings), player, settings
    )
    result = generator.generate(TIER, TOPIC)
    assert not script.remaining
    return result


def test_accepted_two_stage_campaign(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
) -> None:
    """Carry the prior solver program forward and keep only campaign fields."""
    script = ScriptedClient([("plan", _plan()), *_build_script()])
    result = _generate(script, player, settings)

    stages = [
        {
            "stage": number,
            "prompt": planned["prompt"],
            "input": planned["input"],
            **{name: _programs(number)[name] for name in PROGRAM_FIELDS},
        }
        for number, planned in enumerate(_plan()["stages"], start=1)
    ]
    assert result.accepted and result.rejection is None
    assert result.tier is TIER and result.topic == TOPIC
    assert result.campaign == {
        "title": TOPIC,
        "difficulty": TIER.value,
        "stages": stages,
    }
    assert result.log == [
        f"plan: {TOPIC!r} ({DEFAULT_SHAPE})",
        "Stage 1: accepted",
        "Stage 2: accepted",
    ]
    assert validators.stage_problems.call_args_list == [
        call(stages[0], None, player=player, solver_program=FIRST_SOLVER),
        call(
            stages[1],
            stages[0]["reference_program"],
            player=player,
            solver_program=SECOND_SOLVER,
        ),
    ]
    validators.validate_structure.assert_called_once_with(
        result.campaign, TOPIC
    )
    assert [request.schema for request in script.requests] == [
        PLAN_SCHEMA,
        BUILD_SCHEMA,
        SOLVER_SCHEMA,
        BUILD_SCHEMA,
        SOLVER_SCHEMA,
    ]
    second_solver = script.requests[-1]
    prompts = PromptBuilder(settings)
    assert script.requests[1].system == prompts.system()
    assert script.requests[2].system == prompts.solver_system()
    assert second_solver.system == prompts.solver_system()
    assert second_solver.system != script.requests[1].system
    assert SECOND_PROMPT in second_solver.user
    assert FIRST_SOLVER in second_solver.user
    assert stages[0]["reference_program"] not in second_solver.user
    assert stages[1]["check_script"] not in second_solver.user


def _bad_plan(case: str) -> dict[str, Any]:
    plan = _plan()
    if case == "short":
        plan["stages"].pop()
    elif case == "no stages":
        del plan["stages"]
    elif case == "numbering":
        plan["stages"][0]["stage"] = 2
    elif case == "non-object":
        plan["stages"][0] = None
    elif case == "input":
        plan["stages"][0]["input"] = "keys"
    elif case == "goal":
        del plan["stages"][0]["goal"]
    elif case == "prompt":
        del plan["stages"][0]["prompt"]
    elif case == "check plan":
        del plan["stages"][0]["check_plan"]
    elif case == "no title":
        del plan["title"]
    elif case == "empty title":
        plan["title"] = ""
    elif case == "blank title":
        plan["title"] = " "
    elif case == "long title":
        plan["title"] = "A" * (MAX_TITLE_CHARS + 1)
    elif case in ("project", "core_state"):
        del plan[case]
    else:
        raise AssertionError(f"unexpected plan case {case}")
    return plan


@pytest.mark.parametrize(
    ("case", "problem"),
    [
        ("short", "a Beginner campaign has exactly 2 stages"),
        ("no stages", "a Beginner campaign has exactly 2 stages"),
        ("numbering", "stages must be numbered 1 to 2"),
        ("non-object", "stages must be numbered 1 to 2"),
        (
            "input",
            "Stage 1 uses input 'keys'; on Beginner it may use only "
            "none, lines",
        ),
        ("goal", "Stage 1 needs a goal, a prompt, and a check plan"),
        ("prompt", "Stage 1 needs a goal, a prompt, and a check plan"),
        ("check plan", "Stage 1 needs a goal, a prompt, and a check plan"),
        ("project", "the plan needs the project and its core_state"),
        ("core_state", "the plan needs the project and its core_state"),
        ("no title", "the plan needs a title"),
        ("empty title", "the plan needs a title"),
        ("blank title", "the plan needs a title"),
        (
            "long title",
            f"the title must be at most {MAX_TITLE_CHARS} characters",
        ),
    ],
)
def test_plan_retries_run_out(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
    case: str,
    problem: str,
) -> None:
    """Reject each invalid plan with feedback and stop before building."""
    script = ScriptedClient(
        [("plan", _bad_plan(case)), ("plan", _bad_plan(case))]
    )
    result = _generate(script, player, settings)
    assert not result.accepted and result.campaign is None
    assert result.rejection == f"plan: {problem}"
    assert f"- {problem}" in script.requests[1].user
    assert "plan attempt 2 rejected" in result.log[-1]
    validators.stage_problems.assert_not_called()
    validators.validate_structure.assert_not_called()


def test_stage_one_has_stricter_input_styles(
    settings: GenerationSettings, player: Mock
) -> None:
    """Stage 1 has its own styles; later stages must read input."""
    generator = CampaignGenerator(
        ScriptedClient([]), PromptBuilder(settings), player, settings
    )
    plan = _plan()
    first, second = plan["stages"]
    plan["stages"].append(
        {
            "stage": 3,
            "input": "lines",
            "goal": "Add a third airplane to the display.",
            "prompt": "Print three airplanes.",
            "check_plan": "Count three airplanes.",
        }
    )
    assert generator._plan_problems(Difficulty.EASY, plan) == [
        "Stage 1 uses input 'none'; on Easy it may use only lines"
    ]

    first["input"], second["input"] = second["input"], first["input"]

    # A display-only stage after Stage 1 could pass by printing fixed text.
    assert generator._plan_problems(Difficulty.EASY, plan) == [
        "Stage 2 uses input 'none'; on Easy it may use only lines, keys"
    ]

    second["input"] = "keys"

    assert generator._plan_problems(Difficulty.EASY, plan) == []


def test_unusable_plan_is_retried(
    settings: GenerationSettings,
    player: Mock,
    validators: Mock,
) -> None:
    """Retry a reply error with its diagnostic and build the corrected plan."""
    script = ScriptedClient(
        [
            ("plan", LlmReplyError("malformed outline")),
            ("plan", _plan()),
            *_build_script(),
        ]
    )
    result = _generate(script, player, settings)
    assert result.accepted
    assert "the reply wasn't usable: malformed outline" in result.log[0]
    assert (
        "- the reply wasn't usable: malformed outline"
        in script.requests[1].user
    )
    assert validators.stage_problems.call_count == 2


@pytest.mark.parametrize("replacement", ["Print exactly one airplane.", ""])
def test_stage_retry_can_replace_prompt(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
    replacement: str,
) -> None:
    """Give the retry feedback and solve again with the updated prompt."""
    validators.stage_problems.side_effect = [["Output differs."], [], []]
    build = _build_script()
    script = ScriptedClient(
        [
            ("plan", _plan()),
            *build[:2],
            ("retry", {**_programs(3), "prompt": replacement}),
            ("solver", {"program": "print('fixed airplane')"}),
            *build[2:],
        ]
    )
    result = _generate(script, player, settings)
    assert result.accepted
    assert result.campaign is not None
    stage = result.campaign["stages"][0]
    assert stage["prompt"] == (replacement or FIRST_PROMPT)
    assert stage["check_script"] == _programs(3)["check_script"]
    retry_request, solver_request = script.requests[3:5]
    assert (retry_request.role, retry_request.schema) == (
        "build",
        RETRY_SCHEMA,
    )
    assert "- Output differs." in retry_request.user
    assert FIRST_SOLVER in retry_request.user
    assert stage["prompt"] in solver_request.user
    assert "print('fixed airplane')" in script.requests[-1].user


def test_stage_rejected_twice(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
) -> None:
    """Name the failed stage and final problems after the retry limit."""
    validators.stage_problems.side_effect = [
        ["First failure."],
        ["Still wrong.", "Too weak."],
    ]
    script = ScriptedClient(
        [
            ("plan", _plan()),
            *_build_script()[:2],
            ("retry", _programs(3)),
            ("solver", {"program": FIRST_SOLVER}),
        ]
    )
    result = _generate(script, player, settings)
    assert not result.accepted
    assert result.rejection == "Stage 1: Still wrong.; Too weak."
    assert "Stage 1 try 1" in result.log[-2]
    assert "Stage 1 try 2" in result.log[-1]
    validators.validate_structure.assert_not_called()


@pytest.mark.parametrize(
    ("build", "problem"),
    [
        (
            {"check_script": " ", "reference_program": 1},
            "the reply wasn't usable: missing check_script, "
            "reference_program, broken_program",
        ),
        (
            LlmReplyError("malformed build"),
            "the reply wasn't usable: malformed build",
        ),
    ],
)
def test_unusable_stage_build_replies(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
    build: dict[str, Any] | LlmReplyError,
    problem: str,
) -> None:
    """Reject an unusable build before validating its programs."""
    script = ScriptedClient(
        [
            ("plan", _plan()),
            ("build", build),
            ("solver", {"program": FIRST_SOLVER}),
        ]
    )
    result = _generate(script, player, replace(settings, stage_retries=0))
    assert not result.accepted
    assert result.rejection == f"Stage 1: {problem}"
    validators.stage_problems.assert_not_called()


@pytest.mark.parametrize(
    ("solver", "validation_problems", "problem"),
    [
        ({}, [], "the independent solver never gave a program"),
        ({"program": ""}, [], "the independent solver never gave a program"),
        (
            LlmReplyError("malformed solver"),
            [],
            "the independent solver never gave a program",
        ),
        ({}, ["The reference failed."], "The reference failed."),
    ],
)
def test_stage_is_validated_after_solver_attempts_run_out(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
    solver: dict[str, Any] | LlmReplyError,
    validation_problems: list[str],
    problem: str,
) -> None:
    """Validate without a solver and surface any problems from validation."""
    build = _programs(1)
    validators.stage_problems.return_value = validation_problems
    script = ScriptedClient(
        [
            ("plan", _plan()),
            ("build", build),
            ("solver", solver),
            ("solver", solver),
        ]
    )
    result = _generate(script, player, replace(settings, stage_retries=0))

    assert not result.accepted
    assert result.rejection == f"Stage 1: {problem}"
    solver_requests = [
        request for request in script.requests if request.purpose == "solver"
    ]
    assert len(solver_requests) == SOLVER_ATTEMPTS == 2
    validators.stage_problems.assert_called_once_with(
        {
            "stage": 1,
            "prompt": FIRST_PROMPT,
            "input": "none",
            **{name: build[name] for name in PROGRAM_FIELDS},
        },
        None,
        player=player,
        solver_program=None,
    )
    validators.validate_structure.assert_not_called()


def test_solver_can_answer_on_second_attempt(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
) -> None:
    """Retry with the same solver prompt before validating the solution."""
    build = _build_script()
    script = ScriptedClient(
        [("plan", _plan()), build[0], ("solver", {}), *build[1:]]
    )

    assert _generate(script, player, settings).accepted
    assert script.requests[2] == script.requests[3]
    assert validators.stage_problems.call_count == 2
    assert (
        validators.stage_problems.call_args_list[0].kwargs["solver_program"]
        == FIRST_SOLVER
    )


@pytest.mark.parametrize(
    "name", ["reference_program", "broken_program", "the solver's program"]
)
def test_oversized_program_is_a_stage_problem(
    settings: GenerationSettings, validators: Mock, player: Mock, name: str
) -> None:
    """Report oversized programs before handing them to the validator."""
    limit = PRODUCTION_LIMITS.code_bytes
    oversized = "a" * (limit + 1)
    build = _programs(1)
    solver = {"program": FIRST_SOLVER}
    if name == "the solver's program":
        solver["program"] = oversized
    else:
        build[name] = oversized
    script = ScriptedClient(
        [("plan", _plan()), ("build", build), ("solver", solver)]
    )

    result = _generate(script, player, replace(settings, stage_retries=0))

    assert not result.accepted
    assert result.rejection == f"Stage 1: {name} is larger than {limit} bytes"
    validators.stage_problems.assert_not_called()
    validators.validate_structure.assert_not_called()


def test_unusable_stage_retry(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
) -> None:
    """Report the retry's reply error when it cannot supply programs."""
    validators.stage_problems.return_value = ["The initial check failed."]
    script = ScriptedClient(
        [
            ("plan", _plan()),
            *_build_script()[:2],
            ("retry", LlmReplyError("malformed fix")),
            ("solver", {"program": FIRST_SOLVER}),
        ]
    )
    result = _generate(script, player, settings)
    assert not result.accepted
    assert (
        result.rejection == "Stage 1: the reply wasn't usable: malformed fix"
    )
    validators.stage_problems.assert_called_once()


def test_structure_problems_reject_campaign(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
) -> None:
    """Reject a campaign whose stages pass but whose structure fails."""
    validators.validate_structure.return_value = [
        "Invalid title",
        "Duplicate stage",
    ]
    script = ScriptedClient([("plan", _plan()), *_build_script()])
    result = _generate(script, player, settings)
    assert not result.accepted and result.campaign is None
    assert result.rejection == "Invalid title; Duplicate stage"
    assert validators.stage_problems.call_count == 2


def test_generator_propagates_budget_failure(
    settings: GenerationSettings,
    validators: Mock,
    player: Mock,
) -> None:
    """Propagate a budget failure without retrying or validating."""
    script = ScriptedClient([("plan", BudgetExceededError("daily cap"))])
    with pytest.raises(BudgetExceededError, match="daily cap"):
        _generate(script, player, settings)
    assert len(script.requests) == 1
    validators.validate_structure.assert_not_called()


def test_plan_with_a_much_too_long_prompt_is_sent_back() -> None:
    """A stage prompt far over the tier's word budget is a plan problem."""
    settings = load_generation_settings()
    generator = CampaignGenerator(Mock(), Mock(), Mock(), settings)
    budget = settings.tiers[Difficulty.BEGINNER].prompt_words
    stage = {
        "stage": 1,
        "input": "lines",
        "goal": "g",
        "prompt": "word " * round(budget * PROMPT_WORDS_SLACK + 1),
        "check_plan": "c",
    }

    problems = generator._stage_plan_problems(Difficulty.BEGINNER, 1, stage)

    assert problems and "words; keep it under" in problems[0]
    stage["prompt"] = "word " * budget
    assert generator._stage_plan_problems(Difficulty.BEGINNER, 1, stage) == []
