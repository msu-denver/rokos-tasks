"""
File: budget_service.py
Description: Resolve and update LLM budget caps and report recorded spend.
Author(s): Tyler Black
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from src.business.llm.settings import LlmSettings
from src.data.repositories.budget_caps_repository import BudgetCapsRepository
from src.data.repositories.llm_usage_repository import LlmUsageRepository


class BudgetCapError(ValueError):
    """An administrator submitted an invalid spending cap."""


@dataclass(frozen=True)
class BudgetStatus:
    """Recorded spend and currently effective caps, in USD."""

    spent_today_usd: float
    daily_cap_usd: float
    spent_total_usd: float
    total_cap_usd: float
    ceiling_usd: float


class BudgetService:
    """Manage the effective limits on LLM spending."""

    def __init__(
        self,
        caps: BudgetCapsRepository,
        usage: LlmUsageRepository,
        settings: LlmSettings,
        clock: Callable[[], datetime],
    ) -> None:
        """Initialize with repositories, default caps, and a clock."""
        self._caps = caps
        self._usage = usage
        self._settings = settings
        self._clock = clock

    def effective_caps(self) -> tuple[float, float]:
        """Return the total and daily caps bounded by the ceiling."""
        row = self._caps.get()
        if row is None:
            total = self._settings.total_budget_usd
            daily = self._settings.daily_budget_usd
        else:
            total, daily = float(row.total_usd), float(row.daily_usd)
        ceiling = self._settings.ceiling_usd
        return min(total, ceiling), min(daily, ceiling)

    def status(self) -> BudgetStatus:
        """Return the effective caps and spending since UTC midnight."""
        total, daily = self.effective_caps()
        midnight = (
            self._clock()
            .astimezone(UTC)
            .replace(hour=0, minute=0, second=0, microsecond=0)
        )
        return BudgetStatus(
            spent_today_usd=self._usage.spent_since(midnight),
            daily_cap_usd=daily,
            spent_total_usd=self._usage.total_spent(),
            total_cap_usd=total,
            ceiling_usd=self._settings.ceiling_usd,
        )

    def set_caps(
        self,
        total: str | Decimal | int | float,
        daily: str | Decimal | int | float,
        admin_id: int,
    ) -> None:
        """Validate and persist both caps together (total first)."""
        total_usd = self._amount(total)
        daily_usd = self._amount(daily)
        if total_usd > Decimal(str(self._settings.ceiling_usd)):
            raise BudgetCapError("Total cap cannot exceed the ceiling.")
        if daily_usd > total_usd:
            raise BudgetCapError("Daily cap cannot exceed the total cap.")
        cent = Decimal("0.01")
        self._caps.save(
            total_usd.quantize(cent), daily_usd.quantize(cent), admin_id
        )
        self._caps.commit()

    @staticmethod
    def _amount(value: str | Decimal | int | float) -> Decimal:
        """Parse a nonnegative dollar amount with at most two decimals."""
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            raise BudgetCapError("Caps must be finite numbers.") from None
        if not amount.is_finite():
            raise BudgetCapError("Caps must be finite numbers.")
        if amount < 0:
            raise BudgetCapError("Caps cannot be negative.")
        if amount.as_tuple().exponent < -2:
            raise BudgetCapError("Caps can have at most two decimal places.")
        return amount
