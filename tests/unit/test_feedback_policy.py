"""
File: test_feedback_policy.py
Description: Tests difficulty-based filtering of player-visible
    grading feedback for US10.
Author(s): Steph Rivera
"""

from dataclasses import replace

import pytest

from src.business.difficulty import Difficulty
from src.business.feedback_policy import FeedbackPolicy
from src.business.grading_service import Verdict

FAILURE = Verdict(
    passed=False,
    heading="Human hallucination detected",
    kind="rule",
    reason="The board must contain exactly one ball.",
    turn=3,
    inputs=("left", "right", "up"),
    last_screen="..O..",
    traceback="Example traceback",
)

BASE_FIELDS = {"passed", "heading", "kind", "reason"}

DETAIL_FIELDS = {"turn", "inputs", "last_screen", "traceback"}


@pytest.mark.parametrize("tier", ["beginner", "easy", "medium"])
def test_detailed_tiers_receive_all_feedback(tier: str) -> None:
    """US10 AC2: lower tiers receive complete failure details."""
    policy = FeedbackPolicy.for_tier(Difficulty(tier))

    feedback = policy.serialize(FAILURE)

    assert set(feedback) == BASE_FIELDS | DETAIL_FIELDS
    assert feedback["passed"] is False
    assert feedback["heading"] == FAILURE.heading
    assert feedback["reason"] == FAILURE.reason
    assert feedback["turn"] == FAILURE.turn
    assert feedback["inputs"] == list(FAILURE.inputs)
    assert feedback["last_screen"] == FAILURE.last_screen
    assert feedback["traceback"] == FAILURE.traceback


@pytest.mark.parametrize("tier", ["hard", "expert", "impossible"])
@pytest.mark.parametrize(
    "kind",
    [
        "rule",
        "turn_timeout",
        "run_timeout",
        "stage_timeout",
        "output_limit",
        "exited",
    ],
)
def test_restricted_tiers_omit_failure_details(tier: str, kind: str) -> None:
    """US10 AC4: restricted details are absent from the response."""
    policy = FeedbackPolicy.for_tier(Difficulty(tier))
    verdict = replace(FAILURE, kind=kind)

    feedback = policy.serialize(verdict)

    assert set(feedback) == BASE_FIELDS
    assert feedback["passed"] is False
    assert feedback["reason"] == verdict.reason
    assert feedback["kind"] == kind

    for field in DETAIL_FIELDS:
        assert field not in feedback


@pytest.mark.parametrize("tier", ["hard", "expert", "impossible"])
def test_restricted_tiers_receive_crash_traceback(tier: str) -> None:
    """US10 AC2: a crash may expose its traceback, not other details."""
    policy = FeedbackPolicy.for_tier(Difficulty(tier))
    verdict = replace(FAILURE, kind="crashed")

    feedback = policy.serialize(verdict)

    assert set(feedback) == BASE_FIELDS | {"traceback"}
    assert feedback["traceback"] == verdict.traceback
    assert feedback["kind"] == "crashed"

    for field in ("turn", "inputs", "last_screen"):
        assert field not in feedback


@pytest.mark.parametrize("difficulty", list(Difficulty))
def test_pass_respects_tier_policy(difficulty: Difficulty) -> None:
    """Preserve lower-tier output while restricting higher tiers."""
    policy = FeedbackPolicy.for_tier(difficulty)
    verdict = replace(
        FAILURE,
        passed=True,
        heading="Stage cleared.",
        kind=None,
        reason=None,
    )

    feedback = policy.serialize(verdict)

    assert feedback["passed"] is True
    assert feedback["reason"] is None

    if difficulty.value in ("beginner", "easy", "medium"):
        assert set(feedback) == BASE_FIELDS | DETAIL_FIELDS
        assert feedback == verdict.to_dict()
    else:
        assert set(feedback) == BASE_FIELDS


def test_filtering_preserves_original_verdict() -> None:
    """Filtering must not alter the internal grading verdict."""
    policy = FeedbackPolicy.for_tier(Difficulty("hard"))

    policy.serialize(FAILURE)

    assert FAILURE.turn == 3
    assert FAILURE.inputs == ("left", "right", "up")
    assert FAILURE.last_screen == "..O.."
    assert FAILURE.traceback == "Example traceback"
