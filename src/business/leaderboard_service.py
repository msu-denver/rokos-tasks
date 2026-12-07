"""
File: leaderboard_service.py
Description: Builds the top-score tables for the leaderboard and marks
    the run a player just won (US9).
Author(s): Richard Hall
"""

from dataclasses import dataclass, replace
from datetime import UTC, datetime

from src.business.difficulty import Difficulty
from src.data.models.game_run import GameRun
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
    # True on the run the player just finished.
    mine: bool = False


@dataclass(frozen=True)
class YourScore:
    """The finished run's standing when it missed a table's top entries."""

    rank: int
    score: int


@dataclass(frozen=True)
class LeaderboardTable:
    """The top scores overall or for one tier."""

    # None is the overall table.
    difficulty: Difficulty | None
    entries: tuple[LeaderboardEntry, ...]
    # Set only when the player's run belongs here but isn't listed.
    your_score: YourScore | None = None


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

    def boards(
        self, user_id: int | None = None, run_id: int | None = None
    ) -> tuple[LeaderboardTable, ...]:
        """Return the overall table, then one per tier in tier order.

        With both ids, and only if that run is the player's own and was
        won, the overall table and the run's tier table show it: its row
        is marked, or, where it missed the top entries, ``your_score``
        carries its rank and score. Any other run id is ignored.

        Args:
            user_id: The logged-in player, if any.
            run_id: The run the player just finished, if any.

        Returns:
            Seven tables: overall, then Beginner through Impossible.
        """
        run = self._finished_run(user_id, run_id)
        return tuple(
            self._table(difficulty, run) for difficulty in (None, *Difficulty)
        )

    def _finished_run(
        self, user_id: int | None, run_id: int | None
    ) -> GameRun | None:
        if user_id is None or run_id is None:
            return None
        run = self._runs.get_for_user(run_id, user_id)
        if run is None or run.status != "won" or run.ended_at is None:
            return None
        return run

    def _table(
        self, difficulty: Difficulty | None, run: GameRun | None
    ) -> LeaderboardTable:
        entries = tuple(self.top(difficulty))
        if run is None or difficulty not in (None, Difficulty(run.difficulty)):
            return LeaderboardTable(difficulty, entries)
        if any(entry.run_id == run.id for entry in entries):
            marked = tuple(
                replace(entry, mine=entry.run_id == run.id)
                for entry in entries
            )
            return LeaderboardTable(difficulty, marked)
        tier = difficulty.value if difficulty is not None else None
        standing = YourScore(self._runs.rank_of(run, tier), run.score)
        return LeaderboardTable(difficulty, entries, standing)
