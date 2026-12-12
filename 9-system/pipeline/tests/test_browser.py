"""The browser fetch seam: a board reads each page by plain HTTP or with a headless
browser, under the same recordings, pacing and raw copies. No test starts a browser:
the browser adapter is given a fake launcher, and the board reader a fake browser."""

from __future__ import annotations

import argparse

import pytest

from conftest import NOW
from jobpipe import boards
from jobpipe.adapters import Response
from jobpipe.adapters.browser import BrowserFetcher, BrowserMissing, challenged
from jobpipe.boards import Board, BoardSite, fetch_board
from jobpipe.errors import ToolError


class FakeAnswer:
    def __init__(self, status: int) -> None:
        self.status = status


class FakePage:
    def __init__(self, pages: dict[str, tuple[int, str]]) -> None:
        self.pages = pages
        self.current = ""
        self.visits: list[tuple[str, str]] = []
        self.waits: list[tuple[str, str]] = []

    def goto(self, url: str, wait_until: str, timeout: float) -> FakeAnswer | None:
        self.visits.append((url, wait_until))
        if url not in self.pages:
            raise RuntimeError(f"net::ERR_NAME_NOT_RESOLVED at {url}")
        self.current = url
        return FakeAnswer(self.pages[url][0])

    def wait_for_selector(self, selector: str, state: str, timeout: float) -> None:
        self.waits.append((selector, state))
        if "never" in selector:
            raise TimeoutError(f"Timeout waiting for {selector}")

    def wait_for_timeout(self, ms: float) -> None:
        self.waits.append(("settle", str(ms)))

    def content(self) -> str:
        return self.pages[self.current][1]


class FakeLauncher:
    """Stands in for Camoufox: counts launches and closes."""

    def __init__(self, pages: dict[str, tuple[int, str]]) -> None:
        self.page = FakePage(pages)
        self.launches = 0
        self.closed = 0

    def __call__(self) -> tuple[FakePage, object]:
        self.launches += 1
        return self.page, self.close

    def close(self) -> None:
        self.closed += 1


def test_the_browser_starts_on_first_use_and_one_page_serves_the_whole_run():
    launcher = FakeLauncher({"https://a.example/1": (200, "<html>one</html>"),
                             "https://a.example/2": (404, "<html>gone</html>")})

    with BrowserFetcher(launch=launcher) as browser:
        assert launcher.launches == 0
        first = browser.get("https://a.example/1", wait_for="main")
        second = browser.get("https://a.example/2")

    assert first == Response(200, "<html>one</html>")
    assert second == Response(404, "<html>gone</html>")
    assert launcher.launches == 1
    assert launcher.closed == 1
    assert launcher.page.visits == [("https://a.example/1", "domcontentloaded"),
                                    ("https://a.example/2", "domcontentloaded")]
    # A selector is waited for attached (scripts are never visible), else a short settle.
    assert launcher.page.waits[0] == ("main", "attached")
    assert launcher.page.waits[1][0] == "settle"


def test_an_unused_browser_is_never_started():
    launcher = FakeLauncher({})

    with BrowserFetcher(launch=launcher):
        pass

    assert (launcher.launches, launcher.closed) == (0, 0)


def test_a_selector_that_never_shows_still_gives_the_page_for_the_board_to_judge():
    launcher = FakeLauncher({"https://a.example/1": (200, "<html>empty search</html>")})

    with BrowserFetcher(launch=launcher) as browser:
        answer = browser.get("https://a.example/1", wait_for="a.never")

    assert answer == Response(200, "<html>empty search</html>")


def test_a_page_that_cannot_be_reached_is_status_0():
    with BrowserFetcher(launch=FakeLauncher({})) as browser:
        answer = browser.get("https://down.example/")

    assert answer.status == 0
    assert "unreachable" in answer.body


@pytest.mark.parametrize("page", [
    "<html><head><title>Just a moment...</title></head><body>cf</body></html>",
    "<html><head><title>Un instant…</title></head><body>cf</body></html>",
    "<html><head><title>apec.fr</title></head><body><script "
    "src=\"https://ct.captcha-delivery.com/c.js\"></script></body></html>",
    "<html><head><title>ERROR: The request could not be satisfied</title></head>"
    "<body><h1>403 ERROR</h1>Request blocked.</body></html>",
])
def test_a_bot_check_page_is_a_refusal_whatever_its_status(page):
    launcher = FakeLauncher({"https://a.example/": (200, page)})

    with BrowserFetcher(launch=launcher) as browser:
        answer = browser.get("https://a.example/")

    assert challenged(page)
    assert answer.status == 403


def test_an_ordinary_page_mentioning_a_captcha_is_not_a_bot_check():
    page = ("<html><head><title>Offres d'emploi | Apec</title></head><body>"
            "<p>Nous utilisons un CAPTCHA pour protéger le formulaire.</p></body></html>")

    assert not challenged(page)


def test_without_camoufox_the_fetcher_says_how_to_install_it(monkeypatch):
    def missing() -> None:
        raise ModuleNotFoundError("No module named 'camoufox'", name="camoufox")

    monkeypatch.setattr("jobpipe.adapters.browser._import_camoufox", missing)

    with pytest.raises(BrowserMissing) as raised, BrowserFetcher() as browser:
        browser.get("https://a.example/")

    assert "uv sync --locked" in str(raised.value)
    assert "camoufox fetch" in str(raised.value)


class SplitBoard(Board):
    """Listings by plain HTTP, job pages with the browser, as WTTJ."""
    source = "hellowork"  # borrows HelloWork's switch and limits
    label = "Split"

    def listings(self, profile):
        return ["https://split.example/list"] if profile.slug == "menuisier" else []

    def page_url(self, listing, page):
        return listing

    def job_links(self, page):
        return []

    def reads_with(self, url):
        return "browser" if "/jobs/" in url else "http"

    def wait_for(self, url):
        return "script[type='application/ld+json']" if "/jobs/" in url else None


class FakeBrowser:
    def __init__(self) -> None:
        self.asked: list[tuple[str, str | None]] = []

    def get(self, url: str, wait_for: str | None = None) -> Response:
        self.asked.append((url, wait_for))
        return Response(200, "<html>browser</html>")


def test_a_board_reads_each_page_the_way_it_says(monkeypatch):
    monkeypatch.delenv("JOBPIPE_RECORDINGS_DIR", raising=False)
    plain: list[str] = []
    monkeypatch.setattr(boards, "http_get", lambda url, accept="text/html": (
        plain.append(url) or Response(200, "<html>http</html>")))
    browser = FakeBrowser()
    site = BoardSite(SplitBoard(), browser)

    listing = site.get("https://split.example/list")
    job = site.get("https://split.example/jobs/1")

    assert (listing.body, job.body) == ("<html>http</html>", "<html>browser</html>")
    assert plain == ["https://split.example/list"]
    assert browser.asked == [("https://split.example/jobs/1",
                              "script[type='application/ld+json']")]


class BrowserOnlyBoard(SplitBoard):
    def reads_with(self, url):
        return "browser"


def test_a_board_needing_the_missing_browser_stops_with_e106(vault, monkeypatch):
    vault.set_frontmatter("3-settings/sources.md", {"sources": {"hellowork": {"enabled": True}}})
    for name, value in {"VAULT_PATH": str(vault.root), "JOBPIPE_NOW": NOW,
                        "JOBPIPE_HOST_DELAY": "0"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("JOBPIPE_RECORDINGS_DIR", raising=False)

    def missing() -> None:
        raise ModuleNotFoundError("No module named 'camoufox'", name="camoufox")

    monkeypatch.setattr("jobpipe.adapters.browser._import_camoufox", missing)

    with pytest.raises(ToolError) as stopped:
        fetch_board(BrowserOnlyBoard(), argparse.Namespace())

    assert str(stopped.value).startswith("E106:")
    assert "uv sync --locked" in (stopped.value.hint or "")
