"""
File: 0009_stage_timeout.py
Description: Alembic migration allowing stage_timeout submissions (US8).
Author(s): Cameron Greeson
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009_stage_timeout"
down_revision: str | None = "0008_merge_us5_us7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "submissions"
CONSTRAINT = "ck_submissions_failure_kind"

OLD_KINDS = (
    "failure_kind IN ('rule','crashed','exited','turn_timeout',"
    "'run_timeout','output_limit')"
)
NEW_KINDS = (
    "failure_kind IN ('rule','crashed','exited','turn_timeout',"
    "'run_timeout','output_limit','stage_timeout')"
)


def upgrade() -> None:
    """Allow a submission to record that the stage's time ran out."""
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, NEW_KINDS)


def downgrade() -> None:
    """Remove stage_timeout rows, then restore the original rule."""
    op.execute("DELETE FROM submissions WHERE failure_kind = 'stage_timeout'")
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, OLD_KINDS)
