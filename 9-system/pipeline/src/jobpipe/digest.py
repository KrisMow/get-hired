"""The daily digest: what waits in Triage and in Approval, for the Candidate only,
grouped by Profile.

The digest notifies; it never decides. It reads the Posting and Application
notes and writes nothing to them. It is kept as 9-system/digests/<day>.md (gitignored,
wikilinks) and sent as one email (obsidian:// links, which open the note in
the vault from the Candidate's mail client).

Triage: every Posting with status `to_triage`, highest priority (then score)
first. Approval: every Application with status `to_approve` (Follow-ups
included), with:
  - `flagged`: its current Draft went to Approval flagged (`qa_flagged` on the
    Draft): after its third failed QA check (E507), or because Jev was unsure
    about some of its checks (the Draft's `qa_unsure`);
  - `warning`: the Application's `warning` property, set by
    `process_approvals` when another open Application has the same Employer
    and a similar title (a string; a list of strings or mappings with `detail`
    is read too, one line each).
Replies: every Application with status `replied` (track_applications found
the employer's answer), for the Candidate to read and move on.

Grouped by Profile: one section per Profile with something waiting (a Posting
under its `profile`, an Application under its own), paused Profiles included
and marked so, in slug order. Postings no Profile was chosen for yet come last,
under NO_PROFILE. Within a section, only the kinds with something waiting.

Notices come first, every day they hold: PRIVACY_LINE while `agent_privacy: unenforced`
in 3-settings/run.md lets a Harness run that cannot keep agents out of the private files.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote

from jobpipe import layout
from jobpipe.applications import APPLICATIONS_DIR
from jobpipe.drafting import current_kind, draft_entry
from jobpipe.errors import ToolError
from jobpipe.harness import UNENFORCED
from jobpipe.notes import NoteFormatError, read_note
from jobpipe.postings import POSTINGS_DIR
from jobpipe.settings import load_run_settings

DIGESTS_DIR = layout.DIGESTS
TRIAGE_BASE = f"{layout.BASES}/job-postings.base"
APPROVAL_BASE = f"{layout.BASES}/job-applications.base"
FLAGGED_LINE = "flagged: the Draft failed its QA check 3 times (E507); read it closely"
UNSURE_LINE = "flagged: Jev was unsure whether the Draft passes these checks: {}; read it closely"
EMPTY_LINE = "Nothing is waiting in Triage, in Approval or in Replies today."
REPLY_LINE = "reply received: read it, then set the status"
NO_PROFILE = "no Profile yet"
PRIVACY_LINE = ("Privacy is not enforced: `agent_privacy: unenforced` in 3-settings/run.md "
                "lets the agent read your identity note, CV sources and Send packs.")


@dataclass(frozen=True)
class Item:
    note: str  # vault path without .md, e.g. 5-job-postings/<id>
    title: str
    company: str
    details: list[str] = field(default_factory=list)  # short facts on the item's line
    flags: list[str] = field(default_factory=list)  # lines the Candidate must not miss
    flagged: bool = False  # its current Draft went to Approval flagged
    profile: str | None = None  # the Profile it waits under

    @property
    def id(self) -> str:
        return self.note.rsplit("/", 1)[-1]


# One kind of waiting item: its key in the tool output, its heading, its Base.
Kind = tuple[str, str, str]
TRIAGE: Kind = ("triage", "Triage", TRIAGE_BASE)
APPROVAL: Kind = ("approval", "Approval", APPROVAL_BASE)
REPLIES: Kind = ("replies", "Replies", APPROVAL_BASE)
Section = tuple[str, list[Item], str]  # heading, items, the note its link opens


@dataclass(frozen=True)
class Digest:
    day: date
    vault_name: str
    triage: list[Item]
    approval: list[Item]
    replies: list[Item] = field(default_factory=list)
    paused: frozenset[str] = frozenset()  # the vault's paused Profiles
    notices: tuple[str, ...] = ()  # lines shown first, every day they hold

    @property
    def flagged(self) -> int:
        return sum(1 for item in self.approval if item.flagged)

    @property
    def warnings(self) -> int:
        return sum(len(item.flags) for item in self.approval) - self.flagged

    @property
    def empty(self) -> bool:
        return not self.triage and not self.approval and not self.replies

    def subject(self) -> str:
        counts = f"{len(self.triage)} in Triage, {len(self.approval)} in Approval"
        if self.replies:
            counts += f", {len(self.replies)} replied"
        attention = []
        if self.flagged:
            attention.append(f"{self.flagged} flagged")
        if self.warnings:
            attention.append(f"{self.warnings} warning(s)")
        extra = f" ({', '.join(attention)})" if attention else ""
        return f"Job pipeline digest {self.day.isoformat()}: {counts}{extra}"

    def link(self, note: str, ext: str = ".md") -> str:
        return (f"obsidian://open?vault={quote(self.vault_name, safe='')}"
                f"&file={quote(note + ext, safe='')}")

    def by_profile(self) -> dict[str, dict[str, list[str]]]:
        """The ids waiting under each Profile (those with something waiting, slug
        order), by kind. Postings with no Profile are left out."""
        return {
            slug: {key: [item.id for item in items if item.profile == slug]
                   for (key, _, _), items in self._kinds()}
            for slug in self._slugs()
        }

    def groups(self) -> list[tuple[str, list[Section]]]:
        """The digest's Profile sections: the heading, then each kind with something
        waiting under it."""
        wanted: list[tuple[str, str | None]] = [
            (f"{slug} (paused)" if slug in self.paused else slug, slug)
            for slug in self._slugs()]
        if any(not item.profile for _, items in self._kinds() for item in items):
            wanted.append((NO_PROFILE, None))
        groups = []
        for heading, slug in wanted:
            sections = []
            for kind, items in self._kinds():
                mine = [item for item in items if item.profile == slug]
                if mine:
                    sections.append((kind[1], mine, _opens(kind, slug)))
            groups.append((heading, sections))
        return groups

    def note_body(self) -> str:
        """The digest note: the same content with wikilinks."""
        lines = [f"# Digest {self.day.isoformat()}", ""]
        lines += [line for notice in self.notices for line in (f"> **{notice}**", "")]
        if self.empty:
            return "\n".join([*lines, EMPTY_LINE, ""])
        for profile, sections in self.groups():
            lines += [f"## {profile}", ""]
            for heading, items, base in sections:
                lines += [f"### {heading} ({len(items)})", "", f"Open: [[{base}]]", ""]
                for item in items:
                    lines.append(f"- [[{item.note}|{item.title}]]{_rest(item)}")
                    lines += [f"  - **{flag}**" for flag in item.flags]
                lines.append("")
        return "\n".join(lines)

    def text(self) -> str:
        lines = [self.subject(), ""]
        lines += [line for notice in self.notices for line in (f"! {notice}", "")]
        if self.empty:
            return "\n".join([*lines, EMPTY_LINE, "", _footer(), ""])
        for profile, sections in self.groups():
            lines += [f"== {profile} ==", ""]
            for heading, items, base in sections:
                lines += [f"{heading} ({len(items)})", f"Open: {self.link(base, '')}", ""]
                for item in items:
                    lines.append(f"- {item.title}{_rest(item)}")
                    lines += [f"  ! {flag}" for flag in item.flags]
                    lines.append(f"  {self.link(item.note)}")
                lines.append("")
        return "\n".join([*lines, _footer(), ""])

    def html(self) -> str:
        parts = [f"<h2>{escape(self.subject())}</h2>"]
        parts += [f"<p><strong>{escape(notice)}</strong></p>" for notice in self.notices]
        if self.empty:
            parts.append(f"<p>{escape(EMPTY_LINE)}</p>")
        for profile, sections in self.groups():
            parts.append(f"<h3>{escape(profile)}</h3>")
            for heading, items, base in sections:
                parts.append(f'<h4>{escape(heading)} ({len(items)}) · '
                             f'<a href="{escape(self.link(base, ""))}">open</a></h4>')
                parts.append("<ul>")
                for item in items:
                    flags = "".join(f"<br><strong>{escape(flag)}</strong>"
                                    for flag in item.flags)
                    parts.append(f'<li><a href="{escape(self.link(item.note))}">'
                                 f"{escape(item.title)}</a>{escape(_rest(item))}{flags}</li>")
                parts.append("</ul>")
        parts.append(f"<p><small>{escape(_footer())}</small></p>")
        return "\n".join(parts) + "\n"

    def _kinds(self) -> list[tuple[Kind, list[Item]]]:
        return [(TRIAGE, self.triage), (APPROVAL, self.approval), (REPLIES, self.replies)]

    def _slugs(self) -> list[str]:
        return sorted({item.profile for _, items in self._kinds() for item in items
                       if item.profile})


def _opens(kind: Kind, slug: str | None) -> str:
    """What a section's link opens: a Profile's own Triage view (its triage note, which
    the triage sweep writes) for its Triage, else the kind's Base."""
    if kind == TRIAGE and slug is not None:
        return layout.triage_note(slug)
    return kind[2]


def _rest(item: Item) -> str:
    facts = [item.company, *item.details]
    shown = [fact for fact in facts if fact]
    return f" ({', '.join(shown)})" if shown else ""


def _footer() -> str:
    return ("This digest only notifies. Decide in the vault: set the Label in the "
            "Postings Base, the status in the Applications Base.")


def collect(vault: Path, day: date) -> Digest:
    postings = _notes(vault / POSTINGS_DIR)
    triage = sorted(
        (front for front in postings.values() if front.get("status") == "to_triage"),
        key=lambda front: (-_number(front.get("priority"), front.get("score")),
                           -_number(front.get("score")), str(front["_id"])),
    )
    applications = _notes(vault / APPLICATIONS_DIR)
    approval = [(pid, front) for pid, front in applications.items()
                if front.get("status") == "to_approve"]
    replies = [(pid, front) for pid, front in applications.items()
               if front.get("status") == "replied"]
    return Digest(
        day=day, vault_name=vault.name, paused=_paused(vault), notices=_notices(vault),
        triage=[_posting_item(front) for front in triage],
        approval=[_application_item(pid, front, postings.get(pid, {}))
                  for pid, front in approval],
        replies=[_reply_item(pid, front, postings.get(pid, {})) for pid, front in replies],
    )


def _notices(vault: Path) -> tuple[str, ...]:
    try:
        unenforced = load_run_settings(vault).agent_privacy == UNENFORCED
    except ToolError:
        return ()  # the run reports a broken settings note itself
    return (PRIVACY_LINE,) if unenforced else ()


def _paused(vault: Path) -> frozenset[str]:
    """The Profiles whose search note says `enabled: false`, read leniently: the
    digest only names a paused Profile, the tools that use Profiles check them."""
    paused = set()
    for slug in layout.profile_slugs(vault):
        search = vault / layout.search_note(slug)
        try:
            front, _ = read_note(search)
        except (NoteFormatError, OSError):
            continue
        if front.get("enabled") is False:
            paused.add(slug)
    return frozenset(paused)


def _notes(folder: Path) -> dict[str, dict[str, Any]]:
    """Each readable note's frontmatter by file name; unreadable notes are left out
    (the tools that act on them report them)."""
    found = {}
    for path in sorted(folder.glob("*.md")):
        try:
            front, _ = read_note(path)
        except NoteFormatError:
            continue
        found[path.stem] = {**front, "_id": path.stem}
    return found


def _number(*values: Any) -> float:
    for value in values:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return -1.0


def _profile(front: dict[str, Any]) -> str | None:
    profile = front.get("profile")
    return str(profile) if profile else None


def _posting_item(front: dict[str, Any]) -> Item:
    pid = str(front["_id"])
    details = []
    if isinstance(front.get("score"), (int, float)):
        details.append(f"score {front['score']:.2f}")
    if front.get("label"):
        details.append(f"label {front['label']}, applied on the next run")
    return Item(note=f"{POSTINGS_DIR}/{pid}", title=str(front.get("title") or pid),
                company=str(front.get("company_raw") or ""), details=details,
                profile=_profile(front))


def _application_item(pid: str, front: dict[str, Any], posting: dict[str, Any]) -> Item:
    kind = current_kind(front)
    entry = draft_entry(front, kind) or {}
    details = [f"{kind.replace('_', '-')} Draft"]
    if entry.get("format"):
        details[0] += f", {entry['format']}"
    flagged = bool(entry.get("qa_flagged"))
    flags = [_flagged_line(entry)] if flagged else []
    flags += [f"warning: {line}" for line in warning_lines(front)]
    return Item(note=f"{APPLICATIONS_DIR}/{pid}", title=str(posting.get("title") or pid),
                company=str(posting.get("company_raw") or ""), details=details, flags=flags,
                flagged=flagged, profile=_profile(front))


def _reply_item(pid: str, front: dict[str, Any], posting: dict[str, Any]) -> Item:
    return Item(note=f"{APPLICATIONS_DIR}/{pid}", title=str(posting.get("title") or pid),
                company=str(posting.get("company_raw") or ""), details=[REPLY_LINE],
                profile=_profile(front))


def _flagged_line(entry: dict[str, Any]) -> str:
    unsure = entry.get("qa_unsure")
    if isinstance(unsure, list) and unsure:
        return UNSURE_LINE.format(", ".join(str(check) for check in unsure))
    return FLAGGED_LINE


def warning_lines(application: dict[str, Any]) -> list[str]:
    """The Application's `warning` property, one line per warning."""
    warnings = application.get("warning")
    if not warnings:
        return []
    if not isinstance(warnings, list):
        warnings = [warnings]
    lines = []
    for warning in warnings:
        if isinstance(warning, dict):
            text = warning.get("detail") or warning.get("message") or warning.get("type")
        else:
            text = warning
        if text:
            lines.append(str(text))
    return lines
