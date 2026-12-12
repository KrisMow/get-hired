"""Thin web adapter: one plain HTTP GET of a public job page.

It identifies itself honestly, never sends cookies or a logged-in session, and
answers like a recording: the HTTP status and the page's HTML as the body
(status 0 when the host cannot be reached). Recorded pages live at
<recordings dir>/web/<recording_name(url)>.json.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from email.message import Message
from typing import Any

from jobpipe.adapters import ExternalService, Response
from jobpipe.raw import safe_name

USER_AGENT = "jobpipe/0.1 (personal job search; one request every few seconds)"
TIMEOUT_S = 20
MAX_BYTES = 5_000_000


def recording_name(url: str) -> str:
    return safe_name(url)


class Web(ExternalService):
    name = "web"

    def page(self, url: str) -> Response:
        return self.call(recording_name(url), url=url)

    def live(self, request: str, **params: Any) -> Response:
        return http_get(params["url"])


def http_get(url: str, accept: str = "text/html") -> Response:
    """One honest GET, no cookies: the status and the decoded text (status 0 when
    the host cannot be reached)."""
    get = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(get, timeout=TIMEOUT_S) as answer:
            return Response(answer.status, _decode(answer.read(MAX_BYTES), answer.headers))
    except urllib.error.HTTPError as refused:
        return Response(refused.code, _decode(refused.read(MAX_BYTES), refused.headers))
    except (OSError, ValueError) as down:
        return Response(0, f"unreachable: {down}")


def _decode(content: bytes, headers: Message) -> str:
    charset = headers.get_content_charset() or "utf-8"
    try:
        return content.decode(charset, errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")
