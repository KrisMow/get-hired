"""Send the Candidate today's digest: what waits in Triage, in Approval and in
Replies, grouped by Profile (`data.profiles`: the ids waiting under each Profile).

The digest is written to 9-system/digests/<day>.md, then emailed through the Gmail
adapter to the Candidate's own address (`email` in the identity note), and to
no one else. It notifies only: no note is changed. An empty queue still gets a
short digest, so a silent day means the run did not happen.

One email a day: once today's digest note records `sent_at`, a later call sends
nothing and reports `already_sent`.

Dry run (JOBPIPE_DRY_RUN=1): the digest note is written, nothing is sent.
E606 while the kill switch is on. E003 when the identity note has no `email`.
E604 when Gmail refuses the login, E101 when it cannot be reached (the digest
note is written either way).

The output names Posting ids and counts, never the Candidate's address.
"""

from __future__ import annotations

import argparse
import sys
import re
from pathlib import Path
from typing import Any

from jobpipe import clock, runmode
from jobpipe.adapters.gmail import Gmail
from jobpipe.digest import DIGESTS_DIR, Digest, collect
from jobpipe.errors import ToolError
from jobpipe.identity import IDENTITY_NOTE
from jobpipe.notes import NoteFormatError, read_note, write_note
from jobpipe.secrets import get_secret
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def run(args: argparse.Namespace) -> Success:
    vault = vault_root()
    if runmode.kill_switch_on(vault):
        raise ToolError("E606", "The kill switch is on.", param="kill_switch",
                        hint="Stop. No digest was sent; the Candidate turns the switch off.")
    moment = clock.now()
    digest = collect(vault, moment.date())
    path = vault / DIGESTS_DIR / f"{digest.day.isoformat()}.md"
    dry_run = runmode.sending_off()
    data: dict[str, Any] = {
        "digest": path.relative_to(vault).as_posix(), "dry_run": dry_run,
        "triage": [item.id for item in digest.triage],
        "approval": [item.id for item in digest.approval],
        "replies": [item.id for item in digest.replies],
        "profiles": digest.by_profile(),
        "flagged": digest.flagged, "warnings": digest.warnings,
        "sent": False, "already_sent": False,
    }
    _check(digest)
    checks = ["digest_holds_no_email_address"]
    if _sent_at(path):
        data["already_sent"] = True
        return Success(data=data, checks=checks)

    write_note(path, _front(digest, dry_run, None), digest.note_body())
    if dry_run:
        return Success(data=data, checks=checks)

    to = _candidate_address(vault)
    gmail = Gmail(get_secret("GMAIL_ADDRESS"), get_secret("GMAIL_APP_PASSWORD"))
    response = gmail.send([to], digest.subject(), digest.text(), digest.html())
    if response.status in (401, 403):
        raise ToolError("E604", "Gmail refused the login, so the digest was not sent.",
                        param="GMAIL_APP_PASSWORD", data=data,
                        hint="Ask the Candidate to renew the Gmail app password in .env.")
    if response.status != 200:
        raise ToolError("E101", f"Gmail could not send the digest (HTTP {response.status}).",
                        data=data, hint="Do not retry now; the next run sends today's digest.")
    write_note(path, _front(digest, dry_run, clock.iso(moment)), digest.note_body())
    data["sent"] = True
    return Success(data=data, checks=[*checks, "sent_to_the_candidate_only"])


def _check(digest: Digest) -> None:
    """Output check: the digest names no email address (a contact's or the
    Candidate's), so the note and the email hold no personal detail."""
    for text in (digest.note_body(), digest.text(), digest.html(), digest.subject()):
        if _ADDRESS.search(text):
            raise RuntimeError("the digest would hold an email address")


def _front(digest: Digest, dry_run: bool, sent_at: str | None) -> dict[str, Any]:
    return {
        "date": digest.day.isoformat(), "triage": len(digest.triage),
        "approval": len(digest.approval), "replies": len(digest.replies),
        "flagged": digest.flagged,
        "warnings": digest.warnings, "dry_run": dry_run, "sent_at": sent_at,
    }


def _sent_at(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        front, _ = read_note(path)
    except NoteFormatError:
        return None
    sent = front.get("sent_at")
    return str(sent) if sent else None


def _candidate_address(vault: Path) -> str:
    """The Candidate's own address, from the identity note: the only recipient."""
    path = vault / IDENTITY_NOTE
    front: dict[str, Any] = {}
    if path.is_file():
        try:
            front, _ = read_note(path)
        except NoteFormatError:
            front = {}
    address = str(front.get("email") or "").strip()
    if "@" not in address:
        raise ToolError("E003", "The identity note has no `email` to send the digest to.",
                        param=IDENTITY_NOTE,
                        hint="Ask the Candidate to set `email` in their identity note; "
                             "do not read or edit it yourself.")
    return address


def _parser() -> argparse.ArgumentParser:
    return argument_parser("send_digest", __doc__)


TOOL = Tool(name="send_digest", stage="send", parser=_parser(), handler=run)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
