"""Thin adapter for the free French company register (API Recherche d'entreprises).

Live, it searches https://recherche-entreprises.api.gouv.fr/search by company
name; the API needs no key. It answers like a recording: the HTTP status and
the API's JSON body ({"results": [...], "total_results": n, ...}); 503 when the
register cannot be reached. A search is recorded as register/search-<slug>.json,
the slug being the lower-cased name with every run of other characters a hyphen.
"""

from __future__ import annotations

import re
import unicodedata
import urllib.parse
import urllib.request
from typing import Any

from jobpipe.adapters import ExternalService, Response, send_json

SEARCH_URL = "https://recherche-entreprises.api.gouv.fr/search"
PER_PAGE = 10
TIMEOUT_S = 20


def slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-") or "empty"


class CompanyRegister(ExternalService):
    name = "register"

    def search(self, company: str) -> Response:
        return self.call(f"search-{slug(company)}", q=company)

    def live(self, request: str, **params: Any) -> Response:
        if not request.startswith("search-"):
            raise ValueError(f"register: unknown request {request}")
        query = urllib.parse.urlencode({"q": params["q"], "per_page": PER_PAGE})
        http = urllib.request.Request(
            f"{SEARCH_URL}?{query}", headers={"Accept": "application/json"}
        )
        return send_json(http, TIMEOUT_S, "Company register")
