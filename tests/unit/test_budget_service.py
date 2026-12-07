"""
File: test_budget_service.py
Description: Verify budget resolution, accounting readouts, and validation.
Author(s): Tyler Black
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

import pytest

from src.business.budget_service import (
    BudgetCapError,
    BudgetService,
    BudgetStatus,
)
from src.business.llm.settings import load_llm_settings
from src.data.models.llm_budget_caps import LlmBudgetCaps
from src.data.repositories.budget_caps_repository import BudgetCapsRepository
from src.data.repositories.llm_usage_repository import LlmUsageRepository


@pytest.fixture
def service() -> tuple[BudgetService, Mock, Mock]:
    """Use deterministic settings, repositories, and a non-UTC clock."""
    caps = Mock(spec=BudgetCapsRepository)
    caps.get.return_value = None
    usage = Mock(spec=LlmUsageRepository)
    settings = replace(
        load_llm_settings(),
        total_budget_usd=25.0,
        daily_budget_usd=4.0,
        ceiling_usd=20.0,
    )
    return (
        BudgetService(
            caps,
            usage,
            settings,
            lambda: datetime(
                2026, 12, 5, 23, 30, tzinfo=timezone(timedelta(hours=-7))
            ),
        ),
        caps,
        usage,
    )


def test_effective_caps(service: tuple[BudgetService, Mock, Mock]) -> None:
    """Fall back to settings, then clamp each saved amount to the ceiling."""
    budget, caps, _ = service
    assert budget.effective_caps() == (20.0, 4.0)
    caps.get.return_value = LlmBudgetCaps(
        total_usd=Decimal("19.42"), daily_usd=Decimal("3.21")
    )
    assert budget.effective_caps() == (19.42, 3.21)
    caps.get.return_value = LlmBudgetCaps(
        total_usd=Decimal("50"), daily_usd=Decimal("40")
    )
    assert budget.effective_caps() == (20.0, 20.0)


def test_status(service: tuple[BudgetService, Mock, Mock]) -> None:
    """Return both spending totals, using midnight UTC for daily usage."""
    budget, _, usage = service
    usage.spent_since.return_value = 1.25
    usage.total_spent.return_value = 2.5
    assert budget.status() == BudgetStatus(1.25, 4.0, 2.5, 20.0, 20.0)
    usage.spent_since.assert_called_once_with(
        datetime(2026, 12, 6, tzinfo=UTC)
    )


@pytest.mark.parametrize(
    ("daily", "total", "message"),
    [
        ("", "10", "finite numbers"),
        ("1", "bad", "finite numbers"),
        ("NaN", "10", "finite numbers"),
        ("1", "Infinity", "finite numbers"),
        ("-0.01", "10", "cannot be negative"),
        ("1", "-1", "cannot be negative"),
        ("1.001", "10", "two decimal places"),
        ("1", "10.000", "two decimal places"),
        ("1", "20.01", "cannot exceed the ceiling"),
        ("20.01", "20", "cannot exceed the total"),
    ],
)
def test_invalid_caps(
    service: tuple[BudgetService, Mock, Mock],
    daily: str,
    total: str,
    message: str,
) -> None:
    """Reject invalid input without saving or committing."""
    budget, caps, _ = service
    with pytest.raises(BudgetCapError, match=message):
        budget.set_caps(total=total, daily=daily, admin_id=7)
    caps.save.assert_not_called()
    caps.commit.assert_not_called()


@pytest.mark.parametrize(("daily", "total"), [(0, 0), (20, 20), (1.25, 20)])
def test_valid_caps(
    service: tuple[BudgetService, Mock, Mock], daily: int | float, total: int
) -> None:
    """Save exact cents and the admin ID, including amounts at the ceiling."""
    budget, caps, _ = service
    budget.set_caps(total=total, daily=daily, admin_id=7)
    caps.save.assert_called_once_with(
        Decimal(str(total)), Decimal(str(daily)), 7
    )
    caps.commit.assert_called_once_with()
