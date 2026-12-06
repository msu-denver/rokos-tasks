"""
File: test_timer.py
Description: Selenium coverage for the stage countdown, heat bar,
    expiration, automatic submission (US8), and difficulty-based
    Overlord escalation thresholds (US10).
Author(s): Cameron Greeson, Steph Rivera
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from selenium import webdriver
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait
from sqlalchemy.orm import Session

from src.business.dialogue_service import DialogueService
from src.business.difficulty import Difficulty
from src.data.models.game_run import GameRun
from tests.conftest import requires_host_play
from tests.e2e.support import (
    TRAFFIC,
    selector,
    start_run,
    submit,
    write_code,
)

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

    _assert_expiration_feedback(browser)

    browser.refresh()

    assert _lives(browser) == "3 of 4 lives"
    assert not browser.find_element(*selector("game-verdict")).is_displayed()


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


def _set_time_left(browser: webdriver.Chrome, seconds: int) -> None:
    """Freeze the browser clock at a specific remaining stage time."""
    timer = browser.find_element(*selector("game-timer"))

    browser.execute_script(
        "const deadline = Date.parse(arguments[0]);"
        "const now = deadline - arguments[1] * 1000;"
        "Date.now = () => now;",
        timer.get_attribute("data-deadline"),
        seconds,
    )

    expected = f"{seconds // 60:02d}:{seconds % 60:02d}"

    WebDriverWait(browser, 10).until(lambda _driver: timer.text == expected)


@pytest.mark.e2e
@pytest.mark.parametrize(
    "tier,pressure_share,critical",
    [
        ("beginner", 0.5, 60),
        ("easy", 0.5, 60),
        ("medium", 0.6, 60),
        ("hard", 0.6, 60),
        ("expert", 0.7, 90),
        ("impossible", 0.7, 90),
    ],
)
def test_escalation_thresholds_by_difficulty(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
    tier: str,
    pressure_share: float,
    critical: int,
) -> None:
    """US10 AC3: every tier escalates at its exact thresholds.

    Pressure starts at a share of the stage's time left (design.md §6),
    so its second count follows the tier's length in config/game.toml.
    """
    stage_seconds = Difficulty(tier).minutes_per_stage * 60
    pressure = round(stage_seconds * pressure_share)
    start_run(browser, live_server, db_session, "beginner")

    run_id = int(browser.current_url.rsplit("/", 1)[1])
    run = db_session.get_one(GameRun, run_id)
    run.difficulty = tier
    db_session.commit()

    browser.refresh()

    dialogue = DialogueService().escalation_lines()

    for seconds, expected in (
        (pressure + 1, "calm"),
        (pressure, "pressure"),
        (pressure - 1, "pressure"),
        (critical + 1, "pressure"),
        (critical, "critical"),
        (critical - 1, "critical"),
    ):
        _set_time_left(browser, seconds)

        escalation = browser.execute_script(
            "return document.body.dataset.escalation"
        )

        assert escalation == expected, (
            f"{tier}: {seconds}s remaining, "
            f"expected {expected}, got {escalation}"
        )

        for event in ("pressure", "critical"):
            messages = _escalation_messages(browser, event)

            should_appear = expected == "critical" or (
                expected == "pressure" and event == "pressure"
            )

            if should_appear:
                assert len(messages) == 1
                assert messages[0] in dialogue[event]
            else:
                assert messages == []


def _escalation_messages(browser: webdriver.Chrome, event: str) -> list[str]:
    """Return the dialogue messages associated with one threshold."""
    return [
        message.get_attribute("textContent")
        for message in browser.find_elements(*selector("game-dialog-line"))
        if message.get_attribute("data-escalation-event") == event
    ]


@requires_host_play
@pytest.mark.e2e
def test_escalation_dialogue_once_per_stage(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US10: reactions survive retries and reloads without repeating."""
    ready = start_run(browser, live_server, db_session, "beginner")

    assert not _escalation_messages(browser, "pressure")
    assert not _escalation_messages(browser, "critical")

    _set_time_left(browser, 120)
    pressure = _escalation_messages(browser, "pressure")
    assert len(pressure) == 1

    _set_time_left(browser, 119)
    assert _escalation_messages(browser, "pressure") == pressure

    _set_time_left(browser, 60)
    critical = _escalation_messages(browser, "critical")
    assert len(critical) == 1

    _set_time_left(browser, 59)
    assert _escalation_messages(browser, "critical") == critical

    # A reload restores the same reactions.
    browser.refresh()
    _timer_seconds(browser)

    assert _escalation_messages(browser, "pressure") == pressure
    assert _escalation_messages(browser, "critical") == critical

    # A failure resets the countdown, but not the stage's reactions.
    write_code(browser, ready, "raise ValueError('retry')\n")
    submit(browser)

    assert _lives(browser) == "3 of 4 lives"

    _set_time_left(browser, 120)
    _set_time_left(browser, 60)

    assert _escalation_messages(browser, "pressure") == pressure
    assert _escalation_messages(browser, "critical") == critical

    # Restore the real clock before submitting the passing program.
    browser.execute_script("Date.now = () => new Date().getTime();")

    write_code(
        browser,
        ready,
        TRAFFIC["stages"][0]["reference_program"],
    )
    submit(browser)

    editor = browser.find_element(*selector("game-editor"))
    assert editor.get_attribute("data-stage") == "2"

    # A new stage permits new reactions, but not repeated selections.
    _set_time_left(browser, 120)
    _set_time_left(browser, 60)

    next_pressure = _escalation_messages(browser, "pressure")
    next_critical = _escalation_messages(browser, "critical")

    assert len(next_pressure) == 2
    assert len(next_critical) == 2

    assert next_pressure[0] != next_pressure[1]
    assert next_critical[0] != next_critical[1]


@pytest.mark.e2e
def test_clock_jump_posts_both_escalation_reactions(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US10: jumping directly to critical posts both thresholds."""
    start_run(browser, live_server, db_session, "beginner")

    _set_time_left(browser, 59)

    assert len(_escalation_messages(browser, "pressure")) == 1
    assert len(_escalation_messages(browser, "critical")) == 1

    _set_time_left(browser, 58)

    assert len(_escalation_messages(browser, "pressure")) == 1
    assert len(_escalation_messages(browser, "critical")) == 1


@pytest.mark.e2e
def test_escalation_visual_styles_and_reduced_motion(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US10 AC3: escalation changes styling and respects reduced motion."""
    start_run(browser, live_server, db_session, "beginner")

    timer = browser.find_element(*selector("game-timer"))
    button = browser.find_element(*selector("game-submit"))

    for seconds, timer_token, message_token, button_token in (
        (240, "--ink", "--muted", "--cyan"),
        (120, "--magenta", "--magenta", "--cyan"),
        (59, "--red", "--red", "--red"),
    ):
        _set_time_left(browser, seconds)

        newest = browser.find_elements(*selector("game-dialog-line"))[-1]

        styles = browser.execute_script(
            """
            const [timer, message, button, ...tokens] = arguments;
            const probe = document.createElement("span");
            document.body.appendChild(probe);

            const colors = tokens.map(token => {
              probe.style.color = `var(${token})`;
              return getComputedStyle(probe).color;
            });

            probe.remove();

            return {
              actual: [
                getComputedStyle(timer).color,
                getComputedStyle(message).color,
                getComputedStyle(button, "::after").backgroundColor,
              ],
              expected: colors,
            };
            """,
            timer,
            newest,
            button,
            timer_token,
            message_token,
            button_token,
        )

        assert styles["actual"] == styles["expected"]

        heat_tokens = {
            "--ink": ("--cyan", "--cyan"),
            "--magenta": ("--cyan", "--magenta"),
            "--red": ("--magenta", "--red"),
        }[timer_token]

        heat_styles = browser.execute_script(
            """
            const cell = document.querySelector(
              ".stage-bar-cell--current"
            );
            const root = getComputedStyle(document.documentElement);
            const style = getComputedStyle(cell);

            return {
              actual: [
                style.getPropertyValue("--heat-from").trim(),
                style.getPropertyValue("--heat-to").trim(),
              ],
              expected: arguments[0].map(
                token => root.getPropertyValue(token).trim()
              ),
              edge_glow:
                getComputedStyle(document.body, "::after")
                  .boxShadow !== "none",
            };
            """,
            list(heat_tokens),
        )

        assert heat_styles["actual"] == heat_styles["expected"]
        assert heat_styles["edge_glow"] == (timer_token == "--red")

    newest = browser.find_elements(*selector("game-dialog-line"))[-1]

    assert "Michroma" in newest.value_of_css_property("font-family")
    assert newest.value_of_css_property("text-transform") == "uppercase"

    for element in (timer, button):
        assert (
            element.value_of_css_property("animation-name") == "critical-pulse"
        )

    browser.execute_cdp_cmd(
        "Emulation.setEmulatedMedia",
        {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]},
    )

    WebDriverWait(browser, 10).until(
        lambda driver: driver.execute_script(
            "return matchMedia('(prefers-reduced-motion: reduce)').matches"
        )
    )

    for element in (timer, button, newest):
        assert element.value_of_css_property("animation-name") == "none"

    WebDriverWait(browser, 10).until(
        lambda _driver: newest.value_of_css_property("text-shadow") == "none"
    )

    assert newest.value_of_css_property("text-shadow") == "none"
    assert newest.value_of_css_property("text-transform") == "uppercase"

    assert browser.find_element(*selector("game-prompt")).is_displayed()


@pytest.mark.e2e
def test_dialogue_scrolls_without_moving_prompt(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US10: reactions scroll independently of the pinned prompt."""
    start_run(browser, live_server, db_session, "beginner")

    _timer_seconds(browser)

    dialog = browser.find_element(*selector("game-dialog"))
    prompt = browser.find_element(*selector("game-prompt"))

    original_prompt = prompt.text

    # Constrain the dialogue viewport to guarantee overflow.
    browser.execute_script(
        "arguments[0].style.maxHeight = '64px';",
        dialog,
    )

    _set_time_left(browser, 120)
    _set_time_left(browser, 59)

    assert len(browser.find_elements(*selector("game-dialog-line"))) == 3

    WebDriverWait(browser, 10).until(
        lambda driver: driver.execute_script(
            """
            const dialog = arguments[0];

            return dialog.scrollTop > 0 &&
                Math.abs(
                    dialog.scrollHeight -
                    dialog.clientHeight -
                    dialog.scrollTop
                ) <= 1;
            """,
            dialog,
        )
    )

    assert "overlord-dialog--scrolled" in (
        dialog.get_attribute("class").split()
    )

    assert dialog.value_of_css_property("mask-image") != "none"

    # Keyboard users can focus the dialogue and read without fading.
    assert dialog.get_attribute("tabindex") == "0"

    browser.execute_script("arguments[0].focus();", dialog)

    WebDriverWait(browser, 10).until(
        lambda _driver: dialog.value_of_css_property("mask-image") == "none"
    )

    # Scrolling to the beginning removes the scrolled state.
    browser.execute_script("arguments[0].scrollTop = 0;", dialog)

    WebDriverWait(browser, 10).until(
        lambda _driver: (
            "overlord-dialog--scrolled"
            not in dialog.get_attribute("class").split()
        )
    )

    assert prompt.is_displayed()
    assert prompt.text == original_prompt


def _assert_expiration_feedback(browser: webdriver.Chrome) -> None:
    """Verify an expired stage explains the failure without fake output."""
    WebDriverWait(browser, 10).until(
        expected_conditions.visibility_of_element_located(
            selector("game-verdict")
        )
    )

    heading = browser.find_element(*selector("game-verdict-heading"))
    assert heading.text == "Human hallucination detected"

    reason = browser.find_element(*selector("game-verdict-reason"))
    assert reason.text == "The stage's time ran out before you submitted."

    for test_id in (
        "game-verdict-turn",
        "game-verdict-inputs",
        "game-verdict-screen",
        "game-verdict-frame",
        "game-verdict-traceback",
    ):
        assert not browser.find_element(*selector(test_id)).is_displayed()


@pytest.mark.e2e
@pytest.mark.parametrize("tier", ["beginner", "hard"])
def test_expiration_on_final_life_shows_feedback(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
    tier: str,
) -> None:
    """US10: an expired final life shows accurate game-over feedback."""
    start_run(browser, live_server, db_session, "beginner")

    run_id = int(browser.current_url.rsplit("/", 1)[1])
    run = db_session.get_one(GameRun, run_id)
    run.difficulty = tier
    run.lives = 1
    db_session.commit()

    # Twice the tier's stage time, so the stage is overdue on any tier.
    overdue = timedelta(minutes=Difficulty(tier).minutes_per_stage * 2)
    _started_ago(browser, db_session, overdue)

    WebDriverWait(browser, 10).until(
        expected_conditions.visibility_of_element_located(
            selector("game-result")
        )
    )

    heading = browser.find_element(*selector("game-result-heading"))
    assert heading.text == "Game over"

    _assert_expiration_feedback(browser)

    db_session.expire_all()
    run = db_session.get_one(GameRun, run_id)
    assert run.status == "lost"
    assert run.lives == 0
