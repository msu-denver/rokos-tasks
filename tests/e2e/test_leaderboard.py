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

from tests.conftest import requires_host_play
from tests.e2e.support import login_as, selector, win_beginner_run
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

    empty = overall.find_element(*selector("leaderboard-empty"))
    assert empty.is_displayed()
    assert empty.text == "No one has survived the Overlord yet."
    assert overall.find_elements(*selector("leaderboard-row")) == []


@pytest.mark.e2e
def test_start_screen_links_to_the_leaderboard(
    browser: webdriver.Chrome, live_server: str, db_session: Session
) -> None:
    """US9: a logged-in player reaches the leaderboard from Start a run."""
    login_as(browser, live_server, db_session, "Starter")

    _follow(browser, "home-start-link")
    _follow(browser, "start-leaderboard-link")

    _overall(browser)
    title = browser.find_element(*selector("leaderboard-title"))
    assert title.text == "Leaderboard"


@requires_host_play
@pytest.mark.e2e
def test_winning_a_run_highlights_it_on_the_leaderboard(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """US9 AC1, AC2: a win is saved, listed, and marked as the player's.

    From the victory screen, Leaderboard opens the tables with that run's
    row marked in Overall and in Beginner, showing the saved total.
    """
    rival = add_player(db_session, "Rival")
    add_run(db_session, rival.id, seeded_beginner, score=1)
    db_session.commit()
    before_win = datetime.now(UTC).strftime("%Y-%m-%d")
    win_beginner_run(browser, live_server, db_session, "Champion")
    after_win = datetime.now(UTC).strftime("%Y-%m-%d")
    total = browser.find_element(*selector("game-result-total")).text

    _follow(browser, "game-result-leaderboard")
    overall = _overall(browser)

    for board in (
        overall,
        browser.find_element(*selector("leaderboard-tier-beginner")),
    ):
        rows = board.find_elements(*selector("leaderboard-row"))
        assert len(rows) == 2
        marked = [
            row for row in rows if row.get_attribute("aria-current") == "true"
        ]
        assert len(marked) == 1
        cells = _cells(marked[0])
        assert cells["date"] in {before_win, after_win}
        assert cells | {"date": ""} == {
            "rank": "1",
            "username": "Champion",
            "score": total,
            "difficulty": "Beginner",
            "date": "",
        }
    assert browser.find_elements(*selector("leaderboard-your-score")) == []


@requires_host_play
@pytest.mark.e2e
def test_winning_outside_the_top_twenty_shows_the_run_under_the_table(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """Team decision 12/3: a win past 20th is boxed under both tables."""
    for number in range(20):
        rival = add_player(db_session, f"Rival{number}")
        add_run(db_session, rival.id, seeded_beginner, score=90000 + number)
    db_session.commit()
    win_beginner_run(browser, live_server, db_session, "Latecomer")
    total = browser.find_element(*selector("game-result-total")).text

    _follow(browser, "game-result-leaderboard")
    overall = _overall(browser)

    for board in (
        overall,
        browser.find_element(*selector("leaderboard-tier-beginner")),
    ):
        rows = board.find_elements(*selector("leaderboard-row"))
        assert len(rows) == 20
        assert all(row.get_attribute("aria-current") is None for row in rows)
        box = board.find_element(*selector("leaderboard-your-score"))
        assert box.is_displayed()
        rank = box.find_element(*selector("leaderboard-your-rank"))
        points = box.find_element(*selector("leaderboard-your-points"))
        assert (rank.text, points.text) == ("#21", total)
    assert len(browser.find_elements(*selector("leaderboard-your-score"))) == 2


@pytest.mark.e2e
def test_phone_keeps_names_on_one_line_and_scrolls_the_table(
    browser: webdriver.Chrome,
    live_server: str,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """On a phone the table scrolls in its section; nothing else moves.

    The longest username (20 characters) stays on one line, so its row
    is as tall as any other, and the page itself never scrolls sideways.
    """
    longest = add_player(db_session, "Grace_Hopper_1906_ab")
    short = add_player(db_session, "Ada")
    add_run(db_session, longest.id, seeded_beginner, score=1756)
    add_run(db_session, short.id, seeded_beginner, score=1022)
    db_session.commit()
    browser.execute_cdp_cmd(
        "Emulation.setDeviceMetricsOverride",
        {"width": 375, "height": 700, "deviceScaleFactor": 1, "mobile": True},
    )

    browser.get(f"{live_server}/leaderboard")
    overall = _overall(browser)

    long_row, short_row = overall.find_elements(*selector("leaderboard-row"))
    assert long_row.rect["height"] == short_row.rect["height"]
    scroll_box = overall.find_element(*selector("leaderboard-scroll"))
    assert browser.execute_script(
        "const el = arguments[0];"
        "el.scrollLeft = 40;"
        "return el.scrollWidth > el.clientWidth && el.scrollLeft > 0;",
        scroll_box,
    )
    assert browser.execute_script(
        "const page = document.scrollingElement;"
        "return page.scrollWidth === page.clientWidth;"
    )
