"""Fit per requirement: the Posting's text is split into requirement lines in code,
Jev says for each whether it is a must-have, a nice-to-have or not a requirement, and
whether the Candidate's anonymised CV facts meet it; code turns the answers into
`must_cov`, `hard_miss` and `nice_cov` on the Posting. `must_cov` is the score's fit
term (see test_score_postings for its weight), and three hard misses keep a Posting
out of the shortlist."""

from __future__ import annotations

import json
import re

import pytest

import jev_bodies as jev
from test_score_postings import (
    ANONYMISE, KINDS, SCORE, _answers, _jev, _looked_up, _posting, _score, _sent,
    _system_one, _unscored,
)

AD = """Intégrateur Make (H/F)

Qui sommes-nous ?
Violette Conseil accompagne les PME de la région depuis 2010. Nous sommes une équipe passionnée.

Vos missions :
- Automatiser les flux entre CRM et facturation
- Former les équipes aux scénarios Make

Votre profil :
- Maîtrise de Make et n8n exigée
- Expérience de 2 ans en intégration d'API
- Une connaissance de Salesforce serait un plus

Nos avantages :
- Tickets restaurant et mutuelle prise en charge à 100 %
- Prime annuelle sur objectifs
"""
# The lines code finds in AD, in order (years are left to the too-senior check).
AD_LINES = [
    "Automatiser les flux entre CRM et facturation",
    "Former les équipes aux scénarios Make",
    "Maîtrise de Make et n8n exigée",
    "Expérience en intégration d'API",
    "Une connaissance de Salesforce serait un plus",
]


def _cv_facts(vault) -> None:
    """The identity note and the anonymised CV facts on file, as after setup."""
    vault.write_identity()
    run = vault.run(ANONYMISE, "--profile", "menuisier", "--language", "fr")
    assert run.exit_code == 0, run.stdout + run.stderr


def _fit(*lines: tuple[str, float, float]) -> dict:
    """Jev's answers to the requirement questions: per line, its kind, the probability
    of that kind, and P(the CV facts meet it)."""
    answers = {}
    for number, (kind, p_kind, met) in enumerate(lines, start=1):
        answers[f"req_{number}_kind"] = jev.choice(kind, KINDS, p=p_kind)
        answers[f"menuisier__req_{number}_met"] = jev.noul(met)
    return answers


AD_ANSWERS = _fit(
    ("not_a_requirement", 0.9, 0.8),
    ("not_a_requirement", 0.9, 0.6),
    ("must_have", 0.9, 0.9),
    ("must_have", 0.8, 0.1),
    ("nice_to_have", 0.9, 0.2),
)


def _ad_posting(vault, text: str = AD) -> str:
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"text": text})
    return pid


def test_a_recorded_posting_gets_its_fit_per_requirement(vault):
    _cv_facts(vault)
    pid = _ad_posting(vault)

    _score(vault, _jev(vault, {pid: {**_answers(), **AD_ANSWERS}}))

    posting = vault.postings()[pid]
    # Each line counts as a must-have by P(must_have), met by P(met):
    # must: (.05*.8 + .05*.6 + .9*.9 + .8*.1 + .05*.2) / (.05+.05+.9+.8+.05) = .97 / 1.85
    # nice: (.05*.8 + .05*.6 + .05*.9 + .1*.1 + .9*.2) / (.05+.05+.05+.1+.9) = .305 / 1.15
    assert posting["must_cov"] == 0.524
    assert posting["nice_cov"] == 0.265
    assert posting["hard_miss"] == 1  # line 4: clearly a must-have, clearly not met


def _asked_lines(request: dict) -> dict[str, list[str]]:
    """The requirement line each requirement question quotes, by question kind."""
    asked: dict[str, list[str]] = {"kind": [], "met": []}
    for qid, question in request["questions"].items():
        if "req_" in qid:
            [line] = re.findall(r"«(.*)»", question["instructions"])
            asked[qid.rsplit("_", 1)[1]].append(line)
    return asked


def test_the_request_asks_two_questions_per_requirement_line_without_boilerplate(vault):
    _cv_facts(vault)
    pid = _ad_posting(vault)

    _score(vault, _jev(vault, {pid: {**_answers(), **AD_ANSWERS}}))

    request = _sent(vault, pid)  # one saved call for the Posting
    assert _asked_lines(request) == {"kind": AD_LINES, "met": AD_LINES}
    assert set(request["questions"]["req_1_kind"]["criteria"]) == set(KINDS)
    assert set(request["questions"]["menuisier__req_1_met"]["criteria"]) == {"true", "false"}
    sent = json.dumps(request["questions"], ensure_ascii=False)
    for boilerplate in ("Violette Conseil accompagne", "Tickets restaurant", "Prime annuelle"):
        assert boilerplate not in sent
    assert not re.search(r"\d+\s*ans", sent)  # years are judged in code, never by Jev


def test_the_request_holds_the_anonymised_cv_facts_with_gaps_and_nothing_on_age_or_health(
        vault):
    vault.write_identity()
    cv = vault.root / "2-profiles" / "menuisier" / "cv" / "source" / "cv--fr.md"
    cv.write_text(cv.read_text(encoding="utf-8") + (
        "\n## Limites\n\n"
        "- No paid client AI project delivered yet\n"
        "- Pas encore d'expérience cloud (AWS, Azure, GCP)\n"
        "\n## Divers\n\n"
        "- Née en 1985, 41 ans\n"
        "- Reconnaissance RQTH depuis 2020\n"
        "- Mi-temps thérapeutique en 2023 après un burn-out\n"
    ), encoding="utf-8")
    assert vault.run(ANONYMISE, "--profile", "menuisier", "--language", "fr").exit_code == 0
    pid = _ad_posting(vault)

    _score(vault, _jev(vault, {pid: {**_answers(), **AD_ANSWERS}}))

    evidence = _sent(vault, pid)["state"]["candidate"]["menuisier"]["evidence"]
    sent = "\n".join(evidence)
    assert "Built 40 n8n workflows linking a CRM to invoicing, saving 6 hours a week" in sent
    assert "Limites: No paid client AI project delivered yet" in evidence
    assert "Limites: Pas encore d'expérience cloud (AWS, Azure, GCP)" in evidence
    for personal in ("1985", "41 ans", "RQTH", "thérapeutique", "burn-out", "Camille",
                     "Durand", "example.org", "12 34 56 78"):
        assert personal not in sent


def test_an_english_posting_is_measured_against_the_english_cv_facts(vault):
    _cv_facts(vault)
    english = vault.root / "2-profiles" / "menuisier" / "cv" / "cv_facts--en.md"
    english.write_text("---\nfacts:\n- id: cvf-english\n  section: Experience\n"
                       "  text: Built CRM integrations with n8n\n---\n", encoding="utf-8")
    pid = _ad_posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"language": "en"})

    _score(vault, _jev(vault, {pid: {**_answers(), **AD_ANSWERS}}))

    assert _sent(vault, pid)["state"]["candidate"]["menuisier"]["evidence"] == [
        "Experience: Built CRM integrations with n8n"]


def test_only_facts_about_the_candidates_own_age_or_health_are_kept_from_jev(vault):
    _cv_facts(vault)
    pid = _ad_posting(vault)
    vault.set_frontmatter("2-profiles/menuisier/cv/cv_facts--fr.md", {"facts": [
        {"id": "cvf-insurer", "section": "Expérience",
         "text": "Built a claims-tracking tool for a health insurer"},
        {"id": "cvf-clinic", "section": "Expérience",
         "text": "Automatisation des rendez-vous d'un centre médical avec n8n"},
        {"id": "cvf-born", "section": "Divers", "text": "Born in 1985, 41 years old"},
        {"id": "cvf-own-health", "section": "Santé", "text": "Asthme léger"},
        {"id": "cvf-leave", "section": "Parcours", "text": "Arrêt maladie en 2023"},
    ]})

    _score(vault, _jev(vault, {pid: {**_answers(), **AD_ANSWERS}}))

    evidence = _sent(vault, pid)["state"]["candidate"]["menuisier"]["evidence"]
    assert evidence == [
        "Expérience: Built a claims-tracking tool for a health insurer",
        "Expérience: Automatisation des rendez-vous d'un centre médical avec n8n",
    ]


def test_an_identity_value_in_the_cv_facts_stops_the_tool_before_anything_is_sent(vault):
    _cv_facts(vault)
    pid = _ad_posting(vault)
    # As if the Candidate had typed their phone into a fact after anonymising.
    vault.set_frontmatter("2-profiles/menuisier/cv/cv_facts--fr.md", {"facts": [
        {"id": "cvf-planted", "section": "Expérience",
         "text": "Joignable au 06 12 34 56 78 pour des missions n8n"}]})

    with _system_one({**_answers(), **AD_ANSWERS}) as stub:
        vault.write_env({"JEV_API_KEY": "test-jev-key-123", "JEV_API_URL": stub.url})
        run = vault.run(SCORE, env={"JOBPIPE_RECORDINGS_DIR": ""})

    assert run.exit_code == 5, run.stdout + run.stderr
    assert (run.body["code"], run.body["next_step"]) == ("E404", "escalate")
    assert "cv_facts--fr.md" in run.body["detail"] and "phone" in run.body["detail"]
    assert "12 34 56 78" not in run.stdout
    assert stub.received == []
    assert not list((vault.root / "9-system/data").glob("raw/*/jev/*.json"))
    assert _unscored(vault.postings()[pid])


def test_a_long_ad_is_asked_about_its_first_20_requirement_lines(vault):
    _cv_facts(vault)
    bullets = [f"Connaissance de l'outil numéro {n}" for n in range(1, 31)]
    pid = _ad_posting(vault, "Votre profil :\n" + "\n".join(f"- {b}" for b in bullets))

    _score(vault, _jev(vault, {pid: {**_answers(), **_fit(*[("must_have", 0.9, 0.9)] * 20)}}))

    assert _asked_lines(_sent(vault, pid))["kind"] == bullets[:20]
    assert vault.postings()[pid]["must_cov"] == 0.9


SALARY_ON = {"salary": {"enabled": True, "target_net_monthly": 2000, "weight": 1}}


def test_a_posting_with_no_requirement_lines_gets_no_fit_and_waits_in_triage_unscored(vault):
    _cv_facts(vault)
    pid = _ad_posting(vault, "Automatiser les flux entre CRM et facturation.")
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"salary_net_min": 2400})
    vault.set_frontmatter("2-profiles/menuisier/scoring.md", SALARY_ON)

    _score(vault, _jev(vault, {pid: _answers(fit=0.85)}))

    posting = vault.postings()[pid]
    assert {"must_cov", "hard_miss", "nice_cov"}.isdisjoint(posting)
    assert not [qid for qid in _sent(vault, pid)["questions"] if "req_" in qid]
    # Its Gates are judged, and its pay shown, but pay alone never makes a score.
    assert posting["gates"]["vivier"] == 0.98
    assert posting["score_answers"] == {"salary": 1.0}
    assert (posting["score"], posting["priority"]) == (None, None)
    assert (posting["route"], posting["status"]) == ("triage", "to_triage")


def test_without_cv_facts_postings_wait_in_triage_unscored(vault):
    pid = _ad_posting(vault)

    run = _score(vault, _jev(vault, {pid: _answers(fit=0.85)}, cv_facts=False))

    assert run.body["data"]["fit"] == "no_cv_facts"
    posting = vault.postings()[pid]
    assert (posting["score"], posting["status"]) == (None, "to_triage")
    assert run.body["data"]["triage"] == [pid]


# 10 must-haves met, then `missed` clearly missed, out of 13 requirement lines.
LONG_AD = "Votre profil :\n" + "\n".join(f"- Connaissance de l'outil numéro {n}"
                                         for n in range(1, 14))


@pytest.mark.parametrize(("missed", "must_cov", "status"), [
    (2, 0.812, "shortlisted"),  # (11 * .95 * .95 + 2 * .95 * .05) / (13 * .95)
    (3, 0.742, "to_triage"),    # (10 * .95 * .95 + 3 * .95 * .05) / (13 * .95)
])
def test_three_hard_misses_keep_a_high_scoring_posting_out_of_the_shortlist(
        vault, missed, must_cov, status):
    _cv_facts(vault)
    pid = _ad_posting(vault, LONG_AD)
    lines = [("must_have", 0.95, 0.95)] * (13 - missed) + [("must_have", 0.95, 0.05)] * missed

    run = _score(vault, _jev(vault, {pid: {**_answers(), **_fit(*lines)}}))

    posting = vault.postings()[pid]
    assert (posting["must_cov"], posting["hard_miss"]) == (must_cov, missed)
    assert posting["score"] == must_cov  # over the shortlist line (0.7) either way
    assert posting["status"] == status
    # Only a Posting about to be shortlisted is looked up in the register (ADR 0002).
    assert bool(_looked_up(vault)) is (status == "shortlisted")
    assert bool(run.body["data"]["applications"]["created"]) is (status == "shortlisted")
