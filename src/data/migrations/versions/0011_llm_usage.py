"""
File: 0011_llm_usage.py
Description: Alembic migration creating the LLM usage ledger (US11).
Author(s): Tyler Black
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_llm_usage"
down_revision: str | None = "0010_leaderboard_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "llm_usage_records"
CREATED_AT_INDEX = "ix_llm_usage_records_created_at"


def upgrade() -> None:
    """Create the usage ledger and its timestamp index."""
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("purpose", sa.String(64), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column(
            "cached_tokens_in",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=False),
    )
    op.create_index(CREATED_AT_INDEX, TABLE, ["created_at"])


def downgrade() -> None:
    """Drop the usage ledger and its timestamp index."""
    op.drop_index(CREATED_AT_INDEX, table_name=TABLE)
    op.drop_table(TABLE)
