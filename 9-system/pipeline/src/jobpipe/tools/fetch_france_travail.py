"""France Travail fetcher: today's offers on France Travail's public job search become Postings.

Off by default: it runs only when `sources.france_travail.enabled` is true in
3-settings/sources.md, and otherwise succeeds without a request. Once on, it sends
the queries of every enabled Profile (`queries.france_travail` in its search note;
paused Profiles send none). It reads the public search results page (no
credentials) once per town (`commune`) and site distance (the one nearest to the
Profile's `radius_km`: 0, 5, 10, then every 10 km up to 100; the wider one on a
tie), asking for every domain the Profiles sharing them list (`domaine=F,H,M18`).
Each search reads pages of 100 cards, the last ending at the offer count its
heading states, and keeps each card's id, title, employer, town, contract and
snippet. The publication window follows the last run that read every search page:
the days since it started plus 1, rounded up to the site's 1, 3, 7 or 14, and 14
when there was none or it was longer ago (kept in state.sqlite; the body's
`window` says which was asked and why). `--days N` (or JOBPIPE_FETCH_DAYS, from
jobpipe-run --days) asks for the site's smallest window of at least N days instead
(14 at most); a run asked for a window narrower than its own does not count as a
complete read.

Every page is read, then each card is judged for each Profile of the searches that
listed it before any offer is read (jobpipe.card_filter): a title holding one of the
Profile's `keywords` or `target_roles` is kept in code, and Jev judges the rest, one
Noul per card per Profile, packed into few requests (recording names
france-travail-cards-<n>), keeping a card when P(yes) reaches
`sources.france_travail.card_keep_line` (0.3). A Jev call that fails, or Jev being
off or without a key, keeps every card it would have asked about, and
`card_filter_failed` lists it; a failure is never a "no". The body's `card_filter`
gives per Profile the cards listed, kept by keyword, kept by Jev, kept unjudged and
dropped; what Jev used is the tool's `cost_eur`. Only kept cards are read: each
Sighting, and its Posting's `found_by`, names the Profiles that kept it, and an
offer known from an earlier run gains them without being read again. Up to
`max_offers` (sources note) new offers are read, taken in turn one per Profile, each
Profile's newest first; when the cap leaves kept offers unread, `search_incomplete`
says for which Profiles, and the run does not count as one that read everything.
When a search page after the first cannot be read (5xx or unreachable), the offers
of the pages before are kept and the run succeeds with `search_incomplete` saying
which page failed. For each offer not seen in an earlier run,
it reads the JSON that the site's offer widget loads and turns it into a
Sighting. The Sighting text is the description plus the offer's facts: job
title in France Travail's own words (Métier), sector, contract, salary,
experience, education, hours, travel, qualification, skills, soft skills,
languages, driving licences and benefits. The offer's salary is also the
Sighting's stated pay, from which the Posting's salary fields are worked out. The Posting URL is always the France Travail
offer page, partner offers included. Requests go one at a time, a few seconds
apart.

An offer with an anonymous employer becomes a Sighting with an empty company
(its Poster type stays `unknown`). An offer whose JSON is gone (404) or has
lost its title or description is listed under `skipped`. Errors: E003 when the
France Travail settings or a Profile's queries are invalid; E103 (exit 3, wait) on a 429 and E102
(exit 4, give_up) on a 403, both stopping every request for the run but keeping
the offers already read; E101 (exit 3) when the site is down; E105 (exit 5)
when a search page no longer has its result cards; E104 (exit 5) when no
offers came today although some usually do.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from jobpipe import card_filter, clock, jev_ask
from jobpipe.adapters import Response
from jobpipe.adapters.france_travail import (
    DETAIL_URL, NO_EMPLOYER, PAGE_SIZE, WINDOWS_DAYS, FranceTravail, nearest_distance,
    offer_url, search_url,
)
from jobpipe.adapters.jev import Jev, Reply
from jobpipe.errors import ToolError
from jobpipe.fulltext import PoliteFetcher
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import PostingStore
from jobpipe.raw import save_raw
from jobpipe.profiles import Profile, enabled_profiles
from jobpipe.questions import Question
from jobpipe.secrets import get_secret
from jobpipe.settings import (
    france_travail_card_keep_line, france_travail_max_offers, load_jev_settings, load_sources,
)
from jobpipe.sightings import InvalidSighting, Sighting, normalise, normalise_url
from jobpipe.sourcing import record_sightings, silent_sources
from jobpipe.state import State
from jobpipe.fetch_window import add_days_argument, asked_days
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

SOURCE = "france_travail"
GONE_STATUSES = (204, 404, 410)

_CONTRACT = (
    (re.compile(r"apprentissage|professionnalisation", re.IGNORECASE), "alternance"),
    (re.compile(r"^CDI\b"), "cdi"),
    (re.compile(r"^CDD\b|saisonnier", re.IGNORECASE), "cdd"),
    (re.compile(r"^Intérim\b|travail temporaire", re.IGNORECASE), "interim"),
    (re.compile(r"libéral|franchise", re.IGNORECASE), "freelance"),
)

_HINTS = {
    "E103": "France Travail rate-limited us (429). Do not call it again this run; retry "
            "on a later run. Carry on with the other sources.",
    "E102": "France Travail refused access (403). Do not retry; tell the Candidate it may "
            "block automated reads now, and carry on with the other sources.",
    "E101": "Retry after the wait; France Travail's site is down, not the request.",
    "E105": "Do not retry. Tell the Candidate France Travail's search page changed and the "
            "fetcher needs updating. Carry on with the other sources.",
}


class _Stopped(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


def fetch(args: argparse.Namespace) -> Success:
    vault = vault_root()
    sources = load_sources(vault)
    if not sources.is_enabled(SOURCE):
        return Success(data={"enabled": False}, checks=["source_switch_read"])
    max_offers = france_travail_max_offers(sources)
    keep_line = france_travail_card_keep_line(sources)
    profiles = enabled_profiles(vault)
    moment = clock.now()
    now, today = clock.iso(moment), moment.date()
    redact = IdentityRedactor.for_vault(vault)
    fetcher = PoliteFetcher.for_run(FranceTravail().get)
    asker, unavailable = _jev_asker(vault, today, redact)

    def get(url: str) -> Response:
        response = fetcher.fetch(url).response
        if response is None:
            raise _Stopped("E103", "France Travail requests stopped for this run")
        save_raw(vault, today, SOURCE, url.split("/", 3)[-1],
                 redact.scrub({"url": url, "status": response.status, "body": response.body}))
        _stop_on_failure(response, url)
        return response

    sightings: list[Sighting] = []
    skipped: list[dict[str, str]] = []
    stopped: _Stopped | None = None
    incomplete: list[str] = []
    verdicts = card_filter.Verdicts()
    with State(vault) as state:
        own = _window(state.last_complete_read(SOURCE), today)
        window = _asked_window(asked_days(args), own)
        searches = _searches(profiles, window["days"])
        store = PostingStore(vault, state, now, redact)
        try:
            listed = _cards(get, searches, incomplete)
            verdicts = _judge(listed, searches, profiles, keep_line, asker, unavailable)
            for offer_id, found_by in _to_read(listed, searches, verdicts.kept, max_offers,
                                               state, store, incomplete).items():
                problem = _read_offer(get, offer_id, redact, found_by, sightings)
                if problem:
                    skipped.append({"id": offer_id, "detail": problem})
        except _Stopped as stop:
            stopped = stop
        if not stopped and not incomplete and window["days"] >= own["days"]:
            state.remember_complete_read(SOURCE, now)
        per_source = record_sightings(state, store, today, {SOURCE: sightings})
        store.check()

    cost = round(verdicts.cost_eur, 10)
    data = {
        "enabled": True,
        "sources": per_source,
        "postings": store.summary(),
        "skipped": skipped,
        "window": window,
        "queries": [{**search.as_dict(), "profiles": sorted(found_by)}
                    for search, found_by in searches.items()],
        "max_offers": max_offers,
        "card_filter": verdicts.report,
    }
    if verdicts.failed:
        data["card_filter_failed"] = verdicts.failed
    if incomplete:
        data["search_incomplete"] = "; ".join(incomplete)
    if stopped:
        raise ToolError(stopped.code, stopped.detail, hint=_HINTS[stopped.code], data=data,
                        cost_eur=cost)
    silent = silent_sources(per_source)
    if silent:
        raise ToolError(
            "E104", silent[0]["detail"], data=data, cost_eur=cost,
            hint="Report the silent source to the Candidate; check the France Travail "
                 "settings still match offers. Carry on with the other sources.",
        )
    return Success(
        data=data, cost_eur=cost,
        checks=["sequential_per_host", "no_keyword_search", "each_sighting_has_url",
                "usual_count_compared", "postings_follow_schema", "no_personal_details",
                "cards_filtered_fail_open"],
    )


def _jev_asker(vault: Path, today: date, redact: IdentityRedactor
               ) -> tuple[card_filter.Asker | None, str]:
    """How the card filter asks Jev; None, and why, when Jev is off or has no key."""
    settings = load_jev_settings(vault)
    key = get_secret("JEV_API_KEY")
    if not settings.enabled:
        return None, "Jev is switched off (`jev.enabled` in 3-settings/jev.md)"
    if not key:
        return None, "JEV_API_KEY is not set"
    jev = Jev(key, get_secret("JEV_API_URL"))

    def asker(name: str, state: dict[str, Any], questions: list[Question]) -> Reply:
        return jev_ask.ask(vault, today, jev, redact, settings.model, f"france-travail-{name}",
                           state, questions)
    return asker, ""


def _window(last_complete: str | None, today: date) -> dict[str, Any]:
    """The publication window to ask for, in days, and why: the days since the last
    run that read every search page started, plus 1, rounded up to a window the site
    offers; the widest when there was no such run or it was longer ago."""
    widest = WINDOWS_DAYS[-1]
    if last_complete is None:
        return {"days": widest, "why": "no earlier run read every search page: "
                                       f"the widest window, {widest} days"}
    since = (today - datetime.fromisoformat(last_complete).date()).days
    days = next((window for window in WINDOWS_DAYS if window >= since + 1), widest)
    return {"days": days, "why": f"{since} day{'s' * (since != 1)} since the last run "
                                 f"that read every search page ({last_complete}), plus 1, "
                                 f"rounded up to the site's {days} (at most {widest})"}


def _asked_window(days: int | None, own: dict[str, Any]) -> dict[str, Any]:
    """The window the Candidate asked for (--days), rounded up to one the site offers;
    the fetch's own window when none was asked."""
    if days is None:
        return own
    widest = WINDOWS_DAYS[-1]
    window = next((window for window in WINDOWS_DAYS if window >= days), widest)
    return {"days": window, "why": f"{days} day{'s' * (days != 1)} asked, rounded up to "
                                   f"the site's {window} (at most {widest})"}


@dataclass(frozen=True)
class _Search:
    """One search the site is sent: every domain the Profiles sharing a town and a
    distance list, over the run's publication window."""
    domaines: tuple[str, ...]
    commune: str
    radius_km: int  # the site distance (rayon), from the Profiles' radius_km
    published_within_days: int

    def as_dict(self) -> dict[str, Any]:
        return {**self.__dict__, "domaines": list(self.domaines)}

    def label(self) -> str:
        return (f"{','.join(self.domaines)} around {self.commune} ({self.radius_km} km, "
                f"{self.published_within_days} d)")


def _searches(profiles: list[Profile], within_days: int) -> dict[_Search, set[str]]:
    """One search per town and site distance of the enabled Profiles' queries, in
    Profile then query order, asking for the union of their domains (in code order),
    with the Profiles that share it."""
    places: dict[tuple[str, int], tuple[set[str], set[str]]] = {}
    for profile in profiles:
        rayon = nearest_distance(profile.search.radius_km)
        for query in profile.queries.france_travail:
            domaines, slugs = places.setdefault((query.commune, rayon), (set(), set()))
            domaines.update(query.domaines)
            slugs.add(profile.slug)
    return {_Search(tuple(sorted(domaines)), commune, rayon, within_days): slugs
            for (commune, rayon), (domaines, slugs) in places.items()}


def _cards(get: Any, searches: dict[_Search, set[str]], incomplete: list[str]
           ) -> dict[_Search, dict[str, dict[str, str]]]:
    """Every card of every search, newest first, by offer id. Pages are read in rounds
    over the searches with more (up to the count the heading states, or until a page
    comes short when it states none). A page after the first that the site cannot
    serve ends that search's paging and is noted in `incomplete`."""
    found: dict[_Search, dict[str, dict[str, str]]] = {search: {} for search in searches}
    counts: dict[_Search, int | None] = {}
    paging = {search: 0 for search in searches}  # the next start of searches with more
    while paging:
        for search, start in list(paging.items()):
            del paging[search]
            count = counts.get(search)
            end = start + PAGE_SIZE - 1 if count is None else min(start + PAGE_SIZE, count) - 1
            page = _search_page(get, search, start, end, incomplete)
            if page is None:
                continue
            if start == 0:
                count = counts[search] = page["count"]
            for card in page["cards"]:
                found[search].setdefault(card["id"], card)
            more = start + PAGE_SIZE
            if len(page["cards"]) > end - start and (count is None or more < count):
                paging[search] = more
    return found


def _judge(listed: dict[_Search, dict[str, dict[str, str]]], searches: dict[_Search, set[str]],
           profiles: list[Profile], keep_line: float, asker: card_filter.Asker | None,
           unavailable: str) -> card_filter.Verdicts:
    """Each card judged for each Profile of the searches that listed it."""
    cards: dict[str, dict[str, str]] = {}
    wanting: dict[str, set[str]] = {}
    for search, found in listed.items():
        for offer_id, card in found.items():
            cards.setdefault(offer_id, card)
            wanting.setdefault(offer_id, set()).update(searches[search])
    by_slug = {profile.slug: profile.search for profile in profiles}
    return card_filter.judge(cards, wanting, by_slug, keep_line, asker, unavailable)


def _to_read(listed: dict[_Search, dict[str, dict[str, str]]],
             searches: dict[_Search, set[str]], kept: dict[str, set[str]], max_offers: int,
             state: State, store: PostingStore, incomplete: list[str]) -> dict[str, set[str]]:
    """The kept offers to read, with the Profiles that want each. An offer already a
    Posting gains those Profiles and is not read again. Of the new ones, at most
    `max_offers`, taken in turn one per Profile, each Profile's newest first; the
    Profiles whose kept offers the cap leaves unread are noted in `incomplete`."""
    queues: dict[str, list[str]] = {}
    for search, found in listed.items():
        for offer_id in found:
            if offer_id not in kept:
                continue
            url = normalise_url(DETAIL_URL + offer_id)
            if state.posting_for(url):
                store.found_again(url, kept[offer_id])
                continue
            for slug in sorted(kept[offer_id] & searches[search]):
                queues.setdefault(slug, []).append(offer_id)
    chosen: dict[str, None] = {}
    lanes = [queues[slug] for slug in sorted(queues)]
    while len(chosen) < max_offers and any(lanes):
        for lane in lanes:
            while lane and lane[0] in chosen:
                lane.pop(0)
            if lane and len(chosen) < max_offers:
                chosen[lane.pop(0)] = None
    left = sorted(slug for slug, lane in queues.items() if set(lane) - set(chosen))
    if left:
        unread = len({offer_id for slug in left for offer_id in queues[slug]} - set(chosen))
        incomplete.append(f"max_offers ({max_offers}) reached: {unread} offer"
                          f"{'s' * (unread != 1)} kept for {', '.join(left)} not read")
    return {offer_id: kept[offer_id] for offer_id in chosen}


def _search_page(get: Any, search: _Search, start: int, end: int, incomplete: list[str]
                 ) -> dict[str, Any] | None:
    """One search page's heading count and card records; None when a page after the
    first could not be read (noted in `incomplete`)."""
    url = search_url(search.domaines, search.commune, search.radius_km,
                     search.published_within_days, start, end)
    try:
        body = get(url).body
    except _Stopped as stop:
        if stop.code != "E101" or start == 0:
            raise
        incomplete.append(stop.detail)
        return None
    page = body if isinstance(body, dict) else {}
    cards = [card for card in page.get("cards") or [] if isinstance(card, dict) and card.get("id")]
    count = page.get("count")
    if not cards and start == 0 and count != 0:
        raise _Stopped("E105", f"France Travail's search page has no result cards "
                               f"any more ({url})")
    return {"count": count if isinstance(count, int) else None, "cards": cards}


def _read_offer(get: Any, offer_id: str, redact: IdentityRedactor, profiles: Iterable[str],
                sightings: list[Sighting]) -> str | None:
    """Add the offer's Sighting, found by `profiles`; returns why it was skipped, if it
    was."""
    response = get(offer_url(offer_id))
    if response.status in GONE_STATUSES:
        return f"offer no longer on France Travail (HTTP {response.status})"
    record = redact.scrub(response.body) if isinstance(response.body, dict) else {}
    if not record.get("intituleOffre") or not record.get("descriptif"):
        return "offer JSON layout changed: no title or description"
    try:
        sightings.append(normalise(_raw_sighting(offer_id, record), company_required=False,
                                   profiles=profiles))
    except InvalidSighting as invalid:
        return str(invalid)
    return None


def _stop_on_failure(response: Response, url: str) -> None:
    status = response.status
    if status == 429:
        raise _Stopped("E103", f"France Travail rate limit reached ({url})")
    if status == 403:
        raise _Stopped("E102", f"France Travail refused access (HTTP 403, {url})")
    if status == 0 or status >= 500:
        raise _Stopped("E101", f"France Travail could not be read (HTTP {status}, {url})")


def _raw_sighting(offer_id: str, record: dict[str, Any]) -> dict[str, Any]:
    company = str(_mapping(record.get("etablissement")).get("libelleEnseigne") or "")
    place = _mapping(record.get("lieuTravail"))
    return {
        "title": record.get("intituleOffre"),
        "company": "" if NO_EMPLOYER.match(company) else company,
        "location": place.get("syntheseLieuTravail") or record.get("libelleCodeLieuTravail"),
        "text": "\n\n".join(part for part in (record.get("descriptif"), _facts(record)) if part),
        "url": DETAIL_URL + offer_id,
        "contract": _contract(str(record.get("syntheseContrat") or "")),
        "salary": record.get("salaire"),
        "source": SOURCE,
    }


def _facts(record: dict[str, Any]) -> str:
    """The facts scoring needs that the description may leave out, one line each."""
    experience = _mapping(record.get("experienceProfil"))
    asked = str(experience.get("experience") or "")
    if asked and experience.get("estUneExperienceIndispensable"):
        asked += " (exigée)"
    hours = _mapping(record.get("conditionTravailPoste")).get("listeLibelleTypeHoraire") or []
    lines = {
        "Métier": record.get("appellationRome"),
        "Secteur": record.get("syntheseSecteurActivite"),
        "Contrat": record.get("syntheseContrat"),
        "Salaire": record.get("salaire"),
        "Expérience": asked,
        "Formation": _labels(record.get("listeFormation"), "libelleFormation",
                             "estUneFormationIndispensable"),
        "Horaires": ", ".join(str(hour) for hour in hours if hour),
        "Déplacements": record.get("deplacement"),
        "Qualification": record.get("qualification"),
        "Compétences": _labels(record.get("listeCompetence"), "libelleCompetence"),
        "Savoir-être": _labels(record.get("listeSavoirEtre")),
        "Langues": _labels(record.get("listeLangue"), "libelleLangue",
                           "estUneLangueIndispensable"),
        "Permis": _labels(record.get("listePermis"), "libellePermis",
                          "estUnPermisIndispensable"),
        "Avantages": _labels(record.get("listeAvantages")),
    }
    return "\n".join(f"{name} : {value}" for name, value in lines.items() if value)


def _labels(items: Any, key: str | None = None, required: str | None = None) -> str:
    """A France Travail list as one line: plain strings, or each item's `key`,
    marked "(indispensable)" when the item's `required` flag is set."""
    labels = []
    for item in items if isinstance(items, list) else []:
        if key is None:
            label = str(item or "")
        else:
            entry = _mapping(item)
            label = str(entry.get(key) or "")
            if label and required and entry.get(required):
                label += " (indispensable)"
        if label:
            labels.append(label)
    return ", ".join(labels)


def _contract(summary: str) -> str | None:
    for pattern, contract in _CONTRACT:
        if pattern.search(summary):
            return contract
    return None


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("fetch_france_travail", __doc__)
    add_days_argument(parser)
    return parser


TOOL = Tool(name="fetch_france_travail", stage="sourcing", parser=_parser(), handler=fetch)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
