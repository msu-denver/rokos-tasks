"""
File: score_calculator.py
Description: Calculates remaining stage time, stage points, survival
    bonus, and total campaign score.
Author(s): Tyler Black, Richard Hall
"""

import math
from datetime import datetime

from src.business.difficulty import Difficulty

SURVIVAL_BONUS_PER_LIFE = 150


class ScoreCalculator:
    """Calculate stage time, stage points, and campaign scores."""

    @staticmethod
    def seconds_remaining(
        limit_seconds: int, started_at: datetime, now: datetime
    ) -> int:
        """Return the remaining whole seconds, clamped to zero."""
        return max(
            0, math.floor(limit_seconds - (now - started_at).total_seconds())
        )

    @staticmethod
    def stage_points(seconds_remaining: int, difficulty: Difficulty) -> int:
        """Return the whole points earned for passing a stage.

        Raises:
            ValueError: If the remaining time is negative.
        """
        if seconds_remaining < 0:
            raise ValueError("seconds_remaining must be nonnegative")
        return math.floor(
            (100 + seconds_remaining * 2) * difficulty.multiplier
        )

    @staticmethod
    def survival_bonus(lives: int) -> int:
        """Return the bonus for the lives left when a campaign is won.

        Raises:
            ValueError: If lives is negative.
        """
        if lives < 0:
            raise ValueError("lives must be nonnegative")
        return lives * SURVIVAL_BONUS_PER_LIFE

    @staticmethod
    def total(stage_points: int, lives: int) -> int:
        """Return the campaign score: stage points plus survival bonus.

        A failed campaign (0 lives left) scores 0.

        Args:
            stage_points: The sum of the points from every cleared stage.
            lives: The lives left when the campaign ended.

        Raises:
            ValueError: If stage_points or lives is negative.
        """
        if stage_points < 0:
            raise ValueError("stage_points must be nonnegative")
        bonus = ScoreCalculator.survival_bonus(lives)
        if lives == 0:
            return 0
        return stage_points + bonus
