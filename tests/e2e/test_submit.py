"""
File: test_submit.py
Description: Selenium coverage for Submit (US6) and tiered failure
    feedback (US10), including passing and failing programs, submission
    controls, restricted feedback, and final-life feedback restoration.
Author(s): Richard Hall, Tyler Black, Steph Rivera
"""

import json
from pathlib import Path

import pytest
from flask import Flask, Response, request
from selenium import webdriver
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait
from sqlalchemy.orm import Session

from src.business.difficulty import Difficulty
from src.data.models.game_run import GameRun
from tests.conftest import requires_host_play
from tests.e2e.support import (
    PASS_LINES,
    selector,
    start_run,
    submit,
    wait_for_result,
    write_code,
)

ROOT = Path(__file__).resolve().parents[2]
PONG = json.loads(
    (ROOT / "content/campaigns/seed/medium/pong.json").read_text("utf-8")
)
STAGE_1 = PONG["stages"][0]["reference_program"]
TWO_BALLS = PONG["stages"][0]["broken_program"]
TRAFFIC_STAGE_1 = json.loads(
    (ROOT / "content/campaigns/seed/beginner/traffic_light.json").read_text(
        "utf-8"
    )
)["stages"][0]["reference_program"]
# Prints the board after 0.6 s, inside the 1 s limit, so grading is slow
# enough to see the busy button.
SLOW_STAGE_1 = "import time\n\ntime.sleep(0.6)\n" + STAGE_1
BUSY_LABEL = "The Overlord is playing your program…"
VERDICT_SECONDS = 10


def _submit_and_wait(browser: webdriver.Chrome) -> None:
    browser.find_element(*selector("game-submit")).click()
    WebDriverWait(browser, VERDICT_SECONDS).until(
        expected_conditions.visibility_of_element_located(
            selector("game-verdict")
        )
    )


@requires_host_play
@pytest.mark.e2e
def test_reference_program_passes(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_pong: int,
) -> None:
    """US6 AC1: Submit the Pong stage 1 reference and see a pass."""
    ready = start_run(browser, live_server, db_session, "medium")
    write_code(browser, ready, STAGE_1)
    _submit_and_wait(browser)
    heading = browser.find_element(*selector("game-verdict-heading"))
    assert heading.text in PASS_LINES


@requires_host_play
@pytest.mark.e2e
def test_broken_rule_is_named(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_pong: int,
    app: Flask,
) -> None:
    """US6 AC2 and US10 AC2: Medium displays detailed feedback."""
    replies: list[dict] = []

    @app.after_request
    def record_submit(response: Response) -> Response:
        """Capture the actual graded submission response."""
        if request.path == "/game/submit" and request.method == "POST":
            replies.append(response.get_json())
        return response

    ready = start_run(browser, live_server, db_session, "medium")
    write_code(browser, ready, TWO_BALLS)
    submit(browser)

    assert len(replies) == 1
    verdict = replies[0]["verdict"]
    assert verdict["passed"] is False

    heading = browser.find_element(*selector("game-verdict-heading"))
    assert heading.text == "Human hallucination detected"

    reason = browser.find_element(*selector("game-verdict-reason"))
    assert reason.text == "The board must show exactly one ball (O)."

    turn = browser.find_element(*selector("game-verdict-turn"))
    assert turn.is_displayed()
    assert turn.text == f"Turn: {verdict['turn']}"

    inputs = browser.find_element(*selector("game-verdict-inputs"))
    assert inputs.is_displayed()
    assert inputs.text.startswith("Inputs: ")
    assert (
        json.loads(inputs.text.removeprefix("Inputs: ")) == (verdict["inputs"])
    )

    screen = browser.find_element(*selector("game-verdict-screen"))
    assert screen.is_displayed()

    frame = browser.find_element(*selector("game-verdict-frame"))
    assert frame.is_displayed()
    assert frame.get_attribute("textContent").count("O") == 2
    assert frame.get_attribute("textContent") == verdict["last_screen"]

    traceback = browser.find_element(*selector("game-verdict-traceback"))
    assert not traceback.is_displayed()


@requires_host_play
@pytest.mark.e2e
def test_submit_is_busy_until_the_verdict(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_pong: int,
) -> None:
    """US6 AC5: Submit is disabled and says so while grading runs."""
    ready = start_run(browser, live_server, db_session, "medium")
    write_code(browser, ready, SLOW_STAGE_1)
    button = browser.find_element(*selector("game-submit"))
    button.click()
    assert not button.is_enabled()
    assert button.get_attribute("textContent") == BUSY_LABEL
    verdict = browser.find_element(*selector("game-verdict"))
    assert not verdict.is_displayed()
    WebDriverWait(browser, VERDICT_SECONDS).until(
        expected_conditions.visibility_of(verdict)
    )
    assert button.is_enabled()
    assert button.get_attribute("textContent") == "Submit"


@requires_host_play
@pytest.mark.e2e
def test_beginner_stage_gets_a_verdict(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """#19 AC1: Beginner is graded by its check script like Medium."""
    ready = start_run(browser, live_server, db_session, "beginner")
    write_code(browser, ready, TRAFFIC_STAGE_1)
    _submit_and_wait(browser)
    heading = browser.find_element(*selector("game-verdict-heading"))
    assert heading.text in PASS_LINES


@requires_host_play
@pytest.mark.e2e
@pytest.mark.parametrize("crashed", [False, True])
def test_hard_failure_hides_restricted_feedback(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_pong: int,
    crashed: bool,
) -> None:
    """US10 AC2: Hard hides details but permits crash tracebacks."""
    ready = start_run(browser, live_server, db_session, "medium")

    run_id = int(browser.current_url.rsplit("/", 1)[1])
    run = db_session.get_one(GameRun, run_id)
    run.difficulty = Difficulty.HARD.value
    run.lives = 2
    db_session.commit()

    browser.refresh()

    code = "raise ValueError('US10 crash test')\n" if crashed else TWO_BALLS
    write_code(browser, ready, code)
    submit(browser)

    heading = browser.find_element(*selector("game-verdict-heading"))
    assert heading.is_displayed()
    assert heading.text == "Human hallucination detected"

    reason = browser.find_element(*selector("game-verdict-reason"))
    assert reason.is_displayed()

    if crashed:
        assert reason.text == "Your program crashed."
    else:
        assert reason.text == ("The board must show exactly one ball (O).")

    for test_id in (
        "game-verdict-turn",
        "game-verdict-inputs",
        "game-verdict-screen",
        "game-verdict-frame",
    ):
        element = browser.find_element(*selector(test_id))
        assert not element.is_displayed()

    for test_id in (
        "game-verdict-turn",
        "game-verdict-inputs",
        "game-verdict-frame",
    ):
        element = browser.find_element(*selector(test_id))
        assert element.get_attribute("textContent") == ""

    traceback = browser.find_element(*selector("game-verdict-traceback"))

    if crashed:
        assert traceback.is_displayed()
        assert "ValueError: US10 crash test" in traceback.text
    else:
        assert not traceback.is_displayed()
        assert traceback.get_attribute("textContent") == ""


@requires_host_play
@pytest.mark.e2e
@pytest.mark.parametrize("tier", ["medium", "hard"])
def test_final_failure_preserves_feedback(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_pong: int,
    app: Flask,
    tier: str,
) -> None:
    """US10 AC2: final-life feedback survives the game-over transition."""
    replies: list[dict] = []

    @app.after_request
    def record_submit(response: Response) -> Response:
        """Capture the filtered submission response."""
        if request.path == "/game/submit" and request.method == "POST":
            replies.append(response.get_json())
        return response

    ready = start_run(browser, live_server, db_session, "medium")

    run_id = int(browser.current_url.rsplit("/", 1)[1])
    run = db_session.get_one(GameRun, run_id)
    run.difficulty = tier
    run.lives = 1
    db_session.commit()

    browser.refresh()

    write_code(browser, ready, TWO_BALLS)
    submit(browser)
    wait_for_result(browser)

    assert len(replies) == 1
    assert replies[0]["run"]["status"] == "lost"

    verdict = replies[0]["verdict"]

    WebDriverWait(browser, VERDICT_SECONDS).until(
        expected_conditions.visibility_of_element_located(
            selector("game-verdict")
        )
    )

    heading = browser.find_element(*selector("game-verdict-heading"))
    assert heading.text == "Human hallucination detected"

    reason = browser.find_element(*selector("game-verdict-reason"))
    assert reason.text == "The board must show exactly one ball (O)."

    turn = browser.find_element(*selector("game-verdict-turn"))
    inputs = browser.find_element(*selector("game-verdict-inputs"))
    screen = browser.find_element(*selector("game-verdict-screen"))
    frame = browser.find_element(*selector("game-verdict-frame"))

    if tier == "medium":
        assert turn.is_displayed()
        assert turn.text == f"Turn: {verdict['turn']}"
        assert inputs.is_displayed()
        assert (
            json.loads(inputs.text.removeprefix("Inputs: "))
            == (verdict["inputs"])
        )
        assert screen.is_displayed()
        assert frame.get_attribute("textContent") == (verdict["last_screen"])
    else:
        assert not turn.is_displayed()
        assert not inputs.is_displayed()
        assert not screen.is_displayed()
        assert not frame.is_displayed()
        assert "inputs" not in verdict
        assert "last_screen" not in verdict

    assert (
        browser.execute_script(
            "return sessionStorage.getItem('rokos:final-verdict')"
        )
        is None
    )

    browser.refresh()
    wait_for_result(browser)

    panel = browser.find_element(*selector("game-verdict"))
    assert not panel.is_displayed()
