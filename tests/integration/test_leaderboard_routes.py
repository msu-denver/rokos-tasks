"""
File: test_leaderboard_routes.py
Description: Tests the public leaderboard page: who can open it, what each
    table lists, and when a player's own run is marked (US9).
Author(s): Richard Hall
"""

import re
from datetime import UTC, datetime

from flask.testing import FlaskClient
from sqlalchemy.orm import Session

from tests.leaderboard_seed import add_player, add_run

ROW = 'data-testid="leaderboard-row"'


def section(html: str, test_id: str) -> str:
    """Return one table's section from the page, by its ``data-testid``."""
    match = re.search(
        rf'<section[^>]*data-testid="{test_id}".*?</section>', html, re.DOTALL
    )
    assert match is not None, f"no section {test_id}"
    return match[0]


def test_leaderboard_is_public_and_starts_empty(client: FlaskClient) -> None:
    """US9 AC3: a logged-out visitor sees the page, empty before any win."""
    response = client.get("/leaderboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "<title>Leaderboard - Roko's Tasks</title>" in html
    assert 'data-testid="leaderboard-title"' in html
    assert ROW not in html
    for test_id in (
        "leaderboard-overall",
        "leaderboard-tier-beginner",
        "leaderboard-tier-easy",
        "leaderboard-tier-medium",
        "leaderboard-tier-hard",
        "leaderboard-tier-expert",
        "leaderboard-tier-impossible",
    ):
        assert 'data-testid="leaderboard-empty"' in section(html, test_id)


def test_won_run_shows_player_score_tier_and_date(
    client: FlaskClient, db_session: Session, seeded_beginner: int
) -> None:
    """US9 AC2: a row shows the username, score, tier, and finish date."""
    ada = add_player(db_session, "Ada")
    add_run(
        db_session,
        ada.id,
        seeded_beginner,
        score=1756,
        difficulty="hard",
        ended_at=datetime(2026, 11, 30, 23, 59, tzinfo=UTC),
    )
    db_session.commit()

    html = client.get("/leaderboard").get_data(as_text=True)

    for test_id in ("leaderboard-overall", "leaderboard-tier-hard"):
        table = section(html, test_id)
        assert table.count(ROW) == 1
        assert 'data-testid="leaderboard-rank">1<' in table
        assert 'data-testid="leaderboard-username">Ada<' in table
        assert 'data-testid="leaderboard-score">1756<' in table
        assert re.search(
            r'data-testid="leaderboard-difficulty">\s*<span class="tier-badge'
            r' tier-badge--hard">Hard</span>',
            table,
        )
        assert re.search(
            r'<time datetime="2026-11-30T23:59:00\+00:00">2026-11-30</time>',
            table,
        )
    assert ROW not in section(html, "leaderboard-tier-beginner")


def test_each_table_stops_at_twenty_rows(
    client: FlaskClient, db_session: Session, seeded_beginner: int
) -> None:
    """US9 AC2: of 25 won runs, only the top 20 are listed, best first."""
    for number in range(1, 26):
        player = add_player(db_session, f"Ranked{number}")
        add_run(db_session, player.id, seeded_beginner, score=number * 100)
    db_session.commit()

    html = client.get("/leaderboard").get_data(as_text=True)

    for test_id in ("leaderboard-overall", "leaderboard-tier-beginner"):
        table = section(html, test_id)
        scores = re.findall(r'data-testid="leaderboard-score">(\d+)<', table)
        assert [int(score) for score in scores] == list(range(2500, 500, -100))
        assert table.count(ROW) == 20
        assert ">Ranked5<" not in table


def test_failed_campaign_is_not_listed(
    client: FlaskClient, db_session: Session, seeded_beginner: int
) -> None:
    """US9 AC2: a lost run scores 0 and its player is absent."""
    loser = add_player(db_session, "Deprecated")
    add_run(db_session, loser.id, seeded_beginner, score=0, status="lost")
    winner = add_player(db_session, "Survivor")
    add_run(db_session, winner.id, seeded_beginner, score=250)
    db_session.commit()

    html = client.get("/leaderboard").get_data(as_text=True)

    overall = section(html, "leaderboard-overall")
    assert 'data-testid="leaderboard-username">Survivor<' in overall
    assert overall.count(ROW) == 1
    assert "Deprecated" not in html


def test_home_page_links_to_the_leaderboard_logged_in_or_out(
    client: FlaskClient,
) -> None:
    """US9 AC3: the home page links to the leaderboard for everyone."""
    link = re.compile(
        r'<a[^>]*href="/leaderboard"[^>]*data-testid="home-leaderboard-link"'
    )
    assert link.search(client.get("/").get_data(as_text=True))

    client.post(
        "/register",
        data={
            "username": "HomePlayer",
            "password": "password123",
            "confirm": "password123",
        },
    )
    html = client.get("/").get_data(as_text=True)
    assert 'data-testid="home-username"' in html
    assert link.search(html)
