"""
File: test_score_calculator.py
Description: Black-box tests for stage timing, stage points, the survival
    bonus, and the total campaign score.
Author(s): Tyler Black, Richard Hall
"""

from datetime import UTC, datetime, timedelta

import pytest

from src.business.difficulty import Difficulty
from src.business.score_calculator import ScoreCalculator


@pytest.mark.blackbox
@pytest.mark.parametrize(
    ("seconds", "difficulty", "expected"),
    [
        (0, Difficulty.BEGINNER, 100),
        (240, Difficulty.BEGINNER, 580),
        (7, Difficulty.EASY, 142),
        (10, Difficulty.MEDIUM, 180),
        (10, Difficulty.HARD, 240),
        (10, Difficulty.EXPERT, 300),
        (10, Difficulty.IMPOSSIBLE, 360),
    ],
)
def test_stage_points(
    seconds: int, difficulty: Difficulty, expected: int
) -> None:
    """Verify the points for passing a stage on each tier.

    Purpose: check the stage points rule in game-design 3.3.
    Functionality tested: stage points with no time left, with the full
    Beginner time left, and with each tier's multiplier, including one
    that gives fractional points.
    Expected outcome: (100 + seconds left * 2) times the multiplier,
    rounded down to whole points.
    """
    assert ScoreCalculator.stage_points(seconds, difficulty) == expected


@pytest.mark.blackbox
def test_negative_remaining_time_is_rejected() -> None:
    """Verify stage points reject an impossible amount of time left.

    Purpose: check that a stage can't be scored with negative time.
    Functionality tested: stage points with -1 seconds remaining.
    Expected outcome: a ValueError is raised.
    """
    with pytest.raises(ValueError):
        ScoreCalculator.stage_points(-1, Difficulty.BEGINNER)


@pytest.mark.blackbox
@pytest.mark.parametrize(
    ("elapsed", "expected"), [(0, 240), (80.5, 159), (240, 0), (241, 0)]
)
def test_seconds_remaining(elapsed: float, expected: int) -> None:
    """Verify the seconds left on a stage's countdown.

    Purpose: check the time that feeds the stage points rule in
    game-design 3.3.
    Functionality tested: the countdown at the start, part-way through,
    exactly at the limit, and after the limit.
    Expected outcome: whole seconds rounded down, never below zero.
    """
    started = datetime(2026, 11, 18, tzinfo=UTC)
    now = started + timedelta(seconds=elapsed)
    assert ScoreCalculator.seconds_remaining(240, started, now) == expected


@pytest.mark.blackbox
@pytest.mark.parametrize(("lives", "expected"), [(0, 0), (1, 150), (4, 600)])
def test_survival_bonus(lives: int, expected: int) -> None:
    """Verify the bonus for the lives left when a campaign is won.

    Purpose: check the survival bonus rule in game-design 3.3.
    Functionality tested: the bonus at no lives, one life, and the
    largest starting count of four lives.
    Expected outcome: each remaining life is worth 150 points.
    """
    assert ScoreCalculator.survival_bonus(lives) == expected


@pytest.mark.blackbox
def test_negative_lives_have_no_survival_bonus() -> None:
    """Verify the survival bonus rejects a negative life count.

    Purpose: check that an impossible life count is not scored.
    Functionality tested: the survival bonus with -1 lives.
    Expected outcome: a ValueError is raised.
    """
    with pytest.raises(ValueError):
        ScoreCalculator.survival_bonus(-1)


@pytest.mark.blackbox
@pytest.mark.parametrize(
    ("stage_points", "lives", "expected"),
    [(722, 2, 1022), (0, 1, 150), (100, 4, 700)],
)
def test_total_for_a_won_campaign(
    stage_points: int, lives: int, expected: int
) -> None:
    """Verify a won campaign's total score.

    Purpose: check the total campaign score rule in game-design 3.3.
    Functionality tested: the total for cleared stage points (580 + 142
    in the first case) with two lives, one life, and four lives left.
    Expected outcome: the stage points plus 150 for each remaining life.
    """
    assert ScoreCalculator.total(stage_points, lives) == expected


@pytest.mark.blackbox
@pytest.mark.parametrize("stage_points", [0, 580, 722])
def test_failed_campaign_scores_zero(stage_points: int) -> None:
    """Verify a failed campaign awards no leaderboard points.

    Purpose: check the failed campaign rule in game-design 3.3.
    Functionality tested: the total with 0 lives remaining, with and
    without cleared stage points.
    Expected outcome: the total is 0 whatever the stage points were.
    """
    assert ScoreCalculator.total(stage_points, 0) == 0


@pytest.mark.blackbox
@pytest.mark.parametrize(
    ("stage_points", "lives"), [(-1, 1), (-1, 0), (100, -1)]
)
def test_total_rejects_negative_inputs(stage_points: int, lives: int) -> None:
    """Verify the total rejects impossible stage points or lives.

    Purpose: check that an invalid campaign result is not scored.
    Functionality tested: the total with negative stage points (with and
    without lives left), and with a negative life count.
    Expected outcome: a ValueError is raised in all cases.
    """
    with pytest.raises(ValueError):
        ScoreCalculator.total(stage_points, lives)
