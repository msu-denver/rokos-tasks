"""
File: test_timer.py
Description: Selenium coverage for US8: the countdown survives a reload,
    the current stage cell drains, an expired stage costs a life when the
    run is opened, and the editor's code is submitted at 00:00.
Author(s): Cameron Greeson
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from selenium import webdriver
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait
from sqlalchemy.orm import Session

from src.business.difficulty import Difficulty
from src.data.models.game_run import GameRun
from tests.conftest import requires_host_play
from tests.e2e.support import selector, start_run

BEGINNER_LIMIT = timedelta(minutes=Difficulty.BEGINNER.minutes_per_stage)
LIMIT_SECONDS = int(BEGINNER_LIMIT.total_seconds())


def _timer_seconds(browser: webdriver.Chrome) -> int:
    """Wait for the countdown to start, then return its value in seconds."""
    timer = browser.find_element(*selector("game-timer"))
    WebDriverWait(browser, 10).until(lambda _driver: timer.text != "00:00")
    match = re.fullmatch(r"(\d\d):(\d\d)", timer.text)
    assert match, timer.text
    return int(match[1]) * 60 + int(match[2])


def _started_ago(
    browser: webdriver.Chrome, db_session: Session, elapsed: timedelta
) -> None:
    """Move the current stage's start into the past, then reload."""
    run_id = int(browser.current_url.rsplit("/", 1)[1])
    run = db_session.get(GameRun, run_id)
    assert run is not None
    run.stage_started_at = datetime.now(UTC) - elapsed
    db_session.commit()
    browser.refresh()


def _lives(browser: webdriver.Chrome) -> str:
    lives = browser.find_element(*selector("game-lives"))
    return lives.get_attribute("aria-label")


@pytest.mark.e2e
def test_countdown_survives_a_reload(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """AC1: the countdown starts at the tier limit and a reload keeps it."""
    start_run(browser, live_server, db_session, "beginner")
    assert LIMIT_SECONDS - 10 <= _timer_seconds(browser) <= LIMIT_SECONDS

    _started_ago(browser, db_session, timedelta(minutes=1))

    left = _timer_seconds(browser)
    assert LIMIT_SECONDS - 70 <= left <= LIMIT_SECONDS - 60


@pytest.mark.e2e
def test_current_stage_cell_drains(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """Halfway through the stage, the current cell is about half full."""
    start_run(browser, live_server, db_session, "beginner")
    _started_ago(browser, db_session, BEGINNER_LIMIT / 2)
    _timer_seconds(browser)

    heat = browser.execute_script(
        "return document.querySelector('.stage-bar-cell--current')"
        ".style.getPropertyValue('--heat')"
    )
    assert 0.45 < float(heat) <= 0.5


@pytest.mark.e2e
def test_expired_stage_costs_a_life_when_opened(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """AC3: a deadline that passed with the page closed costs one life."""
    start_run(browser, live_server, db_session, "beginner")
    assert _lives(browser) == "4 of 4 lives"

    _started_ago(browser, db_session, BEGINNER_LIMIT * 2)

    assert _lives(browser) == "3 of 4 lives"
    assert LIMIT_SECONDS - 10 <= _timer_seconds(browser) <= LIMIT_SECONDS


@requires_host_play
@pytest.mark.e2e
def test_code_is_submitted_at_zero(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """AC2: at 00:00 the editor's code is submitted and graded."""
    start_run(browser, live_server, db_session, "beginner")
    _started_ago(browser, db_session, BEGINNER_LIMIT - timedelta(seconds=3))

    WebDriverWait(browser, 20).until(
        expected_conditions.visibility_of_element_located(
            selector("game-verdict")
        )
    )
    assert _lives(browser) == "3 of 4 lives"
