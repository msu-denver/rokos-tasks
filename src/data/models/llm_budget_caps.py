"""
File: llm_budget_caps.py
Description: Store the singleton LLM budget override and its last editor.
Author(s): Tyler Black
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from src.data.database import Base


class LlmBudgetCaps(Base):
    """The administrator's daily and total LLM spending caps."""

    __tablename__ = "llm_budget_caps"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_llm_budget_caps_singleton"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    daily_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    total_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
