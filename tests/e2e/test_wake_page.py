"""
File: test_wake_page.py
Description: Selenium tests for the loading page in deploy/wake-page. A
    local server plays GitHub Pages (the page, its CSS, and a filled-in
    config.js), the wake Function (scripted replies), and the game. The
    page must go Waking -> Starting -> the game, and offer a retry when
    the Function never answers.
Author(s): Tyler Black
"""

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "deploy" / "wake-page"
GAME_CSS = ROOT / "src" / "presentation" / "static" / "css"
# Paths as publish-pages.sh lays them out on gh-pages.
FILES = {
    "/": PAGE / "index.html",
    "/wake.js": PAGE / "wake.js",
    "/css/wake.css": PAGE / "wake.css",
    "/css/tokens.css": GAME_CSS / "tokens.css",
    "/css/components.css": GAME_CSS / "components.css",
}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
# Polls are 2 s apart; a full wake takes a few polls.
WAIT_SECONDS = 20


class WakeStub:
    """The scripted wake Function: one reply per poll, the last repeated."""

    def __init__(self) -> None:
        """Start with no replies and the real 15-minute give-up."""
        self.replies: list[tuple[int, str]] = []
        self.give_up_seconds = 900
        self.polls = 0
        self.lock = threading.Lock()

    def next_reply(self) -> tuple[int, str]:
        """Return the next (status, body), repeating the last one."""
        with self.lock:
            self.polls += 1
            if len(self.replies) > 1:
                return self.replies.pop(0)
            return self.replies[0]


@pytest.fixture
def wake_site() -> Iterator[tuple[str, WakeStub]]:
    """Serve the loading page, a stub wake endpoint, and a stub game."""
    stub = WakeStub()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            return None

        def _send(self, status: int, kind: str, body: str) -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            base = f"http://127.0.0.1:{self.server.server_port}"
            if self.path == "/config.js":
                config = (
                    (PAGE / "config.js")
                    .read_text()
                    .replace("__WAKE_URL__", f"{base}/api/wake")
                    .replace("__SITE_URL__", f"{base}/game")
                )
                config += (
                    "window.ROKOS_WAKE.giveUpSeconds = "
                    f"{stub.give_up_seconds};\n"
                )
                self._send(200, TYPES[".js"], config)
            elif self.path == "/game":
                self._send(200, TYPES[".html"], "<title>The game</title>")
            elif self.path in FILES:
                path = FILES[self.path]
                self._send(200, TYPES[path.suffix], path.read_text())
            else:
                self._send(404, "text/plain", "not found")

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            if self.path != "/api/wake":
                self._send(404, "text/plain", "not found")
                return
            status, body = stub.next_reply()
            self._send(status, "application/json", body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", stub
    server.shutdown()
    thread.join()


def _phase(browser: webdriver.Chrome) -> str:
    return browser.find_element(By.ID, "wake-phase").text


def _wait(browser: webdriver.Chrome) -> WebDriverWait:
    return WebDriverWait(browser, WAIT_SECONDS)


@pytest.mark.e2e
def test_page_wakes_the_server_and_sends_the_player_to_the_game(
    browser: webdriver.Chrome, wake_site: tuple[str, WakeStub]
) -> None:
    base, stub = wake_site
    stub.replies = [
        (200, '{"vm": "asleep", "app": false}'),
        (200, '{"vm": "starting", "app": false}'),
        (200, '{"vm": "running", "app": false}'),
        (200, '{"vm": "running", "app": false}'),
        (200, '{"vm": "running", "app": true}'),
    ]

    browser.get(f"{base}/")

    assert browser.find_element(By.TAG_NAME, "h1").text == "Game loading"
    assert _phase(browser) == "Waking"
    _wait(browser).until(lambda driver: _phase(driver) == "Starting")
    bar = browser.find_element(By.ID, "wake-bar")
    # The VM's share of the bar is done once it runs.
    assert int(bar.get_attribute("aria-valuenow")) >= 80
    lit = browser.find_elements(By.CSS_SELECTOR, ".wake-bar-cell--lit")
    assert len(lit) >= 19
    _wait(browser).until(expected_conditions.url_to_be(f"{base}/game"))
    assert browser.title == "The game"


@pytest.mark.e2e
def test_page_offers_a_retry_when_the_function_never_answers(
    browser: webdriver.Chrome, wake_site: tuple[str, WakeStub]
) -> None:
    base, stub = wake_site
    stub.give_up_seconds = 3
    stub.replies = [(502, "Bad gateway")]

    browser.get(f"{base}/")

    failed = browser.find_element(By.ID, "wake-failed")
    _wait(browser).until(lambda _: failed.is_displayed())
    assert "The Overlord is not answering." in failed.text
    retry = browser.find_element(By.ID, "wake-retry")
    assert browser.switch_to.active_element == retry
    assert stub.polls >= 2

    stub.replies = [(200, '{"vm": "running", "app": true}')]
    retry.click()

    assert not failed.is_displayed()
    _wait(browser).until(expected_conditions.url_to_be(f"{base}/game"))
