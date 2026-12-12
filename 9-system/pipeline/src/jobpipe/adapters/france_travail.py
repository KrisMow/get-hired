"""Thin adapter for France Travail's public job search on candidat.francetravail.fr.

No credentials: it reads what a logged-out visitor's browser reads, with the
honest jobpipe user agent and no cookies. The Offres d'emploi API is no longer
open to self-service sign-up (ticket 18). It answers like a recording:
- a search results page: the status and, when the page came (200), its card
  records: {"count": <the heading's offer count, or null>, "cards": [{id, title,
  employer, town, contract, snippet}, ...]}; otherwise the page's text;
- an offer: the status and the JSON that the site's own offer widget loads
  (the raw text when it is not JSON);
- status 0 when the site cannot be reached.
Searches go by place, the site distance nearest to the search radius,
professional domains and publication date, never by keyword (robots.txt
disallows `motsCles`). Recordings live at
france_travail/search-<domaines>-<commune>-<rayon>-<start>.json and
france_travail/offre-<id>.json.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import Any, Iterable

from bs4 import BeautifulSoup, Tag

from jobpipe.adapters import ExternalService, Response
from jobpipe.adapters.register import slug
from jobpipe.adapters.web import http_get

SITE = "https://candidat.francetravail.fr"
SEARCH_PATH = "/offres/recherche"
OFFER_PATH = "/api-descriptifoffre/offre/"
DETAIL_URL = SITE + "/offres/recherche/detail/"
# Cards per search page. The site serves 100 a page; a page running well past the
# last offer gets HTTP 500, so the last page ends at the heading's count.
PAGE_SIZE = 100
# The distances the site's search offers ("Distance autour du lieu choisi"; 0 is
# "Lieu exact"), in km.
DISTANCES_KM = (0, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
# The publication windows the site's "Date de création de l'offre" filter offers
# (`emission`), in days, up to the widest a run asks for.
WINDOWS_DAYS = (1, 3, 7, 14)

# What the site shows instead of the employer's name when the employer stays anonymous.
NO_EMPLOYER = re.compile(r"^\s*(enseigne\s+)?non\s+disponible\s*$", re.IGNORECASE)
_HEADING_COUNT = re.compile(r"(\d[\d\s \xa0]*)\s+offres?\b", re.IGNORECASE)


def nearest_distance(radius_km: int) -> int:
    """The site distance closest to `radius_km`; the wider one on a tie, so no job
    inside the radius is left out."""
    return min(DISTANCES_KM, key=lambda km: (abs(km - radius_km), -km))


def search_url(domaines: Iterable[str], commune: str, rayon: int, within_days: int,
               start: int, end: int) -> str:
    """Offers `start` to `end` (inclusive) published within `within_days` in any of
    `domaines` around `commune`, within the site distance `rayon`, newest first."""
    query = urllib.parse.urlencode({
        "lieux": commune, "rayon": rayon, "domaine": ",".join(domaines),
        "emission": within_days, "offresPartenaires": "true", "tri": 1,
        "range": f"{start}-{end}",
    }, safe=",")
    return f"{SITE}{SEARCH_PATH}?{query}"


def offer_url(offer_id: str) -> str:
    return SITE + OFFER_PATH + urllib.parse.quote(offer_id)


def request_name(url: str) -> str:
    """The recording name of a France Travail URL."""
    parts = urllib.parse.urlsplit(url)
    if parts.path == SEARCH_PATH:
        query = urllib.parse.parse_qs(parts.query)
        start = query.get("range", ["0-"])[0].split("-")[0]
        place = "-".join(query.get(key, [""])[0] for key in ("lieux", "rayon"))
        return f"search-{slug(query.get('domaine', [''])[0])}-{place}-{start}"
    if parts.path.startswith(OFFER_PATH):
        return f"offre-{parts.path[len(OFFER_PATH):]}"
    raise ValueError(f"france_travail: not a search or offer URL: {url}")


def search_page(page: str) -> dict[str, Any]:
    """A search results page as its heading's offer count and its card records."""
    soup = BeautifulSoup(page, "html.parser")
    heading = soup.select_one("#zoneAfficherListeOffres > h1, h1.title")
    match = _HEADING_COUNT.search(heading.get_text(" ")) if heading else None
    return {
        "count": int(re.sub(r"\D", "", match[1])) if match else None,
        "cards": [_card(card) for card in soup.select("li.result[data-id-offre]")],
    }


def _card(card: Tag) -> dict[str, str]:
    subtext = card.select_one("p.subtext")
    employer = "".join(subtext.find_all(string=True, recursive=False)) if subtext else ""
    employer = _text(employer).removesuffix("-").strip()
    title = card.select_one(".media-heading-title") or card.select_one("h2")
    contract = card.select_one("p.contrat.visible-xs") or card.select_one("p.contrat")
    return {
        "id": str(card["data-id-offre"]),
        "title": _text(_get_text(title)),
        "employer": "" if NO_EMPLOYER.match(employer) else employer,
        "town": _text(_get_text(subtext.span if subtext else None)),
        "contract": _text(_get_text(contract)),
        "snippet": _text(_get_text(card.select_one("p.description"))),
    }


def _get_text(tag: Tag | None) -> str:
    return tag.get_text(" ") if tag else ""


def _text(text: str) -> str:
    return " ".join(text.split())


class FranceTravail(ExternalService):
    name = "france_travail"

    def get(self, url: str) -> Response:
        return self.call(request_name(url), url=url)

    def live(self, request: str, **params: Any) -> Response:
        if request.startswith("search-"):
            response = http_get(params["url"])
            if response.status == 200 and isinstance(response.body, str):
                return Response(200, search_page(response.body))
            return response
        if request.startswith("offre-"):
            response = http_get(params["url"], accept="application/json")
            try:
                return Response(response.status, json.loads(response.body))
            except (TypeError, ValueError):
                return response
        raise ValueError(f"france_travail: unknown request {request}")
