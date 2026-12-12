"""Per-Profile Jev questions (ticket 08): each Profile may declare its own questions in
2-profiles/<slug>/jev-questions.md. A `flag` question is asked, in the Posting's one
bundled call, only when its Profile scores the Posting; its answer is recorded under
the Profile's entry in `profiles` with the question's version and shown in Triage, and
never changes the route. A badly written question, or a `gate` or `weight` one not
probed yet (test_probe_questions), stops the tool with E003 naming the question and
the problem."""

from __future__ import annotations

import pytest
import yaml

import jev_bodies as jev
from conftest import PRODUCT_VAULT
from test_bases import _load, _view
from test_score_across_profiles import _both
from test_score_postings import SCORE, _answers, _jev, _posting, _score, _sent
from test_triage_across_profiles import _switch
from test_triage_sweep import _sweep

WORKSHOP = {
    "id": "workshop_only",
    "type": "noul",
    "instructions": "Is the job in `posting.title` and `posting.text` done in a workshop, "
                    "without travel to clients' sites?",
    "criteria": {
        "true": "The work happens in the employer's own workshop; the ad mentions no "
                "fitting or installation on clients' sites.",
        "false": "The ad sends the person hired to clients' sites, such as fitting, "
                 "installation or building-site work, even part of the time.",
    },
    "use": "flag",
    "version": 2,
}
WOOD = {
    "id": "main_material",
    "type": "choice",
    "instructions": "Which material does the job in `posting.text` mostly work with?",
    "criteria": {"solid_wood": "Solid wood: oak, beech, pine, worked by hand or machine.",
                 "panels": "Panels: MDF, chipboard, laminate, assembled into furniture."},
    "use": "flag",
    "version": 1,
}


def _questions(vault, slug: str, *questions: dict) -> None:
    """Write a Profile's jev-questions.md, as the Candidate would."""
    front = yaml.safe_dump({"questions": list(questions)}, allow_unicode=True, sort_keys=False)
    (vault.root / "2-profiles" / slug / "jev-questions.md").write_text(
        f"---\n{front}---\n\nThis Profile's own Jev questions.\n", encoding="utf-8")


def test_a_flag_question_is_asked_in_the_bundled_call_and_recorded_with_its_version(vault):
    _questions(vault, "menuisier", WORKSHOP)
    pid = _posting(vault)
    env = _jev(vault, {pid: {**_answers(fit=0.9), "menuisier__workshop_only": jev.noul(0.91)}})

    _score(vault, env)

    sent = _sent(vault, pid)["questions"]["menuisier__workshop_only"]
    assert sent == {"type": "noul", "instructions": WORKSHOP["instructions"],
                    "criteria": WORKSHOP["criteria"]}
    posting = vault.postings()[pid]
    assert posting["profiles"]["menuisier"]["flags"] == {
        "workshop_only": {"answer": 0.91, "version": 2}}


def _own(sent: dict) -> set[str]:
    """The Profiles' own questions in a request (not fit per requirement)."""
    return {qid for qid in sent["questions"] if "__" in qid and not qid.endswith("_met")}


def test_a_profiles_questions_are_asked_only_when_that_profile_scores_the_posting(vault):
    _questions(vault, "hybrid", WORKSHOP)
    _questions(vault, "menuisier", WOOD)
    only_menuisier = _posting(vault)
    both = _both(vault, url="https://jobboard-hebdo.example/jobs/2")
    env = _jev(vault, {
        only_menuisier: {**_answers(), "menuisier__main_material": jev.choice(
            "panels", ["solid_wood", "panels"], p=0.8)},
        both: {**_answers(fit={"menuisier": 0.8, "hybrid": 0.8}),
               "menuisier__main_material": jev.choice("solid_wood", ["solid_wood", "panels"]),
               "hybrid__workshop_only": jev.noul(0.2)},
    })

    _score(vault, env)

    assert _own(_sent(vault, only_menuisier)) == {"menuisier__main_material"}
    assert _own(_sent(vault, both)) == {"menuisier__main_material", "hybrid__workshop_only"}
    postings = vault.postings()
    assert postings[only_menuisier]["profiles"]["menuisier"]["flags"] == {
        "main_material": {"answer": "panels", "version": 1}}
    assert postings[both]["profiles"]["hybrid"]["flags"] == {
        "workshop_only": {"answer": 0.2, "version": 2}}


def test_a_paused_profiles_questions_are_not_asked(vault):
    _questions(vault, "hybrid", WORKSHOP)
    pid = _both(vault)
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"enabled": False})
    env = _jev(vault, {pid: _answers()})

    _score(vault, env)

    assert _own(_sent(vault, pid)) == set()
    assert vault.postings()[pid]["profiles"]["menuisier"]["flags"] == {}


@pytest.mark.parametrize("p_workshop", [0.02, 0.98])
def test_a_flag_answer_never_changes_the_route(vault, p_workshop):
    _questions(vault, "menuisier", WORKSHOP)
    pid = _posting(vault)
    env = _jev(vault, {pid: {**_answers(fit=0.9),
                             "menuisier__workshop_only": jev.noul(p_workshop)}})

    run = _score(vault, env)

    posting = vault.postings()[pid]
    assert (posting["route"], posting["status"], posting["score"]) == ("draft", "shortlisted", 0.9)
    assert posting["gates"] == {"training_funnel": 0.98, "vivier": 0.98,
                                "too_senior": 0.97, "lead_role": 0.97}
    assert run.body["data"]["shortlisted"] == [pid]


def test_a_score_flag_records_its_position(vault):
    level = {"id": "hand_work", "type": "score", "version": 3, "use": "flag",
             "instructions": "How much of the job in `posting.text` is done by hand?",
             "criteria": ["The job is run from a desk: drawing, quoting, ordering.",
                          "The job mixes desk work and work at the bench.",
                          "The job is done at the bench or on machines all day."]}
    _questions(vault, "menuisier", level)
    pid = _posting(vault)
    env = _jev(vault, {pid: {**_answers(), "menuisier__hand_work": jev.score(0.75, levels=3)}})

    _score(vault, env)

    assert vault.postings()[pid]["profiles"]["menuisier"]["flags"] == {
        "hand_work": {"answer": 0.75, "version": 3}}


def test_the_triage_view_shows_the_flags_of_the_postings_profile(vault):
    _questions(vault, "menuisier", WORKSHOP, WOOD)
    pid = _posting(vault)
    env = _jev(vault, {pid: {**_answers(fit=0.6), "menuisier__workshop_only": jev.noul(0.91),
                             "menuisier__main_material": jev.choice(
                                 "solid_wood", ["solid_wood", "panels"])}})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["status"] == "to_triage"
    assert posting["flags"] == "workshop_only 0.91 · main_material solid_wood"
    base = _load(vault, "job-postings.base")
    for view in ("Triage", "Triage cards", "Profile triage"):
        assert "flags" in _view(base, view)["order"], view
    assert base["properties"]["flags"]["displayName"] == "Flags"


def _refused(run, profile: str, index: int, question: str, problem: str) -> None:
    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": profile, "field": f"questions[{index}]",
                                "question": question, "problem": problem}
    assert question in run.body["detail"] and "jev-questions.md" in run.body["detail"]


@pytest.mark.parametrize("change, problem", [
    ({"criteria": None}, "no_criteria"),
    ({"criteria": {"true": "The work happens in a workshop."}}, "no_criteria"),
    ({"criteria": {"true": "The work happens in a workshop.", "false": " "}}, "no_criteria"),
    ({"type": "choice", "criteria": {"workshop": "The work happens in a workshop."}},
     "no_criteria"),
    ({"type": "choice", "criteria": {"workshop": "In a workshop.", "sites": ""}}, "no_criteria"),
    ({"type": "score", "criteria": ["The work happens in a workshop."]}, "no_criteria"),
    ({"instructions": "How many years of experience does the ad in `posting.text` ask for?"},
     "asks_for_number"),
    ({"instructions": "Does the ad in `posting.text` ask for more than 5 years of experience?"},
     "asks_for_number"),
    ({"instructions": "Combien de jours de déplacement l'annonce `posting.text` prévoit-elle ?"},
     "asks_for_number"),
    ({"criteria": {"true": "The ad asks for at least 3 years in a workshop.",
                   "false": "The ad asks for less than 3 years in a workshop."}},
     "asks_for_number"),
    ({"instructions": "Is the job in `posting.text` done in a workshop and does it pay "
                      "overtime?"}, "several_things"),
    ({"instructions": "Is the job in `posting.text` done in a workshop? Is it full time?"},
     "several_things"),
    ({"instructions": "Is the job done in a workshop, without travel to clients' sites?"},
     "no_state_path"),
    ({"use": "gate"}, "bad_use"),
    ({"use": {"gate": "yes"}}, "bad_use"),
    ({"use": {"gate": True}}, "not_probed"),
    ({"use": {"weight": 0.3}}, "bad_use"),  # a weight is a score question's
    ({"use": "weight"}, "bad_use"),
    ({"use": "shown"}, "bad_use"),
    ({"version": None}, "no_version"),
    ({"version": 0}, "no_version"),
    ({"type": "yes_no"}, "bad_type"),
])
def test_a_badly_written_question_stops_the_tool_naming_it_and_the_problem(
        vault, change, problem):
    _questions(vault, "menuisier", WOOD, {**WORKSHOP, **change})

    _refused(vault.run(SCORE), "menuisier", 1, "workshop_only", problem)


@pytest.mark.parametrize("qid, problem", [
    ("Workshop Only", "bad_id"),
    ("req_1_met", "bad_id"),
    ("main_material", "duplicate_id"),
    ("vivier", "bad_id"),  # a shared Gate's id
    ("must_cov", "bad_id"),  # a score term's id
])
def test_a_question_id_must_be_snake_case_and_unique_in_the_note(vault, qid, problem):
    _questions(vault, "menuisier", WOOD, {**WORKSHOP, "id": qid})

    _refused(vault.run(SCORE), "menuisier", 1, qid, problem)


def test_a_paused_profiles_bad_question_stops_the_tool_too(vault):
    _questions(vault, "creative", {**WORKSHOP, "use": {"gate": True}})

    _refused(vault.run(SCORE), "creative", 0, "workshop_only", "not_probed")


def test_questions_that_are_not_a_list_stop_the_tool(vault):
    (vault.root / "2-profiles/menuisier/jev-questions.md").write_text(
        "---\nquestions: workshop_only\n---\n", encoding="utf-8")

    run = vault.run(SCORE)

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["data"] == {"profile": "menuisier", "field": "questions"}


def test_criteria_written_with_bare_true_and_false_keys_are_read(vault):
    (vault.root / "2-profiles/menuisier/jev-questions.md").write_text(
        "---\nquestions:\n"
        "  - id: workshop_only\n"
        "    type: noul\n"
        "    instructions: Is the job in `posting.text` done in a workshop?\n"
        "    criteria:\n"
        "      true: The work happens in the employer's own workshop.\n"
        "      false: The ad sends the person hired to clients' sites.\n"
        "    use: flag\n"
        "    version: 1\n"
        "---\n", encoding="utf-8")
    pid = _posting(vault)
    env = _jev(vault, {pid: {**_answers(), "menuisier__workshop_only": jev.noul(0.7)}})

    _score(vault, env)

    assert _sent(vault, pid)["questions"]["menuisier__workshop_only"]["criteria"] == {
        "true": "The work happens in the employer's own workshop.",
        "false": "The ad sends the person hired to clients' sites."}


def test_the_template_and_its_example_question_load(vault):
    template = (PRODUCT_VAULT / "9-system/profile-template/jev-questions.md").read_text(
        encoding="utf-8")
    example = template.split("```yaml\n", 1)[1].split("```", 1)[0]
    note = vault.root / "2-profiles/menuisier/jev-questions.md"
    note.write_text(template, encoding="utf-8")
    pid = _posting(vault)
    _score(vault, _jev(vault, {pid: _answers()}))

    note.write_text(f"---\n{example}---\n", encoding="utf-8")
    other = _posting(vault, url="https://jobboard-hebdo.example/jobs/2")
    _score(vault, _jev(vault, {other: {**_answers(),
                                       "menuisier__workshop_only": jev.noul(0.6)}}))

    assert vault.postings()[other]["flags"] == "workshop_only 0.60"


def test_switching_profile_in_triage_shows_that_profiles_flags(vault):
    _questions(vault, "hybrid", WORKSHOP)
    pid = _both(vault)
    env = _jev(vault, {pid: {**_answers(fit={"menuisier": 0.6, "hybrid": 0.5}),
                             "hybrid__workshop_only": jev.noul(0.2)}})
    _score(vault, env)
    assert vault.postings()[pid]["flags"] is None  # menuisier asks none

    _switch(vault, pid, "hybrid")
    _sweep(vault)

    assert vault.postings()[pid]["flags"] == "workshop_only 0.20"
    _switch(vault, pid, "menuisier")
    _sweep(vault)
    assert vault.postings()[pid]["flags"] is None
