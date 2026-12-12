"""Free-Work fetcher: new offers from Free-Work's job search become Postings.

Free-Work's search page loads its results with JavaScript from Free-Work's own JSON
API, `GET /api/job_postings` (robots.txt allows it), and that API is what a query
reads, 16 jobs a page, newest first. A Profile lists its queries in its search note:

    queries:
      free_work:
        - keywords: n8n
          where: toulouse          # around Toulouse, within the Profile's radius_km
        - keywords: agents IA LLM
          where: remote            # full remote, anywhere
          contracts: [contractor, permanent]   # optional, Free-Work's own values

The API's items carry each whole ad (the description, the profile sought, the
company, the skills, the remote mode, the pay), so each item becomes a Sighting
straight from the listing and the job pages are never read. Items that are copies of
another board's ads (`external`, such as France Travail's or HelloWork's) are
skipped: they would be duplicates. The API pages are followed through `hydra:next`.
A day rate (TJM) is stated as one; jobpipe.salary estimates its monthly net.

Switch and limits: `sources.free_work` in 3-settings/sources.md (`enabled`,
`max_offers`, `max_pages`). Everything else, and the errors, as every job-board
Source: see jobpipe.boards. An answer with no `hydra:member` is a layout change
(E105).
"""

from __future__ import annotations

import json
import sys
import urllib.parse
from typing import Any

from jobpipe.boards import Board, board_parser, fetch_board, pay_words
from jobpipe.fulltext import html_to_text
from jobpipe.profiles import Profile
from jobpipe.settings import FreeWorkQuery
from jobpipe.tool import Tool

SITE = "https://www.free-work.com"
API = SITE + "/api/job_postings"
JOB_PAGE = SITE + "/fr/tech-it/job-mission/{job}/{slug}"
TOULOUSE = "fr~occitanie~haute-garonne~toulouse"
PER_PAGE = 16  # the site's own page size

_CONTRACT = {"permanent": "cdi", "fixed-term": "cdd", "contractor": "freelance",
             "internship": "stage", "apprenticeship": "alternance"}
_CONTRACT_WORDS = {"permanent": "CDI", "fixed-term": "CDD", "contractor": "Freelance",
                   "internship": "Stage", "apprenticeship": "Alternance"}
_REMOTE = {"full": "full", "partial": "hybrid", "none": "none"}
_PERIOD = {"day": "jours", "week": "semaines", "month": "mois", "year": "ans"}


class FreeWork(Board):
    source = "free_work"
    label = "Free-Work"
    accept = "application/ld+json"

    def listings(self, profile: Profile) -> list[str]:
        return [search_url(query, profile.search.radius_km)
                for query in profile.queries.free_work]

    def page_url(self, listing: str, page: int) -> str:
        return listing.replace("?page=1&", f"?page={page}&", 1)

    def job_links(self, page: str) -> list[str] | None:
        items = _members(page)
        return None if items is None else [job_url(item) for item in items]

    def listed_sightings(self, page: str) -> dict[str, dict[str, Any]] | None:
        return {job_url(item): sighting(item) for item in _members(page) or []}

    def last_page(self, page: str) -> bool:
        view = _answer(page).get("hydra:view")
        return not (isinstance(view, dict) and view.get("hydra:next"))


def search_url(query: FreeWorkQuery, radius_km: int) -> str:
    """The API's first page for the query, its parameters in the site's own order."""
    params: list[tuple[str, Any]] = [("page", 1), ("itemsPerPage", PER_PAGE),
                                     ("order", "date"), ("searchKeywords", query.keywords)]
    if query.where == "toulouse":
        params += [("locationKeys", TOULOUSE), ("locationRadius", radius_km)]
    else:
        params.append(("remoteMode", "full"))
    if query.contracts:
        params.append(("contracts", ",".join(query.contracts)))
    return f"{API}?{urllib.parse.urlencode(params)}"


def job_url(item: dict[str, Any]) -> str:
    """The job's canonical page on the site."""
    return JOB_PAGE.format(job=_mapping(item, "job").get("nameForUserSlug"),
                           slug=item.get("slug"))


def sighting(item: dict[str, Any]) -> dict[str, Any]:
    """The raw Sighting fields of one API item."""
    contracts = [str(c) for c in item.get("contracts") or [] if c in _CONTRACT]
    yearly = _range(item, "AnnualSalary")
    daily = _range(item, "DailySalary")
    if contracts != ["contractor"] and yearly:
        pay = pay_words(*yearly, "YEAR")
    else:
        pay = pay_words(*daily, "DAY") if daily else ""
    duration = _number(item.get("durationValue"))
    period = str(item.get("durationPeriod") or "")
    facts = {
        "Contrats": ", ".join(_CONTRACT_WORDS[c] for c in contracts) if len(contracts) > 1
        else "",
        "Salaire": pay if yearly and pay.endswith("par an") else "",
        "Compétences": ", ".join(str(skill.get("name")).strip()
                                for skill in item.get("skills") or []
                                if isinstance(skill, dict) and skill.get("name")),
        "Niveau": str(item.get("experienceLevel") or ""),
        "Durée": f"{duration:g} {_PERIOD.get(period, period)}".strip() if duration else "",
        "Démarrage": str(item.get("startsAt") or "")[:10],
        "TJM": _tjm(daily),
        "Publiée le": str(item.get("publishedAt") or "")[:10],
    }
    parts = [html_to_text(item[name]) for name in
             ("description", "candidateProfile", "companyDescription")
             if isinstance(item.get(name), str)]
    parts.append("\n".join(f"{name} : {value}" for name, value in facts.items() if value))
    location, company = _mapping(item, "location"), _mapping(item, "company")
    return {
        "title": item.get("title"),
        "company": company.get("name"),
        "location": location.get("label") or location.get("locality"),
        "text": "\n\n".join(part for part in parts if part),
        "url": job_url(item),
        "contract": _CONTRACT[contracts[0]] if len(contracts) == 1 else None,
        "remote": _REMOTE.get(str(item.get("remoteMode"))),
        "salary": pay or None,
        "source": FreeWork.source,
    }


def _mapping(item: dict[str, Any], name: str) -> dict[str, Any]:
    value = item.get(name)
    return value if isinstance(value, dict) else {}


def _answer(page: str) -> dict[str, Any]:
    try:
        answer = json.loads(page)
    except ValueError:
        return {}
    return answer if isinstance(answer, dict) else {}


def _members(page: str) -> list[dict[str, Any]] | None:
    """The API page's own jobs, copies of other boards' ads left out; None when it has
    no job list (its layout changed)."""
    members = _answer(page).get("hydra:member")
    if not isinstance(members, list):
        return None
    return [item for item in members
            if isinstance(item, dict) and not item.get("external") and item.get("slug")
            and isinstance(item.get("job"), dict) and item["job"].get("nameForUserSlug")]


def _range(item: dict[str, Any], field: str) -> tuple[float, float | None] | None:
    low, high = _number(item.get(f"min{field}")), _number(item.get(f"max{field}"))
    if low is None and high is None:
        return None
    return (low, high) if low is not None else (high or 0.0, None)


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return float(value)
    return None


def _tjm(daily: tuple[float, float | None] | None) -> str:
    if not daily:
        return ""
    low, high = (f"{value:,.0f}".replace(",", " ") for value in (daily[0], daily[1] or 0))
    return f"{low}–{high} €" if daily[1] and daily[1] != daily[0] else f"{low} €"


TOOL = Tool(name="fetch_free_work", stage="sourcing",
            parser=board_parser("fetch_free_work", __doc__),
            handler=lambda args: fetch_board(FreeWork(), args))


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
