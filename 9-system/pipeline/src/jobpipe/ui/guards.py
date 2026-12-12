"""What the UI refuses before any route runs (spec "Safety").

- A request whose Host is not localhost / 127.0.0.1 with the server's own port
  (DNS rebinding: another site's name pointed at 127.0.0.1).
- A state-changing request (anything but GET and HEAD) without the `HX-Request`
  header, or with an Origin that is not the server's own: a page in another tab can
  neither forge the header nor fake the Origin, so it cannot press a button.
- A request for a private path (layout.is_private), whatever route it would reach.
"""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from jobpipe import layout

LOCAL_NAMES = ("localhost", "127.0.0.1")
SAFE_METHODS = frozenset({"GET", "HEAD"})


def allowed_hosts(port: int) -> frozenset[str]:
    return frozenset(f"{name}:{port}" for name in LOCAL_NAMES)


def refusal(request: Request, port: int) -> str | None:
    """Why the request is refused, or None when it may go on."""
    hosts = allowed_hosts(port)
    if request.headers.get("host", "").lower() not in hosts:
        return f"Unknown host: open the UI at http://localhost:{port}/."
    if layout.is_private(unquote(request.url.path).lstrip("/")):
        return "That file is private: open it in Obsidian."
    if request.method in SAFE_METHODS:
        return None
    if request.headers.get("hx-request") != "true":
        return "Buttons work only from the UI's own pages."
    origin = request.headers.get("origin")
    if origin is not None:
        parts = urlsplit(origin)
        if parts.scheme != "http" or parts.netloc.lower() not in hosts:
            return "Buttons work only from the UI's own pages."
    return None


class Guard:
    """ASGI middleware answering 403 to every request `refusal` turns down."""

    def __init__(self, app: ASGIApp, port: int) -> None:
        self.app = app
        self.port = port

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            reason = refusal(Request(scope), self.port)
            if reason is not None:
                response: Response = PlainTextResponse(reason, status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
