"""
File: leaderboard_seed.py
Description: Test helpers that insert players and finished runs directly,
    so leaderboard tests don't have to play campaigns (US9).
Author(s): Richard Hall
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from src.data.models.game_run import GameRun
from src.data.models.user import User

FINISHED = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def add_player(session: Session, username: str) -> User:
    """Insert a player who never logs in and return it with its id."""
    player = User(username=username, password_hash="unused")
    session.add(player)
    session.flush()
    return player


def add_run(
    session: Session,
    user_id: int,
    campaign_id: int,
    *,
    score: int,
    difficulty: str = "beginner",
    status: str = "won",
    ended_at: datetime = FINISHED,
) -> GameRun:
    """Insert a run in the given state and return it with its id.

    Args:
        session: The test session.
        user_id: The player who owns the run.
        campaign_id: Any stored campaign; the leaderboard never reads it.
        score: The run's saved score.
        difficulty: The run's tier value.
        status: ``won``, ``lost``, ``abandoned``, or ``in_progress``.
        ended_at: When the run finished. Ignored for ``in_progress``.

    Returns:
        The flushed run.
    """
    started = ended_at - timedelta(minutes=5)
    run = GameRun(
        user_id=user_id,
        campaign_id=campaign_id,
        difficulty=difficulty,
        status=status,
        lives=0 if status == "lost" else 1,
        current_stage=1,
        score=score,
        started_at=started,
        stage_started_at=started,
        ended_at=None if status == "in_progress" else ended_at,
    )
    session.add(run)
    session.flush()
    return run
