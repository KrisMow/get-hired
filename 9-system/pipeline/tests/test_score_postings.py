"""Postings are scored with small Jev questions (recorded answers) and routed in code
from the scoring settings note."""

from __future__ import annotations

import contextlib
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

import jev_bodies as jev
from test_bases import _rows
from jobpipe.adapters.register import slug
from test_triage_sweep import SIGHTING, _applications
from test_triage_sweep import _posting as _sighted

SCORE = "jobpipe.tools.score_postings"
ANONYMISE = "jobpipe.tools.anonymise_cv"
JEV_ENV = {"JEV_API_KEY": "test-jev-key-123", "JEV_API_URL": "https://jev.test/ask"}
KINDS = ("must_have", "nice_to_have", "not_a_requirement")
# A Posting's text with one requirement line, so that `fit` below is its must_cov.
TEXT = "Automatiser les flux entre CRM et facturation.\nMaîtrise de Make exigée."


def _answers(
    *, training_funnel: float = 0.02, vivier: float = 0.02,
    years_stated: float = 0.03, lead_role: float = 0.03, fit: float | dict[str, float] = 0.8,
    poster_type: str | None = "direct", poster_p: float = 0.9, poster_fits: float = 0.95,
) -> dict:
    """Jev's answers to one Posting: P(yes) for each yes/no Gate, a choice for the
    Poster type, and its first requirement line surely a must-have, met with P = `fit`
    for each judging Profile (`fit` a number: menuisier only; a dict: per Profile slug),
    asked as `<slug>__req_1_met`: a Posting with one requirement line (TEXT) gets
    must_cov = `fit` under that Profile."""
    met = fit if isinstance(fit, dict) else {"menuisier": fit}
    answers: dict = {
        "training_funnel": jev.noul(training_funnel),
        "vivier": jev.noul(vivier),
        "years_stated": jev.noul(years_stated),
        "lead_role": jev.noul(lead_role),
        "req_1_kind": jev.choice("must_have", KINDS, p=1.0),
        **{f"{slug}__req_1_met": jev.noul(p) for slug, p in met.items()},
    }
    if poster_type:
        answers["poster_type"] = jev.choice(poster_type, POSTER_TYPES, p=poster_p)
        answers["poster_type_fits"] = jev.noul(poster_fits)
    return answers


def _posting(vault, **overrides: str) -> str:
    """A Posting waiting in Triage (test_triage_sweep), by default with one
    requirement line (TEXT), found by menuisier only."""
    pid = _sighted(vault, **{"text": TEXT, **overrides})
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"found_by": ["menuisier"]})
    return pid


def _with_cv_facts(vault) -> None:
    """The anonymised CV facts on file, as after setup, so that fit per requirement is
    asked (the identity note is written at runtime, never in the fixture)."""
    if (vault.root / "2-profiles" / "menuisier" / "cv" / "cv_facts--fr.md").is_file():
        return
    if not (vault.root / "2-profiles" / "identity.md").is_file():
        vault.write_identity()
    run = vault.run(ANONYMISE, "--profile", "menuisier", "--language", "fr")
    assert run.exit_code == 0, run.stdout + run.stderr


POSTER_TYPES = ("direct", "esn", "cabinet", "interim", "training")


def _jev(vault, answers: dict[str, dict], status: int = 200,
         register: dict[str, tuple[int, list[dict]]] | None = None,
         cv_facts: bool = True) -> dict[str, str]:
    """Record Jev's answers per Posting id, and the company register's answer per
    Poster name (no company found, unless `register` says otherwise); returns the env.
    The CV facts are put on file first (unless `cv_facts` is false), so the Posting's
    requirement lines are asked."""
    if cv_facts:
        _with_cv_facts(vault)
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    (recordings / "jev").mkdir(parents=True)
    (recordings / "register").mkdir()
    for pid, answer in answers.items():
        (recordings / "jev" / f"score-{pid}.json").write_text(
            json.dumps({"status": status, "body": jev.body(answer)}), encoding="utf-8"
        )
    for name, (code, results) in {SIGHTING["company"]: (200, []), **(register or {})}.items():
        body = {"results": results, "total_results": len(results), "page": 1, "per_page": 10}
        (recordings / "register" / f"search-{slug(name)}.json").write_text(
            json.dumps({"status": code, "body": body}), encoding="utf-8")
    vault.write_env(JEV_ENV)
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings), "JOBPIPE_HOST_DELAY": "0"}


def _company(name: str, siren: str, naf: str) -> dict:
    """One company as the register's search answers it."""
    return {"siren": siren, "nom_complet": name.upper(), "nom_raison_sociale": name.upper(),
            "sigle": None, "activite_principale": naf, "tranche_effectif_salarie": "11",
            "etat_administratif": "A", "siege": {"libelle_commune": "TOULOUSE"}}


def _looked_up(vault) -> list[str]:
    """The Poster names the scorer searched the register for, from 9-system/data/raw."""
    return sorted(json.loads(path.read_text(encoding="utf-8"))["query"]
                  for path in (vault.root / "9-system/data" / "raw").glob("*/register/*.json"))


def _score(vault, env: dict[str, str], *args: str):
    run = vault.run(SCORE, *args, env=env)
    assert run.exit_code == 0, run.stdout + run.stderr
    return run


@pytest.mark.parametrize(("gate", "answers"), [
    ("training_funnel", _answers(training_funnel=0.92)),
    ("vivier", _answers(vivier=0.88)),
    ("lead_role", _answers(lead_role=0.97)),
])
def test_a_failed_gate_archives_the_posting_with_that_gate_as_reason(vault, gate, answers):
    pid = _posting(vault)

    run = _score(vault, _jev(vault, {pid: answers}))

    posting = vault.postings()[pid]
    assert posting["status"] == "archived"
    assert posting["route"] == "archive"
    assert posting["archive_reason"] == gate
    assert run.body["data"]["archived"] == {gate: [pid]}
    assert _applications(vault) == {}


@pytest.mark.parametrize(("answers", "route", "status", "reason"), [
    (_answers(fit=0.85), "draft", "shortlisted", None),                # high
    (_answers(fit=0.55), "triage", "to_triage", None),                 # in between
    (_answers(vivier=0.5), "triage", "to_triage", None),               # unsure Gate
    (_answers(fit=0.2), "archive", "archived", "low_score"),           # low
])
def test_scores_route_to_shortlisted_triage_or_archive(vault, answers, route, status, reason):
    pid = _posting(vault)

    _score(vault, _jev(vault, {pid: answers}))

    posting = vault.postings()[pid]
    assert (posting["route"], posting["status"], posting["archive_reason"]) == (
        route, status, reason)
    expected_applications = [pid] if status == "shortlisted" else []
    assert list(_applications(vault)) == expected_applications


def test_a_shortlisted_posting_gets_exactly_one_application_even_when_scored_again(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(fit=0.9)})

    first = _score(vault, env)
    again = _score(vault, env)

    assert first.body["data"]["shortlisted"] == [pid]
    assert first.body["data"]["applications"]["created"] == [pid]
    assert again.body["data"]["shortlisted"] == []
    assert again.body["data"]["applications"]["created"] == []
    assert list(_applications(vault)) == [pid]
    [created] = _applications(vault)[pid]["events"]
    assert created["detail"] == "score"


def test_the_shortlist_threshold_comes_from_the_scoring_note(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(fit=0.6)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {"thresholds": {"shortlist": 0.55}})

    _score(vault, env)

    assert vault.postings()[pid]["status"] == "shortlisted"


def test_the_archive_threshold_comes_from_the_scoring_note(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(fit=0.6)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {"thresholds": {"archive": 0.65}})

    _score(vault, env)

    assert vault.postings()[pid]["archive_reason"] == "low_score"


@pytest.mark.parametrize(("fail", "route", "reason"), [
    (0.7, "archive", "vivier"),  # P(fail) 0.75 reaches the fail threshold
    (0.8, "triage", None),       # it does not: unsure, the Candidate decides
])
def test_the_gate_fail_threshold_comes_from_the_scoring_note(vault, fail, route, reason):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(vivier=0.75, fit=0.9)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {"gate_thresholds": {"fail": fail}})

    run = _score(vault, env)

    posting = vault.postings()[pid]
    assert (posting["route"], posting["archive_reason"]) == (route, reason)
    unsure = [p["gates"] for p in run.body["data"]["problems"] if p["code"] == "E402"]
    assert unsure == ([] if route == "archive" else [["vivier"]])


@pytest.mark.parametrize(("passes", "route"), [
    (0.7, "draft"),   # P(pass) 0.75 reaches the pass threshold
    (0.8, "triage"),  # it does not: unsure
])
def test_the_gate_pass_threshold_comes_from_the_scoring_note(vault, passes, route):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(training_funnel=0.25, fit=0.9)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {"gate_thresholds": {"pass": passes}})

    run = _score(vault, env)

    assert vault.postings()[pid]["route"] == route
    unsure = [p["gates"] for p in run.body["data"]["problems"] if p["code"] == "E402"]
    assert unsure == ([] if route == "draft" else [["training_funnel"]])


@pytest.mark.parametrize("answers", [
    _answers(vivier=0.6996, fit=0.9),           # P(fail) just under 0.7: not archived
    _answers(training_funnel=0.3004, fit=0.9),  # P(pass) just under 0.7: not passed
])
def test_gate_thresholds_compare_jevs_probability_before_it_is_rounded(vault, answers):
    pid = _posting(vault)

    run = _score(vault, _jev(vault, {pid: answers}))

    assert vault.postings()[pid]["route"] == "triage"
    [problem] = run.body["data"]["problems"]
    assert problem["code"] == "E402"


def _sent(vault, pid: str) -> dict:
    """The request the scorer sent Jev for a Posting, as saved under 9-system/data/raw."""
    [saved] = (vault.root / "9-system/data" / "raw").glob(f"*/jev/score-{pid}-*.json")
    return json.loads(saved.read_text(encoding="utf-8"))["request"]


@pytest.mark.parametrize(("text", "most", "route", "reason"), [
    ("Vous justifiez de 8 ans d'expérience minimum en intégration.", 5, "archive",
     "too_senior"),
    ("At least 7 years of experience with integration platforms.", 5, "archive",
     "too_senior"),
    ("Expérience : 3 à 5 ans sur un poste similaire.", 4, "draft", None),
    ("5+ years of experience building integrations.", 5, "draft", None),
    ("Vous avez deux ans d'expérience en automatisation.", 1, "archive", "too_senior"),
])
def test_the_years_an_ad_states_are_compared_to_the_search_note_in_code(
        vault, text, most, route, reason):
    pid = _posting(vault, text=text)
    env = _jev(vault, {pid: _answers(years_stated=0.95, fit=0.9)})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"max_years_required": most})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert (posting["route"], posting["archive_reason"]) == (route, reason)


def test_an_ad_that_states_no_years_never_fails_the_years_check(vault):
    pid = _posting(vault, text="Automatiser les flux entre CRM et facturation, 10 ans "
                               "après la création de notre agence. Maîtrise de Make exigée.")
    env = _jev(vault, {pid: _answers(years_stated=0.02, fit=0.9)})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"max_years_required": 2})

    _score(vault, env)

    assert vault.postings()[pid]["route"] == "draft"


def test_years_stated_without_a_number_code_can_read_go_to_triage(vault):
    pid = _posting(vault, text="Une solide expérience en intégration est exigée.")

    run = _score(vault, _jev(vault, {pid: _answers(years_stated=0.95, fit=0.9)}))

    posting = vault.postings()[pid]
    assert (posting["route"], posting["status"]) == ("triage", "to_triage")
    [problem] = run.body["data"]["problems"]
    assert (problem["code"], problem["gates"]) == ("E402", ["too_senior"])


@pytest.mark.parametrize("years_stated", [0.05, 0.5])
def test_years_code_reads_above_the_limit_go_to_triage_unless_jev_is_sure_they_are_stated(
        vault, years_stated):
    pid = _posting(vault, text="Vous justifiez de 8 ans d'expérience minimum en intégration.")
    env = _jev(vault, {pid: _answers(years_stated=years_stated, fit=0.9)})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"max_years_required": 5})

    run = _score(vault, env)

    posting = vault.postings()[pid]
    assert (posting["route"], posting["archive_reason"]) == ("triage", None)
    [problem] = run.body["data"]["problems"]
    assert (problem["code"], problem["gates"]) == ("E402", ["too_senior"])


def test_jev_is_never_asked_a_number_of_years_or_to_compare_one(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"max_years_required": 7})

    _score(vault, env)

    questions = _sent(vault, pid)["questions"]
    assert "too_senior" not in questions
    for qid in ("years_stated", "lead_role"):
        sent = json.dumps(questions[qid], ensure_ascii=False).casefold()
        assert not any(ch.isdigit() for ch in sent)
        assert "more than" not in sent and "plus de" not in sent
    assert "7" not in json.dumps(questions)


SALARY_ON = {"salary": {"enabled": True, "target_net_monthly": 2000, "weight": 1}}


@pytest.mark.parametrize(("weight", "score", "route"), [
    (1, 0.45, "triage"),  # (0.9 * 1 + 0 * 1) / 2
    (4, 0.72, "draft"),   # (0.9 * 4 + 0 * 1) / 5
])
def test_the_weight_of_must_cov_comes_from_the_scoring_note(vault, weight, score, route):
    pid = _posting(vault, salary="1 500 € net / mois")  # under 80 % of the target: 0
    env = _jev(vault, {pid: _answers(fit=0.9)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {**SALARY_ON, "weights": {"must_cov": weight}})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["score_answers"] == {"must_cov": 0.9, "salary": 0.0}
    assert (posting["score"], posting["route"]) == (score, route)


@pytest.mark.parametrize(("pay", "fit", "score"), [
    ("2 400 € net / mois", 1.0, 0.75),   # above the target: full marks
    ("1 800 € net / mois", 0.5, 0.5),    # 90 % of the target: half
    ("1 500 € net / mois", 0.0, 0.25),   # under 80 % of the target: none
    ("1 700 - 2 100 € net / mois", 0.75, 0.625),  # the middle of a range counts
    ("Salaire : 160 € par jour", 0.6, 0.55),  # a day rate: ≈ 1 840 € net, 92 %
])
def test_the_salary_criterion_weighs_the_postings_net_pay_against_the_target(
        vault, pay, fit, score):
    pid = _posting(vault, salary=pay)
    env = _jev(vault, {pid: _answers(fit=0.5)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", SALARY_ON)

    _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["score_answers"]["salary"] == fit
    assert posting["score"] == score
    assert "salary" not in set(_sent(vault, pid)["questions"])


def test_a_posting_that_states_no_pay_is_scored_without_the_salary_criterion(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(fit=0.5)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", SALARY_ON)

    _score(vault, env)

    posting = vault.postings()[pid]
    assert "salary" not in posting["score_answers"]
    assert posting["score"] == 0.5


def test_a_switched_off_salary_criterion_leaves_the_score_alone(vault):
    pid = _posting(vault, salary="1 500 € net / mois")
    env = _jev(vault, {pid: _answers(fit=0.5)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {"salary": {"enabled": False}})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert "salary" not in posting["score_answers"]
    assert posting["score"] == 0.5


def test_jev_is_never_sent_the_keyword_list_the_role_list_or_an_automation_question(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {
        "target_roles": ["Menuisier agenceur", "Ébéniste"],
        "keywords": ["contreplaqué cintré", "placage loupe"]})

    _score(vault, env)

    sent = json.dumps(_sent(vault, pid), ensure_ascii=False).casefold()
    for listed in ("menuisier agenceur", "ébéniste", "contreplaqué cintré", "placage loupe",
                   "automation", "stack_overlap", "role_fit", "seniority_fit"):
        assert listed not in sent
    assert not [q for q in _sent(vault, pid)["questions"].values() if q["type"] == "score"]


def _poster(vault, pid: str, poster_type: str) -> None:
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"poster_type": poster_type})


def test_an_esn_posting_loses_priority_but_is_not_shortlisted_or_archived_for_it(vault):
    direct = _posting(vault, url="https://jobboard-hebdo.example/jobs/direct")
    esn = _posting(vault, url="https://jobboard-hebdo.example/jobs/esn")
    _poster(vault, direct, "direct")
    _poster(vault, esn, "esn")
    env = _jev(vault, {direct: _answers(fit=0.75), esn: _answers(fit=0.75)})

    _score(vault, env)

    postings = vault.postings()
    assert postings[direct]["status"] == "shortlisted"
    assert postings[esn]["status"] == "to_triage"
    assert postings[esn]["score"] == postings[direct]["score"] == 0.75
    assert postings[esn]["priority"] < postings[direct]["priority"]


def test_an_esn_posting_just_over_the_archive_threshold_is_never_archived_for_being_esn(vault):
    pid = _posting(vault)
    _poster(vault, pid, "esn")

    _score(vault, _jev(vault, {pid: _answers(fit=0.4)}))  # priority 0.25 < archive 0.35

    posting = vault.postings()[pid]
    assert posting["status"] == "to_triage"
    assert posting["archive_reason"] is None


def test_an_esn_posting_with_a_low_fit_is_archived_for_its_score(vault):
    pid = _posting(vault)
    _poster(vault, pid, "esn")

    _score(vault, _jev(vault, {pid: _answers(fit=0.2)}))

    assert vault.postings()[pid]["archive_reason"] == "low_score"


@pytest.mark.parametrize("fit", [0.85, 0.55, 0.2])
def test_an_interim_posting_is_scored_and_routed_like_a_direct_one(vault, fit):
    direct = _posting(vault, url="https://jobboard-hebdo.example/jobs/direct")
    interim = _posting(vault, url="https://jobboard-hebdo.example/jobs/interim")
    _poster(vault, direct, "direct")
    _poster(vault, interim, "interim")
    env = _jev(vault, {direct: _answers(fit=fit), interim: _answers(fit=fit)})

    _score(vault, env)

    postings = vault.postings()
    for key in ("score", "priority", "route", "status", "archive_reason"):
        assert postings[interim][key] == postings[direct][key], key


def test_jev_decides_the_poster_type_only_when_it_is_unknown(vault):
    unknown = _posting(vault, url="https://jobboard-hebdo.example/jobs/unknown")
    known = _posting(vault, url="https://jobboard-hebdo.example/jobs/known")
    _poster(vault, known, "cabinet")
    env = _jev(vault, {unknown: _answers(poster_type="esn"), known: _answers(poster_type=None)})

    _score(vault, env)

    postings = vault.postings()
    assert postings[unknown]["poster_type"] == "esn"
    assert postings[known]["poster_type"] == "cabinet"
    assert "poster_type" in set(_sent(vault, unknown)["questions"])
    assert "poster_type" not in set(_sent(vault, known)["questions"])
    assert "poster_type_fits" not in set(_sent(vault, known)["questions"])


def test_the_poster_type_is_asked_by_meaning_with_a_none_fits_companion(vault):
    pid = _posting(vault)

    _score(vault, _jev(vault, {pid: _answers()}))

    questions = _sent(vault, pid)["questions"]
    options = questions["poster_type"]["criteria"]
    assert "employs the candidate and places them with its own clients" in \
        options["esn"].casefold()
    assert "temporary-work agency" in options["interim"].casefold()
    fits = questions["poster_type_fits"]
    assert fits["type"] == "noul"
    assert set(fits["criteria"]) == {"true", "false"}
    assert all(len(text) > 30 for text in fits["criteria"].values())


@pytest.mark.parametrize("poster_p, poster_fits, expected", [
    (0.9, 0.95, "cabinet"),
    (0.75, 0.95, "cabinet"),
    (0.6, 0.95, "unknown"),
    (0.9, 0.2, "unknown"),
])
def test_jevs_poster_type_is_kept_only_when_sure_and_an_option_fits(
        vault, poster_p, poster_fits, expected):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(fit=0.5, poster_type="cabinet", poster_p=poster_p,
                                     poster_fits=poster_fits)})

    _score(vault, env)

    assert vault.postings()[pid]["poster_type"] == expected


def test_the_poster_type_threshold_comes_from_the_scoring_note(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers(fit=0.5, poster_type="cabinet", poster_p=0.75)})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", {"poster_type_min_probability": 0.8})

    _score(vault, env)

    assert vault.postings()[pid]["poster_type"] == "unknown"


def _unscored(posting: dict) -> bool:
    return (posting["route"], posting["status"]) == ("triage", "to_triage") and all(
        posting.get(key) in (None, {}) for key in ("score", "confidence", "priority", "gates"))


def _no_jev_calls(vault) -> dict[str, str]:
    """Recordings with no Jev answer at all: a call to Jev would crash the tool."""
    empty = vault.scratch / "no-recordings"
    empty.mkdir()
    return {"JOBPIPE_RECORDINGS_DIR": str(empty)}


def test_with_jev_switched_off_every_posting_goes_to_triage_without_a_score(vault):
    pids = [_posting(vault, url=f"https://jobboard-hebdo.example/jobs/{n}") for n in (1, 2)]
    vault.write_env(JEV_ENV)
    vault.set_frontmatter("3-settings/jev.md", {"jev": {"enabled": False}})

    run = _score(vault, _no_jev_calls(vault))

    assert run.body["data"]["mode"] == "jev_unavailable"
    assert sorted(run.body["data"]["triage"]) == sorted(pids)
    assert all(_unscored(vault.postings()[pid]) for pid in pids)
    assert not (vault.root / "9-system/data" / "raw").exists() or not list(
        (vault.root / "9-system/data" / "raw").glob("*/jev/*"))
    assert _applications(vault) == {}


def test_without_a_jev_key_every_posting_goes_to_triage_without_a_score(vault):
    pid = _posting(vault)

    run = _score(vault, _no_jev_calls(vault))

    assert run.body["data"]["mode"] == "jev_unavailable"
    assert run.body["data"]["triage"] == [pid]
    assert _unscored(vault.postings()[pid])


def test_postings_left_unscored_without_jev_are_scored_once_jev_is_available(vault):
    pid = _posting(vault)
    _score(vault, _no_jev_calls(vault))

    _score(vault, _jev(vault, {pid: _answers(fit=0.9)}))

    assert vault.postings()[pid]["status"] == "shortlisted"


def test_a_jev_error_is_a_wait_and_leaves_the_posting_in_triage_unscored(vault):
    pid = _posting(vault)

    run = vault.run(SCORE, env=_jev(vault, {pid: _answers()}, status=503))

    assert run.exit_code == 3, run.stdout + run.stderr
    assert run.body["code"] == "E401"
    assert run.body["next_step"] == "wait"
    assert run.body["posting_id"] == pid
    assert _unscored(vault.postings()[pid])


def test_a_held_back_posting_is_not_scored(vault):
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"text_status": "held_back"})

    run = _score(vault, _no_jev_calls(vault) | {})

    assert run.body["data"]["not_scored"] == {pid: "held_back"}
    assert _unscored(vault.postings()[pid])


def test_a_summary_is_scored_when_there_is_no_full_text(vault):
    pid = _posting(vault, text="Automatiser les flux entre CRM et facturation avec Make.")

    _score(vault, _jev(vault, {pid: _answers()}))

    sent = _sent(vault, pid)["state"]["posting"]
    assert sent["text"] == "Automatiser les flux entre CRM et facturation avec Make."
    assert sent["title"] == "Intégrateur Make"


def test_jev_reads_the_posting_and_the_cv_facts_at_the_state_paths_its_questions_name(vault):
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {
        "text": "Qui sommes-nous ?\nUne agence fondée en 2005, leader du marché.\n\n"
                "Votre profil :\n- Maîtrise de Make exigée.",
    })

    _score(vault, _jev(vault, {pid: _answers()}))

    sent = _sent(vault, pid)
    state = sent["state"]
    assert set(state) == {"posting", "candidate"}
    assert set(state["posting"]) == {"title", "poster", "location", "contract", "text"}
    assert "leader du marché" not in state["posting"]["text"]  # about-us trimmed
    assert "Maîtrise de Make exigée." in state["posting"]["text"]
    assert state["candidate"]["menuisier"]["evidence"]
    for qid, question in sent["questions"].items():
        paths = re.findall(r"`([a-z_]+(?:\.[a-z_]+)+)`", question["instructions"])
        assert paths, qid
        for path in paths:
            node = state
            for key in path.split("."):
                assert isinstance(node, dict) and key in node, (qid, path)
                node = node[key]


def test_gate_and_score_answers_are_stored_on_the_posting(vault):
    pid = _posting(vault)
    answers = _answers(vivier=0.4, fit=0.7)

    _score(vault, _jev(vault, {pid: answers}))

    posting = vault.postings()[pid]
    assert posting["status"] == "to_triage"  # the vivier Gate is unsure
    assert posting["gates"] == {"training_funnel": 0.98, "vivier": 0.6,
                                "too_senior": 0.97, "lead_role": 0.97}
    assert posting["score_answers"] == {"must_cov": 0.7}
    assert (posting["must_cov"], posting["hard_miss"]) == (0.7, 0)
    assert (posting["score"], posting["priority"]) == (0.7, 0.7)
    [scored] = [e for e in posting["events"] if e["type"] == "scored"]
    assert scored["detail"] == "triage"


@pytest.mark.parametrize(("answers", "confidence"), [
    (_answers(vivier=0.2), 0.6),                     # |2 * 0.2 - 1|, the least sure Gate
    (_answers(vivier=0.2, poster_p=0.5), 0.375),     # the Poster type choice, less sure
])
def test_the_confidence_shown_is_jevs_least_sure_gate_or_poster_type_answer(
        vault, answers, confidence):
    pid = _posting(vault)

    _score(vault, _jev(vault, {pid: answers}))

    assert vault.postings()[pid]["confidence"] == confidence


def test_nothing_sent_to_jev_contains_a_value_from_the_identity_note(vault):
    vault.write_identity()
    pid = _posting(vault)
    # As if a Posting's text had kept the Candidate's details (an alert's greeting).
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {
        "text": "Bonjour Camille Durand, écrivez à camille.durand@example.org "
                "ou au +33 6 12 34 56 78 pour ce poste Make.",
    })

    _score(vault, _jev(vault, {pid: _answers()}))

    [saved] = (vault.root / "9-system/data" / "raw").glob(f"*/jev/score-{pid}-*.json")
    sent = json.dumps(json.loads(saved.read_text(encoding="utf-8"))["request"],
                      ensure_ascii=False).casefold()
    for value in ("camille", "durand", "example.org", "12 34 56 78"):
        assert value not in sent
    assert "poste make" in sent


def test_the_candidates_phone_in_a_national_format_is_not_sent_to_jev_either(vault):
    vault.write_identity()  # the identity note holds "+33 6 12 34 56 78"
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {
        "text": "Appelez le 06 12 34 56 78 pour ce poste Make.",
    })

    _score(vault, _jev(vault, {pid: _answers()}))

    sent = json.dumps(_sent(vault, pid), ensure_ascii=False)
    assert "06 12 34 56 78" not in sent
    assert "[REDACTED:identity.phone]" in sent


def test_an_uncertain_posting_waits_in_the_triage_view_with_its_answers(vault):
    unsure = _posting(vault, url="https://jobboard-hebdo.example/jobs/unsure")
    high = _posting(vault, url="https://jobboard-hebdo.example/jobs/high")

    _score(vault, _jev(vault, {unsure: _answers(fit=0.55), high: _answers(fit=0.9)}))

    assert _rows(vault, "job-postings.base", "Triage") == [unsure]
    shown = vault.postings()[unsure]
    assert shown["gates"] and shown["score_answers"] and shown["score"] == 0.55


def test_new_postings_have_empty_score_answers_until_scored(vault):
    pid = _posting(vault)

    posting = vault.postings()[pid]

    assert (posting["score_answers"], posting["priority"]) == ({}, None)


@pytest.mark.parametrize("update", [
    {"weights": {"stack_overlap": "high"}},
    {"weights": {"salary": 1}},
    {"weights": {"must_cov": 0}},
    # the questions fit per requirement replaced: a note still weighing one is refused
    {"weights": {"stack_overlap": 0.3}},
    {"weights": {"role_fit": 0.5}},
    {"weights": {"builds_automations": 0.4}},
    {"weights": {"seniority_fit": 0.2}},
    {"salary": {"enabled": "yes"}},
    {"salary": {"enabled": True, "target_net_monthly": 0, "weight": 0.2}},
    {"salary": {"enabled": True, "target_net_monthly": 2000, "weight": None}},
    {"thresholds": {"shortlist": 2}},
    {"poster_type_min_probability": None},
    {"poster_type_min_probability": 1.5},
    {"gate_thresholds": None},
    {"gate_thresholds": "0.7"},
    {"gate_thresholds": {"fail": None}},
    {"gate_thresholds": {"pass": None}},
    {"gate_thresholds": {"fail": "high"}},
    {"gate_thresholds": {"pass": 1.2}},
    {"gate_thresholds": {"fail": 0.5}},  # P(fail) and P(pass) could both reach 0.5
])
def test_a_broken_scoring_note_is_for_the_candidate_to_fix(vault, update):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", update)

    run = vault.run(SCORE, env=env)

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert _unscored(vault.postings()[pid])


@pytest.mark.parametrize("update", [
    {"jev": {"enabled": "yes"}},
    {"jev": {"model": None}},
    {"jev": {"model": ""}},
    {"jev": None},
])
def test_a_broken_shared_jev_settings_note_is_for_the_candidate_to_fix(vault, update):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    vault.set_frontmatter("3-settings/jev.md", update)

    run = vault.run(SCORE, env=env)

    assert (run.exit_code, run.body["code"]) == (5, "E003"), run.stdout + run.stderr
    assert run.body["param"] == "3-settings/jev.md"
    assert _unscored(vault.postings()[pid])


@pytest.mark.parametrize("update", [{"jev": {"enabled": True, "model": "jev-1.13.0"}},
                                    {"same_job_min_probability": 0.8}])
def test_a_scoring_note_still_setting_a_shared_jev_setting_is_for_the_candidate_to_fix(
        vault, update):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    vault.set_frontmatter("2-profiles/hybrid/scoring.md", update)

    run = vault.run(SCORE, env=env)

    assert (run.exit_code, run.body["code"]) == (5, "E003"), run.stdout + run.stderr
    assert run.body["data"] == {"profile": "hybrid", "field": next(iter(update))}
    assert "3-settings/jev.md" in run.body["detail"]
    assert _unscored(vault.postings()[pid])


@pytest.mark.parametrize("years", [None, "5 ans", 4.5])
def test_a_search_note_without_whole_max_years_is_for_the_candidate_to_fix(vault, years):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"max_years_required": years})

    run = vault.run(SCORE, env=env)

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert "max_years_required" in run.body["detail"]
    assert _unscored(vault.postings()[pid])


def test_an_unsure_gate_is_reported_as_e402_for_that_posting_only(vault):
    unsure = _posting(vault, url="https://jobboard-hebdo.example/jobs/unsure")
    sure = _posting(vault, url="https://jobboard-hebdo.example/jobs/sure")

    run = _score(vault, _jev(vault, {unsure: _answers(vivier=0.5),
                                     sure: _answers(fit=0.9)}))

    data = run.body["data"]
    assert data["triage"] == [unsure]
    assert data["shortlisted"] == [sure]
    [problem] = data["problems"]
    assert (problem["code"], problem["posting_id"], problem["next_step"]) == (
        "E402", unsure, "escalate")
    assert problem["gates"] == ["vivier"]
    assert "Triage" in problem["detail"]


def test_without_jev_a_new_posting_is_sent_to_triage(vault):
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"status": "new", "route": None})

    run = _score(vault, _no_jev_calls(vault))

    assert run.body["data"]["triage"] == [pid]
    assert _unscored(vault.postings()[pid])


# Enrichment: only the Postings about to be shortlisted are looked up in the register.

def test_only_a_posting_whose_score_reaches_the_shortlist_line_is_looked_up(vault):
    high = _posting(vault, company="Atelier Bois", url="https://jobs.example/1")
    low = _posting(vault, company="Menuiserie Basse", url="https://jobs.example/2")
    env = _jev(vault, {high: _answers(fit=0.8), low: _answers(fit=0.6)},
               register={"Atelier Bois": (200, [_company("Atelier Bois", "111111111", "16.23Z")])})

    run = _score(vault, env)

    assert _looked_up(vault) == ["Atelier Bois"]
    postings = vault.postings()
    assert postings[high]["company_siren"] == "111111111"
    assert postings[high]["naf_code"] == "16.23Z"
    assert postings[low]["company_siren"] is None
    assert run.body["data"]["enrichment"]["enriched"] == [high]


def test_an_esn_found_in_the_register_loses_the_penalty_before_any_application(vault):
    pid = _posting(vault, company="Conseil Numerique")
    env = _jev(vault, {pid: _answers(fit=0.8, poster_type="direct")},
               register={"Conseil Numerique": (200, [_company("Conseil Numerique", "222222222", "62.02A")])})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["poster_type"] == "esn"
    assert posting["priority"] == 0.65
    assert posting["status"] == "to_triage"
    assert _applications(vault) == {}


def test_an_interim_found_in_the_register_is_shortlisted_although_jev_said_esn(vault):
    pid = _posting(vault, company="Interim Sud")
    env = _jev(vault, {pid: _answers(fit=0.8, poster_type="esn")},
               register={"Interim Sud": (200, [_company("Interim Sud", "333333333", "78.20Z")])})

    _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["poster_type"] == "interim"
    assert posting["status"] == "shortlisted"
    assert list(_applications(vault)) == [pid]


def test_several_companies_with_the_posters_name_are_escalated_and_never_guessed(vault):
    pid = _posting(vault, company="Expleo")
    twins = [_company("Expleo", "444444444", "71.12B"), _company("Expleo", "555555555", "62.02A")]
    env = _jev(vault, {pid: _answers(fit=0.8, poster_type="direct")},
               register={"Expleo": (200, twins)})

    run = _score(vault, env)

    posting = vault.postings()[pid]
    assert posting["company_siren"] is None
    assert posting["status"] == "shortlisted"
    [problem] = run.body["data"]["problems"]
    assert (problem["code"], problem["posting_id"], problem["next_step"]) == \
        ("E302", pid, "escalate")
    assert [c["siren"] for c in problem["candidates"]] == ["444444444", "555555555"]


def test_after_a_rate_limit_no_more_lookups_and_postings_keep_jevs_poster_type(vault):
    first = _posting(vault, company="Atelier Un", url="https://jobs.example/1")
    second = _posting(vault, company="Atelier Deux", url="https://jobs.example/2")
    env = _jev(vault, {first: _answers(fit=0.8), second: _answers(fit=0.8)},
               register={"Atelier Un": (429, []), "Atelier Deux": (429, [])})

    run = _score(vault, env)

    assert len(_looked_up(vault)) == 1
    assert sorted(run.body["data"]["enrichment"]["register_unavailable"]) == sorted([first, second])
    assert {vault.postings()[pid]["status"] for pid in (first, second)} == {"shortlisted"}


def test_no_posting_is_asked_about_its_location_whatever_its_source(vault):
    """Every Source keeps to radius_km through the platform's own distance setting."""
    ft = _posting(vault, source="france_travail", url="https://jobs.example/ft")
    alert = _posting(vault, url="https://jobs.example/alert")

    _score(vault, _jev(vault, {ft: _answers(), alert: _answers()}))

    postings = vault.postings()
    for pid in (ft, alert):
        sent = _sent(vault, pid)
        assert "location" not in sent["questions"]
        assert not any("km" in q["instructions"] for q in sent["questions"].values())
        assert "location" not in postings[pid]["gates"]
        assert postings[pid]["status"] == "shortlisted"


# The Jev adapter, seen through the tool: TypeSafe's real request and answer shapes.

def _record(env: dict[str, str], pid: str, recording: dict) -> None:
    path = Path(env["JOBPIPE_RECORDINGS_DIR"]) / "jev" / f"score-{pid}.json"
    path.write_text(json.dumps(recording), encoding="utf-8")


def test_an_answer_in_the_old_internal_shape_is_a_clear_e401(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    _record(env, pid, {"status": 200, "body": {"answers": {
        "vivier": {"p": 0.05}, "stack_overlap": {"score": 0.8, "p": 0.9}}}})

    run = vault.run(SCORE, env=env)

    assert run.exit_code == 3, run.stdout + run.stderr
    assert (run.body["code"], run.body["next_step"]) == ("E401", "wait")
    assert "System One" in run.body["detail"]
    assert _unscored(vault.postings()[pid])


def test_an_answer_missing_a_question_is_a_wait_never_a_no(vault):
    pid = _posting(vault)
    answers = _answers()
    del answers["vivier"]

    run = vault.run(SCORE, env=_jev(vault, {pid: answers}))

    assert run.body["code"] == "E401"
    assert "vivier" in run.body["detail"]
    assert _unscored(vault.postings()[pid])


def test_the_request_sent_is_system_ones_with_criteria_and_the_pinned_model(vault):
    pid = _posting(vault)
    env = _jev(vault, {pid: _answers()})
    vault.set_frontmatter("3-settings/jev.md", {"jev": {"model": "jev-1.13.0"}})

    _score(vault, env)

    sent = _sent(vault, pid)
    assert sent["model"] == "jev-1.13.0"
    assert set(sent) == {"model", "state", "questions"}
    questions = sent["questions"]
    options = questions["poster_type"]["criteria"]
    assert set(options) == {"direct", "esn", "cabinet", "interim", "training"}
    assert all(name not in description.casefold().split()[:1] and len(description) > 30
               for name, description in options.items())


@pytest.mark.parametrize("gate", ["training_funnel", "vivier", "years_stated", "lead_role"])
def test_yes_no_gates_are_sent_as_single_questions_with_criteria(
        vault, gate):
    pid = _posting(vault)

    _score(vault, _jev(vault, {pid: _answers()}))

    question = _sent(vault, pid)["questions"][gate]
    assert question["type"] == "noul"
    assert set(question["criteria"]) == {"true", "false"}
    assert all(len(situation) > 40 for situation in question["criteria"].values())
    instructions = question["instructions"].casefold()
    assert " or " not in instructions and "answer no" not in instructions


def test_what_jev_reports_using_is_the_cost_in_the_trace_line(vault):
    one = _posting(vault, url="https://jobs.example/1")
    two = _posting(vault, url="https://jobs.example/2")
    env = _jev(vault, {one: _answers(), two: _answers()})
    for pid in (one, two):  # 50 million input tokens each: $2.10 at $0.042 a million
        _record(env, pid, {"status": 200, "body": jev.body(_answers(), input_tokens=50_000_000)})

    run = _score(vault, env)

    expected = 2 * 2.10 * 0.86
    assert run.body["cost_eur"] == pytest.approx(expected)
    [line] = [line for line in vault.trace_lines() if line["tool"] == "score_postings"]
    assert line["cost_eur"] == pytest.approx(expected)


def test_a_call_jev_bills_is_counted_even_when_its_answer_cannot_be_used(vault):
    pid = _posting(vault)
    answers = _answers()
    del answers["vivier"]
    env = _jev(vault, {pid: answers})
    _record(env, pid, {"status": 200, "body": jev.body(answers, input_tokens=10_000_000)})

    run = vault.run(SCORE, env=env)

    assert run.body["code"] == "E401"
    assert run.body["cost_eur"] == pytest.approx(0.42 * 0.86)


def test_the_live_call_goes_to_system_one_with_the_key_and_the_body_saved(vault):
    _with_cv_facts(vault)
    pid = _posting(vault)
    with _system_one(_answers(fit=0.55)) as stub:
        vault.write_env({"JEV_API_KEY": "test-jev-key-123", "JEV_API_URL": stub.url})
        run = vault.run(SCORE, env={"JOBPIPE_RECORDINGS_DIR": ""})

    assert run.exit_code == 0, run.stdout + run.stderr
    [(path, auth, body)] = stub.received
    assert path == "/v1/systemone"  # a bare host gets the System One path
    assert auth == "Bearer test-jev-key-123"
    assert body == _sent(vault, pid)
    assert vault.postings()[pid]["score"] == 0.55


def test_jev_out_of_reach_is_a_wait(vault):
    pid = _posting(vault)
    vault.write_env({"JEV_API_KEY": "test-jev-key-123", "JEV_API_URL": "http://127.0.0.1:9"})

    run = vault.run(SCORE, env={"JOBPIPE_RECORDINGS_DIR": ""})

    assert run.exit_code == 3, run.stdout + run.stderr
    assert (run.body["code"], run.body["next_step"]) == ("E401", "wait")
    assert "503" in run.body["detail"]
    assert _unscored(vault.postings()[pid])


class _Stub:
    def __init__(self, url: str) -> None:
        self.url = url
        self.received: list[tuple[str, str | None, dict]] = []


@contextlib.contextmanager
def _system_one(answers: dict[str, dict]):
    """A local stand-in for api.typesafe.ai: answers every call with `answers` and keeps
    what it received (path, Authorization header, body)."""
    received: list[tuple[str, str | None, dict]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, self.headers.get("Authorization"), sent))
            reply = json.dumps(jev.body(answers)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    stub = _Stub(f"http://127.0.0.1:{server.server_address[1]}")
    stub.received = received
    try:
        yield stub
    finally:
        server.shutdown()
        server.server_close()
