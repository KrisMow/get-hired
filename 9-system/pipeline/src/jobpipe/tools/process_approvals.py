"""Act on the Application statuses the Candidate set in the Applications Base.

Approval applies to the current Draft (`current_draft`: the latest one not yet
sent), as it stands in the note body, the Candidate's edits included.

`approved`:
  - the Posting gets an implicit `apply` Label (label_source `implicit`,
    label_profile the Application's `profile`), unless it already has a Label;
  - the Draft's send key is recorded in the local database (once per Draft);
  - the Send pack is built in 4-outbox/<posting-id>/<draft kind>/: the
    Draft with the real values from the identity note, and a link to the CV
    file to attach: the Application's Profile's highest version in the Posting's language
    (2-profiles/<profile>/cv/cv--<lang>--v<n>--<date>.pdf, see jobpipe.cv_files),
    or --cv. The CV is linked, never copied. The Application holds the pack's
    path and `cv_file`, and the Draft its approved_at and send_key.
    When the Posting's language has no CV, the Profile's other language is used
    and the Application gets `cv_fallback` (listed under `cv_fallbacks`).
    A CV PDF named any other way is ignored and listed under `cv_errors` with
    the name it should have.
  The status stays `approved` until the Candidate has sent the pack by hand.
  Running again rebuilds the pack only if the Draft or the CV version changed,
  so a new CV version rebuilds every unsent Send pack that uses that language.
`sent`: records sent_at on the current Draft. A Draft the Candidate sent
without approving it here gets its send key now, so the record stays whole.
A sent Follow-up moves the Application on to `followed_up`.

A `rejection_reason` the Candidate set rejects the current Draft (whatever the
status, until it is sent). Each rejection is recorded in `rejections` (ts,
draft, reason) and the reason is cleared:
  `bad_draft`: back to `drafting` with no Label change; the Draft's entry is
    dropped so the rewrite on the next run gets its own QA attempts.
  `bad_fit`: the Application is closed (outcome `withdrawn`) and the Posting
    labelled `no` (label_source `triage`: the Candidate's own judgement), the
    Label counting for the Application's Profile.

Every Application at Approval (`to_approve` or `approved`) gets a `warning`
when another open Application, under any Profile, has the same company SIREN and a similar title
(see jobpipe.same_employer), and loses it once that is no longer so; they are
listed under `warnings`.

Dry run (JOBPIPE_DRY_RUN=1): approved Applications are left as they are (no
Label, send key or Send pack) for the next live run, and listed under
send_packs.skipped_dry_run. E606 while the kill switch is on.

An Application that cannot be handled (no Draft in the body, a placeholder
the identity note cannot fill, a real value typed into the Draft) is left
untouched and listed under `needs_candidate` with the reason, as is one
whose `profile` names no Profile of the vault (E406). A paused Profile's
Applications go through Approval and sending like any other. E509 when an
Application is approved but the Profile has no CV file named by language and
version.

Each Application is read again and handled under the `postings` and `applications`
locks (in that order: jobpipe.locks), so a decision made from the UI while it runs is
acted on or kept, never written over.

Never read a Send pack: it holds the Candidate's personal details.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jobpipe import clock, cv_files, layout, runmode, same_employer, send_pack
from jobpipe.applications import APPLICATION_FIELDS, APPLICATIONS_DIR
from jobpipe.drafting import current_kind, draft_entry, facts_choice, requested_language
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.locks import applications_lock, postings_lock
from jobpipe.notes import NoteFormatError, append_event, check_note, read_note, write_note
from jobpipe.postings import POSTING_FIELDS, POSTINGS_DIR
from jobpipe.send_pack import PackError
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

REJECTION_REASONS = ("bad_draft", "bad_fit")
# Statuses after the current Draft went out: there is no Draft left to reject.
AT_APPROVAL = {"to_approve", "approved"}
AFTER_SENDING = {"sent", "followed_up", "replied", "in_discussion", "closed"}


@dataclass
class Processed:
    built: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    skipped_dry_run: list[str] = field(default_factory=list)
    implicit_labels: list[str] = field(default_factory=list)
    sent: list[str] = field(default_factory=list)
    rejected: dict[str, list[str]] = field(
        default_factory=lambda: {reason: [] for reason in REJECTION_REASONS})
    warnings: dict[str, list[str]] = field(default_factory=dict)
    needs_candidate: dict[str, str] = field(default_factory=dict)
    cv_fallbacks: dict[str, str] = field(default_factory=dict)
    cv_errors: dict[str, str] = field(default_factory=dict)
    unreadable: list[str] = field(default_factory=list)
    packs: list[Path] = field(default_factory=list)
    notes: list[Path] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "send_packs": {"built": self.built, "unchanged": self.unchanged,
                           "skipped_dry_run": self.skipped_dry_run},
            "labels": {"implicit": self.implicit_labels},
            "sent": self.sent,
            "rejections": self.rejected,
            "warnings": self.warnings,
            "needs_candidate": self.needs_candidate,
            "cv_fallbacks": self.cv_fallbacks,
            "cv_errors": self.cv_errors,
            "unreadable": self.unreadable,
        }


class Attachment:
    """The CV each Send pack links: the one given with --cv, else the Profile's
    current CV in the Posting's language (or its other language, flagged)."""

    def __init__(self, vault: Path, slug: str, today: str, given: str | None) -> None:
        self.vault, self.slug, self.today, self.given = vault, slug, today, given
        self.folder = cv_files.cv_folder(vault, slug, today)

    def check(self) -> None:
        """E509 when there is no CV to attach at all."""
        if self.given is not None:
            if (self.vault / self.given).is_file():
                return
        elif self.folder.current:
            return
        directory = layout.cv_dir(self.slug)
        example = f"{directory}/{cv_files.example_name(self.today)}"
        raise ToolError("E509", "There is no CV file to attach.", param="cv",
                        data={"cv_errors": self.folder.errors},
                        hint=f"Ask the Candidate to put their CV PDF in {directory}/, named "
                        f"{cv_files.CV_PATTERN} (for example {example}); nothing was built.")

    def for_posting(self, posting: dict[str, Any]) -> tuple[str, str | None]:
        """The CV link for the Posting, and the fallback flag when the CV or the CV
        facts its Draft cites are not in the Posting's language."""
        wanted = requested_language(posting)
        flags = []
        facts = facts_choice(self.vault, self.slug, wanted)
        if facts is not None and facts.fallback:
            flags.append(cv_files.fallback_text(self.slug, "CV facts", facts))
        if self.given is not None:
            link = send_pack.relative_path(self.vault, self.vault / self.given)
        elif (choice := cv_files.choose(wanted, self.folder.current)) is None:
            link = layout.cv_dir(self.slug)  # dry run only: check() stops a live run first
        else:
            link = self.folder.current[choice.language]
            if choice.fallback:
                flags.insert(0, cv_files.fallback_text(self.slug, "CV", choice))
        return link, " ".join(flags) or None


class Attachments:
    """The Attachment of each Profile, made when an Application under it first needs one."""

    def __init__(self, vault: Path, today: str, given: str | None) -> None:
        self.vault, self.today, self.given = vault, today, given
        self._made: dict[str, Attachment] = {}

    def of(self, slug: str) -> Attachment:
        if slug not in self._made:
            self._made[slug] = Attachment(self.vault, slug, self.today, self.given)
        return self._made[slug]

    def errors(self) -> dict[str, str]:
        """The misnamed CV PDFs of every Profile looked at."""
        return {path: message for attachment in self._made.values()
                for path, message in attachment.folder.errors.items()}


def run(args: argparse.Namespace) -> Success:
    vault = vault_root()
    now = clock.iso(clock.now())
    redact = IdentityRedactor.for_vault(vault)
    if runmode.kill_switch_on(vault):
        raise ToolError("E606", "The kill switch is on.", param="kill_switch",
                        hint="Stop. Nothing was built; the Candidate turns the switch off.")
    dry_run = runmode.sending_off()
    processed = Processed()
    applications = _applications(vault, processed)
    attachments = Attachments(vault, now[:10], args.cv)
    # E509 before anything is built when an approved Application's Profile has no CV.
    approving = {str(front["profile"]) for _, front, _ in applications
                 if front.get("status") == "approved"
                 and front.get("rejection_reason") in (None, "")
                 and layout.is_profile(vault, front.get("profile"))}
    if not dry_run:
        for slug in sorted(approving):
            attachments.of(slug).check()
    values = send_pack.identity_values(vault)
    with State(vault) as state:
        for index, (path, _, _) in enumerate(applications):
            # Both notes it may write, in the lock order; read again under them, as the
            # Candidate may have changed the Application since it was listed.
            with postings_lock(vault), applications_lock(vault):
                try:
                    front, body = read_note(path)
                except (OSError, NoteFormatError):
                    processed.unreadable.append(path.name)
                    continue
                applications[index] = (path, front, body)
                status = front.get("status")
                if front.get("rejection_reason") not in (None, ""):
                    _reject(vault, path, front, body, now, processed)
                elif status == "approved":
                    _approve(vault, path, front, body, values, attachments, state, redact,
                             now, dry_run, processed)
                elif status == "sent":
                    _record_sent(path, front, body, state, now, processed)
    processed.cv_errors = attachments.errors()
    _warn_same_employer(vault, applications, processed)
    _check(vault, processed, redact)
    return Success(
        data={"dry_run": dry_run, **processed.summary()},
        checks=["send_key_recorded_before_send", "no_placeholder_in_send_packs",
                "send_packs_inside_send_pack_area", "notes_hold_no_personal_details",
                "application_follows_schema"],
    )


def _applications(vault: Path, processed: Processed) -> list[tuple[Path, dict[str, Any], str]]:
    found = []
    for path in sorted((vault / APPLICATIONS_DIR).glob("*.md")):
        try:
            front, body = read_note(path)
        except NoteFormatError:
            processed.unreadable.append(path.name)
            continue
        found.append((path, front, body))
    return found


def _current(front: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    kind = current_kind(front)
    return kind, draft_entry(front, kind)


def _approve(
    vault: Path, path: Path, front: dict[str, Any], body: str, values: dict[str, str],
    attachments: Attachments, state: State, redact: IdentityRedactor, now: str, dry_run: bool,
    processed: Processed,
) -> None:
    pid = path.stem
    profile = front.get("profile")
    if not layout.is_profile(vault, profile):
        processed.needs_candidate[pid] = (
            f"E406: its profile ({profile}) names no Profile of the vault; set the Profile it "
            "is made under")
        return
    attachment = attachments.of(str(profile))
    kind, entry = _current(front)
    if entry is None:
        processed.needs_candidate[pid] = f"no {kind} Draft to approve"
        return
    if entry.get("sent_at"):
        processed.needs_candidate[pid] = f"the {kind} Draft was already sent"
        return
    posting_path = vault / POSTINGS_DIR / f"{pid}.md"
    try:
        posting, posting_body = read_note(posting_path)
    except (OSError, NoteFormatError):
        processed.needs_candidate[pid] = "its Posting note is missing or unreadable"
        return
    cv_link, fallback = attachment.for_posting(posting)
    try:
        draft = send_pack.read_draft(body, kind)
        typed = redact.found_in(f"{draft.subject or ''}\n{draft.text}")
        if typed:
            # Keys only, never the values.
            raise PackError("the Draft holds real values (" + ", ".join(typed)
                            + "); use placeholders, the Send pack fills them in")
        text = send_pack.compose_message(draft, values, front, posting, cv_link)
    except PackError as problem:
        processed.needs_candidate[pid] = str(problem)
        return
    if dry_run:
        processed.skipped_dry_run.append(pid)
        return
    folder = send_pack.pack_dir(vault, pid, kind)

    if not posting.get("label"):
        posting["label"] = "apply"
        posting["label_source"] = "implicit"
        posting["label_profile"] = profile  # the Label counts for the Application's Profile
        append_event(posting, now, "labelled", "apply (implicit, approval)")
        write_note(posting_path, posting, posting_body)
        processed.implicit_labels.append(pid)
        processed.notes.append(posting_path)

    entry["send_key"] = state.send_key(pid, kind, now)  # before anything is sent
    changed = send_pack.write_pack(folder, text)
    processed.packs.append(folder)
    (processed.built if changed else processed.unchanged).append(pid)
    if changed or entry.get("approved_at") is None:
        entry["approved_at"] = now  # the approval of what the Send pack now holds
    front["send_pack"] = send_pack.relative_path(vault, folder)
    front["cv_file"] = cv_link
    front["cv_fallback"] = fallback
    if fallback:
        processed.cv_fallbacks[pid] = fallback
    if changed:
        append_event(front, now, "send_pack_built", f"{kind} draft")
    write_note(path, front, body)
    processed.notes.append(path)


def _reject(
    vault: Path, path: Path, front: dict[str, Any], body: str, now: str, processed: Processed,
) -> None:
    pid = path.stem
    reason = front.get("rejection_reason")
    kind, entry = _current(front)
    if reason not in REJECTION_REASONS:
        processed.needs_candidate[pid] = (
            f"rejection reason `{reason}` is not one of " + ", ".join(REJECTION_REASONS))
        return
    if front.get("status") in AFTER_SENDING or (entry or {}).get("sent_at"):
        processed.needs_candidate[pid] = f"the {kind} Draft was already sent; it cannot be rejected"
        return
    if entry is None:
        processed.needs_candidate[pid] = f"no {kind} Draft to reject"
        return
    front["rejections"] = [*(front.get("rejections") or []),
                           {"ts": now, "draft": kind, "reason": reason}]
    front["rejection_reason"] = None
    if reason == "bad_draft":
        # The rewrite starts afresh: its own QA attempts, approval and Send pack.
        front["drafts"] = [d for d in front.get("drafts") or [] if d is not entry]
        if front.get("send_pack") == send_pack.relative_path(
                vault, send_pack.pack_dir(vault, pid, kind)):
            front["send_pack"] = None
        front["status"] = "drafting"
        append_event(front, now, "rejected", f"{kind} draft, bad_draft: to be rewritten")
    else:
        posting_path = vault / POSTINGS_DIR / f"{pid}.md"
        try:
            posting, posting_body = read_note(posting_path)
        except (OSError, NoteFormatError):
            processed.needs_candidate[pid] = "its Posting note is missing or unreadable"
            return
        # The Candidate's own judgement on the job, as in Triage: a calibration signal.
        posting["label"] = "no"
        posting["label_source"] = "triage"
        posting["label_profile"] = front.get("profile")
        append_event(posting, now, "labelled", "no (bad_fit rejection at Approval)")
        write_note(posting_path, posting, posting_body)
        processed.notes.append(posting_path)
        front["status"] = "closed"
        front["outcome"] = "withdrawn"
        append_event(front, now, "rejected", f"{kind} draft, bad_fit: closed")
    write_note(path, front, body)
    processed.rejected[str(reason)].append(pid)
    processed.notes.append(path)


def _warn_same_employer(
    vault: Path, applications: list[tuple[Path, dict[str, Any], str]], processed: Processed,
) -> None:
    """Set (or clear) the same-Employer warning on every Application at Approval."""
    candidacies = [_candidacy(vault, path, front) for path, front, _ in applications]
    for (path, front, _), candidacy in zip(applications, candidacies):
        if candidacy.status not in AT_APPROVAL:
            continue
        overlaps = same_employer.overlapping(candidacy, candidacies)
        by_id = {other.posting_id: other for other in candidacies}
        warning = (same_employer.warning_text(str(candidacy.siren),
                                              [by_id[pid] for pid in overlaps])
                   if overlaps else None)
        if overlaps:
            processed.warnings[candidacy.posting_id] = overlaps
        if front.get("warning") != warning:
            front["warning"] = warning
            with applications_lock(vault):  # set on the note as it is now
                current, current_body = read_note(path)
                current["warning"] = warning
                write_note(path, current, current_body)
            processed.notes.append(path)


def _candidacy(vault: Path, path: Path, front: dict[str, Any]) -> same_employer.Candidacy:
    try:
        posting, _ = read_note(vault / POSTINGS_DIR / f"{path.stem}.md")
    except (OSError, NoteFormatError):
        posting = {}
    siren = posting.get("company_siren")
    return same_employer.Candidacy(
        posting_id=path.stem, status=str(front.get("status") or ""),
        siren=str(siren) if siren else None, title=str(posting.get("title") or ""),
        profile=str(front["profile"]) if front.get("profile") else None)


def _record_sent(
    path: Path, front: dict[str, Any], body: str, state: State, now: str, processed: Processed,
) -> None:
    pid = path.stem
    kind, entry = _current(front)
    if entry is None:
        processed.needs_candidate[pid] = f"marked sent but has no {kind} Draft"
        return
    if entry.get("sent_at"):
        return
    entry["send_key"] = entry.get("send_key") or state.send_key(pid, kind, now)
    entry["sent_at"] = now
    if kind == "follow_up":
        front["status"] = "followed_up"
    append_event(front, now, "sent", f"{kind} draft, sent by hand")
    write_note(path, front, body)
    processed.sent.append(pid)
    processed.notes.append(path)


def _check(vault: Path, processed: Processed, redact: IdentityRedactor) -> None:
    """Output checks: the notes written hold no personal detail (Applications
    also follow the schema), and every Send pack sits in the Send pack area
    with no placeholder left."""
    area = (vault / send_pack.SEND_PACK_AREA).resolve()
    for note in processed.notes:
        if note.parent.name == APPLICATIONS_DIR:
            check_note(note, APPLICATION_FIELDS, "Application", redact.found_in)
        else:
            check_note(note, POSTING_FIELDS, "Posting", redact.found_in)
    for folder in processed.packs:
        if area not in folder.resolve().parents:
            raise RuntimeError(f"a Send pack was written outside {send_pack.SEND_PACK_AREA}")
        if send_pack.has_placeholder((folder / send_pack.MESSAGE).read_text(encoding="utf-8")):
            raise RuntimeError(f"the Send pack in {folder.name} still holds a placeholder")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("process_approvals", __doc__)
    parser.add_argument("--cv", default=None,
                        help="the CV file to attach, relative to the vault (default: the "
                        f"Profile's highest {cv_files.CV_PATTERN} in the Posting's language)")
    return parser


TOOL = Tool(name="process_approvals", stage="send", parser=_parser(), handler=run)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
