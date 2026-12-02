"""
File: llm_usage_repository.py
Description: Persists LLM usage records and reports aggregate spend.
Author(s): Tyler Black
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select

from src.data.models.llm_usage import LlmUsageRecord
from src.data.repositories.base_repository import BaseRepository


class LlmUsageRepository(BaseRepository[LlmUsageRecord]):
    """Store and aggregate LLM usage records."""

    model_cls = LlmUsageRecord

    def record(
        self,
        model: str,
        purpose: str,
        tokens_in: int,
        cached_tokens_in: int,
        tokens_out: int,
        cost_usd: float,
    ) -> LlmUsageRecord:
        """Add and flush one call's usage, including its estimated USD cost."""
        return self.add(
            LlmUsageRecord(
                model=model,
                purpose=purpose,
                tokens_in=tokens_in,
                cached_tokens_in=cached_tokens_in,
                tokens_out=tokens_out,
                cost_usd=Decimal(str(cost_usd)),
            )
        )

    def total_spent(self) -> float:
        """Return the total recorded USD cost, or zero when empty."""
        stmt = select(func.coalesce(func.sum(LlmUsageRecord.cost_usd), 0))
        return float(self._session.execute(stmt).scalar_one())

    def spent_since(self, start: datetime) -> float:
        """Return the recorded USD cost at or after the given timestamp."""
        stmt = select(
            func.coalesce(func.sum(LlmUsageRecord.cost_usd), 0)
        ).where(LlmUsageRecord.created_at >= start)
        return float(self._session.execute(stmt).scalar_one())

    def summary(self) -> list[tuple[str, str, int, int, float]]:
        """Return (model, purpose, call count, input + output tokens, USD)."""
        stmt = (
            select(
                LlmUsageRecord.model,
                LlmUsageRecord.purpose,
                func.count(),
                func.sum(LlmUsageRecord.tokens_in)
                + func.sum(LlmUsageRecord.tokens_out),
                func.sum(LlmUsageRecord.cost_usd),
            )
            .group_by(LlmUsageRecord.model, LlmUsageRecord.purpose)
            .order_by(LlmUsageRecord.model, LlmUsageRecord.purpose)
        )
        return [
            (model, purpose, calls, tokens, float(cost))
            for model, purpose, calls, tokens, cost in self._session.execute(
                stmt
            )
        ]
