"""
File: test_llm_usage_repository.py
Description: PostgreSQL integration tests for LLM usage and spend reports.
Author(s): Tyler Black
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from src.data.models import LlmUsageRecord
from src.data.repositories.llm_usage_repository import LlmUsageRepository


def test_record_persists_usage(db_session: Session) -> None:
    """Flush one usage record with all call fields and a UTC timestamp."""
    repo = LlmUsageRepository(db_session)
    before = datetime.now(UTC)
    record = repo.record("gpt-5.4", "plan", 100, 30, 20, 0.000123)
    after = datetime.now(UTC)
    record_id = record.id
    db_session.expunge(record)

    saved = repo.get(record_id)

    assert saved is not None
    assert saved.model == "gpt-5.4"
    assert saved.purpose == "plan"
    assert saved.tokens_in == 100
    assert saved.cached_tokens_in == 30
    assert saved.tokens_out == 20
    assert saved.cost_usd == Decimal("0.000123")
    assert before <= saved.created_at <= after


def test_cached_tokens_default(db_session: Session) -> None:
    """Default cached input to zero if the model field is omitted."""
    repo = LlmUsageRepository(db_session)
    record = repo.add(
        LlmUsageRecord(
            model="gpt-5.4",
            purpose="plan",
            tokens_in=100,
            tokens_out=20,
            cost_usd=Decimal("0.000123"),
        )
    )

    assert record.cached_tokens_in == 0


def test_empty_spend(db_session: Session) -> None:
    """Return zero spend and no summary groups in an empty ledger."""
    repo = LlmUsageRepository(db_session)

    assert repo.total_spent() == 0.0
    assert repo.spent_since(datetime.now(UTC)) == 0.0
    assert repo.summary() == []


def test_spend_since_includes_boundary(db_session: Session) -> None:
    """Sum all costs and include records at the requested cutoff."""
    repo = LlmUsageRepository(db_session)
    start = datetime(2026, 12, 2, tzinfo=UTC)
    before = repo.record("gpt-5.4", "plan", 100, 0, 10, 0.25)
    at = repo.record("gpt-5.4", "plan", 100, 0, 10, 0.50)
    after = repo.record("gpt-5.4", "build", 200, 0, 20, 0.75)
    before.created_at = start - timedelta(microseconds=1)
    at.created_at = start
    after.created_at = start + timedelta(microseconds=1)

    assert repo.total_spent() == 1.50
    assert repo.spent_since(start) == 1.25
    assert repo.spent_since(start + timedelta(seconds=1)) == 0.0


def test_summary_groups_by_model_and_purpose(db_session: Session) -> None:
    """Sum calls, tokens, and costs without counting cached input twice."""
    repo = LlmUsageRepository(db_session)
    repo.record("gpt-5.4", "plan", 100, 30, 10, 0.50)
    repo.record("gpt-5.4", "plan", 200, 40, 20, 0.75)
    repo.record("gpt-5.4", "build", 300, 50, 30, 0.25)
    repo.record("another-model", "plan", 400, 60, 40, 0.125)

    assert sorted(repo.summary()) == [
        ("another-model", "plan", 1, 440, 0.125),
        ("gpt-5.4", "build", 1, 330, 0.25),
        ("gpt-5.4", "plan", 2, 330, 1.25),
    ]


def test_settle_replaces_a_reservation(db_session: Session) -> None:
    """A reservation's estimate is replaced by the real usage and cost."""
    repo = LlmUsageRepository(db_session)
    repo.lock_ledger()
    reservation = repo.record("gpt-5.4", "build", 9000, 0, 32000, 0.5)

    repo.settle(reservation, 1200, 200, 800, 0.015)

    assert (reservation.tokens_in, reservation.cached_tokens_in) == (1200, 200)
    assert reservation.tokens_out == 800
    assert repo.total_spent() == 0.015
