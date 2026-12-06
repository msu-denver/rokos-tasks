"""
File: 0012_admin_and_budget_caps.py
Description: Add administrator accounts and a singleton LLM budget override.
Author(s): Tyler Black
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_admin_and_budget_caps"
down_revision: str | None = "0011_llm_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the admin flag and the budget override table."""
    op.add_column(
        "users",
        sa.Column(
            "is_admin",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.create_table(
        "llm_budget_caps",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("daily_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("total_usd", sa.Numeric(10, 2), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.CheckConstraint("id = 1", name="ck_llm_budget_caps_singleton"),
    )


def downgrade() -> None:
    """Remove the budget override and the admin flag."""
    op.drop_table("llm_budget_caps")
    op.drop_column("users", "is_admin")
