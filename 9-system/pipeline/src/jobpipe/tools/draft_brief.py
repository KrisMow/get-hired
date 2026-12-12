"""Everything the writer needs for an Application's next Draft, and nothing personal.

Picks the Channel and format by the MVP rules (see jobpipe.drafting): email
only for a contact verified `valid`, otherwise web form; the format from the
Poster type and Channel. Returns them with the Posting's facts, the anonymised
CV facts (the only claims a Draft may make: the Application's Profile's, in the Posting's
language, or in its other language with `cv_fallback` saying so), the placeholders to use instead of
personal details, the application-voice skill and its banned-phrases list, and
after a failed check the failures to fix (qa_feedback). Writes nothing: the
Channel is recorded when write_draft writes the Draft.

Pass --maxlength with a web form field's character limit. E406 when the Application
names no Profile of the vault.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from jobpipe.applications import APPLICATIONS_DIR, profile_of
from jobpipe.drafting import (
    MAX_QA_ATTEMPTS, cv_facts, draft_entry, identity_keys, load_note, placeholders,
    plan_draft, requested_language,
)
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import POSTINGS_DIR
from jobpipe.qa import BANNED_PHRASES, SKILL_DIR
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

POSTING_FACTS = ("title", "company_raw", "poster_type", "location_raw", "remote", "contract",
                 "language", "stack", "url", "text")


def brief(args: argparse.Namespace) -> Success:
    vault = vault_root()
    pid = args.posting_id
    application = load_note(vault / APPLICATIONS_DIR / f"{pid}.md", "Application", "posting_id")
    posting = load_note(vault / POSTINGS_DIR / f"{pid}.md", "Posting", "posting_id")
    planned = plan_draft(application, posting)
    profile = profile_of(vault, application, pid)
    chosen = cv_facts(vault, profile, requested_language(posting))
    entry = draft_entry(application, planned.kind) or {}
    attempts = int(entry.get("qa_attempts") or 0)
    last = (entry.get("qa") or [{}])[-1]
    data: dict[str, Any] = {
        "posting_id": pid,
        "status": application.get("status"),
        "profile": profile,
        "kind": planned.kind,
        "channel": planned.channel,
        "format": planned.format,
        "language": requested_language(posting),
        "maxlength": planned.maxlength(args.maxlength),
        "qa_attempts_left": max(MAX_QA_ATTEMPTS - attempts, 0),
        "qa_feedback": [] if last.get("passed", True) else last.get("failures", []),
        "posting": {key: posting.get(key) for key in POSTING_FACTS},
        "cv_facts": list(chosen.facts.values()),
        "cv_facts_language": chosen.language,
        "cv_fallback": chosen.fallback,
        "placeholders": sorted("{{" + name + "}}" for name in placeholders(identity_keys(vault))),
        "skill": f"{SKILL_DIR}/SKILL.md",
        "banned_phrases": BANNED_PHRASES,
        "write_with": f"write_draft --posting-id {pid} --input <the skill's JSON output>",
    }
    leaked = IdentityRedactor.for_vault(vault).found_in(json.dumps(data, ensure_ascii=False))
    if leaked:
        raise RuntimeError(f"the brief would show personal details: {', '.join(leaked)}")
    return Success(data=data, posting_id=pid,
                   checks=["channel_and_format_by_rule", "no_personal_details"])


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("draft_brief", __doc__)
    parser.add_argument("--posting-id", required=True, help="the Application's Posting id")
    parser.add_argument("--maxlength", type=int, default=None,
                        help="the web form field's character limit")
    return parser


TOOL = Tool(name="draft_brief", stage="draft", parser=_parser(), handler=brief)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
