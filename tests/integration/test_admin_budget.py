"""
File: test_admin_budget.py
Description: Verify the migrated budget schema, admin access, and cap saves.
Author(s): Tyler Black
"""

import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash

from src.business.auth_service import AuthService
from src.business.llm.settings import load_llm_settings
from src.business.service_factory import build_budget_ledger
from src.data.models.llm_usage import LlmUsageRecord
from src.data.models.user import User
from src.data.repositories.budget_caps_repository import BudgetCapsRepository
from src.data.repositories.llm_usage_repository import LlmUsageRepository
from src.data.repositories.user_repository import UserRepository

BUDGET_URL = "/admin/budget"
PASSWORD = "budget-tests-only"


@pytest.fixture(autouse=True)
def standard_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give each test predictable default caps and a fixed ceiling."""
    for name, value in (
        ("LLM_TOTAL_BUDGET_USD", "20"),
        ("LLM_DAILY_BUDGET_USD", "5"),
        ("LLM_BUDGET_CEILING_USD", "40"),
    ):
        monkeypatch.setenv(name, value)


def _login(client: FlaskClient, db_session: Session, *, admin: bool) -> int:
    """Create the account, log in through the auth route, and return its ID."""
    auth = AuthService(UserRepository(db_session))
    if admin:
        user = auth.upsert_admin("Operator", generate_password_hash(PASSWORD))
    else:
        user = auth.register("Operator", PASSWORD, PASSWORD)
    user_id = user.id
    response = client.post(
        "/login", data={"username": "Operator", "password": PASSWORD}
    )
    assert response.status_code == 302
    return user_id


def test_migration_and_budget_repository(db_session: Session) -> None:
    """Apply the migration, upsert row one, and null a deleted editor."""
    assert db_session.scalar(
        text("SELECT version_num FROM alembic_version")
    ) == ("0012_admin_and_budget_caps")
    inspector = inspect(db_session.connection())
    columns = {col["name"]: col for col in inspector.get_columns("users")}
    assert columns["is_admin"]["nullable"] is False
    assert columns["is_admin"]["default"] == "false"

    users = UserRepository(db_session)
    operator = users.add(User(username="Operator", password_hash="unused"))
    assert operator.is_admin is False
    editor_id = operator.id
    caps = BudgetCapsRepository(db_session)
    assert caps.get() is None
    caps.save(Decimal("2.50"), Decimal("6.01"), editor_id)
    caps.commit()
    first = caps.get()
    assert first is not None
    assert (first.id, first.daily_usd, first.total_usd) == (
        1,
        Decimal("2.50"),
        Decimal("6.01"),
    )
    assert first.updated_at.utcoffset() == timedelta(0)
    assert first.updated_by == editor_id

    caps.save(Decimal("1.05"), Decimal("4.90"), editor_id)
    caps.commit()
    updated = caps.get()
    assert updated is not None
    assert (updated.id, updated.daily_usd, updated.total_usd) == (
        1,
        Decimal("1.05"),
        Decimal("4.90"),
    )
    db_session.delete(operator)
    caps.commit()
    assert updated.updated_by is None


def test_anonymous_budget_redirects_to_login(
    app: Flask, client: FlaskClient
) -> None:
    """Send anonymous visitors to log in, and refuse a tokenless POST."""
    app.config["WTF_CSRF_ENABLED"] = True
    assert client.post(BUDGET_URL).status_code == 400
    response = client.get(BUDGET_URL)
    assert response.status_code == 302
    target = urlsplit(response.headers["Location"])
    assert target.path == "/login"
    assert parse_qs(target.query)["next"] == [BUDGET_URL]
    assert b"header-budget" not in client.get("/").data


def test_non_admin_budget_is_hidden(
    app: Flask, client: FlaskClient, db_session: Session
) -> None:
    """Hide the header link and the page from a player."""
    _login(client, db_session, admin=False)
    app.config["WTF_CSRF_ENABLED"] = True
    assert b"header-budget" not in client.get("/").data
    assert client.get(BUDGET_URL).status_code == 404
    assert client.post(BUDGET_URL).status_code == 400


def test_admin_budget_get(client: FlaskClient, db_session: Session) -> None:
    """Show spend and effective caps, and prefill both fields."""
    _login(client, db_session, admin=True)
    usage = LlmUsageRepository(db_session)
    midnight = datetime.now(UTC).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    for created_at, amount in (
        (midnight - timedelta(seconds=1), Decimal("2.00")),
        (midnight, Decimal("1.25")),
    ):
        usage.add(
            LlmUsageRecord(
                created_at=created_at,
                model="test",
                purpose="test",
                tokens_in=1,
                tokens_out=1,
                cost_usd=amount,
            )
        )
    usage.commit()

    response = client.get(BUDGET_URL)
    assert response.status_code == 200
    assert b'data-testid="header-budget"' in response.data
    assert b'data-testid="budget-today">$1.25 / $5.00' in response.data
    assert b'data-testid="budget-total">$3.25 / $20.00' in response.data
    assert b'data-testid="budget-ceiling">$40.00' in response.data
    assert b'value="5.00"' in response.data
    assert b'value="20.00"' in response.data


def test_admin_budget_save_and_csrf(
    app: Flask, client: FlaskClient, db_session: Session
) -> None:
    """Require CSRF, then save caps that a running ledger sees at once."""
    admin_id = _login(client, db_session, admin=True)
    app.config["WTF_CSRF_ENABLED"] = True
    settings = load_llm_settings()
    running = build_budget_ledger(settings)
    assert running.remaining() == (20.0, 5.0)

    data = {"daily_usd": "3.25", "total_usd": "14.50"}
    assert client.post(BUDGET_URL, data=data).status_code == 400
    assert BudgetCapsRepository(db_session).get() is None
    page = client.get(BUDGET_URL).get_data(as_text=True)
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', page)
    assert token is not None
    response = client.post(BUDGET_URL, data={**data, "csrf_token": token[1]})
    assert response.status_code == 302
    assert response.headers["Location"] == BUDGET_URL
    page = client.get(BUDGET_URL)
    assert b"Budget saved." in page.data
    assert b'value="3.25"' in page.data
    assert b'value="14.50"' in page.data
    row = BudgetCapsRepository(db_session).get()
    assert row is not None
    assert (row.daily_usd, row.total_usd, row.updated_by) == (
        Decimal("3.25"),
        Decimal("14.50"),
        admin_id,
    )
    assert build_budget_ledger(settings).remaining() == (14.50, 3.25)
    assert running.remaining() == (14.50, 3.25)


def test_admin_budget_invalid(
    client: FlaskClient, db_session: Session
) -> None:
    """Keep the prior readouts and show the validation error on failure."""
    _login(client, db_session, admin=True)
    response = client.post(
        BUDGET_URL, data={"daily_usd": "9.00", "total_usd": "8.00"}
    )
    assert response.status_code == 400
    assert b'data-testid="budget-error"' in response.data
    assert b"Daily cap cannot exceed the total cap." in response.data
    assert b'data-testid="budget-today">$0.00 / $5.00' in response.data
    assert b'value="9.00"' in response.data
    assert BudgetCapsRepository(db_session).get() is None
