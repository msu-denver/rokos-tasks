"""
File: support.py
Description: Shared Selenium helpers for the game page: data-testid
    selectors, registering and starting a run, typing into Monaco,
    submitting, and winning the Beginner campaign.
Author(s): Richard Hall, Tyler Black
"""

import json
from pathlib import Path

import yaml
from selenium import webdriver
from selenium.common.exceptions import StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait
from sqlalchemy.orm import Session

from src.business.auth_service import AuthService
from src.business.dialogue_service import DEFAULT_DIALOGUE_PATH
from src.data.repositories.user_repository import UserRepository

PASS_LINES = tuple(
    yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))["pass"]
)

PASSWORD = "password123"
VERDICT_SECONDS = 10
TRAFFIC = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "content/campaigns/seed/beginner/traffic_light.json"
    ).read_text("utf-8")
)


def selector(test_id: str) -> tuple[str, str]:
    """Return a Selenium locator for a ``data-testid`` attribute.

    Args:
        test_id: The element's ``data-testid`` value.

    Returns:
        A ``(By, value)`` locator.
    """
    return By.CSS_SELECTOR, f'[data-testid="{test_id}"]'


def login_as(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    username: str = "Submitter",
) -> WebDriverWait:
    """Register a player and log in, leaving the browser on the home page.

    Args:
        browser: The Selenium driver.
        live_server: The live server's base URL.
        db_session: The test session, used to register the player.
        username: The player to register and log in as.

    Returns:
        A ``WebDriverWait`` for the browser session.
    """
    AuthService(UserRepository(db_session)).register(
        username, PASSWORD, PASSWORD
    )
    browser.get(f"{live_server}/login")
    ready = WebDriverWait(browser, 15)
    ready.until(
        expected_conditions.visibility_of_element_located(
            selector("login-username")
        )
    ).send_keys(username)
    browser.find_element(*selector("login-password")).send_keys(PASSWORD)
    browser.find_element(*selector("login-submit")).click()
    return ready


def start_run(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    tier: str,
    username: str = "Submitter",
) -> WebDriverWait:
    """Register a player, log in, and start a run on ``tier``.

    Args:
        browser: The Selenium driver.
        live_server: The live server's base URL.
        db_session: The test session, used to register the player.
        tier: The difficulty to start, such as ``"medium"``.
        username: The player to register and log in as.

    Returns:
        A ``WebDriverWait`` for the play page, which is now loaded.
    """
    ready = login_as(browser, live_server, db_session, username)
    ready.until(
        expected_conditions.element_to_be_clickable(
            selector("home-start-link")
        )
    ).click()
    ready.until(
        expected_conditions.element_to_be_clickable(
            selector(f"start-tier-{tier}-button")
        )
    ).click()
    ready.until(expected_conditions.url_matches(r"/play/\d+$"))
    return ready


def write_code(
    browser: webdriver.Chrome, ready: WebDriverWait, code: str
) -> None:
    """Put ``code`` in the Monaco editor, the way a paste would.

    Args:
        browser: The Selenium driver.
        ready: A wait used until Monaco has loaded.
        code: The program text.
    """
    ready.until(
        lambda driver: driver.execute_script(
            "return !!window.monaco && monaco.editor.getEditors().length > 0"
        )
    )
    browser.execute_script(
        "monaco.editor.getEditors()[0].setValue(arguments[0])", code
    )


def submit(browser: webdriver.Chrome) -> None:
    """Click Submit and wait until the button is idle or the page reloads.

    Args:
        browser: The Selenium driver, on a play page.
    """
    button = browser.find_element(*selector("game-submit"))
    button.click()

    def idle(_driver: webdriver.Chrome) -> bool:
        try:
            return button.get_attribute("textContent") == "Submit"
        except StaleElementReferenceException:
            return True  # The run ended and the page reloaded.

    WebDriverWait(browser, VERDICT_SECONDS).until(idle)


def wait_for_result(browser: webdriver.Chrome) -> None:
    """Wait for the victory or game-over screen.

    Args:
        browser: The Selenium driver.
    """
    WebDriverWait(browser, VERDICT_SECONDS).until(
        expected_conditions.visibility_of_element_located(
            selector("game-result")
        )
    )


def win_beginner_run(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    username: str = "Submitter",
) -> None:
    """Register, start a Beginner run, and pass every stage first try.

    Leaves the browser on the victory screen. Needs the seeded Beginner
    campaign and a machine that can play programs.

    Args:
        browser: The Selenium driver.
        live_server: The live server's base URL.
        db_session: The test session, used to register the player.
        username: The player to register and log in as.
    """
    ready = start_run(browser, live_server, db_session, "beginner", username)
    for stage in TRAFFIC["stages"]:
        write_code(browser, ready, stage["reference_program"])
        submit(browser)
    wait_for_result(browser)
