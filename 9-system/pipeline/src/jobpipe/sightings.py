"""Sightings in one common shape, and the URL rules that make them Postings.

A Sighting is one appearance of a job in one source. normalise() turns the raw
fields a parser (or the agent) found into a Sighting, inferring remote, contract
and language when the source did not state them, and reading the pay the ad
states (a source's own `salary` field first, then its text; see salary.py). Two Sightings are the same
Posting when their normalised URLs are equal; the Posting id hashes that URL.

A source that states the Employer may be hidden (France Travail's anonymous
offers) normalises with `company_required=False`: the company is then empty,
and the Posting's Poster type stays `unknown` until it is known.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from jobpipe.salary import Salary, find_salary

REMOTE = ("none", "hybrid", "full", "unknown")
CONTRACT = ("cdi", "cdd", "interim", "freelance", "alternance", "stage", "unknown")
LANGUAGES = ("fr", "en")  # the Posting languages; a Profile has one CV in each
REQUIRED = ("title", "company", "url", "source")
SOURCE_NAME = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
# Sources whose Sighting text is the job ad's whole description: their Postings
# start with `text_status: full` and the full-text fetcher leaves them alone.
# France Travail's detail page loads the description with JavaScript, so fetching
# it would replace the description with the page shell. The job boards (jobpipe.boards)
# take the whole description from the job page's JobPosting (Free-Work: from its API).
FULL_TEXT_SOURCES = frozenset({"france_travail", "hellowork", "meteojob", "free_work",
                               "wttj", "apec"})

# Query parameters that only track the click and never identify the job.
_TRACKING = re.compile(
    r"^(utm_.*|xtor|trk.*|tracking.*|refid|ref|fbclid|gclid|mc_.*|_hs.*|from|tk)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Sighting:
    title: str
    company: str
    location: str
    remote: str
    contract: str
    language: str
    text: str
    url: str
    source: str
    salary: Salary | None = None
    # The Profiles whose queries found it (ADR 0004), sorted; they judge its Posting.
    profiles: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class InvalidSighting(ValueError):
    def __init__(self, problems: dict[str, str]) -> None:
        super().__init__("; ".join(f"{field}: {why}" for field, why in problems.items()))
        self.problems = problems


def normalise(raw: Mapping[str, Any], *, company_required: bool = True,
              profiles: Iterable[str] = ()) -> Sighting:
    """Validate raw fields and return a Sighting found by `profiles`, or raise
    InvalidSighting."""
    problems: dict[str, str] = {}
    fields = {name: _clean(raw.get(name)) for name in
              ("title", "company", "location", "url", "source", "tags")}
    fields["text"] = _clean_text(raw.get("text"))
    for name in REQUIRED:
        if name == "company" and not company_required:
            continue
        if not fields[name]:
            problems[name] = "missing"
    url = fields["url"]
    if url and not _is_web_url(url):
        problems["url"] = "not an http(s) URL"
    if fields["source"] and not SOURCE_NAME.match(fields["source"]):
        problems["source"] = "must be a lower_snake_case source name, e.g. apec_alert"

    clues = " ".join(fields[name] for name in ("title", "location", "tags", "text"))
    stated = {
        "remote": (raw.get("remote"), REMOTE, _infer_remote),
        "contract": (raw.get("contract"), CONTRACT, _infer_contract),
        "language": (raw.get("language"), LANGUAGES, _infer_language),
    }
    chosen: dict[str, str] = {}
    for name, (value, allowed, infer) in stated.items():
        if value in (None, ""):
            chosen[name] = infer(clues)
        elif value in allowed:
            chosen[name] = str(value)
        else:
            problems[name] = f"must be one of {', '.join(allowed)}"
    if problems:
        raise InvalidSighting(problems)
    # The raw text keeps its lines, so a "Salaire : …" line stays a line of its own.
    pay_text = "\n".join(str(raw.get(name) or "") for name in ("tags", "text"))
    stated_pay = raw.get("salary")
    return Sighting(
        title=fields["title"], company=fields["company"], location=fields["location"],
        text=fields["text"], url=normalise_url(url), source=fields["source"], **chosen,
        salary=find_salary(pay_text, chosen["contract"],
                           str(stated_pay) if stated_pay else None),
        profiles=tuple(sorted(set(profiles))),
    )


def normalise_url(url: str) -> str:
    """https, lower-case host, no fragment, no tracking parameters, no trailing slash."""
    parts = urlsplit(url.strip())
    query = sorted(
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _TRACKING.match(key)
    )
    path = parts.path.rstrip("/") or ""
    return urlunsplit(("https", parts.netloc.lower(), path, urlencode(query), ""))


def posting_id(normalised_url: str) -> str:
    return "p-" + hashlib.sha256(normalised_url.encode("utf-8")).hexdigest()[:12]


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _clean_text(value: Any) -> str:
    """Spaces tidied within each line, at most one blank line in a row: the line
    breaks stay, because the requirement extractor reads the ad's bullets as lines."""
    if value is None:
        return ""
    lines = (" ".join(line.split()) for line in str(value).splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _is_web_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _has(text: str, pattern: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def _infer_remote(text: str) -> str:
    if _has(text, r"full[ -]remote|100 ?% (remote|télétravail)|télétravail (complet|total)"
                  r"|fully remote|\bremote\b(?! partiel)"):
        return "full"
    if _has(text, r"hybrid|hybride|télétravail (partiel|fréquent|occasionnel|possible)"
                  r"|jours? de télétravail"):
        return "hybrid"
    if _has(text, r"sur site|on[- ]site|présentiel|pas de télétravail"):
        return "none"
    return "unknown"


def _infer_contract(text: str) -> str:
    for contract, pattern in (
        ("alternance", r"\b(alternance|apprentissage|apprenti)"),
        ("stage", r"\b(stage|stagiaire|internship)\b"),
        ("interim", r"\b(intérim|interim|intérimaire|travail temporaire)\b"),
        ("cdd", r"\bcdd\b"),
        ("cdi", r"\b(cdi|permanent contract)\b"),
        ("freelance", r"\b(freelance|indépendant|portage)\b"),
    ):
        if _has(text, pattern):
            return contract
    return "unknown"


_FRENCH = r"\b(le|la|les|des|du|et|vous|nos|notre|pour|avec|une|h/f)\b"
_ENGLISH = r"\b(the|and|you|our|with|for|team|join|we)\b"


def language_counts(text: str) -> dict[str, int]:
    """How many common French and English words the text holds: a simple FR/EN clue."""
    return {"fr": len(re.findall(_FRENCH, text, re.IGNORECASE)),
            "en": len(re.findall(_ENGLISH, text, re.IGNORECASE))}


def _infer_language(text: str) -> str:
    counts = language_counts(text)
    return "en" if counts["en"] > counts["fr"] else "fr"
