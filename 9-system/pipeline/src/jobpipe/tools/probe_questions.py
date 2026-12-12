"""Probe a Profile's own Jev questions against the Candidate's Labels (spec stories 42-43).

    probe_questions --profile <slug> [--question <id>]

Asks every question in the Profile's jev-questions.md (or only --question) about each
Posting labelled under that Profile (`label` set and `label_profile` the slug), one
bundled Jev call per Posting (recording `probe-<slug>-<posting-id>`, saved raw under
9-system/data/raw like every Jev call). Jev reads the Posting only (jobpipe.jev_ask),
under the ids `<slug>__<id>`. A choice question is also asked with its options in the
reverse order (`<slug>__<id>__reordered`), to see whether its answer depends on the
order.

It writes one probe report per question and version into the Profile folder
(layout.probe_report_note, `probe-reports/<id>--v<version>.md`), replacing an earlier
report of the same version. Its frontmatter holds the question as probed (type,
instructions, criteria and their `wording` fingerprint), when, with which model and
over how many Postings, the Labels counted, and `answers_by_label`, per Label:

- a yes/no question: `postings`, `mean_p_yes`, and how many answers were `yes`
  (P(yes) >= 0.5) and `no`;
- a choice: `postings` and how many times each option came top;
- a score: `postings` and `mean_position` (normalised, 0 to 1).

A choice also gets `option_order`: on how many Postings (`stable` of `postings`, and
the `share`) the top option was the same in both orders, and the Postings where it
was not (`unstable`). The body is a table with one row per Posting. Once a report
exists for a question's current version, the question may be promoted to `gate` or
`weight` (jobpipe.profile_questions). Promoted questions are probed too: their probe
report is not required here, so a reworded question can be bumped and probed again.

It changes no Posting. E407 (escalate) when fewer than PROBE_MIN Postings are
labelled under the Profile: nothing is sent. E002 for a Profile folder or question
that does not exist; E003 for a broken question or Jev settings note, or when Jev is not
set up (`jev.enabled: false` in 3-settings/jev.md, or no JEV_API_KEY): a probe needs Jev. E401 (wait) when
Jev errs or answers out of shape: no report is written. The tool's cost is what Jev
reports using.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from jobpipe import clock, layout
from jobpipe.adapters.jev import (
    Answer, ChoiceAnswer, Jev, JevFailed, NoulAnswer, ScoreAnswer,
)
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.jev_ask import JEV_RETRY_AFTER, ask, posting_state
from jobpipe.notes import NoteFormatError, read_note, write_note
from jobpipe.postings import POSTINGS_DIR
from jobpipe.profile_questions import ProfileQuestion, asked_id, load_questions, wording
from jobpipe.questions import Question
from jobpipe.secrets import get_secret
from jobpipe.settings import JEV_NOTE, load_jev_settings
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.triage import LABELS
from jobpipe.vault import vault_root

PROBE_MIN = 15  # Postings labelled under the Profile a probe needs
REORDERED = "__reordered"


def probe(args: argparse.Namespace) -> Success:
    vault = vault_root()
    slug = args.profile
    if not layout.is_profile(vault, slug):
        raise ToolError("E002", f"There is no Profile {slug!r} in {layout.PROFILES}/.",
                        param="profile", hint="Pass the slug of a Profile folder.")
    settings = load_jev_settings(vault)
    probed = load_questions(vault, slug, probed=False)
    if args.question:
        probed = [pq for pq in probed if pq.question.id == args.question]
        if not probed:
            raise ToolError("E002", f"Profile {slug} has no question {args.question!r} in "
                            f"{layout.jev_questions_note(slug)}.", param="question",
                            hint="Pass the id of one of the Profile's own questions.")
    labelled = _labelled(vault, slug)
    if len(labelled) < PROBE_MIN:
        raise ToolError(
            "E407", f"Profile {slug} has {len(labelled)} Postings labelled under it; a "
            f"probe needs {PROBE_MIN}. Nothing was sent to Jev.", param="profile",
            data={"profile": slug, "labelled": len(labelled), "needed": PROBE_MIN},
            hint=f"Ask the Candidate to label more Postings under {slug} in Triage, then "
                 "probe again.")
    key, url = get_secret("JEV_API_KEY"), get_secret("JEV_API_URL")
    if not (settings.enabled and key):
        raise ToolError("E003", f"Jev is not set up (jev.enabled in {JEV_NOTE}, or "
                        "JEV_API_KEY in .env): a probe needs Jev.", param=JEV_NOTE,
                        data={"profile": slug, "field": "jev.enabled"},
                        hint="Ask the Candidate to set Jev up; do not probe another way.")

    moment = clock.now()
    jev = Jev(key, url)
    redact = IdentityRedactor.for_vault(vault)
    asked = [q for pq in probed for q in _asked(slug, pq.question)]
    rows: list[tuple[str, str, dict[str, Answer]]] = []
    cost = 0.0
    for pid, label, front in labelled:
        name = f"probe-{slug}-{pid}"
        reply = ask(vault, moment.date(), jev, redact, settings.model, name,
                    {"posting": posting_state(front)}, asked)
        cost += reply.cost_eur
        try:
            rows.append((pid, label, reply.answers()))
        except JevFailed as failed:
            raise ToolError("E401", f"Jev's answer for {pid} could not be used: {failed}. "
                            "No probe report was written.", posting_id=pid,
                            retry_after=JEV_RETRY_AFTER, cost_eur=round(cost, 10),
                            hint="Wait and run probe_questions again.") from None

    reports = {}
    for pq in probed:
        note = layout.probe_report_note(slug, pq.question.id, pq.version)
        _write_report(vault / note, slug, pq, rows, settings.model, clock.iso(moment))
        reports[pq.question.id] = note
    _check(vault, reports, probed)
    return Success(data={"profile": slug, "postings": len(rows), "reports": reports},
                   cost_eur=round(cost, 10),
                   checks=["one_report_per_question_version"])


def _labelled(vault: Path, slug: str) -> list[tuple[str, str, dict[str, Any]]]:
    """Each Posting labelled under the Profile: (id, Label, frontmatter)."""
    found = []
    for path in sorted((vault / POSTINGS_DIR).glob("*.md")):
        try:
            front, _ = read_note(path)
        except NoteFormatError:
            continue
        label = front.get("label")
        label = "no" if label is False else label  # YAML 1.1 reads a bare `no` as false
        if front.get("label_profile") == slug and label in LABELS and front.get("id"):
            found.append((str(front["id"]), str(label), front))
    return found


def _asked(slug: str, question: Question) -> list[Question]:
    """The question as probed, and a choice again with its options reversed."""
    asked = [Question(asked_id(slug, question.id), question.type, question.instructions,
                      question.criteria, question.use)]
    if question.type == "choice" and isinstance(question.criteria, dict):
        reversed_options = dict(reversed(list(question.criteria.items())))
        asked.append(Question(asked_id(slug, question.id) + REORDERED, "choice",
                              question.instructions, reversed_options, question.use))
    return asked


def _write_report(
    path: Path, slug: str, pq: ProfileQuestion, rows: list[tuple[str, str, dict[str, Answer]]],
    model: str, now: str,
) -> None:
    q = pq.question
    qid = asked_id(slug, q.id)
    answers = [(pid, label, found[qid]) for pid, label, found in rows]
    front: dict[str, Any] = {
        "question": q.id, "version": pq.version, "profile": slug, "type": q.type,
        "instructions": q.instructions, "criteria": q.criteria, "wording": wording(q),
        "probed_at": now, "model": model, "postings": len(rows),
        "labels": dict(Counter(label for _, label, _ in answers)),
        "answers_by_label": {label: _summary(q, [a for _, lab, a in answers if lab == label])
                             for label in LABELS if any(lab == label for _, lab, _ in answers)},
    }
    lines = ["| Posting | Label | Answer |" + (" Reordered |" if q.type == "choice" else ""),
             "|---|---|---|" + ("---|" if q.type == "choice" else "")]
    unstable = []
    for pid, label, answer in answers:
        row = f"| [[{pid}]] | {label} | {_shown(answer)} |"
        if q.type == "choice":
            again = _answer_of(rows, pid, qid + REORDERED)
            row += f" {_shown(again)} |"
            if _shown(again) != _shown(answer):
                unstable.append(pid)
        lines.append(row)
    if q.type == "choice":
        stable = len(answers) - len(unstable)
        front["option_order"] = {"stable": stable, "postings": len(answers),
                                 "share": round(stable / len(answers), 3),
                                 "unstable": unstable}
    path.parent.mkdir(parents=True, exist_ok=True)
    body = (f"\n# Probe of `{q.id}` v{pq.version} ({slug})\n\n"
            "Each answer against the Candidate's Label. Written by probe_questions; "
            "do not edit.\n\n" + "\n".join(lines) + "\n")
    write_note(path, front, body)


def _answer_of(rows: list[tuple[str, str, dict[str, Answer]]], pid: str, qid: str) -> Answer:
    return next(found[qid] for row_pid, _, found in rows if row_pid == pid)


def _summary(q: Question, answers: list[Answer]) -> dict[str, Any]:
    summary: dict[str, Any] = {"postings": len(answers)}
    if q.type == "noul":
        p_yes = [a.p_yes for a in answers if isinstance(a, NoulAnswer)]
        yes = sum(p >= 0.5 for p in p_yes)
        summary.update(mean_p_yes=round(sum(p_yes) / len(p_yes), 3), yes=yes,
                       no=len(p_yes) - yes)
    elif q.type == "choice":
        tops = Counter(a.top for a in answers if isinstance(a, ChoiceAnswer))
        summary.update({option: tops[option] for option in q.criteria})
    else:
        positions = [a.position for a in answers if isinstance(a, ScoreAnswer)]
        summary["mean_position"] = round(sum(positions) / len(positions), 3)
    return summary


def _shown(answer: Answer) -> str:
    if isinstance(answer, NoulAnswer):
        return f"{answer.p_yes:.2f}"
    if isinstance(answer, ChoiceAnswer):
        return answer.top
    return f"{answer.position:.2f}"


def _check(vault: Path, reports: dict[str, str], probed: list[ProfileQuestion]) -> None:
    """Output check: each probed question's report holds its version and wording."""
    for pq in probed:
        front, _ = read_note(vault / reports[pq.question.id])
        if (front.get("version"), front.get("wording")) != (pq.version, wording(pq.question)):
            raise RuntimeError(f"The probe report of {pq.question.id} was not written")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("probe_questions", __doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--question", default=None)
    return parser


TOOL = Tool(name="probe_questions", stage="score", parser=_parser(), handler=probe)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
