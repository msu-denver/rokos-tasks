"""
File: 0008_merge_us5_us7.py
Description: Merge the US5 and US7 Alembic migration branches.
Author(s): Steph Rivera
"""

revision = "0008_merge_us5_us7"
down_revision = (
    "0007_stage_input_style",
    "0007_checkpoints_submissions",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Join the two migration branches without changing the schema."""


def downgrade() -> None:
    """Return to the two independent migration branches."""
