"""Probing a Profile's own Jev questions (ticket 09): the probe tool asks a Profile's
questions about the Postings labelled under that Profile (`label_profile`) and writes a
probe report per question and version into the Profile folder: how each answer lines up
with the Labels and, for a choice, whether the answer holds when the options are
reordered. Only a question whose current version has a probe report may be promoted to
`gate` or `weight`; it then routes like any Gate or weighted term."""

from __future__ import annotations

import hashlib
import json

import jev_bodies as jev
from test_profile_questions import WOOD, WORKSHOP, _questions
from test_score_postings import JEV_ENV, SCORE, _answers, _jev, _posting, _score
from test_triage_sweep import ADD, SIGHTING

PROBE = "jobpipe.tools.probe_questions"
LABELS = ("apply", "maybe", "no")


def _labelled(vault, count: int, profile: str = "menuisier") -> list[str]:
    """`count` Postings, each labelled (apply, maybe, no in turn) under `profile`."""
    path = vault.scratch / f"sightings-{len(list(vault.scratch.iterdir()))}.json"
    sightings = [{**SIGHTING, "title": f"Menuisier poseur {n}", "company": f"Atelier {n}",
                  "url": f"https://jobboard-hebdo.example/jobs/probe-{profile}-{n}"}
                 for n in range(count)]
    path.write_text(json.dumps({"message_id": None, "sightings": sightings},
                               ensure_ascii=False), encoding="utf-8")
    run = vault.run(ADD, "--input", str(path))
    assert run.exit_code == 0, run.stdout + run.stderr
    pids = sorted(run.body["data"]["postings"]["created"])
    assert len(pids) == count
    for n, pid in enumerate(pids):
        vault.set_frontmatter(f"5-job-postings/{pid}.md",
                              {"label": LABELS[n % 3], "label_profile": profile})
    return pids


def _recorded(vault, answers: dict[str, dict]) -> dict[str, str]:
    """Record Jev's answers to each probed Posting (probe-<slug>-<pid>); returns the env."""
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    (recordings / "jev").mkdir(parents=True)
    for name, answer in answers.items():
        (recordings / "jev" / f"{name}.json").write_text(
            json.dumps({"status": 200, "body": jev.body(answer)}), encoding="utf-8")
    vault.write_env(JEV_ENV)
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings)}


def _fingerprint(vault) -> dict[str, str]:
    folder = vault.root / "5-job-postings"
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.glob("*.md"))}


def _probe(vault, env, *args: str):
    run = vault.run(PROBE, "--profile", "menuisier", *args, env=env)
    assert run.exit_code == 0, run.stdout + run.stderr
    return run


def _workshop_answers(pids: list[str]) -> dict[str, dict]:
    """menuisier's workshop_only per Posting: P(yes) high for `apply`, low otherwise."""
    return {f"probe-menuisier-{pid}": {"menuisier__workshop_only": jev.noul(
        0.9 if n % 3 == 0 else 0.2)} for n, pid in enumerate(pids)}


def test_with_fewer_than_15_labelled_postings_the_probe_refuses(vault):
    _questions(vault, "menuisier", WORKSHOP)
    _labelled(vault, 14)
    _labelled(vault, 3, profile="hybrid")  # labelled under another Profile: not counted

    run = vault.run(PROBE, "--profile", "menuisier", env=_recorded(vault, {}))

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E407"
    assert run.body["data"] == {"profile": "menuisier", "labelled": 14, "needed": 15}
    assert not (vault.root / "2-profiles/menuisier/probe-reports").exists()
    [trace] = [line for line in vault.trace_lines() if line["tool"] == "probe_questions"]
    assert trace["code"] == "E407"


def test_the_probe_reports_each_answer_against_the_labels_and_changes_no_posting(vault):
    _questions(vault, "menuisier", WORKSHOP)
    pids = _labelled(vault, 15)
    before = _fingerprint(vault)

    run = _probe(vault, _recorded(vault, _workshop_answers(pids)))

    assert _fingerprint(vault) == before
    note = vault.root / "2-profiles/menuisier/probe-reports/workshop_only--v2.md"
    report = vault.note(note)
    assert report["question"] == "workshop_only" and report["version"] == 2
    assert report["postings"] == 15
    assert report["answers_by_label"] == {
        "apply": {"postings": 5, "mean_p_yes": 0.9, "yes": 5, "no": 0},
        "maybe": {"postings": 5, "mean_p_yes": 0.2, "yes": 0, "no": 5},
        "no": {"postings": 5, "mean_p_yes": 0.2, "yes": 0, "no": 5},
    }
    text = note.read_text(encoding="utf-8")
    assert all(pid in text for pid in pids)  # one row per Posting
    assert run.body["data"]["reports"] == {
        "workshop_only": "2-profiles/menuisier/probe-reports/workshop_only--v2.md"}
    assert any(line["tool"] == "probe_questions" and line["exit"] == 0
               for line in vault.trace_lines())


def test_a_choice_is_asked_again_with_its_options_reordered(vault):
    _questions(vault, "menuisier", WOOD)
    pids = _labelled(vault, 15)
    options = list(WOOD["criteria"])
    answers = {}
    for n, pid in enumerate(pids):
        first = "solid_wood" if n % 3 == 0 else "panels"
        again = "panels" if n < 3 else first  # the first three flip when reordered
        answers[f"probe-menuisier-{pid}"] = {
            "menuisier__main_material": jev.choice(first, options),
            "menuisier__main_material__reordered": jev.choice(again, options[::-1])}

    _probe(vault, _recorded(vault, answers))

    report = vault.note(vault.root / "2-profiles/menuisier/probe-reports/main_material--v1.md")
    assert report["answers_by_label"] == {
        "apply": {"postings": 5, "solid_wood": 5, "panels": 0},
        "maybe": {"postings": 5, "solid_wood": 0, "panels": 5},
        "no": {"postings": 5, "solid_wood": 0, "panels": 5},
    }
    assert report["option_order"] == {"stable": 14, "postings": 15, "share": 0.933,
                                      "unstable": [pids[0]]}
    [saved] = (vault.root / "9-system/data/raw").glob(f"*/jev/probe-menuisier-{pids[1]}-*.json")
    sent = json.loads(saved.read_text(encoding="utf-8"))["request"]["questions"]
    assert list(sent["menuisier__main_material__reordered"]["criteria"]) == options[::-1]


GATE = {**WORKSHOP, "use": {"gate": False}}  # fails when the job is not workshop-only


def _probed(vault, question: dict = WORKSHOP) -> None:
    """Probe `question` (as a flag) over 15 Postings, so its version has a report."""
    _questions(vault, "menuisier", question)
    pids = _labelled(vault, 15)
    _probe(vault, _recorded(vault, _workshop_answers(pids)))


def _refused(run, problem: str) -> None:
    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": "menuisier", "field": "questions[0]",
                                "question": "workshop_only", "problem": problem}


def test_a_gate_without_a_probe_report_for_its_version_is_refused(vault):
    _questions(vault, "menuisier", GATE)

    _refused(vault.run(SCORE), "not_probed")


def test_a_probed_question_promoted_to_gate_archives_a_posting_that_fails_it(vault):
    _probed(vault)
    _questions(vault, "menuisier", GATE)
    failing, passing = _posting(vault), _posting(
        vault, url="https://jobboard-hebdo.example/jobs/2", title="Ébéniste")
    env = _jev(vault, {
        failing: {**_answers(fit=0.9), "menuisier__workshop_only": jev.noul(0.03)},
        passing: {**_answers(fit=0.9), "menuisier__workshop_only": jev.noul(0.97)}})

    _score(vault, env)

    postings = vault.postings()
    assert (postings[failing]["status"], postings[failing]["archive_reason"]) == (
        "archived", "workshop_only")
    assert postings[passing]["status"] == "shortlisted"
    assert postings[passing]["gates"]["workshop_only"] == 0.97
    assert postings[passing]["profiles"]["menuisier"]["flags"] == {}


def test_a_bumped_version_needs_a_new_probe(vault):
    _probed(vault)
    _questions(vault, "menuisier", {**GATE, "version": 3})

    _refused(vault.run(SCORE), "not_probed")


def test_rewording_a_promoted_question_without_bumping_its_version_is_refused(vault):
    _probed(vault)
    reworded = {**GATE, "instructions": WORKSHOP["instructions"].replace("workshop",
                                                                         "joinery shop")}
    _questions(vault, "menuisier", reworded)

    _refused(vault.run(SCORE), "wording_changed")


def test_a_promoted_question_can_be_probed_again_after_its_version_is_bumped(vault):
    _probed(vault)
    pids = sorted(vault.postings())
    bumped = {**GATE, "version": 3}
    _questions(vault, "menuisier", bumped)

    _probe(vault, _recorded(vault, _workshop_answers(pids)))

    assert (vault.root / "2-profiles/menuisier/probe-reports/workshop_only--v3.md").is_file()
    _score(vault, _jev(vault, {}))  # the bumped version is accepted now


def test_a_probed_score_question_promoted_to_weight_joins_the_score(vault):
    level = {"id": "hand_work", "type": "score", "version": 1, "use": "flag",
             "instructions": "How much of the job in `posting.text` is done by hand?",
             "criteria": ["The job is run from a desk.", "The job mixes desk and bench.",
                          "The job is done at the bench all day."]}
    _questions(vault, "menuisier", level)
    pids = _labelled(vault, 15)
    _probe(vault, _recorded(vault, {f"probe-menuisier-{pid}": {
        "menuisier__hand_work": jev.score(0.5, levels=3)} for pid in pids}))
    _questions(vault, "menuisier", {**level, "use": {"weight": 1.0}})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {"weights": {"must_cov": 1.0}})
    pid = _posting(vault)
    env = _jev(vault, {pid: {**_answers(fit=0.4), "menuisier__hand_work": jev.score(1.0,
                                                                                   levels=3)}})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["score_answers"]["hand_work"] == 1.0
    assert posting["score"] == 0.7  # (1.0 * 1.0 + 1.0 * 0.4) / 2, salary off
