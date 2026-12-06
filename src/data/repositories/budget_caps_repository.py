"""
File: budget_caps_repository.py
Description: Retrieve and upsert the singleton LLM budget override.
Author(s): Tyler Black
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from src.data.models.llm_budget_caps import LlmBudgetCaps
from src.data.repositories.base_repository import BaseRepository

BUDGET_CAPS_ID = 1


class BudgetCapsRepository(BaseRepository[LlmBudgetCaps]):
    """Persist the budget caps shared by the web app and refill job."""

    model_cls = LlmBudgetCaps

    def get(self, ident: int = BUDGET_CAPS_ID) -> LlmBudgetCaps | None:
        """Read the current caps, refreshing any previously loaded row."""
        stmt = (
            select(LlmBudgetCaps)
            .where(LlmBudgetCaps.id == ident)
            .execution_options(populate_existing=True)
        )
        return self._session.scalars(stmt).one_or_none()

    def save(
        self, daily_usd: Decimal, total_usd: Decimal, updated_by: int
    ) -> None:
        """Atomically insert or replace the singleton budget override."""
        values = {
            "daily_usd": daily_usd,
            "total_usd": total_usd,
            "updated_at": datetime.now(UTC),
            "updated_by": updated_by,
        }
        stmt = insert(LlmBudgetCaps).values(id=BUDGET_CAPS_ID, **values)
        self._session.execute(
            stmt.on_conflict_do_update(
                index_elements=[LlmBudgetCaps.id], set_=values
            )
        )
