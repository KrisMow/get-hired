"""Alert emails and one parser per platform layout.

A parser claims an email by its sender's domain and returns the raw fields of
each Sighting it lists (title, company, location, url, text, tags). It returns an
empty list when it recognises the sender but not the layout (E105); an email no
parser claims goes to the agent to read.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from email.utils import parseaddr
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag

RawSighting = dict[str, str]


@dataclass(frozen=True)
class Email:
    message_id: str
    sender: str
    subject: str
    date: str
    html: str

    @classmethod
    def from_recording(cls, raw: dict[str, Any]) -> Email:
        return cls(
            message_id=str(raw["id"]), sender=str(raw.get("from", "")),
            subject=str(raw.get("subject", "")), date=str(raw.get("date", "")),
            html=str(raw.get("html", "")),
        )

    def as_dict(self) -> dict[str, str]:
        return asdict(self)

    @property
    def sender_domain(self) -> str:
        return parseaddr(self.sender)[1].rpartition("@")[2].lower()


@dataclass(frozen=True)
class Parser:
    source: str
    domains: tuple[str, ...]
    parse: Callable[[BeautifulSoup], list[RawSighting]]

    def claims(self, email: Email) -> bool:
        domain = email.sender_domain
        return any(domain == known or domain.endswith("." + known) for known in self.domains)

    def sightings(self, email: Email) -> list[RawSighting]:
        found = self.parse(BeautifulSoup(email.html, "html.parser"))
        return [{**raw, "source": self.source} for raw in found]


def parser_for(email: Email) -> Parser | None:
    return next((parser for parser in PARSERS if parser.claims(email)), None)


def readable_text(html: str) -> str:
    """The email as plain text with each link's URL kept, for the agent to read."""
    soup = BeautifulSoup(html, "html.parser")
    for link in soup.find_all("a"):
        href = link.get("href")
        if href:
            link.replace_with(f"{link.get_text(' ', strip=True)} <{href}>")
    lines = (line.strip() for line in soup.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)


# Helpers shared by the parsers


def _text(node: Tag | None, selector: str | None = None) -> str:
    if node is None:
        return ""
    found = node.select_one(selector) if selector else node
    return found.get_text(" ", strip=True) if found is not None else ""


def _href(node: Tag | None) -> str:
    if node is None:
        return ""
    href = node.get("href")
    return href if isinstance(href, str) else ""


def _without_query(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


# One parser per platform layout


def _apec(soup: BeautifulSoup) -> list[RawSighting]:
    sightings = []
    for card in soup.select("tr.offre"):
        link = card.select_one("a.offre-titre")
        sightings.append({
            "title": _text(link),
            "url": _without_query(_href(link)),
            "company": _text(card, ".offre-entreprise"),
            "location": _text(card, ".offre-lieu"),
            "tags": _text(card, ".offre-contrat"),
            "text": _text(card, ".offre-resume"),
        })
    return sightings


def _indeed(soup: BeautifulSoup) -> list[RawSighting]:
    sightings = []
    for card in soup.select("td.job"):
        link = card.select_one("a.jobtitle")
        sightings.append({
            "title": _text(link),
            "url": _indeed_url(_href(link)),
            "company": _text(card, ".company"),
            "location": _text(card, ".location"),
            "text": _text(card, ".snippet"),
        })
    return sightings


def _indeed_url(url: str) -> str:
    """Indeed's click-tracking link (/rc/clk?jk=…) becomes the job's own page."""
    parts = urlsplit(url)
    job_key = parse_qs(parts.query).get("jk")
    if parts.netloc.endswith("indeed.com") and job_key:
        return f"https://fr.indeed.com/viewjob?jk={job_key[0]}"
    return url


def _linkedin(soup: BeautifulSoup) -> list[RawSighting]:
    sightings = []
    for link in soup.find_all("a", href=re.compile(r"linkedin\.com/(comm/)?jobs/view/\d+")):
        job_id = re.search(r"/jobs/view/(\d+)", _href(link))
        cell = link.find_parent("td")
        company, _, location = _text(cell, ".job-meta").partition(" · ")
        sightings.append({
            "title": _text(link, ".job-title") or _text(link),
            "url": f"https://www.linkedin.com/jobs/view/{job_id.group(1)}" if job_id else "",
            "company": company,
            "location": location,
        })
    return sightings


def _wttj(soup: BeautifulSoup) -> list[RawSighting]:
    sightings = []
    for card in soup.select("div.job"):
        link = card.select_one("a.job-link")
        info = _text(card, ".job-info")
        sightings.append({
            "title": _text(link, "h2") or _text(link),
            "url": _without_query(_href(link)),
            "company": _text(card, ".job-company"),
            "location": _location_among(info.split("·")),
            "tags": info,
        })
    return sightings


def _hellowork(soup: BeautifulSoup) -> list[RawSighting]:
    sightings = []
    for card in soup.select("ul.offers > li"):
        link = card.select_one("a")
        sightings.append({
            "title": _text(link, "strong") or _text(link),
            "url": _without_query(_href(link)),
            "company": _text(card, ".company"),
            "location": _text(card, ".city"),
            "tags": _text(card, ".tags"),
        })
    return sightings


_NOT_A_PLACE = re.compile(
    r"\b(cdi|cdd|stage|alternance|freelance|intérim|télétravail|remote|hybride?|full)\b",
    re.IGNORECASE,
)


def _location_among(parts: list[str]) -> str:
    """The first part of a "CDI · Toulouse · Télétravail" line that is a place."""
    places = [part.strip() for part in parts if part.strip() and not _NOT_A_PLACE.search(part)]
    return places[0] if places else ""


PARSERS: tuple[Parser, ...] = (
    Parser("apec_alert", ("apec.fr",), _apec),
    Parser("indeed_alert", ("indeed.com", "indeed.fr"), _indeed),
    Parser("linkedin_alert", ("linkedin.com",), _linkedin),
    Parser("wttj_alert", ("welcometothejungle.com",), _wttj),
    Parser("hellowork_alert", ("hellowork.com",), _hellowork),
)
