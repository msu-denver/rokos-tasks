"""
File: 0010_leaderboard_index.py
Description: Alembic migration indexing runs by status, tier, and score
    for the leaderboard's top-score queries (US9).
Author(s): Richard Hall
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010_leaderboard_index"
down_revision: str | None = "0009_stage_timeout"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "game_runs"
INDEX = "ix_game_runs_status_difficulty_score"


def upgrade() -> None:
    """Index runs so each tier's won runs are found in score order."""
    op.create_index(INDEX, TABLE, ["status", "difficulty", "score"])


def downgrade() -> None:
    """Drop the leaderboard index."""
    op.drop_index(INDEX, table_name=TABLE)
