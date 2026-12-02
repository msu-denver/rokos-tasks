"""
File: test_budget_ledger.py
Description: Unit tests for LLM pricing, spend caps, and usage recording.
Author(s): Tyler Black
"""

from datetime import UTC, datetime, timedelta, timezone
from typing import cast

import pytest

from src.business.llm.budget import (
    BudgetExceededError,
    BudgetLedger,
    ModelPrice,
    UnknownModelPriceError,
    Usage,
)
from src.data.repositories.llm_usage_repository import LlmUsageRepository

NOW = datetime(2026, 12, 1, 17, 15, tzinfo=timezone(timedelta(hours=-7)))
MIDNIGHT = datetime(2026, 12, 2, tzinfo=UTC)
MODEL = "gpt-5.4"


class FakeUsageRepository:
    """Track pending and committed costs in memory."""

    def __init__(self) -> None:
        """Initialize with no recorded calls."""
        self.committed: list[tuple[datetime, float]] = []
        self.pending: list[tuple[datetime, float]] = []
        self.recorded: list[tuple[str, str, int, int, int, float]] = []

    def total_spent(self) -> float:
        """Sum committed costs across all days."""
        return sum((cost for _, cost in self.committed), 0.0)

    def spent_since(self, start: datetime) -> float:
        """Sum committed costs from the given timestamp onward."""
        return sum(
            (cost for when, cost in self.committed if when >= start), 0.0
        )

    def record(
        self,
        model: str,
        purpose: str,
        tokens_in: int,
        cached_tokens_in: int,
        tokens_out: int,
        cost_usd: float,
    ) -> None:
        """Stage the recorded usage until commit."""
        self.recorded.append(
            (model, purpose, tokens_in, cached_tokens_in, tokens_out, cost_usd)
        )
        self.pending.append((NOW, cost_usd))

    def commit(self) -> None:
        """Make staged costs visible to spend queries."""
        self.committed.extend(self.pending)
        self.pending.clear()


@pytest.fixture
def repository() -> FakeUsageRepository:
    """Supply an empty usage store."""
    return FakeUsageRepository()


@pytest.fixture
def ledger(repository: FakeUsageRepository) -> BudgetLedger:
    """Supply a ledger with a fixed clock and a daily and total cap."""
    return BudgetLedger(
        cast(LlmUsageRepository, repository),
        {
            MODEL: ModelPrice(2.0, 8.0, 0.5),
            "standard": ModelPrice(2.0, 8.0),
            "free-cache": ModelPrice(2.0, 8.0, 0.0),
        },
        total_cap_usd=10.0,
        daily_cap_usd=3.0,
        clock=lambda: NOW,
    )


@pytest.mark.parametrize(
    ("model", "expected"),
    [(MODEL, 0.85), ("standard", 1.0), ("free-cache", 0.8)],
)
def test_cost_of(ledger: BudgetLedger, model: str, expected: float) -> None:
    """Charge cached input at its configured rate or the normal input rate."""
    usage = Usage(
        model, tokens_in=300_000, tokens_out=50_000, cached_tokens_in=100_000
    )

    assert ledger.cost_of(usage) == pytest.approx(expected)


def test_unknown_model(ledger: BudgetLedger) -> None:
    """Reject models without prices during pricing and before calls."""
    with pytest.raises(UnknownModelPriceError, match="unpriced"):
        ledger.cost_of(Usage("unpriced", tokens_in=1, tokens_out=1))
    with pytest.raises(UnknownModelPriceError, match="unpriced"):
        ledger.ensure_room("unpriced")


def test_ensure_room_at_total_cap(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Refuse new calls when past spend reaches the total cap."""
    repository.committed.append((MIDNIGHT - timedelta(seconds=1), 10.0))

    with pytest.raises(BudgetExceededError, match=r"Total.*\$10.*\$10"):
        ledger.ensure_room(MODEL)


def test_ensure_room_at_daily_cap(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Include midnight UTC and later spend in the daily cap."""
    repository.committed.extend(
        [
            (MIDNIGHT - timedelta(microseconds=1), 3.0),
            (MIDNIGHT, 1.0),
        ]
    )
    ledger.ensure_room(MODEL)

    repository.committed.append((NOW, 2.0))

    with pytest.raises(BudgetExceededError, match=r"Daily.*\$3.*\$3"):
        ledger.ensure_room(MODEL)


def test_record_commits_usage_and_returns_cost(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Commit the call with all token counts and return its calculated cost."""
    usage = Usage(
        MODEL, tokens_in=300_000, tokens_out=50_000, cached_tokens_in=100_000
    )

    cost = ledger.record(usage, "build")

    assert cost == pytest.approx(0.85)
    assert repository.recorded == [
        (MODEL, "build", 300_000, 100_000, 50_000, cost)
    ]
    assert repository.committed == [(NOW, cost)]


def test_remaining_clamps_each_balance(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Report separate balances and clamp exhausted balances to zero."""
    repository.committed.extend(
        [(MIDNIGHT - timedelta(seconds=1), 4.0), (NOW, 2.0)]
    )
    assert ledger.remaining() == (4.0, 1.0)

    repository.committed.append((NOW, 2.0))
    assert ledger.remaining() == (2.0, 0.0)

    repository.committed.append((NOW, 3.0))
    assert ledger.remaining() == (0.0, 0.0)
