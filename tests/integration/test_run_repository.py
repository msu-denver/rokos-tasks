"""
File: test_run_repository.py
Description: Tests run locking, replacement, progress persistence, and
    the leaderboard's top-score queries.
Author(s): Tyler Black, Cameron Greeson, Richard Hall
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import Engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.business.campaign_selector import CampaignSelector
from src.business.difficulty import Difficulty
from src.business.game_service import GameService
from src.data.models import Checkpoint, Submission
from src.data.models.campaign import Campaign
from src.data.models.game_run import GameRun
from src.data.models.user import User
from src.data.repositories.campaign_repository import CampaignRepository
from src.data.repositories.run_repository import RunRepository, ScoreRow
from tests.leaderboard_seed import FINISHED, add_player, add_run


def test_concurrent_starts_leave_one_active_run(engine: Engine) -> None:
    """Confirmed starts serialize and leave exactly one active run."""
    test_id = uuid4().hex
    with Session(engine, expire_on_commit=False) as session:
        player = User(username=f"Race{test_id[:12]}", password_hash="unused")
        campaign = Campaign(
            title="Concurrent test pool",
            slug=f"impossible/race-{test_id}",
            difficulty="impossible",
            status="validated",
            content_hash="a" * 64,
        )
        session.add_all([player, campaign])
        session.commit()
        player_id, campaign_id = player.id, campaign.id

    ready = Barrier(2, timeout=5)

    def start() -> int:
        with Session(engine) as session:
            runs = RunRepository(session)
            selector = CampaignSelector(CampaignRepository(session), runs)
            service = GameService(selector, runs, lambda: datetime.now(UTC))
            ready.wait()
            return service.start_run(
                player_id, Difficulty.IMPOSSIBLE, replace_active=True
            ).id

    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            first, second = workers.submit(start), workers.submit(start)
            run_ids = {first.result(timeout=10), second.result(timeout=10)}

        with Session(engine) as session:
            runs = session.scalars(
                select(GameRun).where(GameRun.user_id == player_id)
            ).all()
            assert {run.id for run in runs} == run_ids
            assert sorted(run.status for run in runs) == [
                "abandoned",
                "in_progress",
            ]
    finally:
        with Session(engine) as session:
            session.delete(session.get_one(User, player_id))
            session.flush()
            session.delete(session.get_one(Campaign, campaign_id))
            session.commit()


@pytest.fixture
def run_with_stages(db_session: Session, seeded_beginner: int) -> GameRun:
    """Create a Beginner-tier run and flush it for repository tests."""
    player = User(username="ProgressPlayer", password_hash="unused")
    db_session.add(player)
    db_session.flush()
    now = datetime.now(UTC)
    return RunRepository(db_session).add(
        GameRun(
            user_id=player.id,
            campaign_id=seeded_beginner,
            difficulty="beginner",
            status="in_progress",
            lives=4,
            current_stage=1,
            score=0,
            started_at=now,
            stage_started_at=now,
        )
    )


def test_checkpoint_and_submission_round_trip(
    db_session: Session, run_with_stages: GameRun
) -> None:
    """Read the checkpoint below the run's stage and passes in order."""
    runs = RunRepository(db_session)
    run = run_with_stages
    run_id = run.id
    now = run.started_at
    assert runs.latest_checkpoint(run) is None
    assert runs.passed_submissions(run) == []
    assert runs.stage_count(run) == 2
    second = runs.save_checkpoint(
        Checkpoint(run_id=run.id, stage_number=2, code="two", saved_at=now)
    )
    first = runs.save_checkpoint(
        Checkpoint(run_id=run.id, stage_number=1, code="one", saved_at=now)
    )
    passes = [
        runs.add_submission(
            Submission(
                run_id=run.id,
                stage_number=stage,
                code=code,
                passed=True,
                seconds_remaining=7,
                submitted_at=now,
            )
        )
        for stage, code in [(2, "two"), (1, "one")]
    ]
    runs.add_submission(
        Submission(
            run_id=run.id,
            stage_number=1,
            code="failed",
            passed=False,
            failure_kind="rule",
            failed_rule="Print one",
            failed_turn=4,
            seconds_remaining=12,
            submitted_at=now,
        )
    )
    runs.commit()
    checkpoint_ids = (first.id, second.id)
    pass_ids = [sub.id for sub in reversed(passes)]
    db_session.expunge_all()

    run = db_session.get_one(GameRun, run_id)
    # A checkpoint for the run's own stage isn't one it has reached yet.
    run.current_stage = 2
    latest = runs.latest_checkpoint(run)
    assert (latest.id, latest.stage_number, latest.code, latest.saved_at) == (
        checkpoint_ids[0],
        1,
        "one",
        now,
    )
    run.current_stage = 3
    assert runs.latest_checkpoint(run).id == checkpoint_ids[1]
    history = runs.passed_submissions(run)
    assert [sub.id for sub in history] == pass_ids
    assert [(sub.stage_number, sub.code) for sub in history] == [
        (1, "one"),
        (2, "two"),
    ]
    assert all(sub.submitted_at == now for sub in history)


def test_lock_for_user_checks_ownership(
    db_session: Session, run_with_stages: GameRun
) -> None:
    """Return the run only when locked by its owning player."""
    stranger = User(username="ProgressStranger", password_hash="unused")
    db_session.add(stranger)
    db_session.flush()
    runs = RunRepository(db_session)
    run = run_with_stages
    assert runs.lock_for_user(run.id, stranger.id) is None
    assert runs.lock_for_user(run.id, run.user_id) is run


def test_unknown_failure_kind_rejected(
    db_session: Session, run_with_stages: GameRun
) -> None:
    """Reject a submission outside the database's failure-kind constraint."""
    runs = RunRepository(db_session)
    with pytest.raises(IntegrityError, match="ck_submissions_failure_kind"):
        with db_session.begin_nested():
            runs.add_submission(
                Submission(
                    run_id=run_with_stages.id,
                    stage_number=1,
                    code="failed",
                    passed=False,
                    failure_kind="unknown",
                    seconds_remaining=7,
                    submitted_at=run_with_stages.started_at,
                )
            )


def test_stage_timeout_failure_kind_is_accepted(
    db_session: Session, run_with_stages: GameRun
) -> None:
    """Accept a submission recorded as a stage timeout (US8)."""
    runs = RunRepository(db_session)
    runs.add_submission(
        Submission(
            run_id=run_with_stages.id,
            stage_number=1,
            code="",
            passed=False,
            failure_kind="stage_timeout",
            seconds_remaining=0,
            submitted_at=run_with_stages.started_at,
        )
    )
    db_session.flush()


def test_leaderboard_index_exists(engine: Engine) -> None:
    """Migration 0010 indexes won runs by tier and score (US9)."""
    indexes = {
        index["name"]: index["column_names"]
        for index in inspect(engine).get_indexes("game_runs")
    }
    assert indexes["ix_game_runs_status_difficulty_score"] == [
        "status",
        "difficulty",
        "score",
    ]


def test_top_scores_lists_the_highest_won_runs(
    db_session: Session, seeded_beginner: int
) -> None:
    """US9 AC2: of 25 won runs, the top 20 come back, highest first."""
    for number in range(1, 26):
        player = add_player(db_session, f"Ranked{number}")
        add_run(db_session, player.id, seeded_beginner, score=number * 100)

    rows = RunRepository(db_session).top_scores(None, 20)

    assert [row.score for row in rows] == list(range(2500, 500, -100))
    assert rows[0] == ScoreRow(
        rows[0].run_id, "Ranked25", 2500, "beginner", FINISHED
    )


@pytest.mark.parametrize("status", ["lost", "abandoned", "in_progress"])
def test_top_scores_lists_only_won_runs(
    db_session: Session, seeded_beginner: int, status: str
) -> None:
    """US9 AC2: a run that was not won is never listed, whatever it scored."""
    winner = add_player(db_session, "Winner")
    other = add_player(db_session, "NotAWinner")
    won = add_run(db_session, winner.id, seeded_beginner, score=100)
    add_run(db_session, other.id, seeded_beginner, score=900, status=status)

    rows = RunRepository(db_session).top_scores(None, 20)

    assert [(row.run_id, row.username) for row in rows] == [(won.id, "Winner")]


def test_top_scores_filters_by_tier(
    db_session: Session, seeded_beginner: int
) -> None:
    """US9 AC2: a tier's table holds only that tier's runs."""
    player = add_player(db_session, "TierPlayer")
    add_run(db_session, player.id, seeded_beginner, score=900)
    hard = add_run(
        db_session, player.id, seeded_beginner, score=400, difficulty="hard"
    )
    runs = RunRepository(db_session)

    assert [row.run_id for row in runs.top_scores("hard", 20)] == [hard.id]
    assert [row.difficulty for row in runs.top_scores("hard", 20)] == ["hard"]
    assert runs.top_scores("expert", 20) == []
    assert [row.score for row in runs.top_scores(None, 20)] == [900, 400]


def test_top_scores_breaks_ties_by_earlier_finish_then_id(
    db_session: Session, seeded_beginner: int
) -> None:
    """US9 AC4: equal scores list the earlier finish first, then lower id."""
    player = add_player(db_session, "TiePlayer")
    later = add_run(
        db_session,
        player.id,
        seeded_beginner,
        score=500,
        ended_at=FINISHED + timedelta(hours=1),
    )
    first_at_noon = add_run(db_session, player.id, seeded_beginner, score=500)
    second_at_noon = add_run(db_session, player.id, seeded_beginner, score=500)

    rows = RunRepository(db_session).top_scores(None, 20)

    assert [row.run_id for row in rows] == [
        first_at_noon.id,
        second_at_noon.id,
        later.id,
    ]


def test_one_player_can_fill_the_whole_table(
    db_session: Session, seeded_beginner: int
) -> None:
    """Team decision 12/3: every won run is listed, not a player's best."""
    player = add_player(db_session, "Grinder")
    for number in range(1, 26):
        add_run(db_session, player.id, seeded_beginner, score=number)

    rows = RunRepository(db_session).top_scores(None, 20)

    assert [row.username for row in rows] == ["Grinder"] * 20
    assert [row.score for row in rows] == list(range(25, 5, -1))


def test_rank_of_matches_each_runs_place_in_top_scores(
    db_session: Session, seeded_beginner: int
) -> None:
    """A run's rank is its place in the table, ties included.

    Pins ``rank_of`` to the order ``top_scores`` uses (score, then earlier
    finish, then lower id), overall and inside each tier.
    """
    player = add_player(db_session, "RankPlayer")
    made = []
    for number in range(25):
        made.append(
            add_run(
                db_session,
                player.id,
                seeded_beginner,
                # Five scores, so every run ties with four others.
                score=(number % 5) * 100,
                difficulty="hard" if number % 2 else "beginner",
                # Three finish times, so some ties fall through to the id.
                ended_at=FINISHED + timedelta(minutes=number % 3),
            )
        )
    add_run(db_session, player.id, seeded_beginner, score=999, status="lost")
    runs = RunRepository(db_session)
    by_id = {run.id: run for run in made}

    for tier in (None, "beginner", "hard"):
        rows = runs.top_scores(tier, 25)
        assert len(rows) == (25 if tier is None else 12 + (tier != "hard"))
        for place, row in enumerate(rows, start=1):
            assert runs.rank_of(by_id[row.run_id], tier) == place


def test_won_run_with_no_finish_time_is_not_ranked(
    db_session: Session, seeded_beginner: int
) -> None:
    """A won row with no ``ended_at`` (hand-made data) is left out.

    The app always stamps a win, but the column allows NULL. Such a row
    has no date to show and no place in the tie order, so it is neither
    listed nor counted ahead of another run.
    """
    player = add_player(db_session, "Undated")
    undated = add_run(db_session, player.id, seeded_beginner, score=900)
    undated.ended_at = None
    dated = add_run(db_session, player.id, seeded_beginner, score=100)
    db_session.flush()
    runs = RunRepository(db_session)

    assert [row.run_id for row in runs.top_scores(None, 20)] == [dated.id]
    assert runs.rank_of(dated, None) == 1
    assert runs.rank_of(dated, "beginner") == 1
    with pytest.raises(ValueError, match="ended_at"):
        runs.rank_of(undated, None)
