"""
File: test_dialogue.py
Description: Selenium coverage for US10 Overlord dialogue reactions,
    non-repetition, stage progression, victory, and defeat.
Author(s): Steph Rivera
"""

import pytest
import yaml
from selenium import webdriver
from selenium.webdriver.support.ui import WebDriverWait
from sqlalchemy.orm import Session

from src.business.dialogue_service import DEFAULT_DIALOGUE_PATH
from tests.conftest import requires_host_play
from tests.e2e.support import (
    TRAFFIC,
    selector,
    start_run,
    submit,
    wait_for_result,
    write_code,
)

DIALOGUE = yaml.safe_load(DEFAULT_DIALOGUE_PATH.read_text(encoding="utf-8"))

CRASH = "raise ValueError('test crash')\n"


def _dialogue_lines(browser: webdriver.Chrome) -> list[str]:
    """Return every reaction currently in the dialogue feed."""
    return [
        element.get_attribute("textContent")
        for element in browser.find_elements(*selector("game-dialog-line"))
    ]


def _wait_for_lines(browser: webdriver.Chrome, count: int) -> list[str]:
    """Wait until the expected number of reactions has appeared."""
    return WebDriverWait(browser, 10).until(
        lambda driver: (
            _dialogue_lines(driver)
            if len(_dialogue_lines(driver)) == count
            else False
        )
    )


@requires_host_play
@pytest.mark.e2e
def test_dialogue_reacts_to_failures_and_progression(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US10 AC1: reactions follow gameplay without repeated lines."""
    ready = start_run(browser, live_server, db_session, "beginner")

    first, second = TRAFFIC["stages"]
    initial = _wait_for_lines(browser, 1)

    assert initial[0] in DIALOGUE["stage_start"]

    write_code(browser, ready, first["broken_program"])
    submit(browser)

    first_failure = _wait_for_lines(browser, 2)
    assert first_failure[-1] in DIALOGUE["fail_rule"]

    submit(browser)

    second_failure = _wait_for_lines(browser, 3)
    assert second_failure[-1] in DIALOGUE["fail_rule"]
    assert second_failure[-1] != first_failure[-1]

    write_code(browser, ready, first["reference_program"])
    submit(browser)

    progressed = _wait_for_lines(browser, 5)

    assert progressed[:3] == second_failure
    assert progressed[-2] in DIALOGUE["pass"]
    assert progressed[-1] in DIALOGUE["stage_start"]
    assert progressed[-1] != initial[0]

    prompt = browser.find_element(*selector("game-prompt"))
    assert prompt.is_displayed()

    write_code(browser, ready, second["reference_program"])
    submit(browser)
    wait_for_result(browser)

    finished = _wait_for_lines(browser, 2)

    assert finished[0] in DIALOGUE["pass"]
    assert finished[0] != progressed[-2]
    assert finished[1] in DIALOGUE["victory"]

    WebDriverWait(browser, 15).until(
        lambda driver: (
            driver.execute_script("return document.readyState") == "complete"
        )
    )

    browser.refresh()
    wait_for_result(browser)

    assert _wait_for_lines(browser, 2) == finished


@requires_host_play
@pytest.mark.e2e
def test_crash_dialogue_and_defeat(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US10 AC1: repeated crashes and defeat show matching dialogue."""
    ready = start_run(browser, live_server, db_session, "beginner")

    initial = _wait_for_lines(browser, 1)
    assert initial[0] in DIALOGUE["stage_start"]

    write_code(browser, ready, CRASH)
    previous = None

    for count in (2, 3, 4):
        submit(browser)

        lines = _wait_for_lines(browser, count)
        assert lines[-1] in DIALOGUE["fail_crash"]
        assert lines[-1] != previous

        previous = lines[-1]

        newest = browser.find_elements(*selector("game-dialog-line"))[-1]

        assert newest.is_displayed()

    submit(browser)
    wait_for_result(browser)

    finished = _wait_for_lines(browser, 2)

    assert finished[0] in DIALOGUE["fail_crash"]
    assert finished[0] != previous
    assert finished[1] in DIALOGUE["defeat"]

    WebDriverWait(browser, 15).until(
        lambda driver: (
            driver.execute_script("return document.readyState") == "complete"
        )
    )

    browser.refresh()
    wait_for_result(browser)

    assert _wait_for_lines(browser, 2) == finished
