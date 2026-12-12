"""Headless browser adapter: reads a page the way a visitor's browser shows it.

Some job boards refuse a plain HTTP read (WTTJ's job pages behind CloudFront, APEC
behind DataDome) and let a real browser through. BrowserFetcher is that browser:
one Camoufox (a hardened Firefox), headless, in French, logged out, with a fresh
profile and no stored cookies. It starts on the first page asked for, keeps one tab
for the whole run, and closes when the run ends. Pacing, recordings and raw copies
stay with the caller (jobpipe.boards), so a test never starts it.

Each page answers like a plain GET: the main document's HTTP status and the page's
HTML once its DOM is loaded and, when the board names one, its selector is there
(a board judges a page whose selector never shows, such as an empty search). A bot
check page (Cloudflare "Just a moment" / "Un instant", DataDome's
captcha-delivery.com, CloudFront "Request blocked") answers 403, so the board stops
for the run as on any refusal. A page that cannot be reached answers status 0.

Camoufox is a dependency, installed with the rest (`uv sync --locked`); the browser
itself is fetched once with `python -m camoufox fetch`. Without either, a board that
needs the browser stops with E106 and says so (BrowserMissing).
"""

from __future__ import annotations

import importlib
import re
import warnings
from contextlib import ExitStack
from types import ModuleType, TracebackType
from typing import Any, Callable, Protocol

from jobpipe.adapters import Response

GOTO_TIMEOUT_MS = 45_000
SELECTOR_TIMEOUT_MS = 15_000  # APEC's results once took 12 s to show
SETTLE_MS = 2_000  # when the board names no selector
INSTALL = ("install it once: `uv sync --locked` in 9-system/pipeline, then "
           "`python -m camoufox fetch`")

_CHALLENGE_TITLE = re.compile(
    r"<title[^>]*>\s*(just a moment|un instant|attention required|"
    r"error: the request could not be satisfied)", re.IGNORECASE)
_CHALLENGE_MARK = re.compile(r"captcha-delivery\.com|/cdn-cgi/challenge-platform/",
                             re.IGNORECASE)


class BrowserMissing(Exception):
    """Camoufox or its browser is not installed."""


class Page(Protocol):
    def goto(self, url: str, wait_until: str, timeout: float) -> Any: ...
    def wait_for_selector(self, selector: str, state: str, timeout: float) -> Any: ...
    def wait_for_timeout(self, ms: float) -> Any: ...
    def content(self) -> str: ...


# Starts a browser: its one page, and how to close it.
Launcher = Callable[[], tuple[Page, Callable[[], None]]]


def challenged(page: str) -> bool:
    """True when the page is a bot check, not the page asked for."""
    head = page[:20_000]
    return bool(_CHALLENGE_TITLE.search(head) or _CHALLENGE_MARK.search(head))


class BrowserFetcher:
    """One headless browser for a run, started on first use (see the module doc)."""

    def __init__(self, launch: Launcher | None = None) -> None:
        self._launch = launch or launch_camoufox
        self._page: Page | None = None
        self._close: Callable[[], None] | None = None

    def __enter__(self) -> BrowserFetcher:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None,
                 trace: TracebackType | None) -> None:
        self.close()

    def close(self) -> None:
        if self._close is not None:
            close, self._close, self._page = self._close, None, None
            close()

    def get(self, url: str, wait_for: str | None = None) -> Response:
        page = self._started()
        try:
            answer = page.goto(url, wait_until="domcontentloaded", timeout=GOTO_TIMEOUT_MS)
        except Exception as down:  # Playwright's errors: DNS, timeout, reset
            return Response(0, f"unreachable: {down}")
        try:
            if wait_for:
                page.wait_for_selector(wait_for, state="attached", timeout=SELECTOR_TIMEOUT_MS)
            else:
                page.wait_for_timeout(SETTLE_MS)
        except Exception:  # the selector never showed: the board judges the page
            pass
        html = page.content()
        status = int(getattr(answer, "status", 0) or 0) if answer is not None else 0
        return Response(403 if challenged(html) else status, html)

    def _started(self) -> Page:
        if self._page is None:
            self._page, self._close = self._launch()
        return self._page


def _import_camoufox() -> ModuleType:
    return importlib.import_module("camoufox.sync_api")


def launch_camoufox() -> tuple[Page, Callable[[], None]]:
    """Camoufox, headless, French, logged out and with a fresh profile: its page and
    how to close it."""
    try:
        sync_api = _import_camoufox()
    except ImportError as missing:
        raise BrowserMissing(f"the headless browser is not installed ({missing}); "
                             f"{INSTALL}") from missing
    stack = ExitStack()
    try:
        with warnings.catch_warnings():  # its fingerprint notes are not the Candidate's
            warnings.simplefilter("ignore")
            browser = stack.enter_context(sync_api.Camoufox(headless=True, locale="fr-FR"))
        page = browser.new_page()
    except Exception as failed:
        stack.close()
        raise BrowserMissing(f"the headless browser could not start ({failed}); "
                             f"{INSTALL}") from failed
    return page, stack.close
