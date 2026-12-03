"""
File: test_leaderboard.py
Description: Selenium tests for the leaderboard (US9): reaching it logged
    out, reading a ranked run, the empty state, and the run a player just
    won.
Author(s): Richard Hall
"""

from datetime import UTC, datetime

import pytest
from selenium import webdriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait
from sqlalchemy.orm import Session

from src.business.auth_service import AuthService
from src.data.repositories.user_repository import UserRepository
from tests.e2e.support import PASSWORD, selector
from tests.leaderboard_seed import add_player, add_run


def _follow(browser: webdriver.Chrome, link_test_id: str) -> None:
    """Click a link on the current page once it can be clicked."""
    WebDriverWait(browser, 10).until(
        expected_conditions.element_to_be_clickable(selector(link_test_id))
    ).click()


def _overall(browser: webdriver.Chrome) -> WebElement:
    """Wait for the leaderboard and return its Overall section."""
    return WebDriverWait(browser, 10).until(
        expected_conditions.visibility_of_element_located(
            selector("leaderboard-overall")
        )
    )


def _cells(row: WebElement) -> dict[str, str]:
    """Return a row's text by column, as written (badges show uppercase)."""
    return {
        name: row.find_element(*selector(f"leaderboard-{name}"))
        .get_attribute("textContent")
        .strip()
        for name in ("rank", "username", "score", "difficulty", "date")
    }


@pytest.mark.e2e
def test_logged_out_visitor_reads_the_leaderboard(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US9 AC2, AC3: logged out, the home link opens the ranked tables.

    Each row shows the username, score, tier, and date, overall and in
    the run's own tier.
    """
    ada = add_player(db_session, "Ada")
    grace = add_player(db_session, "Grace")
    finished = datetime(2026, 11, 30, 18, 30, tzinfo=UTC)
    add_run(
        db_session,
        ada.id,
        seeded_beginner,
        score=1756,
        difficulty="hard",
        ended_at=finished,
    )
    add_run(db_session, grace.id, seeded_beginner, score=1022)
    db_session.commit()

    browser.get(live_server)
    _follow(browser, "home-leaderboard-link")
    overall = _overall(browser)

    rows = overall.find_elements(*selector("leaderboard-row"))
    assert [_cells(row) for row in rows] == [
        {
            "rank": "1",
            "username": "Ada",
            "score": "1756",
            "difficulty": "Hard",
            "date": "2026-11-30",
        },
        {
            "rank": "2",
            "username": "Grace",
            "score": "1022",
            "difficulty": "Beginner",
            "date": "2026-12-01",
        },
    ]
    hard = browser.find_element(*selector("leaderboard-tier-hard"))
    hard_rows = hard.find_elements(*selector("leaderboard-row"))
    assert [_cells(row)["username"] for row in hard_rows] == ["Ada"]
    beginner = browser.find_element(*selector("leaderboard-tier-beginner"))
    beginner_rows = beginner.find_elements(*selector("leaderboard-row"))
    assert [_cells(row)["username"] for row in beginner_rows] == ["Grace"]
    easy = browser.find_element(*selector("leaderboard-tier-easy"))
    assert easy.find_element(*selector("leaderboard-empty")).is_displayed()


@pytest.mark.e2e
def test_leaderboard_is_empty_before_anyone_wins(
    browser: webdriver.Chrome, live_server: str
) -> None:
    """US9: with no won runs, the tables show the empty state instead."""
    browser.get(live_server)
    _follow(browser, "home-leaderboard-link")
    overall = _overall(browser)

    assert overall.find_element(*selector("leaderboard-empty")).is_displayed()
    assert overall.find_elements(*selector("leaderboard-row")) == []


@pytest.mark.e2e
def test_start_screen_links_to_the_leaderboard(
    browser: webdriver.Chrome, live_server: str, db_session: Session
) -> None:
    """US9: a logged-in player reaches the leaderboard from Start a run."""
    # Not a common name: with "Starter" and this password, headless Chrome
    # stopped delivering clicks after login (it looks like its
    # leaked-password warning), on every page and element.
    AuthService(UserRepository(db_session)).register(
        "BoardVisitor", PASSWORD, PASSWORD
    )
    browser.get(f"{live_server}/login")
    ready = WebDriverWait(browser, 10)
    ready.until(
        expected_conditions.visibility_of_element_located(
            selector("login-username")
        )
    ).send_keys("BoardVisitor")
    browser.find_element(*selector("login-password")).send_keys(PASSWORD)
    browser.find_element(*selector("login-submit")).click()

    _follow(browser, "home-start-link")
    _follow(browser, "start-leaderboard-link")

    _overall(browser)
    title = browser.find_element(*selector("leaderboard-title"))
    assert title.text == "Leaderboard"
