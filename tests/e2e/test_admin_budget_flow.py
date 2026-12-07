"""
File: test_admin_budget_flow.py
Description: Exercise the administrator's budget change in a browser.
Author(s): Tyler Black
"""

import pytest
from selenium import webdriver
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash

from src.business.auth_service import AuthService
from src.data.repositories.user_repository import UserRepository
from tests.e2e.support import PASSWORD, selector

pytestmark = pytest.mark.e2e


def test_admin_can_change_daily_budget(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Log in as an admin and save a daily cap from the Budget page."""
    monkeypatch.setenv("LLM_BUDGET_CEILING_USD", "50")
    monkeypatch.setenv("LLM_TOTAL_BUDGET_USD", "20")
    monkeypatch.setenv("LLM_DAILY_BUDGET_USD", "5")
    AuthService(UserRepository(db_session)).upsert_admin(
        "BudgetAdmin", generate_password_hash(PASSWORD)
    )
    browser.get(f"{live_server}/login")
    ready = WebDriverWait(browser, 15)
    ready.until(
        expected_conditions.visibility_of_element_located(
            selector("login-username")
        )
    ).send_keys("BudgetAdmin")
    browser.find_element(*selector("login-password")).send_keys(PASSWORD)
    browser.find_element(*selector("login-submit")).click()
    ready.until(
        expected_conditions.element_to_be_clickable(selector("header-budget"))
    ).click()
    daily = ready.until(
        expected_conditions.element_to_be_clickable(
            selector("budget-daily-input")
        )
    )
    assert daily.get_property("value") == "5.00"
    daily.clear()
    daily.send_keys("3.50")
    browser.find_element(*selector("budget-submit")).click()
    ready.until(
        expected_conditions.text_to_be_present_in_element(
            selector("flash-message"), "Budget saved."
        )
    )
    assert (
        browser.find_element(*selector("budget-today")).text == "$0.00 / $3.50"
    )
    assert (
        browser.find_element(*selector("budget-daily-input")).get_property(
            "value"
        )
        == "3.50"
    )
