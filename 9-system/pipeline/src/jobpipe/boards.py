"""Job-board Sources: boards whose job pages carry a schema.org `JobPosting`, or whose
listings carry the jobs themselves.

A board (HelloWork, Meteojob) is read logged-out, the way a visitor's browser reads
it: one plain GET at a time, a few seconds apart, with the honest jobpipe user agent
and no cookies, only on pages its robots.txt allows. A board that refuses a plain
GET (WTTJ's job pages, APEC) has those pages read with a headless browser instead
(`reads_with`, jobpipe.adapters.browser), at the same pace, still logged out and
with no stored cookies. Each board says only how its listing pages are addressed
and where their job links are (a `Board`); fetch_board() does the rest, the same
for every board:

- It is off unless `sources.<board>.enabled` is true in 3-settings/sources.md.
- Each enabled Profile lists its queries for the board under `queries.<board>` of its
  search note. A listing page several Profiles' queries ask for is read once; paused
  Profiles send none.
- Each listing is read page by page, up to `max_pages` (sources note, 3 when
  absent). A listing stops paging at a page with no job not already a Posting, as
  listings show the newest first.
- A job already a Posting gains the Profiles that found it now and is not read
  again. The new ones, taken in turn from each listing so one busy listing never
  crowds out another Profile's, are read up to `max_offers` a run (100 when absent).
- A job page's `JobPosting` becomes a Sighting: title, employer, place, contract,
  stated pay and the whole description, plus the facts scoring needs (pay,
  experience, skills, sector). Its Posting starts with `text_status: full`.
- With `--days N` (or JOBPIPE_FETCH_DAYS, from jobpipe-run --days), a new job
  published more than N days ago is listed in `skipped`, not kept (jobpipe.fetch_window);
  a job with no publication date is kept.
- A board whose listing already holds each job's whole ad (an API, such as
  Free-Work's) gives its Sightings from the listing (`listed_sightings`), and its job
  pages are never read. It may also say a listing page is the last one (`last_page`).

Errors: E003 when the board's settings or a Profile's queries are invalid; E103
(exit 3, wait) on a 429 and E102 (exit 4, give_up) on a 403, both stopping the board
for the run but keeping what was read; E101 (exit 3) when the board is down; E105
(exit 5) when a listing page no longer shows its job list or no job page read has a
`JobPosting`; E104 (exit 5) when nothing came today although some usually does;
E106 (exit 5) when the board needs the headless browser and it is not installed. A
listing page the board does not have (404, such as a job name HelloWork has no page
for, or a page that says so, `not_found`) is listed in `queries_not_found`, and the
other queries carry on. A job page
that is gone, or has no usable `JobPosting`, is listed in `skipped`.
"""

from __future__ import annotations

import argparse
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Iterable, Literal, Protocol

from bs4 import BeautifulSoup

from jobpipe import clock
from jobpipe.adapters import ExternalService, Response
from jobpipe.adapters.browser import INSTALL, BrowserFetcher, BrowserMissing
from jobpipe.adapters.web import http_get
from jobpipe.errors import ToolError
from jobpipe.fetch_window import add_days_argument, asked_days, too_old
from jobpipe.fulltext import PoliteFetcher, html_to_text, job_posting_nodes
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import PostingStore
from jobpipe.profiles import Profile, enabled_profiles
from jobpipe.raw import safe_name, save_raw
from jobpipe.settings import BoardLimits, board_limits, load_sources
from jobpipe.sightings import InvalidSighting, Sighting, normalise, normalise_url
from jobpipe.sourcing import record_sightings, silent_sources
from jobpipe.state import State
from jobpipe.tool import Success, argument_parser
from jobpipe.vault import vault_root

GONE_STATUSES = (204, 404, 410)
NO_JOB_POSTING = "no JobPosting on the job page"
# The publication date job_posting_sighting and listed Sightings write in their text.
_PUBLISHED = re.compile(r"^Publiée le : (\d{4}-\d\d-\d\d)", re.M)

# Contract words a board's page title uses, first one found wins.
_TITLE_CONTRACT = (
    (re.compile(r"\b(alternance|apprentissage|professionnalisation)\b", re.I), "alternance"),
    (re.compile(r"\bstage\b", re.I), "stage"),
    (re.compile(r"\bint[ée]rim\b", re.I), "interim"),
    (re.compile(r"\bCDD\b"), "cdd"),
    (re.compile(r"\bCDI\b"), "cdi"),
    (re.compile(r"\b(freelance|ind[ée]pendant)\b", re.I), "freelance"),
)
# schema.org employmentType values that name one contract (FULL_TIME and TEMPORARY don't).
_EMPLOYMENT_TYPE = {"INTERN": "stage", "CONTRACTOR": "freelance"}
_PERIOD = {"HOUR": "par heure", "DAY": "par jour", "WEEK": "par semaine",
           "MONTH": "par mois", "YEAR": "par an"}


class Board(ABC):
    """What one job board adds to the shared reader: how its listing pages are
    addressed and read."""

    source: str  # the Source name, e.g. hellowork
    label: str  # the board's own name, for messages: HelloWork
    accept: str = "text/html"  # what its pages are, for the Accept header

    @abstractmethod
    def listings(self, profile: Profile) -> list[str]:
        """The first listing page URL of each of the Profile's queries."""

    @abstractmethod
    def page_url(self, listing: str, page: int) -> str:
        """The URL of the listing's page `page` (1 is the first)."""

    @abstractmethod
    def job_links(self, page: str) -> list[str] | None:
        """The job page URLs a listing page shows, newest first; None when the page
        no longer shows a job list at all (its layout changed)."""

    def listed_sightings(self, page: str) -> dict[str, dict[str, Any]] | None:
        """The raw Sighting of each job the listing page shows, keyed by its job URL
        (as job_links gives it), when the listing holds the whole ad; None (the
        default) when each job's page must be read for it."""
        return None

    def last_page(self, page: str) -> bool:
        """True when the listing page says no page follows it (default False: the
        reader stops at a page with nothing new, or at max_pages)."""
        return False

    def not_found(self, page: str) -> bool:
        """True when a listing page answered 200 but says the board has no such page
        (default False: only a 404 or 410 says so)."""
        return False

    def reads_with(self, url: str) -> Literal["http", "browser"]:
        """How the page at `url` is read: a plain GET (the default) or the headless
        browser, for pages the board refuses to a plain GET."""
        return "http"

    def wait_for(self, url: str) -> str | None:
        """For a page read with the browser: the CSS selector that shows the page is
        ready (None: a short settle after its DOM is loaded)."""
        return None

    def contract_text(self, soup: BeautifulSoup) -> str:
        """The words of a job page that name its contract (default: its title)."""
        return soup.title.get_text(" ") if soup.title else ""

    def more_text(self, node: dict[str, Any]) -> list[str]:
        """Parts of the ad a job page's JobPosting holds beside its description, such
        as the profile sought (default none)."""
        return []


class PageReader(Protocol):
    def get(self, url: str, wait_for: str | None = None) -> Response: ...


class BoardSite(ExternalService):
    """A board's pages, each by plain GET or with the headless browser, as the board
    says. Recordings live at <board>/<safe_name(url)>.json, however a page is read."""

    def __init__(self, board: Board, browser: PageReader) -> None:
        super().__init__()
        self.name = board.source
        self.board = board
        self.browser = browser

    def get(self, url: str) -> Response:
        return self.call(recording_name(url), url=url)

    def live(self, request: str, **params: Any) -> Response:
        url = params["url"]
        if self.board.reads_with(url) == "browser":
            return self.browser.get(url, wait_for=self.board.wait_for(url))
        return http_get(url, accept=self.board.accept)


def recording_name(url: str) -> str:
    return safe_name(url)


class _Stopped(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def board_parser(prog: str, description: str | None) -> argparse.ArgumentParser:
    """A board fetch's arguments: only --days (jobpipe.fetch_window)."""
    parser = argument_parser(prog, description)
    add_days_argument(parser)
    return parser


def fetch_board(board: Board, args: argparse.Namespace) -> Success:
    vault = vault_root()
    sources = load_sources(vault)
    if not sources.is_enabled(board.source):
        return Success(data={"enabled": False}, checks=["source_switch_read"])
    limits = board_limits(sources, board.source)
    listings = _listings(board, enabled_profiles(vault))
    moment = clock.now()
    now, today = clock.iso(moment), moment.date()
    redact = IdentityRedactor.for_vault(vault)
    with BrowserFetcher() as browser:
        return _fetch(board, vault, limits, listings, now, today, redact,
                      PoliteFetcher.for_run(BoardSite(board, browser).get),
                      days=asked_days(args))


def _fetch(board: Board, vault: Path, limits: BoardLimits,
           listings: dict[str, set[str]], now: str, today: date,
           redact: IdentityRedactor, fetcher: PoliteFetcher,
           days: int | None = None) -> Success:
    def get(url: str) -> Response:
        try:
            response = fetcher.fetch(url).response
        except BrowserMissing as missing:
            raise _Stopped("E106", f"{board.label} needs the headless browser: {missing}")
        if response is None:
            raise _Stopped("E103", f"{board.label} requests stopped for this run")
        save_raw(vault, today, board.source, url.split("/", 3)[-1],
                 redact.scrub({"url": url, "status": response.status, "body": response.body}))
        _stop_on_failure(board, response, url)
        return response

    sightings: list[Sighting] = []
    skipped: list[dict[str, str]] = []
    not_found: list[str] = []
    stopped: _Stopped | None = None
    new: list[str] = []
    listed: dict[str, dict[str, Any]] = {}  # raw Sightings a listing gave, by job URL
    with State(vault) as state:
        store = PostingStore(vault, state, now, redact)
        try:
            found = _read_listings(board, get, listings, limits.max_pages, not_found,
                                   known=lambda url: state.posting_for(url) is not None,
                                   listed=listed)
            for url, profiles in found.items():
                if state.posting_for(url):
                    store.found_again(url, profiles)
            new = [url for url in found if not state.posting_for(url)]
            for url in new[:limits.max_offers]:
                problem = (_listed_job(listed[url], redact, found[url], sightings,
                                       today, days)
                           if url in listed else
                           _read_job(board, get, url, redact, found[url], sightings,
                                     today, days))
                if problem:
                    skipped.append({"url": url, "detail": problem})
            unreadable = [skip for skip in skipped if skip["detail"] == NO_JOB_POSTING]
            if len(unreadable) >= 2 and not sightings:
                raise _Stopped("E105", f"no {board.label} job page read has a "
                                       f"JobPosting any more ({unreadable[0]['url']})")
        except _Stopped as stop:
            stopped = stop
        per_source = record_sightings(state, store, today, {board.source: sightings})
        store.check()

    data: dict[str, Any] = {
        "enabled": True,
        "sources": per_source,
        "postings": store.summary(),
        "skipped": skipped,
        "queries": [{"url": url, "profiles": sorted(profiles)}
                    for url, profiles in listings.items()],
        "max_offers": limits.max_offers,
        "max_pages": limits.max_pages,
    }
    if days is not None:
        data["days"] = days
    if not_found:
        data["queries_not_found"] = not_found
    if stopped is None and len(new) > limits.max_offers:
        data["offers_left_for_later"] = len(new) - limits.max_offers
    if stopped:
        raise ToolError(stopped.code, stopped.detail, hint=_hint(board, stopped.code), data=data)
    silent = silent_sources(per_source)
    if silent:
        raise ToolError(
            "E104", silent[0]["detail"], data=data,
            hint=f"Report the silent source to the Candidate; check the Profiles' "
                 f"{board.label} queries still match offers. Carry on with the other sources.",
        )
    return Success(
        data=data,
        checks=["sequential_per_host", "robots_txt_paths_only", "each_sighting_has_url",
                "usual_count_compared", "postings_follow_schema", "no_personal_details"],
    )


def _listings(board: Board, profiles: list[Profile]) -> dict[str, set[str]]:
    """Each distinct listing of the enabled Profiles' queries, in Profile then query
    order, with the Profiles that ask for it."""
    listings: dict[str, set[str]] = {}
    for profile in profiles:
        for listing in board.listings(profile):
            listings.setdefault(listing, set()).add(profile.slug)
    return listings


def _read_listings(board: Board, get: Callable[[str], Response],
                   listings: dict[str, set[str]], max_pages: int, not_found: list[str],
                   known: Callable[[str], bool],
                   listed: dict[str, dict[str, Any]]) -> dict[str, set[str]]:
    """Every job URL the listings show, with the Profiles whose listings show it: new
    jobs taken in turn from each listing, newest first, then the known ones. The raw
    Sightings a board gives from its listings go in `listed`."""
    found: dict[str, list[str]] = {listing: [] for listing in listings}
    paging = list(listings)
    for page in range(1, max_pages + 1):
        for listing in list(paging):
            url = board.page_url(listing, page)
            response = get(url)
            body = response.body if isinstance(response.body, str) else ""
            gone = response.status in GONE_STATUSES or board.not_found(body)
            links = None if gone else board.job_links(body)
            if gone:
                if page == 1:
                    not_found.append(listing)
                paging.remove(listing)
                continue
            if links is None:
                if page == 1:
                    raise _Stopped("E105", f"{board.label}'s listing page no longer shows "
                                           f"its job list ({url})")
                paging.remove(listing)
                continue
            listed.update((normalise_url(link), raw)
                          for link, raw in (board.listed_sightings(body) or {}).items())
            fresh = [normalise_url(link) for link in links]
            fresh = [link for link in dict.fromkeys(fresh) if link not in found[listing]]
            found[listing].extend(fresh)
            if not fresh or all(known(link) for link in fresh) or board.last_page(body):
                paging.remove(listing)
    jobs: dict[str, set[str]] = {}
    for url in _in_turn(found):
        jobs[url] = {slug for listing, urls in found.items() if url in urls
                     for slug in listings[listing]}
    return dict(sorted(jobs.items(), key=lambda job: known(job[0])))


def _in_turn(found: dict[str, list[str]]) -> list[str]:
    """Every URL once, one from each listing in turn, each listing's newest first."""
    kept: dict[str, None] = {}
    queues = [list(urls) for urls in found.values()]
    while any(queues):
        for queue in queues:
            while queue and queue[0] in kept:
                queue.pop(0)
            if queue:
                kept[queue.pop(0)] = None
    return list(kept)


def _listed_job(raw: dict[str, Any], redact: IdentityRedactor, profiles: Iterable[str],
                sightings: list[Sighting], today: date | None = None,
                days: int | None = None) -> str | None:
    """Add the Sighting a listing gave, found by `profiles`; returns why it was
    skipped, if it was."""
    published = _PUBLISHED.search(str(raw.get("text") or ""))
    old = too_old(published.group(1) if published else None, today or date.today(), days)
    if old:
        return old
    try:
        sightings.append(normalise(redact.scrub(raw), company_required=False,
                                   profiles=profiles))
    except InvalidSighting as invalid:
        return str(invalid)
    return None


def _read_job(board: Board, get: Callable[[str], Response], url: str,
              redact: IdentityRedactor, profiles: Iterable[str],
              sightings: list[Sighting], today: date | None = None,
              days: int | None = None) -> str | None:
    """Add the job page's Sighting, found by `profiles`; returns why it was skipped, if
    it was."""
    response = get(url)
    if response.status in GONE_STATUSES:
        return f"job no longer on {board.label} (HTTP {response.status})"
    page = response.body if isinstance(response.body, str) else ""
    soup = BeautifulSoup(page, "html.parser")
    node = next(job_posting_nodes(soup), None)
    if node is None:
        return NO_JOB_POSTING
    old = too_old(node.get("datePosted"), today or date.today(), days)
    if old:
        return old
    node = redact.scrub(node)
    raw = job_posting_sighting(node, url, board.source, page_title=board.contract_text(soup),
                               more=board.more_text(node))
    try:
        sightings.append(normalise(raw, company_required=False, profiles=profiles))
    except InvalidSighting as invalid:
        return str(invalid)
    return None


def job_posting_sighting(node: dict[str, Any], url: str, source: str,
                         page_title: str = "", more: Iterable[str] = ()) -> dict[str, Any]:
    """The raw Sighting fields of a schema.org JobPosting found at `url`; `more` are
    parts of the ad beside its description, added after it."""
    description = node.get("description")
    pay = _salary(node.get("baseSalary"))
    contract = _contract(page_title, node.get("employmentType"))
    facts = {
        "Salaire": pay,
        "Expérience": _experience(node.get("experienceRequirements")),
        "Compétences": _joined(node.get("skills")),
        "Secteur": _joined(node.get("industry")) or _joined(node.get("occupationalCategory")),
        "Horaires": _joined(node.get("workHours")),
        "Publiée le": str(node.get("datePosted") or "")[:10],
    }
    text = "\n\n".join(part for part in (
        html_to_text(description) if isinstance(description, str) else "",
        *more,
        "\n".join(f"{name} : {value}" for name, value in facts.items() if value),
    ) if part)
    remote = "full" if "TELECOMMUTE" in str(node.get("jobLocationType") or "") else None
    return {
        "title": node.get("title"),
        "company": _name(node.get("hiringOrganization")),
        "location": _place(node.get("jobLocation")),
        "text": text,
        "url": url,
        "contract": contract,
        "remote": remote,
        "salary": pay or None,
        "source": source,
    }


def _contract(page_title: str, employment_type: Any) -> str | None:
    for pattern, contract in _TITLE_CONTRACT:
        if pattern.search(page_title):
            return contract
    types = employment_type if isinstance(employment_type, list) else [employment_type]
    for kind in types:
        if str(kind).upper() in _EMPLOYMENT_TYPE:
            return _EMPLOYMENT_TYPE[str(kind).upper()]
    return None


def _salary(value: Any) -> str:
    """A schema.org MonetaryAmount as the words find_salary reads ("De 30 000 € à
    35 000 € par an"); empty when it states no amount."""
    if not isinstance(value, dict):
        return ""
    amount = value.get("value")
    amount = amount if isinstance(amount, dict) else {"value": amount}
    low = _number(amount.get("minValue")) or _number(amount.get("value"))
    if low is None:
        return ""
    return pay_words(low, _number(amount.get("maxValue")), str(amount.get("unitText") or ""))


def pay_words(low: float, high: float | None, unit: str) -> str:
    """An amount or a range per schema.org unit (HOUR, DAY, WEEK, MONTH, YEAR) as the
    words find_salary reads: "De 30 000 € à 35 000 € par an", "450 € par jour"."""
    period = _PERIOD.get(unit.upper(), "")
    figures = f"De {_euros(low)} à {_euros(high)}" if high and high != low else _euros(low)
    return f"{figures} {period}".strip()


def _number(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return float(value)
    if isinstance(value, str):
        try:
            number = float(value.replace(",", ".").replace(" ", ""))
        except ValueError:
            return None
        return number if number > 0 else None
    return None


def _euros(amount: float) -> str:
    if amount == int(amount):
        return f"{int(amount):,} €".replace(",", " ")
    return f"{amount:.2f} €".replace(".", ",")


def _experience(value: Any) -> str:
    if isinstance(value, str):
        return value
    months = _number(value.get("monthsOfExperience")) if isinstance(value, dict) else None
    if not months:
        return ""
    years = months / 12
    return f"{years:g} an{'s' if years >= 2 else ''} minimum" if years >= 1 else \
        f"{months:g} mois minimum"


def _name(value: Any) -> str:
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        return str(value.get("name") or "").strip()
    return str(value or "").strip()


def _place(value: Any) -> str:
    places = value if isinstance(value, list) else [value]
    names = []
    for place in places:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, dict):
            town = str(address.get("addressLocality") or "").strip()
            postcode = str(address.get("postalCode") or "").strip()
            name = f"{town} ({postcode})" if town and postcode else town or postcode
        else:
            name = str(address or "").strip()
        if name and name not in names:
            names.append(name)
    return ", ".join(names)


def _joined(value: Any) -> str:
    items = value if isinstance(value, list) else [value]
    return ", ".join(str(item).strip() for item in items
                     if isinstance(item, (str, int, float)) and str(item).strip())


def _stop_on_failure(board: Board, response: Response, url: str) -> None:
    status = response.status
    if status == 429:
        raise _Stopped("E103", f"{board.label} rate limit reached ({url})")
    if status == 403:
        raise _Stopped("E102", f"{board.label} refused access (HTTP 403, {url})")
    if status == 0 or status >= 500:
        raise _Stopped("E101", f"{board.label} could not be read (HTTP {status}, {url})")


def _hint(board: Board, code: str) -> str:
    return {
        "E103": f"{board.label} rate-limited us (429). Do not call it again this run; "
                "retry on a later run. Carry on with the other sources.",
        "E102": f"{board.label} refused access (403). Do not retry; tell the Candidate it "
                "may block automated reads now, and carry on with the other sources.",
        "E101": f"Retry after the wait; {board.label}'s site is down, not the request.",
        "E105": f"Do not retry. Tell the Candidate {board.label}'s pages changed and its "
                "fetcher needs updating. Carry on with the other sources.",
        "E106": f"Do not retry. Tell the Candidate {board.label} needs the headless "
                f"browser: {INSTALL}. Carry on with the other sources.",
    }[code]
