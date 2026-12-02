"""
File: budget.py
Description: Prices LLM usage and enforces total and daily spend limits.
Author(s): Tyler Black
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.data.repositories.llm_usage_repository import LlmUsageRepository


@dataclass(frozen=True)
class ModelPrice:
    """Prices in USD per million tokens for input, output, and cached input."""

    input_per_million: float
    output_per_million: float
    cached_input_per_million: float | None = None


@dataclass(frozen=True)
class Usage:
    """Call usage with cached input and reasoning output in their totals."""

    model: str
    tokens_in: int
    tokens_out: int
    cached_tokens_in: int = 0


class BudgetExceededError(Exception):
    """Raised when a total or daily budget cap has been reached."""


class UnknownModelPriceError(KeyError):
    """Raised when no price is configured for the model."""


class BudgetLedger:
    """Check spend before live calls and commit the cost of completed calls."""

    def __init__(
        self,
        usage: LlmUsageRepository,
        prices: Mapping[str, ModelPrice],
        total_cap_usd: float,
        daily_cap_usd: float,
        clock: Callable[[], datetime],
    ) -> None:
        """Initialize with the usage store, model prices, caps, and clock."""
        self._usage = usage
        self._prices = prices
        self._total_cap_usd = total_cap_usd
        self._daily_cap_usd = daily_cap_usd
        self._clock = clock

    def _price_for(self, model: str) -> ModelPrice:
        """Look up the price or raise the ledger's domain error."""
        try:
            return self._prices[model]
        except KeyError as error:
            raise UnknownModelPriceError(model) from error

    def _spent_today(self) -> float:
        """Return spend from the current UTC midnight onward."""
        midnight = (
            self._clock()
            .astimezone(UTC)
            .replace(hour=0, minute=0, second=0, microsecond=0)
        )
        return self._usage.spent_since(midnight)

    def cost_of(self, usage: Usage) -> float:
        """Return the estimated USD cost at the configured model price."""
        price = self._price_for(usage.model)
        cached_rate = price.cached_input_per_million
        if cached_rate is None:
            cached_rate = price.input_per_million
        return (
            (usage.tokens_in - usage.cached_tokens_in)
            * price.input_per_million
            + usage.cached_tokens_in * cached_rate
            + usage.tokens_out * price.output_per_million
        ) / 1_000_000

    def ensure_room(self, model: str) -> None:
        """Reject unpriced models or calls at or above either spend cap."""
        self._price_for(model)
        total = self._usage.total_spent()
        if total >= self._total_cap_usd:
            raise BudgetExceededError(
                f"Total cap reached: ${total:g} spent of "
                f"${self._total_cap_usd:g}."
            )
        today = self._spent_today()
        if today >= self._daily_cap_usd:
            raise BudgetExceededError(
                f"Daily cap reached: ${today:g} spent of "
                f"${self._daily_cap_usd:g}."
            )

    def record(self, usage: Usage, purpose: str) -> float:
        """Record and commit one call's usage and return its USD cost."""
        cost = self.cost_of(usage)
        self._usage.record(
            model=usage.model,
            purpose=purpose,
            tokens_in=usage.tokens_in,
            cached_tokens_in=usage.cached_tokens_in,
            tokens_out=usage.tokens_out,
            cost_usd=cost,
        )
        self._usage.commit()
        return cost

    def remaining(self) -> tuple[float, float]:
        """Return nonnegative total and daily USD balances, respectively."""
        return (
            max(0.0, self._total_cap_usd - self._usage.total_spent()),
            max(0.0, self._daily_cap_usd - self._spent_today()),
        )
