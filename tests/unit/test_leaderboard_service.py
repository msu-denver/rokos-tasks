"""
File: test_leaderboard_service.py
Description: Unit tests for the leaderboard's tables: ranking, the tier
    order, and marking the run a player just won (US9).
Author(s): Richard Hall
"""

from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import Mock, call

import pytest

from src.business.difficulty import Difficulty
from src.business.leaderboard_service import (
    LEADERBOARD_SIZE,
    LeaderboardEntry,
    LeaderboardService,
    LeaderboardTable,
)
from src.data.repositories.run_repository import RunRepository, ScoreRow

NOON = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
ROWS = [
    ScoreRow(11, "Ada", 900, "hard", NOON),
    ScoreRow(12, "Grace", 700, "beginner", NOON),
]


@pytest.fixture
def runs() -> Mock:
    """Provide a run repository whose every table holds the same rows."""
    repository = Mock(spec=RunRepository)
    repository.top_scores.return_value = ROWS
    return repository


def test_top_ranks_a_tiers_rows(runs: Mock) -> None:
    """US9 AC2: rows become entries ranked 1..n with their tier and date."""
    entries = LeaderboardService(runs).top(Difficulty.HARD)

    assert entries == [
        LeaderboardEntry(1, 11, "Ada", 900, Difficulty.HARD, NOON),
        LeaderboardEntry(2, 12, "Grace", 700, Difficulty.BEGINNER, NOON),
    ]
    runs.top_scores.assert_called_once_with("hard", LEADERBOARD_SIZE)


def test_top_reports_the_finish_time_in_utc(runs: Mock) -> None:
    """The date shown is the UTC date, whatever zone the database used."""
    denver = timezone(timedelta(hours=-7))
    late_evening = datetime(2026, 11, 30, 20, 0, tzinfo=denver)
    runs.top_scores.return_value = [
        ScoreRow(11, "Ada", 900, "hard", late_evening)
    ]

    (entry,) = LeaderboardService(runs).top()

    assert entry.finished_at.utcoffset() == timedelta(0)
    assert entry.finished_at.date().isoformat() == "2026-12-01"


def test_top_defaults_to_twenty_overall(runs: Mock) -> None:
    """US9 AC2: with no tier, the overall top 20 is requested."""
    LeaderboardService(runs).top()

    runs.top_scores.assert_called_once_with(None, 20)


def test_top_passes_a_custom_limit(runs: Mock) -> None:
    """A caller can ask for a shorter table."""
    LeaderboardService(runs).top(limit=5)

    runs.top_scores.assert_called_once_with(None, 5)


@pytest.mark.parametrize("limit", [0, -1])
def test_top_rejects_a_limit_below_one(runs: Mock, limit: int) -> None:
    """A table of no rows is a caller's mistake, not an empty board."""
    with pytest.raises(ValueError):
        LeaderboardService(runs).top(limit=limit)
    runs.top_scores.assert_not_called()


def test_boards_are_overall_then_each_tier_in_order(runs: Mock) -> None:
    """US9 AC2: one overall table, then one per tier, easiest first."""
    boards = LeaderboardService(runs).boards()

    assert [table.difficulty for table in boards] == [None, *Difficulty]
    assert runs.top_scores.call_args_list == [
        call(None, 20),
        *(call(difficulty.value, 20) for difficulty in Difficulty),
    ]
    entries = (
        LeaderboardEntry(1, 11, "Ada", 900, Difficulty.HARD, NOON),
        LeaderboardEntry(2, 12, "Grace", 700, Difficulty.BEGINNER, NOON),
    )
    assert boards[0] == LeaderboardTable(None, entries)
    assert boards[4] == LeaderboardTable(Difficulty.HARD, entries)


def test_boards_with_no_won_runs_are_empty() -> None:
    """US9: before anyone wins, every table exists and has no entries."""
    runs = Mock(spec=RunRepository)
    runs.top_scores.return_value = []

    boards = LeaderboardService(runs).boards()

    assert len(boards) == 7
    assert all(table.entries == () for table in boards)
