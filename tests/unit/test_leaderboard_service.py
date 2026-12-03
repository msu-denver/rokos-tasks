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
    YourScore,
)
from src.data.models.game_run import GameRun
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


PLAYER_ID = 7


def _own_run(
    run_id: int, status: str = "won", ended_at: datetime | None = NOON
) -> GameRun:
    """Build the Hard run the logged-in player asks to have marked."""
    return GameRun(
        id=run_id,
        user_id=PLAYER_ID,
        difficulty="hard",
        status=status,
        score=640,
        ended_at=ended_at,
    )


def _plain(boards: tuple[LeaderboardTable, ...]) -> bool:
    """Report whether no table marks a row or boxes a score."""
    return all(
        table.your_score is None
        and not any(entry.mine for entry in table.entries)
        for table in boards
    )


def test_own_top_run_is_marked_overall_and_in_its_tier(runs: Mock) -> None:
    """Team decision 12/3: a just-won run in the top 20 is highlighted.

    Its row is marked in the overall table and its own tier's table.
    Another tier's table can't hold the run, so nothing there is marked,
    even though this fake repository returns the same rows everywhere.
    """
    runs.get_for_user.return_value = _own_run(11)

    boards = LeaderboardService(runs).boards(PLAYER_ID, 11)

    runs.get_for_user.assert_called_once_with(11, PLAYER_ID)
    marked = {
        table.difficulty: [e.run_id for e in table.entries if e.mine]
        for table in boards
    }
    assert marked == {
        None: [11],
        Difficulty.BEGINNER: [],
        Difficulty.EASY: [],
        Difficulty.MEDIUM: [],
        Difficulty.HARD: [11],
        Difficulty.EXPERT: [],
        Difficulty.IMPOSSIBLE: [],
    }
    assert all(table.your_score is None for table in boards)
    runs.rank_of.assert_not_called()


def test_own_run_outside_the_top_gets_its_rank_and_score(runs: Mock) -> None:
    """Team decision 12/3: a just-won run past 20th is boxed, not listed.

    The overall and tier tables each carry the run's own rank there and
    its score. No row is marked and no other table gets a box.
    """
    run = _own_run(99)
    runs.get_for_user.return_value = run
    runs.rank_of.side_effect = lambda _run, tier: 34 if tier is None else 21

    boards = LeaderboardService(runs).boards(PLAYER_ID, 99)

    boxes = {table.difficulty: table.your_score for table in boards}
    assert boxes.pop(None) == YourScore(34, 640)
    assert boxes.pop(Difficulty.HARD) == YourScore(21, 640)
    assert set(boxes.values()) == {None}
    assert not any(e.mine for table in boards for e in table.entries)
    assert runs.rank_of.call_args_list == [call(run, None), call(run, "hard")]


def test_own_run_can_be_listed_in_its_tier_but_boxed_overall(
    runs: Mock,
) -> None:
    """A run can make its tier's top 20 while missing the overall one."""
    run = _own_run(99)
    runs.get_for_user.return_value = run
    runs.rank_of.return_value = 25
    tier_rows = [*ROWS, ScoreRow(99, "Me", 640, "hard", NOON)]
    runs.top_scores.side_effect = lambda tier, _limit: (
        tier_rows if tier == "hard" else ROWS
    )

    boards = LeaderboardService(runs).boards(PLAYER_ID, 99)

    overall, hard = boards[0], boards[4]
    assert overall.your_score == YourScore(25, 640)
    assert not any(entry.mine for entry in overall.entries)
    assert hard.your_score is None
    assert [e.run_id for e in hard.entries if e.mine] == [99]
    runs.rank_of.assert_called_once_with(run, None)


@pytest.mark.parametrize(
    ("user_id", "run_id"), [(None, None), (PLAYER_ID, None), (None, 11)]
)
def test_boards_are_plain_without_both_ids(
    runs: Mock, user_id: int | None, run_id: int | None
) -> None:
    """A visitor, or a page opened without a run, gets no highlight."""
    boards = LeaderboardService(runs).boards(user_id, run_id)

    assert _plain(boards)
    runs.get_for_user.assert_not_called()


def test_another_players_run_is_not_marked(runs: Mock) -> None:
    """A run id that isn't the player's own is ignored, not an error."""
    runs.get_for_user.return_value = None

    boards = LeaderboardService(runs).boards(PLAYER_ID, 11)

    assert _plain(boards)
    runs.rank_of.assert_not_called()


@pytest.mark.parametrize("status", ["lost", "abandoned", "in_progress"])
def test_run_that_was_not_won_is_not_marked(runs: Mock, status: str) -> None:
    """Only a won run is on the leaderboard, so only a won run is marked."""
    runs.get_for_user.return_value = _own_run(11, status)

    boards = LeaderboardService(runs).boards(PLAYER_ID, 11)

    assert _plain(boards)
    runs.rank_of.assert_not_called()


def test_undated_won_run_is_not_marked(runs: Mock) -> None:
    """A won run with no finish time is unranked and never passed to rank."""
    runs.get_for_user.return_value = _own_run(11, ended_at=None)

    boards = LeaderboardService(runs).boards(PLAYER_ID, 11)

    assert _plain(boards)
    runs.rank_of.assert_not_called()
