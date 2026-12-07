"""
File: run_repository.py
Description: Persists runs, queries each player's progress and history,
    and lists the top scores for the leaderboard.
Author(s): Tyler Black, Richard Hall
"""

from datetime import datetime
from typing import NamedTuple

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import load_only

from src.data.models.campaign import Stage
from src.data.models.checkpoint import Checkpoint
from src.data.models.game_run import GameRun
from src.data.models.submission import Submission
from src.data.models.user import User
from src.data.repositories.base_repository import BaseRepository


class ScoreRow(NamedTuple):
    """One leaderboard line as stored."""

    run_id: int
    username: str
    score: int
    difficulty: str
    ended_at: datetime


class RunRepository(BaseRepository[GameRun]):
    """Store game runs and scope run access to their owners."""

    model_cls = GameRun

    def lock_player(self, user_id: int) -> None:
        """Serialize starts for this player until the transaction ends."""
        query = select(User.id).where(User.id == user_id).with_for_update()
        self._session.execute(query).scalar_one()

    def get_for_user(self, run_id: int, user_id: int) -> GameRun | None:
        """Retrieve a run only if it belongs to the given player."""
        query = select(GameRun).where(
            GameRun.id == run_id, GameRun.user_id == user_id
        )
        return self._session.scalars(query).one_or_none()

    def lock_for_user(self, run_id: int, user_id: int) -> GameRun | None:
        """Lock the owned run and refresh any previously loaded state."""
        query = (
            select(GameRun)
            .where(GameRun.id == run_id, GameRun.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self._session.scalars(query).one_or_none()

    def current_stage_for(self, run: GameRun) -> Stage:
        """Load what play shows of the current stage, in one query."""
        query = (
            select(Stage)
            .where(
                Stage.campaign_id == run.campaign_id,
                Stage.number == run.current_stage,
            )
            .options(load_only(Stage.id, Stage.prompt, Stage.input_style))
        )
        return self._session.scalars(query).one()

    def check_script_for(self, run: GameRun) -> str | None:
        """Return the current stage's check script if available."""
        query = select(Stage.check_script).where(
            Stage.campaign_id == run.campaign_id,
            Stage.number == run.current_stage,
        )
        return self._session.scalars(query).one_or_none()

    def stage_count(self, run: GameRun) -> int:
        """Count the stages in the run's campaign."""
        query = (
            select(func.count())
            .select_from(Stage)
            .where(Stage.campaign_id == run.campaign_id)
        )
        return self._session.execute(query).scalar_one()

    def save_checkpoint(self, checkpoint: Checkpoint) -> Checkpoint:
        """Add a passing program to the current transaction."""
        self._session.add(checkpoint)
        return checkpoint

    def add_submission(self, submission: Submission) -> Submission:
        """Add a graded attempt to the current transaction."""
        self._session.add(submission)
        return submission

    def latest_checkpoint(self, run: GameRun) -> Checkpoint | None:
        """Return the checkpoint from the last stage before the run's own.

        Only stages below ``run.current_stage`` count, so a page that read
        the run just before a pass never pairs its stage with that pass.
        """
        query = (
            select(Checkpoint)
            .where(
                Checkpoint.run_id == run.id,
                Checkpoint.stage_number < run.current_stage,
            )
            .order_by(Checkpoint.stage_number.desc())
            .limit(1)
        )
        return self._session.scalars(query).one_or_none()

    def passed_submissions(self, run: GameRun) -> list[Submission]:
        """List the run's passing submissions in stage order."""
        query = (
            select(Submission)
            .where(Submission.run_id == run.id, Submission.passed.is_(True))
            .order_by(Submission.stage_number)
        )
        return list(self._session.scalars(query))

    def active_for(self, user_id: int) -> GameRun | None:
        """Retrieve the player's current in-progress run, if any."""
        query = select(GameRun).where(
            GameRun.user_id == user_id, GameRun.status == "in_progress"
        )
        return self._session.scalars(query).one_or_none()

    def last_started_by_user(self, user_id: int) -> dict[int, datetime]:
        """Map each campaign played by this user to its latest start time."""
        query = (
            select(GameRun.campaign_id, func.max(GameRun.started_at))
            .where(GameRun.user_id == user_id)
            .group_by(GameRun.campaign_id)
        )
        return dict(self._session.execute(query).all())

    def top_scores(self, difficulty: str | None, limit: int) -> list[ScoreRow]:
        """List the highest-scoring won runs, overall or for one tier.

        Ties go to the earlier finish, then the lower run id. A won run
        with no finish time has no place in that order and is left out.

        Args:
            difficulty: A tier value, or None for every tier.
            limit: The most rows to return.

        Returns:
            The rows in leaderboard order.
        """
        query = (
            select(
                GameRun.id,
                User.username,
                GameRun.score,
                GameRun.difficulty,
                GameRun.ended_at,
            )
            .join(User, User.id == GameRun.user_id)
            .where(GameRun.status == "won", GameRun.ended_at.is_not(None))
            .order_by(
                GameRun.score.desc(), GameRun.ended_at.asc(), GameRun.id.asc()
            )
            .limit(limit)
        )
        if difficulty is not None:
            query = query.where(GameRun.difficulty == difficulty)
        return [ScoreRow(*row) for row in self._session.execute(query)]

    def rank_of(self, run: GameRun, difficulty: str | None) -> int:
        """Return the won run's 1-based place, overall or within one tier.

        Counts the won runs that sort ahead of it under the same order as
        ``top_scores`` (higher score, or equal score and earlier finish,
        or equal both and lower id), plus one.

        Args:
            run: A won run.
            difficulty: A tier value, or None for every tier.

        Returns:
            The run's rank among the won runs counted.

        Raises:
            ValueError: If ``run.ended_at`` is None.
        """
        if run.ended_at is None:
            raise ValueError("run must have an ended_at timestamp")
        same_score = GameRun.score == run.score
        ahead = or_(
            GameRun.score > run.score,
            and_(same_score, GameRun.ended_at < run.ended_at),
            and_(
                same_score,
                GameRun.ended_at == run.ended_at,
                GameRun.id < run.id,
            ),
        )
        query = (
            select(func.count())
            .select_from(GameRun)
            .where(
                GameRun.status == "won", GameRun.ended_at.is_not(None), ahead
            )
        )
        if difficulty is not None:
            query = query.where(GameRun.difficulty == difficulty)
        return self._session.execute(query).scalar_one() + 1
