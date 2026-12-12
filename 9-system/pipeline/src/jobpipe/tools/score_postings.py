"""Score each Posting waiting in Triage with small Jev questions and route it in code.

Profiles (ADR 0004): a Posting is judged by every enabled Profile in its `found_by`
(a paused Profile is skipped; a Posting no enabled Profile found is listed under
`not_scored` as `no_enabled_profile`). Each Profile routes with its own scoring note
(Gate thresholds, weights, shortlist and archive lines, Salary target) and its own
search note (`max_years_required`). The shared parts are worked out once per
Posting: one bundled Jev call holds the shared questions (Gates, Poster type, what
each requirement line is) once, and each Profile's own questions under ids prefixed
by its slug (`<slug>__req_<n>_met`, against `candidate.<slug>.evidence`); the
company lookup happens once, when any Profile is about to shortlist; the Salary
estimate is the Posting's own. The Posting's route is the best over its Profiles
(shortlist > Triage > archive, then priority, then score): that Profile becomes
`profile`, its values fill the flat score fields, `other_profiles` lists the others'
scores (`hybrid 0.62 · btp 0.41`), and every Profile's result (score, route, Gate
answers, `must_cov`/`hard_miss`, unsure Gates, flags, archive reason) is kept under
`profiles`. `data.profiles` gives each Posting's route or archive reason per Profile.
A Profile's own questions (jobpipe.profile_questions, its jev-questions.md) join
the same call as `<slug>__<id>` only when that Profile judges the Posting. A `flag`
question's answer, with its version, goes to `profiles.<slug>.flags` and, for the
chosen Profile, to the flat `flags` text shown in Triage; it never changes a route.
A probed question promoted to `gate` or `weight` routes that Profile only, under its
own id: a Gate beside the shared ones (in `gates`, archiving as its `archive_reason`
when it fails), a weighted term in `score_answers` and the score.
The call is shared, so `jev.enabled` and the pinned `jev.model` are set once for
every Profile, in 3-settings/jev.md. The cost of the one call per
Posting counts once against the run's cost cap, whatever the number of Profiles.

Every Posting in Triage that has no Label and has not been scored yet (or only
the one given with --posting-id) is sent to Jev. So is a Posting already scored, when
an enabled Profile in its `found_by` has not judged it yet (it found the Posting
later, through a new Sighting or a merge of duplicates, or was paused then): only
those Profiles are asked, the earlier judgements under `profiles` are kept, and the
best route is chosen again over all of them. This holds for a Posting in Triage or
archived by its score, never for one with a Label, shortlisted (its Application
exists) or archived as a duplicate, and only when Jev is available. What is sent: only the Posting itself
(jobpipe.jev_ask: title, Poster, location, contract and whatever text it has,
summary or full text, trimmed of boilerplate) and the anonymised CV facts, never a personal detail. Jev answers the
Gates, the fit per requirement and, when poster_type is `unknown`, the Poster type.
The score is the weighted mean of `must_cov` and the salary term (jobpipe.scoring);
E003 when the scoring note weighs anything else, such as a removed question.
The salary criterion, when the scoring note switches it on, comes from the
Posting's salary fields in code; Jev is not asked about pay.
Jev is never asked about distance: every source's search keeps to the search
note's radius_km through the platform's own distance setting. Routing follows
the Profile's scoring note and the too-senior Gate's years follow its search note,
compared in code with the years read from the Posting's title and text (see
jobpipe.scoring and jobpipe.years):

- a failed Gate archives the Posting with that Gate as archive_reason;
- a high priority shortlists it (route `draft`) and creates its one Application;
- a low score archives it as `low_score` (an ESN Posting loses priority, never score);
- three or more clear must-haves missed (`hard_miss`) keep it out of the shortlist;
- a Posting without `must_cov` gets no score (pay alone is never one);
- anything in between, or no score, leaves it in Triage, with its answers shown in
  the Triage view.
  A Gate in the unsure band (see jobpipe.scoring) is also listed under `problems` as E402 (escalate)
  for that Posting: the Candidate decides it in Triage. It never fails the batch.

Enrichment: only a Posting whose score reaches the shortlist line (every Gate
passed) can be changed by its Poster type, so only those are looked up
in the company register, one a second, before routing them for good. The
register's NAF rule (78.10Z cabinet, 78.20Z interim, 62.02A esn) replaces Jev's
Poster type and fills company_siren, naf_code and company_size. A Poster the
register does not know (`not_found`) or cannot answer for (`register_unavailable`:
after a 429 or an outage no more lookups are made this call) keeps Jev's Poster
type; several companies with its name (`ambiguous`) are escalated under
`problems` as E302, never guessed. Outcomes are listed under `data.enrichment`.

Fit per requirement (jobpipe.fit): once anonymise_cv has written the CV facts, the
Posting's requirement lines join the same call, two questions each, and Jev reads
the Profile's anonymised CV facts in the Posting's language (else its other
language) as `candidate.<slug>.evidence` (honest gaps included, nothing on
age or health). `must_cov`, `hard_miss` and `nice_cov` are stored on the Posting as
flat properties; `must_cov` joins the score and `hard_miss` caps the route. Without
CV facts (`data.fit` is `no_cv_facts`) or without requirement lines the Posting has
no `must_cov`: its Gates are still judged, but it waits in Triage unscored.
E404 (escalate) when a CV fact holds a value from the identity note: the tool
stops before anything is sent to Jev.

The Gate probabilities (`gates`), the score terms (`score_answers`), `score`, `confidence`
and `priority` are stored on the Posting. Every Jev request and answer is saved
under 9-system/data/raw/<day>/jev/ as score-<posting-id>, in TypeSafe's own shape
(jobpipe.adapters.jev),
and what Jev reports using is the tool's `cost_eur`.

Jev-unavailable mode (`jev.enabled: false` in 3-settings/jev.md, or no
JEV_API_KEY in .env): Jev is not called, every Posting that passes
the code checks stays in Triage and no score is recorded; no other score is
used instead. Each such Posting is written with route `triage` and status
`to_triage` (a Posting still `new` included). Postings held back (text_status `held_back`) or without any text
are never scored and are listed under `not_scored`.

Each result is written under the `postings` lock onto the Posting as it is then, so a
change made while Jev was asked (a new Sighting, a decision from the UI) is kept. A
Posting the Candidate labelled meanwhile is left to their Label, unscored, and listed
under `not_scored` as `labelled`.

E401 (wait) when Jev errs or answers out of shape: the Posting it was scoring
and those after it stay in Triage unscored; what was done is in `data`.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from dataclasses import dataclass
from typing import Any

from jobpipe import clock, fit, layout
from jobpipe.adapters.jev import Jev, JevFailed
from jobpipe.applications import ApplicationStore
from jobpipe.cv_files import LANGUAGES, choose
from jobpipe.drafting import cv_facts, requested_language
from jobpipe.duplicates import DUPLICATE
from jobpipe.enrichment import PacedRegister, apply
from jobpipe.errors import ToolError
from jobpipe.identity import IdentityRedactor
from jobpipe.jev_ask import JEV_RETRY_AFTER, ask, posting_state
from jobpipe.locks import postings_lock
from jobpipe.notes import NoteFormatError, append_event, read_note, rebase, write_note
from jobpipe.postings import POSTINGS_DIR
from jobpipe.profile_questions import asked_id, flag_text, flags, promoted
from jobpipe.profiles import Profile, enabled_profiles
from jobpipe.scoring import (
    ROUTE_STATUS, Routed, best, other_profiles, poster_type_decides, questions, route,
    salary_fit, settle, unknown_weights,
)
from jobpipe.secrets import get_secret
from jobpipe.settings import load_jev_settings
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root
from jobpipe.years import Years, years_required

Evidence = dict[str, list[str]]  # language -> a Profile's `candidate.<slug>.evidence`


@dataclass
class _Judged:
    """One Profile's judgement of a Posting: its routing, its fit per requirement and
    the answers to its own `flag` questions (shown, never routed)."""
    routed: Routed
    measured: fit.Fit | None
    flags: dict[str, Any]


def score(args: argparse.Namespace) -> Success:
    vault = vault_root()
    moment = clock.now()
    now = clock.iso(moment)
    judges = {profile.slug: profile for profile in enabled_profiles(vault)}
    for profile in judges.values():
        _check_weights(profile)
    settings = load_jev_settings(vault)
    model = settings.model
    redact = IdentityRedactor.for_vault(vault)
    key, url = get_secret("JEV_API_KEY"), get_secret("JEV_API_URL")
    available = settings.enabled and bool(key)
    evidence = {slug: _evidence(vault, slug, redact) for slug in judges} if available else {}

    result: dict[str, Any] = {
        "mode": "jev" if available else "jev_unavailable",
        "fit": "per_requirement" if any(evidence.values()) else "no_cv_facts",
        "shortlisted": [], "triage": [], "archived": {}, "not_scored": {}, "problems": [],
        "profiles": {},
        "enrichment": {"enriched": [], "not_found": [], "ambiguous": [],
                       "register_unavailable": []},
    }
    waiting = _waiting(vault, args.posting_id, result, judges, available)
    jev = Jev(key, url)
    register = PacedRegister()
    cost = 0.0
    stopped: ToolError | None = None
    with State(vault) as state:
        applications = ApplicationStore(vault, state, now, redact)
        for path, front, body, pending in waiting:
            pid = str(front["id"])
            read = (copy.deepcopy(front), body)
            if not available:
                _to_triage(vault, path, read, now)
                result["triage"].append(pid)
                continue
            judging = [judges[slug] for slug in pending]
            try:
                fresh, spent = _ask(vault, moment.date(), jev, front, judging, model, redact,
                                    evidence)
            except ToolError as error:
                stopped = error
                break
            cost += spent
            if any(poster_type_decides(judgement.routed, judges[slug].scoring)
                   for slug, judgement in fresh.items()):
                _enrich(vault, moment.date(), register, front, fresh, judges, now, result)
            judged = {**_earlier(front), **fresh}
            chosen = best({slug: judgement.routed for slug, judgement in judged.items()})
            recorded = _record(vault, path, read, front, judged, chosen, now)
            if recorded is None:
                result["not_scored"][pid] = "labelled"
                continue
            front = recorded
            routed = judged[chosen].routed
            result["profiles"][pid] = {slug: judgement.routed.archive_reason
                                       or judgement.routed.route
                                       for slug, judgement in judged.items()}
            if routed.status == "shortlisted":
                result["shortlisted"].append(pid)
                applications.ensure_for(front, "score")
            elif routed.status == "archived":
                result["archived"].setdefault(routed.archive_reason, []).append(pid)
            else:
                result["triage"].append(pid)
            if routed.unsure_gates:
                result["problems"].append(_unsure_gate(pid, routed.unsure_gates))
        result["applications"] = {"created": applications.created}
        result["problems"].extend(applications.problems())
        applications.check()
    _check(vault, result)
    if stopped is not None:
        stopped.data = result
        stopped.cost_eur = round(cost + stopped.cost_eur, 10)
        raise stopped
    return Success(
        data=result, cost_eur=round(cost, 10),
        checks=["no_personal_detail_sent_to_jev", "routed_by_scoring_note",
                "one_application_per_shortlisted_posting", "no_score_without_jev"],
    )


def _check_weights(profile: Profile) -> None:
    """E003 when a Profile's scoring note weighs a term the score does not use."""
    unknown = unknown_weights(profile.scoring, questions(ask_poster_type=True))
    if unknown:
        note = layout.scoring_note(profile.slug)
        raise ToolError("E003", f"Profile {profile.slug}: settings note {note} weighs "
                        f"{unknown}, which the score does not use (it weighs `must_cov`).",
                        param=note, data={"profile": profile.slug, "field": "weights"},
                        hint=f"Ask the Candidate to fix {note}; do not edit it yourself.")


def _waiting(
    vault: Path, only: str | None, result: dict[str, Any], judges: dict[str, Profile],
    available: bool,
) -> list[tuple[Path, dict[str, Any], str, list[str]]]:
    """Postings without a Label that pass the code checks, each with the enabled
    Profiles of its `found_by` that have not judged it yet (in slug order): one in
    Triage not yet scored, or, when Jev is available, one already scored, in Triage or
    archived by its score, that such a Profile found later."""
    waiting = []
    for path in sorted((vault / POSTINGS_DIR).glob("*.md")):
        try:
            front, body = read_note(path)
        except NoteFormatError:
            continue
        pid = front.get("id")
        if not pid or (only and pid != only) or front.get("label"):
            continue
        scored = any(isinstance(e, dict) and e.get("type") == "scored"
                     for e in front.get("events") or [])
        pending = sorted(set(front.get("found_by") or []) & set(judges)
                         - set(front.get("profiles") or {}))
        if scored:
            if available and pending and _open_to_more_profiles(front):
                waiting.append((path, front, body, pending))
            continue
        if front.get("status") not in ("new", "to_triage"):
            continue
        if front.get("text_status") == "held_back":
            result["not_scored"][pid] = "held_back"
        elif not str(front.get("text") or "").strip():
            result["not_scored"][pid] = "no_text"
        elif not pending:
            result["not_scored"][pid] = "no_enabled_profile"
        else:
            waiting.append((path, front, body, pending))
    return waiting


def _open_to_more_profiles(front: dict[str, Any]) -> bool:
    """A scored Posting another Profile's judgement can still move: in Triage, or
    archived by its score (not as a duplicate). A shortlisted one has its Application."""
    status = front.get("status")
    return status == ROUTE_STATUS["triage"] or (
        status == ROUTE_STATUS["archive"] and front.get("archive_reason") != DUPLICATE)


def _earlier(front: dict[str, Any]) -> dict[str, _Judged]:
    """The judgements the Posting's `profiles` map keeps from earlier runs."""
    earlier = {}
    for slug, entry in (front.get("profiles") or {}).items():
        if not isinstance(entry, dict):
            continue
        routed = Routed(
            route=str(entry.get("route") or "triage"),
            archive_reason=entry.get("archive_reason"),
            gates=dict(entry.get("gates") or {}),
            score_answers=dict(entry.get("score_answers") or {}),
            score=entry.get("score"), confidence=entry.get("confidence"),
            priority=entry.get("priority"),
            unsure_gates=list(entry.get("unsure_gates") or []),
            hard_miss=int(entry.get("hard_miss") or 0))
        measured = (fit.Fit(entry.get("must_cov"), int(entry.get("hard_miss") or 0),
                            entry.get("nice_cov"))
                    if any(entry.get(key) is not None for key in FIT_FIELDS) else None)
        earlier[str(slug)] = _Judged(routed, measured, dict(entry.get("flags") or {}))
    return earlier


def _evidence(vault: Path, slug: str, redact: IdentityRedactor) -> Evidence:
    """A Profile's `candidate.<slug>.evidence` per language: its anonymised CV facts
    (jobpipe.fit). Empty before anonymise_cv has written any (then fit per
    requirement is not asked for that Profile). A Posting gets the facts in its
    language, or the other language's (see jobpipe.cv_files).

    E404 when a fact holds a value from the identity note: nothing is sent to Jev."""
    found = {}
    for language in LANGUAGES:
        note = layout.cv_facts_note(slug, language)
        if not (vault / note).is_file():
            continue
        evidence = fit.evidence(cv_facts(vault, slug, language).facts.values())
        leaked = redact.found_in(json.dumps(evidence, ensure_ascii=False))
        if leaked:
            raise ToolError(
                "E404", f"{note} holds personal details from the identity note "
                f"({', '.join(leaked)}); nothing was sent to Jev.", param="cv_facts",
                hint="Ask the Candidate to remove them from the CV and run anonymise_cv "
                     "again; do not score the Postings another way.")
        found[language] = evidence
    return found


def _posting_evidence(evidence: Evidence, front: dict[str, Any]) -> list[str] | None:
    choice = choose(requested_language(front), evidence)
    return evidence[choice.language] if choice else None


def _ask(
    vault: Path, day: Any, jev: Jev, front: dict[str, Any], judging: list[Profile],
    model: str, redact: IdentityRedactor, evidence: dict[str, Evidence],
) -> tuple[dict[str, _Judged], float]:
    """One bundled Jev call for the Posting: the shared questions (Gates, Poster type,
    what each requirement line is) once, and each judging Profile's own questions
    (whether its CV facts meet each line) under ids prefixed by its slug. Then each
    Profile routes the answers with its own scoring and search notes."""
    pid = str(front["id"])
    poster_type = str(front.get("poster_type") or "unknown")
    shared = questions(ask_poster_type=poster_type == "unknown")
    facts = {profile.slug: found for profile in judging
             if (found := _posting_evidence(evidence.get(profile.slug, {}), front))}
    lines = fit.requirement_lines(str(front.get("text") or "")) if facts else []
    asked = list(shared)
    for profile in judging:
        asked += [pq.asked(profile.slug) for pq in profile.questions]
    state: dict[str, Any] = {"posting": posting_state(front)}
    if lines:
        asked += fit.kind_questions(lines)
        for slug in facts:
            asked += fit.met_questions(lines, slug)
        state["candidate"] = {slug: {"evidence": found} for slug, found in facts.items()}
    reply = ask(vault, day, jev, redact, model, f"score-{pid}", state, asked)
    try:
        answers = reply.answers()
        measured = {profile.slug: fit.measure(lines, answers, profile.slug)
                    if profile.slug in facts else None for profile in judging}
        flagged = {profile.slug: flags(list(profile.questions), profile.slug, answers)
                   for profile in judging}
    except JevFailed as failed:
        raise _jev_error(pid, f"Jev's answer for {pid} could not be used: {failed}.",
                         reply.cost_eur)
    ad = f"{front.get('title') or ''}\n{front.get('text') or ''}"
    years = years_required(ad)
    judged = {}
    for profile in judging:
        scoring = profile.scoring
        own = promoted(profile.questions)  # its Gates and weights, under their own ids
        mine = {**answers, **{q.id: answers[asked_id(profile.slug, q.id)] for q in own}}
        routed = route(shared + own, mine, scoring, poster_type,
                       salary_fit(front, scoring.salary),
                       Years(years, profile.search.max_years_required), measured[profile.slug])
        judged[profile.slug] = _Judged(routed, measured[profile.slug], flagged[profile.slug])
    return judged, reply.cost_eur


def _enrich(
    vault: Path, day: Any, register: PacedRegister, front: dict[str, Any],
    judged: dict[str, _Judged], judges: dict[str, Profile], now: str, result: dict[str, Any],
) -> None:
    """Look a Posting some Profile is about to shortlist up in the company register,
    once, and settle every Profile that scored it again with the register's Poster
    type, before any Application exists. A Poster the register does not know, names
    twice, or cannot answer for keeps Jev's (or the source's) Poster type; several
    matches are escalated, never guessed."""
    pid, poster = str(front["id"]), str(front.get("company_raw") or "").strip()
    if not poster or front.get("company_siren"):
        return
    outcome = result["enrichment"]
    try:
        company = register.look_up(vault, day, poster, pid)
    except ToolError as miss:
        if miss.error.code == "E302":
            outcome["ambiguous"].append(pid)
            result["problems"].append({
                "code": "E302", "posting_id": pid, "next_step": "escalate",
                "detail": miss.detail, "candidates": (miss.data or {}).get("candidates", []),
            })
        elif miss.error.code == "E301":
            outcome["not_found"].append(pid)
        else:
            outcome["register_unavailable"].append(pid)
        return
    outcome["enriched"].append(pid)
    rule = apply(front, company, now)
    if not rule:
        return
    for slug, judgement in judged.items():
        judgement.routed.poster_type = rule
        if judgement.routed.score is not None:  # a failed Gate stays failed
            settle(judgement.routed, judges[slug].scoring, rule)


def _jev_error(pid: str, detail: str, cost: float) -> ToolError:
    return ToolError("E401", detail, posting_id=pid, retry_after=JEV_RETRY_AFTER,
                     cost_eur=cost,
                     hint="Wait and run score_postings again; the Postings not scored yet "
                          "stay in Triage. Never score them another way.")


FIT_FIELDS = ("must_cov", "hard_miss", "nice_cov")


def _record(
    vault: Path, path: Path, read: tuple[dict[str, Any], str], front: dict[str, Any],
    judged: dict[str, _Judged], chosen: str, now: str,
) -> dict[str, Any] | None:
    """Every judging Profile's result under `profiles`, and the chosen (best) Profile's
    copied to the flat fields, with `profile`, its `flags` as text and `other_profiles`.
    Written under the `postings` lock onto the note as it is now (`front` was `read`
    before Jev was asked), and the Posting as written returned; None, and nothing
    written, when the Candidate labelled it meanwhile: their Label wins."""
    routed, measured = judged[chosen].routed, judged[chosen].measured
    for key in FIT_FIELDS:
        front.pop(key, None)
    if measured is not None:
        front.update(must_cov=measured.must_cov, hard_miss=measured.hard_miss,
                     nice_cov=measured.nice_cov)
    front.update({
        "gates": routed.gates, "score_answers": routed.score_answers, "score": routed.score,
        "confidence": routed.confidence, "priority": routed.priority,
        "route": routed.route, "status": routed.status,
        "archive_reason": routed.archive_reason,
        "profile": chosen, "flags": flag_text(judged[chosen].flags),
        "other_profiles": other_profiles(
            {slug: judgement.routed for slug, judgement in judged.items()}, chosen),
        "profiles": {slug: _entry(judged[slug]) for slug in sorted(judged)},
    })
    if routed.poster_type:
        front["poster_type"] = routed.poster_type
    append_event(front, now, "scored", routed.archive_reason or routed.route)
    with postings_lock(vault):
        if read_note(path)[0].get("label"):
            return None
        written, body = rebase(path, read, (front, read[1]))
        write_note(path, written, body)
    return written


def _entry(judgement: _Judged) -> dict[str, Any]:
    """One Profile's result as the Posting's `profiles` map keeps it. `flags` holds the
    answers to the Profile's own `flag` questions, each with the question's version."""
    routed, measured = judgement.routed, judgement.measured
    return {
        "score": routed.score, "priority": routed.priority, "confidence": routed.confidence,
        "route": routed.route, "archive_reason": routed.archive_reason,
        "gates": routed.gates, "unsure_gates": list(routed.unsure_gates),
        "score_answers": routed.score_answers,
        **{key: getattr(measured, key) if measured is not None else None
           for key in FIT_FIELDS},
        "flags": judgement.flags,
    }


def _to_triage(vault: Path, path: Path, read: tuple[dict[str, Any], str], now: str) -> None:
    """Jev-unavailable mode: the Posting waits in Triage, unscored."""
    front = copy.deepcopy(read[0])
    if (front.get("route"), front.get("status")) == ("triage", ROUTE_STATUS["triage"]):
        return
    front.update(route="triage", status=ROUTE_STATUS["triage"])
    append_event(front, now, "to_triage", "jev_unavailable")
    with postings_lock(vault):
        write_note(path, *rebase(path, read, (front, read[1])))


def _unsure_gate(pid: str, gates: list[str]) -> dict[str, Any]:
    return {
        "code": "E402", "posting_id": pid, "next_step": "escalate", "gates": gates,
        "detail": f"Jev is unsure about the {', '.join(gates)} Gate(s); the Posting waits in "
                  "Triage for the Candidate to decide.",
    }


def _check(vault: Path, result: dict[str, Any]) -> None:
    """Output check: each routed Posting holds its route, and without Jev no score."""
    expected = {"shortlisted": "draft", "triage": "triage"}
    for group, route_name in expected.items():
        status = ROUTE_STATUS[route_name]
        for pid in result[group]:
            front, _ = read_note(vault / POSTINGS_DIR / f"{pid}.md")
            if (front.get("route"), front.get("status")) != (route_name, status):
                raise RuntimeError(f"Posting {pid} does not hold route {route_name}")
            if result["mode"] == "jev_unavailable" and front.get("score") is not None:
                raise RuntimeError(f"Posting {pid} has a score although Jev was not used")
    for reason, pids in result["archived"].items():
        for pid in pids:
            front, _ = read_note(vault / POSTINGS_DIR / f"{pid}.md")
            if (front.get("status") != ROUTE_STATUS["archive"]
                    or front.get("archive_reason") != reason):
                raise RuntimeError(f"Posting {pid} is not archived as {reason}")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("score_postings", __doc__)
    parser.add_argument("--posting-id", default=None)
    return parser


TOOL = Tool(name="score_postings", stage="score", parser=_parser(), handler=score)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
