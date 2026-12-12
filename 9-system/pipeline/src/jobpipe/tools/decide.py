"""Set one decision the Candidate makes, as the user guide has them type it in Obsidian.

  jobpipe-decide label --posting-id p-… apply|maybe|no|clear
      A Posting's `label`, only while it is in Triage (status `to_triage`); `clear`
      empties it.
  jobpipe-decide profile --posting-id p-… <slug>
      The `profile` a Posting in Triage is shown and labelled under, only one of the
      Profiles that found it (`found_by`). E405 when it already has an Application
      under another Profile.
  jobpipe-decide application --posting-id p-… <action> [--outcome …]
      An Application's `status`, `rejection_reason` or `outcome`, only from the
      statuses where the guide allows the step:
        approve           to_approve -> status approved (refused while a rejection
                          waits to be processed)
        reject-bad-draft  to_approve or approved -> rejection_reason bad_draft
        reject-bad-fit    to_approve or approved -> rejection_reason bad_fit
        undo-reject       empties a rejection_reason not acted on yet
        sent              approved -> status sent
        in-discussion     sent, followed_up or replied -> status in_discussion
        close             sent, followed_up, replied or in_discussion -> status closed
                          and `outcome` (--outcome offer|rejected|no_reply|withdrawn)

It sets only those properties and appends one `decided` event; the note's body and
every other property are kept. It does not act on the decision: the Triage sweep
(labels, profiles), jobpipe-process-approvals (approvals, rejections, sent) and
jobpipe-track-applications (closes) do, at the next run, exactly as for the same
property typed by hand. Asking for the value the note already holds changes nothing
(`changed: false`).

A Posting is read and written under the `postings` lock the fetches hold, an
Application under the `applications` lock, so two writers never lose each other's
change.

E002 for an unknown value, Posting or Application; E005 for a step the note's current
state does not allow (the detail names what is allowed); the note is then untouched.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobpipe import clock, layout
from jobpipe.applications import APPLICATIONS_DIR
from jobpipe.errors import ToolError
from jobpipe.locks import vault_lock
from jobpipe.notes import NoteFormatError, append_event, read_note, write_note
from jobpipe.postings import POSTINGS_DIR
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.tools.process_approvals import AT_APPROVAL
from jobpipe.tools.track_applications import OUTCOMES
from jobpipe.triage import FLAT_FIELDS, LABELS, SweepResult, application_profile, show_profile
from jobpipe.vault import vault_root

CLEAR = "clear"
IN_TRIAGE = "to_triage"
_POSTING_ID = re.compile(r"p-[0-9a-f]{12}")


@dataclass(frozen=True)
class Step:
    """One step of an Application: the statuses it is allowed from, what it sets and
    the tool that acts on it."""

    allowed_from: tuple[str, ...]
    sets: dict[str, str | None]
    acted_on_by: str | None


_AFTER_SENDING = ("sent", "followed_up", "replied")
STEPS: dict[str, Step] = {
    "approve": Step(("to_approve",), {"status": "approved"}, "jobpipe-process-approvals"),
    "reject-bad-draft": Step(tuple(sorted(AT_APPROVAL, reverse=True)),
                             {"rejection_reason": "bad_draft"}, "jobpipe-process-approvals"),
    "reject-bad-fit": Step(tuple(sorted(AT_APPROVAL, reverse=True)),
                           {"rejection_reason": "bad_fit"}, "jobpipe-process-approvals"),
    "undo-reject": Step(tuple(sorted(AT_APPROVAL, reverse=True)),
                        {"rejection_reason": None}, None),
    "sent": Step(("approved",), {"status": "sent"}, "jobpipe-process-approvals"),
    "in-discussion": Step(_AFTER_SENDING, {"status": "in_discussion"}, None),
    "close": Step((*_AFTER_SENDING, "in_discussion"), {"status": "closed"},
                  "jobpipe-track-applications"),
}


def run(args: argparse.Namespace) -> Success:
    vault = vault_root()
    pid = _posting_id(args.posting_id)
    if args.decision == "application":
        path, lock, acted_on_by = (vault / APPLICATIONS_DIR / f"{pid}.md", "applications",
                                   STEPS[args.action].acted_on_by)
        _check_outcome(args)
    else:
        path, lock, acted_on_by = (vault / POSTINGS_DIR / f"{pid}.md", "postings",
                                   "jobpipe-triage-sweep")
    with vault_lock(vault, lock):
        front, body = _read(path, pid, args.decision)
        wanted = _wanted(args)
        changes = [{"property": key, "old": front.get(key), "new": value}
                   for key, value in wanted.items() if front.get(key) != value]
        if changes:
            _check_allowed(vault, args, front, pid)
            before = dict(front)
            for change in changes:
                front[change["property"]] = change["new"]
            now = clock.iso(clock.now())
            if args.decision == "profile":  # show that Profile's score now, as the sweep would
                show_profile(front, now, SweepResult(), pid)
            append_event(front, now, "decided", ", ".join(
                f"{c['property']}: {c['old'] or 'none'} -> {c['new'] or 'none'}"
                for c in changes))
            write_note(path, front, body)
            _check_written(path, before, body, set(wanted) | _shown_with(args))
    return Success(
        data={"posting_id": pid, "note": path.relative_to(vault).as_posix(),
              "decision": args.decision, "changed": bool(changes), "changes": changes,
              "acted_on_by": acted_on_by},
        checks=["allowed_from_current_state", "only_decided_properties_changed"],
        posting_id=pid,
    )


def _posting_id(given: str) -> str:
    if not _POSTING_ID.fullmatch(given):
        raise ToolError("E002", f"{given!r} is not a Posting id.", param="posting_id",
                        hint="Pass the Posting's id, as in its note's name: p- and 12 "
                             "lowercase hexadecimal characters. Nothing was changed.")
    return given


def _check_outcome(args: argparse.Namespace) -> None:
    if args.action == "close" and args.outcome is None:
        raise ToolError("E002", "close needs an --outcome.", param="outcome",
                        hint="Pass --outcome with one of " + ", ".join(OUTCOMES)
                        + ". Nothing was changed.")
    if args.action != "close" and args.outcome is not None:
        raise ToolError("E002", f"--outcome goes only with close, not {args.action}.",
                        param="outcome", hint="Leave --outcome out. Nothing was changed.")


def _read(path: Path, pid: str, decision: str) -> tuple[dict[str, Any], str]:
    kind, folder = (("Application", APPLICATIONS_DIR) if decision == "application"
                    else ("Posting", POSTINGS_DIR))
    if not path.is_file():
        raise ToolError("E002", f"No {kind} {pid} in {folder}/.", param="posting_id",
                        posting_id=pid,
                        hint=f"Pass the id of a {kind} the vault holds. Nothing was changed.")
    try:
        return read_note(path)
    except NoteFormatError as broken:
        raise ToolError("E005", f"The {kind} note {pid} cannot be read: {broken}",
                        posting_id=pid,
                        hint="Ask the Candidate to fix its properties in Obsidian. Nothing "
                             "was changed.") from broken


def _wanted(args: argparse.Namespace) -> dict[str, Any]:
    """The properties the decision sets, and their new values."""
    if args.decision == "label":
        return {"label": None if args.value == CLEAR else args.value}
    if args.decision == "profile":
        return {"profile": args.slug}
    wanted: dict[str, Any] = dict(STEPS[args.action].sets)
    if args.action == "close":
        wanted["outcome"] = args.outcome
    return wanted


def _check_allowed(vault: Path, args: argparse.Namespace, front: dict[str, Any],
                   pid: str) -> None:
    status = front.get("status")
    if args.decision == "application":
        _check_step(args.action, front, pid)
        return
    what = "A Label" if args.decision == "label" else "The Profile"
    if status != IN_TRIAGE:
        raise ToolError(
            "E005", f"Posting {pid} is {status}, not in Triage: {what.lower()} is set only "
                    f"on a Posting in Triage (status {IN_TRIAGE}).",
            param=args.decision, posting_id=pid,
            hint=f"{what} changes only while the Posting waits in Triage. Nothing was "
                 "changed.")
    if args.decision == "profile":
        _check_profile(vault, args.slug, front, pid)


def _check_profile(vault: Path, slug: str, front: dict[str, Any], pid: str) -> None:
    """The same rule the Triage sweep keeps: a Profile that found the Posting, and not
    another than its Application's."""
    found = sorted({s for s in front.get("found_by") or [] if layout.is_profile(vault, s)})
    if slug not in found:
        raise ToolError(
            "E005", f"Posting {pid} was not found by the Profile {slug}: it can be shown "
                    f"only under " + (", ".join(found) or "no Profile") + ".",
            param="profile", posting_id=pid, data={"allowed": found},
            hint="Pick one of the Profiles that found it. Nothing was changed.")
    exists, under = application_profile(vault, pid)
    if exists and under is not None and under != slug:
        raise ToolError(
            "E405", f"Posting {pid} has an Application under the Profile {under}, so its "
                    f"profile cannot be switched to {slug}.",
            param="profile", posting_id=pid,
            hint="An Application keeps the Profile it was made under. Nothing was changed.")


def _check_step(action: str, front: dict[str, Any], pid: str) -> None:
    step = STEPS[action]
    status = front.get("status")
    if status not in step.allowed_from:
        raise ToolError(
            "E005", f"Application {pid} is {status}: {action} is allowed only from "
                    + " or ".join(step.allowed_from) + ".",
            param="action", posting_id=pid, data={"allowed_from": list(step.allowed_from)},
            hint="Refresh: the Application may have moved on since it was shown. Nothing "
                 "was changed.")
    pending = front.get("rejection_reason")
    if action == "approve" and pending not in (None, ""):
        raise ToolError(
            "E005", f"Application {pid}'s Draft was already rejected ({pending}); the "
                    "rejection is acted on at the next run.",
            param="action", posting_id=pid,
            hint="Wait for the rewrite, or run jobpipe-process-approvals now. Nothing was "
                 "changed.")


def _shown_with(args: argparse.Namespace) -> set[str]:
    """Properties a decision changes besides the ones it sets."""
    if args.decision == "profile":
        return {*FLAT_FIELDS, "flags", "other_profiles"}
    return set()


def _check_written(path: Path, before: dict[str, Any], body: str, owned: set[str]) -> None:
    """Output check: the note on disk has the same body and every property it had,
    with the same value, but the decided ones (and a shown Profile's score) and the events added."""
    front, written = read_note(path)
    if written != body:
        raise RuntimeError(f"{path.name}: the body changed")
    kept = [key for key in before if key not in owned]
    if [key for key in front if key not in owned] != kept:
        raise RuntimeError(f"{path.name}: properties were added, removed or reordered")
    for key in kept:
        if key != "events" and front[key] != before[key]:
            raise RuntimeError(f"{path.name}: {key} changed")
    events = list(before.get("events") or [])
    if front["events"][:len(events)] != events or front["events"][-1]["type"] != "decided":
        raise RuntimeError(f"{path.name}: the events were not kept with one decided event")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("decide", __doc__)
    decisions = parser.add_subparsers(dest="decision", required=True)
    label = decisions.add_parser("label", help="a Posting's Label, in Triage")
    label.add_argument("value", choices=(*LABELS, CLEAR))
    profile = decisions.add_parser("profile", help="the Profile a Posting in Triage is under")
    profile.add_argument("slug")
    application = decisions.add_parser("application", help="a step of an Application")
    application.add_argument("action", choices=tuple(STEPS))
    application.add_argument("--outcome", choices=OUTCOMES, default=None)
    for sub in (label, profile, application):
        sub.add_argument("--posting-id", required=True)
    return parser


TOOL = Tool(name="decide", stage="score", parser=_parser(), handler=run)
# An Application's steps are reported under the send stage, as process_approvals is.
APPLICATION_TOOL = Tool(name="decide", stage="send", parser=_parser(), handler=run)


def tool_for(argv: list[str]) -> Tool:
    return APPLICATION_TOOL if argv[:1] == ["application"] else TOOL


def main() -> None:
    argv = sys.argv[1:]
    sys.exit(tool_for(argv).main(argv))


if __name__ == "__main__":
    main()
