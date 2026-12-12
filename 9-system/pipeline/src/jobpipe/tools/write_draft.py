"""Write an Application's Draft and run the QA checks on it: code checks, then Jev.

Input (a JSON file, or `-` for stdin): the application-voice skill's output,
  {"format", "language", "subject", "text", "maxlength", "claims":
   [{"claim", "cv_fact_id"}], "hook"?, "notes"?}
`format` must be the one draft_brief gave; `maxlength` is required for a
form_field (a linkedin_note defaults to LinkedIn's limit).

Refused before anything is written (no QA attempt is used):
  E510  the Draft holds a real value from the identity note (use placeholders)
  E505  a claim is not tied to an existing CV fact id of the Application's Profile
        (in the Posting's language, else its other one)
  E406  the Application names no Profile of the vault
  E501  the text is empty
  E002  the Application is not in `drafting`, or the input is malformed
  E401  Jev errs or answers out of shape during its check (wait, then send the
        same Draft again)

A Draft that passes the code checks is then checked by Jev (jobpipe.jev_qa):
claims backed by CV facts (each claim beside the text of its own CV fact), a
specific Posting detail, not sendable unchanged to any company, no generic
flattery. A clear failure joins the rewrite loop; an unsure check flags the
Draft instead. Only the anonymised Draft, the CV facts and the Posting (scrubbed of identity values) are sent; request and answer are saved
under 9-system/data/raw/<day>/jev/. Without Jev (`jev.enabled: false` in 3-settings/jev.md
or no JEV_API_KEY) the code checks decide alone. Jev's failures join the code
check's, under the same rewrite cap.

Otherwise the Draft is written as a section of the Application note body
(`## Draft: initial` or `## Draft: follow-up`), its details go in the
Application's `drafts` property (kind, format, subject, char_count, maxlength,
claims, qa_attempts, qa_flagged, qa_unsure, qa: one result per attempt, its `jev`
part saying whether Jev ran, each check's probability of failing and the checks
Jev was unsure about) and the Channel in
`channel`. Then:
  passed              status `to_approve`, exit 0
  passed, Jev unsure  (a check in Jev's unsure band, none clearly failed) status
                      `to_approve` with qa_flagged true and the unsure checks in
                      the Draft's qa_unsure and in data.unsure, exit 0: no rewrite,
                      the Candidate reads it closely
  failed, attempt 1-2 status stays `drafting`; E502-E506 with every failure
                      and its hint in data.failures: rewrite fixing all of them
  failed, attempt 3   E507: status `to_approve` with qa_flagged true, for the
                      Candidate to decide

The Application is read again and written under the `applications` lock once the
checks are done, so a change made meanwhile (a decision from the UI) is kept.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobpipe import clock, jev_qa
from jobpipe.adapters.jev import Jev, JevFailed
from jobpipe.applications import APPLICATION_FIELDS, APPLICATIONS_DIR, profile_of
from jobpipe.drafting import (
    MAX_QA_ATTEMPTS, DraftPlan, cv_facts, draft_entry, draft_section, identity_keys,
    load_note, placeholders, plan_draft, requested_language, with_draft,
)
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.jev_ask import JEV_RETRY_AFTER, ask
from jobpipe.locks import applications_lock
from jobpipe.notes import append_event, check_note, read_note, write_note
from jobpipe.postings import POSTINGS_DIR
from jobpipe.qa import BANNED_PHRASES, Result, Rules, RulesError
from jobpipe.secrets import get_secret
from jobpipe.settings import load_jev_settings
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root


@dataclass(frozen=True)
class Draft:
    """The skill's output, once its shape is checked."""
    text: str
    subject: str | None
    maxlength: int | None
    claims: list[dict[str, Any]]


def write(args: argparse.Namespace) -> Success:
    vault = vault_root()
    now = clock.iso(clock.now())
    pid = args.posting_id
    app_path = vault / APPLICATIONS_DIR / f"{pid}.md"
    application = load_note(app_path, "Application", "posting_id")
    posting = load_note(vault / POSTINGS_DIR / f"{pid}.md", "Posting", "posting_id")
    if application.get("status") != "drafting":
        raise ToolError(
            "E002", f"Application {pid} is `{application.get('status')}`, not `drafting`.",
            param="posting_id", hint="Only an Application in drafting takes a new Draft.",
        )
    planned = plan_draft(application, posting)
    identity = identity_keys(vault)
    redact = IdentityRedactor.for_vault(vault)
    draft = _read_draft(args.input, planned)
    _refuse_personal_details(draft, redact)
    profile = profile_of(vault, application, pid)
    chosen = cv_facts(vault, profile, requested_language(posting))
    facts = chosen.facts
    _refuse_unbacked_claims(draft.claims, facts)
    rules = _rules(vault)

    previous = draft_entry(application, planned.kind)
    attempt = int(previous.get("qa_attempts") or 0) + 1 if previous else 1
    result = rules.check(draft.text, draft.subject, planned.format, draft.maxlength,
                         placeholders(identity), requested_language(posting))
    jev, cost = _jev_check(vault, profile, f"{pid}-{planned.kind}-{attempt}", draft, facts,
                           posting, result, redact)
    unsure = list(jev.get("unsure") or []) if result.passed else []
    flagged = bool(unsure) or (not result.passed and attempt >= MAX_QA_ATTEMPTS)
    entry = _new_entry(planned, draft, attempt, flagged, unsure, result, jev, previous, now)

    with applications_lock(vault):  # read again: Jev was asked since it was loaded
        front, body = read_note(app_path)
        front["channel"] = planned.channel
        front["cv_fallback"] = chosen.fallback
        front["drafts"] = [*(d for d in front.get("drafts") or []
                             if not (isinstance(d, dict) and d.get("kind") == planned.kind)),
                           entry]
        if result.passed or flagged:
            front["status"] = "to_approve"
        outcome = "qa_flagged" if flagged else ("qa_passed" if result.passed else "qa_failed")
        append_event(front, now, outcome, f"{planned.kind} draft, QA attempt {attempt}"
                     + (f", Jev unsure: {', '.join(entry['qa_unsure'])}" if unsure else ""))
        write_note(app_path, front, with_draft(body, planned.kind, draft.subject, draft.text))
    _check_written(app_path, planned, draft.text, redact)

    data = {
        "posting_id": pid, "kind": planned.kind, "channel": planned.channel,
        "format": planned.format, "char_count": entry["char_count"],
        "maxlength": entry["maxlength"], "qa_attempts": attempt,
        "status": front["status"], "qa_flagged": flagged,
        "failures": [finding.as_dict() for finding in result.failures],
        "warnings": [finding.as_dict() for finding in result.warnings],
        "unsure": [{"check": qid, "fail_p": jev["fail_p"][qid],
                    "detail": f"Jev is unsure whether the Draft passes the "
                              f"{jev_qa.check_name(qid)} check."} for qid in unsure],
    }
    if flagged and not result.passed:
        raise ToolError(
            "E507",
            f"The {planned.kind} Draft failed the QA checks {attempt} times; it goes to "
            "Approval flagged.", data=data, posting_id=pid, cost_eur=cost,
            hint="Stop rewriting. The Candidate decides in the Approval view.",
        )
    if not result.passed:
        first = result.failures[0]
        left = MAX_QA_ATTEMPTS - attempt
        raise ToolError(
            first.code,
            f"The Draft failed {len(result.failures)} QA check(s): "
            + "; ".join(f.rule for f in result.failures) + ".",
            data=data, posting_id=pid, cost_eur=cost,
            hint=f"Rewrite with the application-voice skill, passing data.failures as "
                 f"qa_feedback; fix every one and change little else. {left} rewrite(s) left.",
        )
    return Success(
        data=data, posting_id=pid, cost_eur=cost,
        checks=["no_personal_details", "claims_tied_to_cv_facts", "code_qa_passed",
                ("jev_qa_unsure" if unsure else "jev_qa_passed") if jev["ran"]
                else "jev_qa_skipped",
                "draft_written_to_body", "application_follows_schema"],
    )


def _read_draft(where: str, planned: DraftPlan) -> Draft:
    try:
        raw = sys.stdin.read() if where == "-" else Path(where).read_text(encoding="utf-8")
        payload = json.loads(raw)
    except (OSError, json.JSONDecodeError) as error:
        raise ToolError("E002", f"Could not read the Draft JSON ({type(error).__name__}).",
                        param="input", hint="Pass the skill's JSON output as a file or on stdin.")
    if not isinstance(payload, dict):
        raise ToolError("E002", "The Draft JSON must be an object.", param="input",
                        hint="Pass the skill's JSON output unchanged.")
    fmt = payload.get("format")
    if fmt is not None and fmt != planned.format:
        raise ToolError(
            "E002", f"This Draft must be a {planned.format}, not a {fmt}.", param="format",
            hint=f"Write it in the {planned.format} format (draft_brief gives it), then retry.",
        )
    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolError("E501", "The Draft has no text.", param="text",
                        hint="Return the Draft's full text in `text`.")
    if any(line.startswith("#") for line in text.splitlines()):
        raise ToolError("E002", "The Draft holds a Markdown heading.", param="text",
                        hint="Drafts are plain text: remove the lines starting with #.")
    subject = payload.get("subject")
    if subject is not None and not isinstance(subject, str):
        raise ToolError("E002", "`subject` must be a string or null.", param="subject",
                        hint="Give the email subject as text, or null for a form answer.")
    maxlength = planned.maxlength(payload.get("maxlength"))
    if maxlength is not None and (not isinstance(maxlength, int) or maxlength <= 0):
        raise ToolError("E002", "`maxlength` must be a positive whole number.",
                        param="maxlength", hint="Give the form field's character limit.")
    if maxlength is None and planned.format == "form_field":
        raise ToolError("E002", "A form_field Draft needs the field's maxlength.",
                        param="maxlength", hint="Read the form field's character limit and "
                        "pass it in `maxlength` (use 1000 if the form shows none).")
    claims = payload.get("claims") or []
    if not isinstance(claims, list):
        raise ToolError("E002", "`claims` must be a list.", param="claims",
                        hint='Send [{"claim": "...", "cv_fact_id": "cvf-..."}].')
    _refuse_unbacked_shape(claims)
    return Draft(text=text.strip("\n"), subject=subject or None, maxlength=maxlength,
                 claims=[{"claim": c["claim"], "cv_fact_id": c.get("cv_fact_id")} for c in claims])


def _refuse_personal_details(draft: Draft, redact: IdentityRedactor) -> None:
    found = redact.found_in(json.dumps(
        [draft.subject, draft.text, draft.claims], ensure_ascii=False))
    if found:
        # Name the identity keys only: never the values.
        raise ToolError(
            "E510", f"The Draft holds real values from the identity note ({', '.join(found)}).",
            param="text",
            hint="Replace them with placeholders ({{FIRST_NAME}}, {{FULL_NAME}}, {{EMAIL}}, "
                 "{{PHONE}}…); the Send pack fills them in. Nothing was written.",
        )


def _refuse_unbacked_shape(claims: list[Any]) -> None:
    bad = [f"claims[{index}] is not {{claim, cv_fact_id}}" for index, claim in enumerate(claims)
           if not isinstance(claim, dict) or not isinstance(claim.get("claim"), str)]
    if bad:
        raise _unbacked(bad)


def _refuse_unbacked_claims(claims: list[dict[str, Any]], facts: dict[str, Any]) -> None:
    bad = [f"claims[{index}] «{claim['claim']}» cites {claim['cv_fact_id'] or 'no CV fact'}"
           for index, claim in enumerate(claims) if claim["cv_fact_id"] not in facts]
    if bad:
        raise _unbacked(bad)


def _unbacked(bad: list[str]) -> ToolError:
    return ToolError(
        "E505", "Claims not tied to an existing CV fact: " + "; ".join(bad) + ".",
        param="claims",
        hint="Tie each claim to a CV fact id from draft_brief's cv_facts, or remove the "
             "claim from the text and the list. Nothing was written.",
    )


def _rules(vault: Path) -> Rules:
    try:
        return Rules.for_vault(vault)
    except RulesError as error:
        raise ToolError("E003", f"{BANNED_PHRASES} {error}.", param=BANNED_PHRASES,
                        hint="Restore the application-voice skill's banned-phrases.yaml.") from None


def _jev_check(
    vault: Path, profile: str, name: str, draft: Draft, facts: dict[str, Any],
    posting: dict[str, Any], result: Result, redact: IdentityRedactor,
) -> tuple[dict[str, Any], float]:
    """Run the Jev QA check on a Draft that passed the code checks; its failures are
    added to `result`. Returns what to record (whether it ran, and Jev's answers as the
    probability each check fails) and what the call cost."""
    if not result.passed:
        return {"ran": False, "reason": "code_checks_failed"}, 0.0
    key = get_secret("JEV_API_KEY")
    settings = load_jev_settings(vault)
    if not (settings.enabled and key):
        return {"ran": False, "reason": "jev_unavailable"}, 0.0
    asked = jev_qa.questions(draft.claims)
    reply = ask(vault, clock.now().date(), Jev(key, get_secret("JEV_API_URL")), redact,
                settings.model, f"qa-{name}",
                jev_qa.state(draft.text, draft.subject, draft.claims, facts, posting), asked)
    try:
        judged = jev_qa.judge(asked, reply.answers(), draft.claims, facts)
    except JevFailed as failed:
        raise ToolError(
            "E401", f"The Jev QA check could not run: {failed}.", retry_after=JEV_RETRY_AFTER,
            cost_eur=reply.cost_eur,
            hint="Wait and run write_draft again with the same Draft; nothing was written and "
                 "no QA attempt was used.") from None
    result.failures.extend(judged.findings)
    return {"ran": True, "passed": not judged.findings, "fail_p": judged.fail_p,
            "unsure": judged.unsure}, reply.cost_eur


def _new_entry(
    planned: DraftPlan, draft: Draft, attempt: int, flagged: bool, unsure: list[str],
    result: Result, jev: dict[str, Any], previous: dict[str, Any] | None, now: str,
) -> dict[str, Any]:
    history = list((previous or {}).get("qa") or [])
    history.append({
        "attempt": attempt, "ts": now, "passed": result.passed,
        "failures": [finding.as_dict() for finding in result.failures],
        "warnings": [finding.as_dict() for finding in result.warnings],
        "jev": jev,
    })
    return {
        "kind": planned.kind,
        "format": planned.format,
        "subject": draft.subject,
        "char_count": len(draft.text),
        "maxlength": draft.maxlength,
        "claims": list(draft.claims),
        "qa_attempts": attempt,
        "qa_flagged": flagged,
        "qa_unsure": [jev_qa.check_name(qid) for qid in unsure],
        "qa": history,
        "approved_at": None,
        "sent_at": None,
        "send_key": None,
    }


def _check_written(path: Path, planned: DraftPlan, text: str, redact: IdentityRedactor) -> None:
    """Output check: the note follows the schema, holds no personal detail, and its
    body section holds exactly the Draft that was checked."""
    check_note(path, APPLICATION_FIELDS, "Application", redact.found_in)
    _, body = read_note(path)
    section = draft_section(body, planned.kind)
    if section is None or text.strip("\n") not in section:
        raise RuntimeError(f"{path.name}: the {planned.kind} Draft is not in the note body")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("write_draft", __doc__)
    parser.add_argument("--posting-id", required=True, help="the Application's Posting id")
    parser.add_argument("--input", default="-", help="the Draft JSON file, or - for stdin")
    return parser


TOOL = Tool(name="write_draft", stage="draft_qa", parser=_parser(), handler=write)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
