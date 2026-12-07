"""
File: budget.py
Description: Prices LLM usage and enforces total and daily spend limits.
    Each live call first reserves its worst-case cost under a database
    lock, so no call can cross a cap and two processes can't both spend
    the same balance; the reservation is then settled to the real usage,
    released when Azure clearly charged nothing, or kept as the charge
    when the outcome is unknown.
Author(s): Tyler Black
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.data.models.llm_usage import LlmUsageRecord
    from src.data.repositories.llm_usage_repository import LlmUsageRepository

# The ledger stores costs to the micro-dollar (Numeric(12, 6)).
MICRO_DOLLARS_PER_DOLLAR = Decimal(1_000_000)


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
        *,
        caps: Callable[[], tuple[float, float]] | None = None,
    ) -> None:
        """Initialize with the usage store, model prices, caps, and clock.

        ``caps``, when given, returns the current ``(total, daily)`` caps
        and is read before every check, so a cap an admin lowers applies
        to the very next call. Otherwise the fixed caps are used.
        """
        self._usage = usage
        self._prices = prices
        self._caps = caps or (lambda: (total_cap_usd, daily_cap_usd))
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
        """Return the estimated USD cost at the configured model price.

        Rounded up to the micro-dollar the ledger stores, so a stored
        cost is never below the real one and the caps stay exact.
        """
        price = self._price_for(usage.model)
        cached_rate = price.cached_input_per_million
        if cached_rate is None:
            cached_rate = price.input_per_million
        # Exact decimals from the configured rates, then one ceiling.
        micro_dollars = (
            (usage.tokens_in - usage.cached_tokens_in)
            * Decimal(str(price.input_per_million))
            + usage.cached_tokens_in * Decimal(str(cached_rate))
            + usage.tokens_out * Decimal(str(price.output_per_million))
        )
        return float(
            micro_dollars.to_integral_value(rounding=ROUND_CEILING)
            / MICRO_DOLLARS_PER_DOLLAR
        )

    def remaining(self) -> tuple[float, float]:
        """Return nonnegative total and daily USD balances, respectively."""
        total_cap, daily_cap = self._caps()
        return (
            max(0.0, total_cap - self._usage.total_spent()),
            max(0.0, daily_cap - self._spent_today()),
        )

    def reserve(self, usage: Usage, purpose: str) -> LlmUsageRecord:
        """Reserve the worst-case cost of one call before it's sent.

        ``usage`` is the most the call could use: its estimated input and
        its full ``max_output_tokens``. The reservation is committed at
        once, inside the ledger lock, so it counts against both caps for
        every other process until it's settled.

        Args:
            usage: The call's worst-case usage.
            purpose: The job, for example ``"build"``.

        Returns:
            The reservation row, for ``settle`` or ``release``.

        Raises:
            UnknownModelPriceError: If the model has no price.
            BudgetExceededError: If the worst case would cross a cap.
        """
        cost = self.cost_of(usage)
        self._usage.lock_ledger()
        try:
            self._check_room(cost)
        except BudgetExceededError:
            self._usage.rollback()
            raise
        record = self._usage.record(
            model=usage.model,
            purpose=purpose,
            tokens_in=usage.tokens_in,
            cached_tokens_in=usage.cached_tokens_in,
            tokens_out=usage.tokens_out,
            cost_usd=cost,
        )
        self._usage.commit()
        return record

    def settle(self, reservation: LlmUsageRecord, usage: Usage) -> float:
        """Replace a reservation with the call's real usage and cost.

        Returns:
            The real cost in USD.
        """
        cost = self.cost_of(usage)
        self._usage.settle(
            reservation,
            usage.tokens_in,
            usage.cached_tokens_in,
            usage.tokens_out,
            cost,
        )
        self._usage.commit()
        return cost

    def release(self, reservation: LlmUsageRecord) -> None:
        """Cancel a reservation for a call Azure refused (nothing charged)."""
        self._usage.settle(reservation, 0, 0, 0, 0.0)
        self._usage.commit()

    def _check_room(self, cost: float) -> None:
        """Raise unless ``cost`` fits under both caps."""
        total_cap, daily_cap = self._caps()
        total = self._usage.total_spent()
        if total + cost > total_cap:
            raise BudgetExceededError(
                f"Total cap: ${total:.4f} spent, this call could cost "
                f"${cost:.4f}, cap ${total_cap:g}."
            )
        today = self._spent_today()
        if today + cost > daily_cap:
            raise BudgetExceededError(
                f"Daily cap: ${today:.4f} spent today, this call could cost "
                f"${cost:.4f}, cap ${daily_cap:g}."
            )
