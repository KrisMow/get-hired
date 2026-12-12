"""The FastAPI app: the guards, the vendored static files and one router per screen.

A screen lives in screens/<key>.py (a module with `router`) and its template in
templates/<key>.html; every screen of shell.SCREENS is included.
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from jobpipe.ui.guards import Guard
from jobpipe.ui.shell import SCREENS

STATIC = Path(__file__).parent / "static"
DEFAULT_PORT = 8080


def create_app(vault: Path, port: int = DEFAULT_PORT) -> FastAPI:
    """The UI over `vault`, answering only as http://localhost:<port>."""
    app = FastAPI(title="Get Hired", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.vault = vault
    app.add_middleware(Guard, port=port)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    for screen in SCREENS:
        app.include_router(import_module(f"jobpipe.ui.screens.{screen.key}").router)
    return app
