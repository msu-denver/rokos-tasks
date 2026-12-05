"""
File: test_leaderboard_routes.py
Description: Tests the public leaderboard page: who can open it, what each
    table lists, and when a player's own run is marked (US9).
Author(s): Richard Hall
"""

import re
from datetime import UTC, datetime

import pytest
from flask.testing import FlaskClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.data.models.user import User
from tests.leaderboard_seed import add_player, add_run

ROW = 'data-testid="leaderboard-row"'
MINE = 'aria-current="true"'
BOX = 'data-testid="leaderboard-your-score"'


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
        assert (
            'data-testid="leaderboard-empty">'
            "No one has survived the Overlord yet.<" in section(html, test_id)
        )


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
        assert "Your run" not in table
        # The table can scroll sideways, so the keyboard must reach it.
        assert re.search(
            r'<div class="leaderboard-scroll" '
            r'data-testid="leaderboard-scroll" role="region" '
            rf'aria-labelledby="{test_id}-title" tabindex="0">',
            table,
        )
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


@pytest.fixture
def player_id(client: FlaskClient, db_session: Session) -> int:
    """Register and log in a player on ``client``; return the player's id."""
    client.post(
        "/register",
        data={
            "username": "BoardPlayer",
            "password": "password123",
            "confirm": "password123",
        },
    )
    return db_session.scalars(
        select(User.id).where(User.username == "BoardPlayer")
    ).one()


def _seed_rivals(db_session: Session, campaign_id: int, count: int) -> None:
    """Add ``count`` Beginner wins by other players, 1000 points and up."""
    for number in range(count):
        rival = add_player(db_session, f"Rival{number}")
        add_run(db_session, rival.id, campaign_id, score=1000 + number)


def test_own_run_in_the_top_is_highlighted(
    client: FlaskClient,
    player_id: int,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """Team decision 12/3: ``?run=`` marks the player's just-won row."""
    _seed_rivals(db_session, seeded_beginner, 5)
    run = add_run(db_session, player_id, seeded_beginner, score=1002)
    db_session.commit()

    html = client.get(f"/leaderboard?run={run.id}").get_data(as_text=True)

    for test_id in ("leaderboard-overall", "leaderboard-tier-beginner"):
        table = section(html, test_id)
        assert table.count(MINE) == 1
        mine = re.search(rf"<tr[^>]*{MINE}.*?</tr>", table, re.DOTALL)[0]
        assert "leaderboard-row--mine" in mine
        assert ROW in mine
        assert 'data-testid="leaderboard-username">BoardPlayer<' in mine
        # 1004 and 1003 are ahead; 1002 ties but finished at the same
        # time with a lower id.
        assert 'data-testid="leaderboard-rank">4<' in mine
        # Screen readers get the mark as words, not only aria-current.
        assert '<span class="visually-hidden"> Your run</span>' in mine
        assert table.count(ROW) == 6
    assert html.count(MINE) == 2
    assert html.count("Your run") == 2
    assert BOX not in html


def test_own_run_outside_the_top_is_boxed_under_the_table(
    client: FlaskClient,
    player_id: int,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """Team decision 12/3: past 20th, the run's rank and score are boxed."""
    _seed_rivals(db_session, seeded_beginner, 22)
    run = add_run(db_session, player_id, seeded_beginner, score=640)
    db_session.commit()

    html = client.get(f"/leaderboard?run={run.id}").get_data(as_text=True)

    assert MINE not in html
    assert "BoardPlayer" not in section(html, "leaderboard-overall")
    for test_id in ("leaderboard-overall", "leaderboard-tier-beginner"):
        table = section(html, test_id)
        assert table.count(ROW) == 20
        assert table.count(BOX) == 1
        assert 'data-testid="leaderboard-your-rank">#23<' in table
        assert 'data-testid="leaderboard-your-points">640<' in table
        assert table.index("</table>") < table.index(BOX)
    assert html.count(BOX) == 2


def test_run_parameter_that_is_not_the_players_won_run_is_ignored(
    client: FlaskClient,
    player_id: int,
    db_session: Session,
    seeded_beginner: int,
) -> None:
    """A foreign, lost, or malformed ``?run=`` shows the plain page."""
    rival = add_player(db_session, "Rival")
    theirs = add_run(db_session, rival.id, seeded_beginner, score=900)
    lost = add_run(
        db_session, player_id, seeded_beginner, score=0, status="lost"
    )
    undated = add_run(db_session, player_id, seeded_beginner, score=950)
    undated.ended_at = None
    db_session.commit()

    for value in (
        theirs.id,
        lost.id,
        undated.id,
        "abc",
        "",
        0,
        999999999,
        -1,
        2**63,
        10**30,
    ):
        response = client.get(f"/leaderboard?run={value}")
        assert response.status_code == 200, value
        html = response.get_data(as_text=True)
        assert MINE not in html, value
        assert BOX not in html, value
        assert html.count(ROW) == 2, value


def test_logged_out_run_parameter_is_ignored(
    client: FlaskClient, db_session: Session, seeded_beginner: int
) -> None:
    """A visitor can't have any run marked, even with a real run id."""
    ada = add_player(db_session, "Ada")
    run = add_run(db_session, ada.id, seeded_beginner, score=900)
    db_session.commit()

    response = client.get(f"/leaderboard?run={run.id}")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert html.count(ROW) == 2
    assert MINE not in html
    assert BOX not in html
