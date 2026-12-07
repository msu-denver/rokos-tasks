"""
File: test_budget_ledger.py
Description: Unit tests for LLM pricing, spend caps, and usage recording.
Author(s): Tyler Black
"""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import cast

import pytest

from src.business.llm.budget import (
    BudgetExceededError,
    BudgetLedger,
    ModelPrice,
    UnknownModelPriceError,
    Usage,
)
from src.data.models.llm_usage import LlmUsageRecord
from src.data.repositories.llm_usage_repository import LlmUsageRepository

NOW = datetime(2026, 12, 1, 17, 15, tzinfo=timezone(timedelta(hours=-7)))
MIDNIGHT = datetime(2026, 12, 2, tzinfo=UTC)
MODEL = "gpt-5.4"
ONE_DOLLAR = Usage(MODEL, tokens_in=100_000, tokens_out=100_000)


class FakeUsageRepository:
    """Track pending and committed costs in memory."""

    def __init__(self) -> None:
        """Initialize with no recorded calls."""
        self.committed: list[LlmUsageRecord] = []
        self.pending: list[LlmUsageRecord] = []
        self.locked = False
        self.commits = 0
        self.rollbacks = 0

    def add_spend(self, when: datetime, cost: float) -> None:
        """Seed a previously committed charge."""
        self.committed.append(
            LlmUsageRecord(created_at=when, cost_usd=Decimal(str(cost)))
        )

    def total_spent(self) -> float:
        """Sum committed costs across all days."""
        return sum((float(row.cost_usd) for row in self.committed), 0.0)

    def spent_since(self, start: datetime) -> float:
        """Sum committed costs from the given timestamp onward."""
        return sum(
            (
                float(row.cost_usd)
                for row in self.committed
                if row.created_at >= start
            ),
            0.0,
        )

    def lock_ledger(self) -> None:
        """Hold the reservation lock until commit or rollback."""
        assert not self.locked
        self.locked = True

    def record(
        self,
        model: str,
        purpose: str,
        tokens_in: int,
        cached_tokens_in: int,
        tokens_out: int,
        cost_usd: float,
    ) -> LlmUsageRecord:
        """Stage the recorded usage until commit."""
        assert self.locked
        row = LlmUsageRecord(
            created_at=NOW,
            model=model,
            purpose=purpose,
            tokens_in=tokens_in,
            cached_tokens_in=cached_tokens_in,
            tokens_out=tokens_out,
            cost_usd=Decimal(str(cost_usd)),
        )
        self.pending.append(row)
        return row

    def settle(
        self,
        record: LlmUsageRecord,
        tokens_in: int,
        cached_tokens_in: int,
        tokens_out: int,
        cost_usd: float,
    ) -> LlmUsageRecord:
        """Replace the usage on an existing reservation."""
        assert record in self.committed
        record.tokens_in = tokens_in
        record.cached_tokens_in = cached_tokens_in
        record.tokens_out = tokens_out
        record.cost_usd = Decimal(str(cost_usd))
        return record

    def commit(self) -> None:
        """Make staged costs visible to spend queries."""
        self.committed.extend(self.pending)
        self.pending.clear()
        self.locked = False
        self.commits += 1

    def rollback(self) -> None:
        """Discard uncommitted reservations and release the lock."""
        assert self.locked
        self.pending.clear()
        self.locked = False
        self.rollbacks += 1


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


@pytest.mark.parametrize(
    ("tokens_out", "expected"),
    [(161, 0.000202), (160, 0.0002), (0, 0.0)],
)
def test_cost_rounds_up_to_the_stored_micro_dollar(
    repository: FakeUsageRepository, tokens_out: int, expected: float
) -> None:
    """A stored cost (6 decimals) is never below the real cost."""
    ledger = BudgetLedger(
        cast(LlmUsageRepository, repository),
        {"nano": ModelPrice(0.2, 1.25), "odd": ModelPrice(0.2, 1.0000001)},
        total_cap_usd=10.0,
        daily_cap_usd=3.0,
        clock=lambda: NOW,
    )
    usage = Usage("nano", tokens_in=0, tokens_out=tokens_out)

    assert ledger.cost_of(usage) == expected
    # A rate just above a whole micro-dollar still rounds up.
    assert ledger.cost_of(Usage("odd", tokens_in=0, tokens_out=1)) == 2e-6


def test_unknown_model(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Reject models without prices during pricing and before calls."""
    usage = Usage("unpriced", tokens_in=1, tokens_out=1)
    with pytest.raises(UnknownModelPriceError, match="unpriced"):
        ledger.cost_of(usage)
    with pytest.raises(UnknownModelPriceError, match="unpriced"):
        ledger.reserve(usage, "build")
    assert repository.committed == repository.pending == []
    assert not repository.locked


@pytest.mark.parametrize(
    ("prior", "daily", "message"),
    [
        (9.5, 0.0, r"Total cap: \$9\.5000.*\$1\.0000.*cap \$10"),
        (3.0, 2.5, r"Daily cap: \$2\.5000.*\$1\.0000.*cap \$3"),
    ],
)
def test_reserve_rejects_cost_that_would_cross_cap(
    ledger: BudgetLedger,
    repository: FakeUsageRepository,
    prior: float,
    daily: float,
    message: str,
) -> None:
    """Roll back when a call would overspend a balance that is still open."""
    repository.add_spend(MIDNIGHT - timedelta(microseconds=1), prior)
    repository.add_spend(MIDNIGHT, daily)

    with pytest.raises(BudgetExceededError, match=message):
        ledger.reserve(ONE_DOLLAR, "build")

    assert repository.rollbacks == 1
    assert repository.commits == 0
    assert not repository.locked
    assert repository.pending == []
    assert repository.total_spent() == prior + daily


@pytest.mark.parametrize(
    ("prior", "daily", "remaining"),
    [(9.0, 0.0, (0.0, 2.0)), (3.0, 2.0, (4.0, 0.0))],
)
def test_reserve_allows_exact_cap(
    ledger: BudgetLedger,
    repository: FakeUsageRepository,
    prior: float,
    daily: float,
    remaining: tuple[float, float],
) -> None:
    """Allow exact fits and count daily spend from midnight UTC."""
    repository.add_spend(MIDNIGHT - timedelta(microseconds=1), prior)
    repository.add_spend(MIDNIGHT, daily)

    ledger.reserve(ONE_DOLLAR, "build")

    assert ledger.remaining() == remaining


def test_reserve_commits_usage_and_returns_record(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Commit the estimated cost and token counts and return the saved row."""
    reservation = ledger.reserve(ONE_DOLLAR, "build")

    assert repository.committed == [reservation]
    assert repository.commits == 1
    assert not repository.locked
    assert reservation.model == MODEL
    assert reservation.purpose == "build"
    assert reservation.tokens_in == 100_000
    assert reservation.cached_tokens_in == 0
    assert reservation.tokens_out == 100_000
    assert reservation.cost_usd == Decimal("1.0")


def test_settle_replaces_reserved_usage_and_cost(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Commit the actual usage to the same row and return the new cost."""
    reservation = ledger.reserve(ONE_DOLLAR, "build")
    usage = Usage(
        MODEL, tokens_in=300_000, tokens_out=50_000, cached_tokens_in=100_000
    )

    cost = ledger.settle(reservation, usage)

    assert cost == pytest.approx(0.85)
    assert repository.committed == [reservation]
    assert repository.commits == 2
    assert reservation.tokens_in == 300_000
    assert reservation.cached_tokens_in == 100_000
    assert reservation.tokens_out == 50_000
    assert reservation.cost_usd == Decimal("0.85")


def test_release_zeroes_reserved_usage_and_cost(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Commit a zero charge and restore the balances after refusal."""
    reservation = ledger.reserve(
        Usage(MODEL, 300_000, 50_000, 100_000), "build"
    )

    ledger.release(reservation)

    assert repository.committed == [reservation]
    assert repository.commits == 2
    assert reservation.tokens_in == 0
    assert reservation.cached_tokens_in == 0
    assert reservation.tokens_out == 0
    assert reservation.cost_usd == 0
    assert ledger.remaining() == (10.0, 3.0)


def test_remaining_clamps_each_balance(
    ledger: BudgetLedger, repository: FakeUsageRepository
) -> None:
    """Report separate balances and clamp exhausted balances to zero."""
    repository.add_spend(MIDNIGHT - timedelta(seconds=1), 4.0)
    repository.add_spend(NOW, 2.0)
    assert ledger.remaining() == (4.0, 1.0)

    repository.add_spend(NOW, 2.0)
    assert ledger.remaining() == (2.0, 0.0)

    repository.add_spend(NOW, 3.0)
    assert ledger.remaining() == (0.0, 0.0)


def test_caps_provider_is_read_before_every_check(
    repository: FakeUsageRepository,
) -> None:
    """A cap lowered mid-run stops the very next reservation."""
    caps = [(10.0, 3.0)]
    ledger = BudgetLedger(
        cast(LlmUsageRepository, repository),
        {MODEL: ModelPrice(2.0, 8.0, 0.5)},
        total_cap_usd=99.0,
        daily_cap_usd=99.0,
        clock=lambda: NOW,
        caps=lambda: caps[-1],
    )
    usage = Usage(MODEL, tokens_in=0, tokens_out=125_000)

    assert ledger.remaining() == (10.0, 3.0)
    ledger.reserve(usage, "build")
    caps.append((10.0, 1.0))

    assert ledger.remaining() == (9.0, 0.0)
    with pytest.raises(BudgetExceededError, match="Daily cap"):
        ledger.reserve(usage, "build")
