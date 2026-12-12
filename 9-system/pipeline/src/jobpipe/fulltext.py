"""The full text of a Posting's page, and polite fetching of those pages.

extract() reads a JSON-LD `JobPosting` description first and falls back to the
page's readable content (the main article, without navigation, scripts or
footers). PoliteFetcher sends requests one at a time, waits a few seconds
between two requests to the same host, and stops asking a host once it has
answered 429 or 403.
"""

from __future__ import annotations

import html as html_lib
import json
import os
import random
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Literal
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag

from jobpipe.adapters import Response

MIN_TEXT_LENGTH = 300
# Both stop requests to the host for the run: 429 (rate limited, E103: wait for a
# later run) and 403 (access refused, E102: give up).
BLOCKING_STATUSES = (429, 403)

Method = Literal["json_ld", "readable"]

_NOT_CONTENT = ("script", "style", "noscript", "template", "svg", "iframe",
                "nav", "header", "footer", "aside", "form", "button")


@dataclass(frozen=True)
class Extracted:
    text: str
    method: Method


def extract(page: str) -> Extracted:
    """The Posting text on a page: JSON-LD when it has enough, else readable content.
    The longer of the two is returned when neither reaches MIN_TEXT_LENGTH."""
    soup = BeautifulSoup(page, "html.parser")
    json_ld = Extracted(_json_ld_text(soup), "json_ld")
    if len(json_ld.text) >= MIN_TEXT_LENGTH:
        return json_ld
    readable = Extracted(_readable_text(soup), "readable")
    return readable if len(readable.text) >= len(json_ld.text) else json_ld


def _json_ld_text(soup: BeautifulSoup) -> str:
    for node in job_posting_nodes(soup):
        description = node.get("description")
        if isinstance(description, str):
            return html_to_text(description)
    return ""


def json_ld_nodes(soup: BeautifulSoup) -> Iterator[dict[str, Any]]:
    """Every JSON-LD node of a page, with @graph and lists opened."""
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.get_text(), strict=False)
        except json.JSONDecodeError:
            continue
        yield from _nodes(data)


def job_posting_nodes(soup: BeautifulSoup) -> Iterator[dict[str, Any]]:
    """Every schema.org JobPosting node of a page's JSON-LD."""
    return (node for node in json_ld_nodes(soup) if _is_job_posting(node))


def _nodes(data: Any) -> Iterator[dict[str, Any]]:
    if isinstance(data, list):
        for item in data:
            yield from _nodes(item)
    elif isinstance(data, dict):
        yield data
        yield from _nodes(data.get("@graph"))


def _is_job_posting(node: dict[str, Any]) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return "JobPosting" in kinds


def html_to_text(description: str) -> str:
    """A description's HTML as plain lines."""
    # Some sites escape the description's HTML once more inside the JSON.
    if "&lt;" in description:
        description = html_lib.unescape(description)
    return _lines(BeautifulSoup(description, "html.parser"))


def _readable_text(soup: BeautifulSoup) -> str:
    body = soup.body or soup
    for tag in body.find_all(_NOT_CONTENT):
        tag.decompose()
    for selector in ("article", "main", "[role=main]"):
        found = body.select_one(selector)
        if isinstance(found, Tag) and found.get_text(strip=True):
            return _lines(found)
    return _lines(body)


def _lines(node: Tag | BeautifulSoup) -> str:
    lines = (re.sub(r"\s+", " ", line).strip() for line in node.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


def host_of(url: str) -> str:
    return urlsplit(url).netloc.lower()


@dataclass
class Fetched:
    url: str
    response: Response | None  # None when the host had already blocked us

    @property
    def blocked(self) -> bool:
        return self.response is None or self.response.status in BLOCKING_STATUSES


class PoliteFetcher:
    """Fetch pages one at a time, `delay` (+ up to `jitter`) seconds apart per host.

    `get`, `sleep`, `clock` and `jitter_draw` are injected so tests never wait."""

    def __init__(
        self,
        get: Callable[[str], Response],
        *,
        delay: float = 3.0,
        jitter: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter_draw: Callable[[], float] = random.random,
    ) -> None:
        self._get = get
        self._delay = delay
        self._jitter = jitter
        self._sleep = sleep
        self._clock = clock
        self._draw = jitter_draw
        self._last: dict[str, float] = {}
        self.blocked: dict[str, int] = {}  # host -> the status that stopped it

    @classmethod
    def for_run(cls, get: Callable[[str], Response]) -> PoliteFetcher:
        """3 s plus up to 2 s of jitter between two requests to one host.
        JOBPIPE_HOST_DELAY (seconds, no jitter) overrides it for tests and replays."""
        override = os.environ.get("JOBPIPE_HOST_DELAY")
        if override is None:
            return cls(get)
        return cls(get, delay=float(override), jitter=0.0)

    def fetch(self, url: str) -> Fetched:
        host = host_of(url)
        if host in self.blocked:
            return Fetched(url, None)
        if host in self._last:
            gap = self._delay + self._jitter * self._draw()
            wait = self._last[host] + gap - self._clock()
            if wait > 0:
                self._sleep(wait)
        try:
            response = self._get(url)
        finally:
            self._last[host] = self._clock()
        if response.status in BLOCKING_STATUSES:
            self.blocked[host] = response.status
        return Fetched(url, response)
