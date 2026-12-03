"""
File: leaderboard_service.py
Description: Builds the top-score tables for the leaderboard (US9).
Author(s): Richard Hall
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from src.business.difficulty import Difficulty
from src.data.repositories.run_repository import RunRepository

LEADERBOARD_SIZE = 20


@dataclass(frozen=True)
class LeaderboardEntry:
    """One won run's line in a leaderboard table."""

    rank: int
    run_id: int
    username: str
    score: int
    difficulty: Difficulty
    # In UTC, so the date shown doesn't depend on the database's zone.
    finished_at: datetime


@dataclass(frozen=True)
class LeaderboardTable:
    """The top scores overall or for one tier."""

    # None is the overall table.
    difficulty: Difficulty | None
    entries: tuple[LeaderboardEntry, ...]


class LeaderboardService:
    """Rank won runs for the public leaderboard."""

    def __init__(self, runs: RunRepository) -> None:
        """Store the repository the tables are read from."""
        self._runs = runs

    def top(
        self,
        difficulty: Difficulty | None = None,
        limit: int = LEADERBOARD_SIZE,
    ) -> list[LeaderboardEntry]:
        """Return the highest-scoring won runs, ranked from 1.

        Args:
            difficulty: The tier to rank, or None for every tier.
            limit: The most entries to return.

        Returns:
            The entries in rank order.

        Raises:
            ValueError: If limit is below 1.
        """
        if limit < 1:
            raise ValueError("limit must be at least 1")
        tier = difficulty.value if difficulty is not None else None
        return [
            LeaderboardEntry(
                rank,
                row.run_id,
                row.username,
                row.score,
                Difficulty(row.difficulty),
                row.ended_at.astimezone(UTC),
            )
            for rank, row in enumerate(
                self._runs.top_scores(tier, limit), start=1
            )
        ]

    def boards(self) -> tuple[LeaderboardTable, ...]:
        """Return the overall table, then one per tier in tier order."""
        return tuple(
            LeaderboardTable(difficulty, tuple(self.top(difficulty)))
            for difficulty in (None, *Difficulty)
        )
