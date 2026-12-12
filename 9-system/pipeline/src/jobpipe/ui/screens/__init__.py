"""One module per screen, each with its `router` (app.py includes every one of
shell.SCREENS). A screen not built yet answers with `coming_soon`."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from jobpipe.ui.shell import SCREEN_BY_KEY, page, render


def coming_soon(key: str) -> APIRouter:
    """A router whose one page says the screen is coming."""
    router = APIRouter()

    @router.get(SCREEN_BY_KEY[key].path, response_class=HTMLResponse)
    def screen(request: Request) -> HTMLResponse:
        return render(request, "coming_soon.html", page(request, key))

    return router
