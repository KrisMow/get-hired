"""The Profiles screen (`/profiles`, spec §7).

One card per Profile folder: its slug (a link that sets the Profile filter), the
enabled switch (`jobpipe-settings set <search note> enabled`), target roles and town,
its queries per Source, its CV PDFs per language and whether CV facts exist, its
thresholds and pay target, and counts: Postings found, waiting in Triage under it,
Applications. Links open its search, scoring and triage notes in Obsidian.

New Profile (`/profiles/new`): a name, the Candidate's documents (CV, career notes)
and a CV PDF to send per language, uploaded and handed to `jobpipe-profiles add`,
which keeps them private, reads the documents into the background note and records
the Profile as waiting for setup: it shows as its own card until the profile-setup
skill writes it. Remove (`/profiles/remove`, on a Profile's card or a waiting one):
`jobpipe-profiles remove`, after the Candidate types the Profile's name.

Each Profile is loaded on its own, so one the pipeline refuses shows the loader's
error on its card (its search read leniently) and the other cards still show. CV PDFs
are private: they are named from the folder listing (`cv_files.cv_folder`), never
opened.
"""

from __future__ import annotations

import tempfile
from collections import Counter
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse

from jobpipe import clock, cv_files, layout
from jobpipe.errors import ToolError
from jobpipe.profiles import Profile, load_profile
from jobpipe.settings import Queries
from jobpipe.ui import data
from jobpipe.ui.commands import CommandResult, run_command
from jobpipe.ui.screens.triage import IN_TRIAGE, shows_under
from jobpipe.ui.shell import page, render

router = APIRouter()

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # a file; a CV or career document is far smaller
DOCUMENT_TYPES = ".pdf,.docx,.md,.markdown,.txt"


@dataclass(frozen=True)
class Notice:
    ok: bool
    text: str
    hint: str = ""


@dataclass(frozen=True)
class CvLanguage:
    language: str  # "fr"
    name: str  # "French"
    current: str | None  # the current PDF's file name
    versions: int  # well-named PDFs in that language
    facts: bool  # its CV facts note exists


@dataclass(frozen=True)
class Waiting:
    """A Profile asked for in the UI and not set up yet (jobpipe-profiles add)."""
    slug: str
    requested: str
    documents: int
    cv_languages: list[str]


@dataclass
class Card:
    slug: str
    enabled: bool
    town: str = ""
    roles: list[str] = field(default_factory=list)
    queries: list[tuple[str, int]] = field(default_factory=list)  # (Source label, count)
    shortlist: float | None = None
    archive: float | None = None
    pay_target: float | None = None  # None: the pay criterion is off
    cvs: list[CvLanguage] = field(default_factory=list)
    misnamed: list[tuple[str, str]] = field(default_factory=list)  # (file name, error)
    found: int = 0
    in_triage: int = 0
    applications: int = 0
    error: Notice | None = None  # the loader's words when the pipeline refuses it

    @property
    def search_note(self) -> str:
        return layout.search_note(self.slug)

    @property
    def scoring_note(self) -> str:
        return layout.scoring_note(self.slug)

    @property
    def triage_note(self) -> str:
        return layout.triage_note(self.slug)


# ---------- Routes ----------

@router.get("/profiles", response_class=HTMLResponse)
def view(request: Request, added: str | None = None,
         removed: str | None = None) -> HTMLResponse:
    shell = page(request, "profiles")
    found = None
    if added and layout.is_profile_slug(added):
        found = Notice(True, f"Profile {added} is waiting for setup: ask your AI to set "
                             f"up the Profile {added} (profile-setup skill).")
    elif removed and layout.is_profile_slug(removed):
        found = Notice(True, f"Profile {removed} was removed.")
    return render(request, "profiles.html", shell, cards=cards(shell.vault),
                  waiting=waiting(shell.vault), notice=found,
                  document_types=DOCUMENT_TYPES, languages=cv_files.LANGUAGES,
                  language_names=cv_files.LANGUAGE_NAMES)


@router.post("/profiles/new", response_class=HTMLResponse)
async def new_profile(request: Request, slug: Annotated[str, Form()],
                      documents: Annotated[list[UploadFile] | None, File()] = None,
                      cv_fr: Annotated[UploadFile | None, File()] = None,
                      cv_en: Annotated[UploadFile | None, File()] = None) -> HTMLResponse:
    """Save the uploads to a temporary folder and hand them to jobpipe-profiles add."""
    shell = page(request, "profiles")
    slug = slug.strip().lower()
    with tempfile.TemporaryDirectory(prefix="jobpipe-upload-") as folder:
        args = ["add", slug]
        try:
            for number, upload in enumerate(documents or []):
                saved = await _save(upload, Path(folder) / f"doc-{number}")
                if saved:
                    args += ["--file", str(saved)]
            cvs: dict[str, UploadFile | None] = {"fr": cv_fr, "en": cv_en}
            for language, cv in cvs.items():
                saved = await _save(cv, Path(folder) / f"cv-{language}")
                if saved:
                    args += ["--cv", f"{language}={saved}"]
        except _TooBig as big:
            return render(request, "profiles_notice.html", shell, notice=Notice(
                False, f"{big} is larger than {MAX_UPLOAD_BYTES // 1024 // 1024} MB.",
                "Upload a smaller file (a CV or career document is far smaller)."),
                target="new-profile-notice")
        result = run_command(shell.vault, "jobpipe-profiles", *args)
    if not result.ok:
        return render(request, "profiles_notice.html", shell,
                      notice=Notice(False, result.detail, result.hint),
                      target="new-profile-notice")
    return HTMLResponse("", headers={"HX-Redirect": shell.href("/profiles", added=slug)})


@router.post("/profiles/remove", response_class=HTMLResponse)
def remove_profile(request: Request, slug: Annotated[str, Form()]) -> HTMLResponse:
    """Remove a Profile once the Candidate typed its name (hx-prompt)."""
    shell = page(request, "profiles")
    typed = (request.headers.get("HX-Prompt") or "").strip()
    if typed != slug:
        return render(request, "profiles_notice.html", shell, notice=Notice(
            False, f"Profile {slug} was not removed: the name typed was not {slug!r}.",
            "Click Remove again and type the Profile's name exactly."), oob=False)
    result = run_command(shell.vault, "jobpipe-profiles", "remove", slug)
    if not result.ok:
        return render(request, "profiles_notice.html", shell,
                      notice=Notice(False, result.detail, result.hint), oob=False)
    return HTMLResponse("", headers={"HX-Redirect": shell.href(
        "/profiles", removed=slug, profile=None if shell.profile == slug else shell.profile)})


@router.post("/profiles/enabled", response_class=HTMLResponse)
def set_enabled(request: Request, slug: Annotated[str, Form()],
                value: Annotated[str, Form()]) -> HTMLResponse:
    vault: Path = request.app.state.vault
    if layout.is_profile(vault, slug):
        found = notice(run_command(vault, "jobpipe-settings", "set",
                                   layout.search_note(slug), "enabled", value))
    else:
        found = Notice(False, f"There is no Profile {slug!r} in {layout.PROFILES}/.",
                       "Reload the page to see the Profiles the vault has now.")
    shell = page(request, "profiles")  # after the change: the header shows it
    card = next((card for card in cards(shell.vault) if card.slug == slug), None)
    return render(request, "profiles_saved.html", shell, card=card, notice=found)


class _TooBig(Exception):
    pass


async def _save(upload: UploadFile | None, folder: Path) -> Path | None:
    """Write an uploaded file under its own name in `folder`; None when none was
    chosen (a browser sends an empty part for an empty file field)."""
    if upload is None or not upload.filename:
        return None
    name = Path(upload.filename.replace("\\", "/")).name or "document"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    size = 0
    with target.open("wb") as out:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise _TooBig(name)
            out.write(chunk)
    return target if size else None


# ---------- Readers ----------

def waiting(vault: Path) -> list[Waiting]:
    """The Profiles waiting for setup, from their request records."""
    folder = vault / layout.PROFILE_REQUESTS
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = data.json_file(vault, f"{layout.PROFILE_REQUESTS}/{path.name}") or {}
        slug = record.get("slug")
        if not isinstance(slug, str) or not layout.is_profile_slug(slug) \
                or layout.is_profile(vault, slug):
            continue
        languages = record.get("cv_languages")
        documents = record.get("documents")
        found.append(Waiting(
            slug, str(record.get("requested") or "")[:10],
            documents if isinstance(documents, int) else 0,
            [str(item) for item in languages] if isinstance(languages, list) else []))
    return found

def cards(vault: Path) -> list[Card]:
    postings = data.postings(vault)
    applications = data.applications(vault)
    today = clock.now().date().isoformat()
    found = []
    for slug in layout.profile_slugs(vault):
        card = _card(vault, slug)
        _add_cvs(card, vault, today)
        card.found = sum(slug in _list(front.get("found_by")) for front in postings.values())
        card.in_triage = sum(front.get("status") == IN_TRIAGE and shows_under(front, slug)
                             for front in postings.values())
        card.applications = sum(front.get("profile") == slug
                                for front in applications.values())
        found.append(card)
    return found


def _card(vault: Path, slug: str) -> Card:
    try:
        profile = load_profile(vault, slug)
    except ToolError as error:
        return _lenient(vault, slug, Notice(False, error.detail, error.hint or ""))
    scoring = profile.scoring
    return Card(slug=slug, enabled=profile.enabled, town=profile.search.location,
                roles=list(profile.search.target_roles), queries=query_counts(profile),
                shortlist=scoring.shortlist, archive=scoring.archive,
                pay_target=scoring.salary.target_net_monthly if scoring.salary else None)


def _lenient(vault: Path, slug: str, error: Notice) -> Card:
    """A Profile the pipeline refuses, read as its notes stand."""
    search = data.front(vault, layout.search_note(slug)) or {}
    scoring = data.front(vault, layout.scoring_note(slug)) or {}
    roles = search.get("target_roles")
    queries = search.get("queries")
    thresholds = scoring.get("thresholds")
    thresholds = thresholds if isinstance(thresholds, dict) else {}
    salary = scoring.get("salary")
    salary = salary if isinstance(salary, dict) else {}
    return Card(
        slug=slug, enabled=search.get("enabled") is not False,
        town=str(search.get("location") or ""),
        roles=[str(role) for role in roles] if isinstance(roles, list) else [],
        queries=[(data.source_label(str(name)), len(found))
                 for name, found in queries.items() if isinstance(found, list) and found]
        if isinstance(queries, dict) else [],
        shortlist=_number(thresholds.get("shortlist")),
        archive=_number(thresholds.get("archive")),
        pay_target=_number(salary.get("target_net_monthly"))
        if salary.get("enabled") is True else None,
        error=error)


def query_counts(profile: Profile) -> list[tuple[str, int]]:
    """How many queries the Profile sends to each Source, Sources with none left out."""
    return [(data.source_label(source.name), len(getattr(profile.queries, source.name)))
            for source in fields(Queries) if getattr(profile.queries, source.name)]


def _add_cvs(card: Card, vault: Path, today: str) -> None:
    """The CV PDFs from the folder listing (never opened) and the CV facts notes."""
    folder = cv_files.cv_folder(vault, card.slug, today)
    versions: Counter[str] = Counter()
    directory = vault / layout.cv_dir(card.slug)
    for path in directory.glob("cv--*.pdf") if directory.is_dir() else []:
        relative = f"{layout.cv_dir(card.slug)}/{path.name}"
        if relative not in folder.errors:
            versions[path.name.split("--")[1]] += 1
    for language in cv_files.LANGUAGES:
        current = folder.current.get(language)
        facts = (vault / layout.cv_facts_note(card.slug, language)).is_file()
        if current or facts:
            card.cvs.append(CvLanguage(
                language, cv_files.LANGUAGE_NAMES.get(language, language),
                current.rsplit("/", 1)[-1] if current else None, versions[language], facts))
    card.misnamed = [(relative.rsplit("/", 1)[-1], error)
                     for relative, error in folder.errors.items()]


def notice(result: CommandResult) -> Notice:
    if result.ok:
        found = result.data or {}
        note = found.get("note", "")
        return Notice(True, f"Saved to {note}" if found.get("changed", True)
                      else f"Already so in {note}")
    return Notice(False, result.detail, result.hint)


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
        else None

