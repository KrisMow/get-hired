"""Each Application in drafting gets a Draft that passed the code QA check.

The agent asks `draft_brief` for the Channel, format and inputs, writes the
Draft with the application-voice skill, and hands it to `write_draft`, which
refuses personal details and unbacked claims, runs the code QA check, writes
the Draft into the Application note and moves it on to Approval.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import PRODUCT_VAULT
from test_triage_sweep import _label, _posting, _sweep

ANONYMISE = "jobpipe.tools.anonymise_cv"
BRIEF = "jobpipe.tools.draft_brief"
WRITE = "jobpipe.tools.write_draft"

FORMATS_NOTE = PRODUCT_VAULT / ".agents" / "skills" / "application-voice" / "references" / "formats.md"


def _example(heading: str) -> str:
    """The example Draft under a format's heading in the voice skill's formats.md."""
    text = FORMATS_NOTE.read_text(encoding="utf-8")
    section = text.split(f"## {heading}", 1)[1].split("\n## ", 1)[0]
    quoted = [line[2:] if line.startswith("> ") else "" for line in section.splitlines()
              if line.startswith(">")]
    return "\n".join(quoted).strip()


DIRECT_EMAIL = _example("direct_email")
SUBJECT, DIRECT_EMAIL_TEXT = (part.strip() for part in DIRECT_EMAIL.split("\n", 1))
SUBJECT = SUBJECT.removeprefix("**Objet :** ")
AGENCY_REPLY = _example("agency_reply")
FORM_FIELD = _example("form_field")
LINKEDIN_NOTE = _example("linkedin_note")
FOLLOW_UP = _example("follow_up")


VALID_CONTACT = {"name": "Claire", "role": "CTO", "email": "claire@violette.example",
                 "verified": "valid"}


def _application(vault, poster_type: str = "direct", contact: dict | None = VALID_CONTACT) -> str:
    """A shortlisted Posting with its Application in drafting, and the CV facts on file."""
    vault.write_identity()
    assert vault.run(ANONYMISE, "--profile", "menuisier", "--language", "fr").exit_code == 0
    pid = _posting(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"poster_type": poster_type})
    _label(vault, pid, "apply", "menuisier")
    _sweep(vault)
    vault.set_frontmatter(f"6-job-applications/{pid}.md", {"contact": contact})
    return pid


def _fact_ids(vault) -> list[str]:
    facts = vault.note(vault.root / "2-profiles" / "menuisier" / "cv" / "cv_facts--fr.md")["facts"]
    return [fact["id"] for fact in facts]


def _draft(vault, **fields) -> dict:
    [fact] = _fact_ids(vault)[:1]
    return {
        "format": "direct_email", "language": "fr", "subject": SUBJECT,
        "text": DIRECT_EMAIL_TEXT, "maxlength": None,
        "claims": [{"claim": "built n8n workflows linking a CRM to invoicing",
                    "cv_fact_id": fact}],
        **fields,
    }


def _write(vault, pid: str, draft: dict, env: dict | None = None):
    path = vault.scratch / f"draft-{len(list(vault.scratch.iterdir()))}.json"
    path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    return vault.run(WRITE, "--posting-id", pid, "--input", str(path), env=env)


def _app(vault, pid: str) -> dict:
    return vault.note(vault.root / "6-job-applications" / f"{pid}.md")


def _app_text(vault, pid: str) -> str:
    return (vault.root / "6-job-applications" / f"{pid}.md").read_text(encoding="utf-8")


def test_a_passing_draft_is_written_to_the_body_and_its_details_to_the_properties(vault):
    pid = _application(vault)
    draft = _draft(vault)

    run = _write(vault, pid, draft)

    assert run.exit_code == 0, run.stdout + run.stderr
    body = _app_text(vault, pid).split("---", 2)[2]
    assert "## Draft: initial" in body
    assert DIRECT_EMAIL_TEXT in body
    assert SUBJECT in body
    [entry] = _app(vault, pid)["drafts"]
    assert entry["kind"] == "initial"
    assert entry["subject"] == SUBJECT
    assert entry["char_count"] == len(DIRECT_EMAIL_TEXT)
    assert entry["maxlength"] is None
    assert entry["claims"] == draft["claims"]
    assert entry["qa_attempts"] == 1
    assert _app(vault, pid)["status"] == "to_approve"


def test_a_draft_holding_a_real_value_from_the_identity_note_is_refused(vault):
    pid = _application(vault)
    before = _app_text(vault, pid)
    signed = DIRECT_EMAIL_TEXT.replace("{{FIRST_NAME}}", "Camille Durand")

    run = _write(vault, pid, _draft(vault, text=signed))

    assert run.exit_code == 2
    assert run.body["code"] == "E510"
    assert run.body["next_step"] == "fix_request"
    assert "Camille" not in run.stdout and "Durand" not in run.stdout
    assert _app_text(vault, pid) == before


def test_a_real_phone_number_in_the_subject_is_refused_too(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault, subject="Appelez-moi au +33 6 12 34 56 78"))

    assert run.body["code"] == "E510"
    assert "12 34" not in run.stdout


@pytest.mark.parametrize("phone", ["06 12 34 56 78", "06.12.34.56.78", "0612345678",
                                   "+33 (0)6 12 34 56 78", "0033 6 12 34 56 78"])
def test_a_real_phone_number_is_refused_whatever_its_format(vault, phone):
    pid = _application(vault)  # the identity note holds "+33 6 12 34 56 78"
    text = DIRECT_EMAIL_TEXT.replace("Belle journée,", f"Appelez-moi au {phone}.\n\nBelle journée,")

    run = _write(vault, pid, _draft(vault, text=text))

    assert run.body["code"] == "E510"
    assert "phone" in run.body["detail"]


def test_a_claim_not_tied_to_an_existing_cv_fact_id_is_refused(vault):
    pid = _application(vault)
    before = _app_text(vault, pid)
    claims = [{"claim": "led a team of 20 engineers", "cv_fact_id": "cvf-00000000"}]

    run = _write(vault, pid, _draft(vault, claims=claims))

    assert run.exit_code == 2
    assert run.body["code"] == "E505"
    assert "led a team of 20 engineers" in run.body["detail"]
    assert _app_text(vault, pid) == before


def test_a_claim_without_a_cv_fact_id_is_refused(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault, claims=[{"claim": "speaks Japanese"}]))

    assert run.body["code"] == "E505"


# ---------- The code QA check, on the voice skill's own format examples ----------

def _form_answer(vault, text: str, maxlength: int):
    """Write a form_field Draft (a Direct Poster with no verified contact)."""
    pid = _application(vault, contact=None)
    run = _write(vault, pid, _draft(vault, format="form_field", subject=None, text=text,
                                    maxlength=maxlength))
    return pid, run


def _failures(run) -> list[dict]:
    return run.body["data"]["failures"]


@pytest.mark.parametrize(
    ("poster_type", "contact", "fmt", "text", "maxlength"),
    [
        ("direct", VALID_CONTACT, "direct_email", DIRECT_EMAIL_TEXT, None),
        ("cabinet", VALID_CONTACT, "agency_reply", AGENCY_REPLY, None),
        ("direct", None, "form_field", FORM_FIELD, 360),
        ("direct", None, "form_field", LINKEDIN_NOTE, 250),
    ],
)
def test_the_skill_format_examples_pass_the_code_check(
    vault, poster_type, contact, fmt, text, maxlength,
):
    pid = _application(vault, poster_type=poster_type, contact=contact)

    run = _write(vault, pid, _draft(vault, format=fmt, text=text, maxlength=maxlength))

    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["failures"] == []
    assert _app(vault, pid)["status"] == "to_approve"


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        (DIRECT_EMAIL_TEXT.replace("Mon CV est en pièce jointe.",
                                   "N'hésitez pas à me contacter, mon CV est en pièce jointe."),
         "n'hésitez pas à"),
        (DIRECT_EMAIL_TEXT.replace("Basé à Toulouse,", "Passionné et basé à Toulouse,"),
         "passionné"),
        (DIRECT_EMAIL_TEXT.replace("Bonjour Claire,", "Bonjour Claire, I am thrilled to apply."),
         "i am thrilled to"),
    ],
)
def test_a_banned_phrase_fails_with_a_hint_naming_it(vault, text, phrase):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault, text=text))

    assert run.exit_code == 2
    assert run.body["code"] == "E504"
    [failure] = _failures(run)
    assert failure["rule"] == "banned_phrase"
    assert phrase in failure["hint"].casefold()


def test_the_accepted_je_me_permets_of_a_follow_up_passes(vault):
    pid = _application(vault)
    vault.set_frontmatter(f"6-job-applications/{pid}.md",
                          {"current_draft": "follow_up", "channel": "email"})

    run = _write(vault, pid, _draft(vault, format="follow_up", subject=None, text=FOLLOW_UP))

    assert run.exit_code == 0, run.stdout
    assert "## Draft: follow-up" in _app_text(vault, pid)


def test_a_form_answer_over_its_maxlength_fails_with_how_much_to_cut(vault):
    _, run = _form_answer(vault, FORM_FIELD, maxlength=300)  # the example is 319 characters

    assert run.body["code"] == "E503"
    [failure] = _failures(run)
    assert failure["rule"] == "over_maxlength"
    assert "19 over the maxlength of 300" in failure["hint"]
    assert "255–270" in failure["hint"]  # 85–90% of 300


def test_a_form_answer_well_under_its_maxlength_passes_with_a_fill_hint(vault):
    pid, run = _form_answer(vault, FORM_FIELD, maxlength=500)

    assert run.exit_code == 0
    [warning] = run.body["data"]["warnings"]
    assert warning["rule"] == "fill_ratio"
    assert "425–450" in warning["hint"]
    assert _app(vault, pid)["drafts"][0]["maxlength"] == 500


@pytest.mark.parametrize("leftover", ["{company}", "{{COMPANY}}", "[NOM DU POSTE]", "[lien]"])
def test_leftover_template_text_fails_but_send_pack_placeholders_do_not(vault, leftover):
    pid = _application(vault)
    text = DIRECT_EMAIL_TEXT.replace("dans HubSpot", f"dans HubSpot chez {leftover}")

    run = _write(vault, pid, _draft(vault, text=text))

    assert run.body["code"] == "E502"
    [failure] = _failures(run)
    assert failure["rule"] == "leftover_template"
    assert failure["hint"].startswith(f"Leftover template text: {leftover}. ")  # not {{FIRST_NAME}}


def test_more_than_one_em_dash_fails(vault):
    text = FORM_FIELD.replace(", et c'est là", " — et c'est là").replace(
        ", et je suis", " — et je suis")

    _, run = _form_answer(vault, text, maxlength=360)

    assert run.body["code"] == "E504"
    [failure] = _failures(run)
    assert failure["rule"] == "em_dash"
    assert "2 em dashes" in failure["hint"]


def test_any_em_dash_fails_in_a_field_under_300_characters(vault):
    text = LINKEDIN_NOTE.replace(". Je construis", " — je construis")

    _, run = _form_answer(vault, text, maxlength=250)

    [failure] = _failures(run)
    assert failure["rule"] == "em_dash"
    assert "at most 0" in failure["hint"]


def test_the_subject_may_hold_its_em_dash(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault))  # "Intégrateur no-code — vos relances…"

    assert run.exit_code == 0


def test_more_than_one_exclamation_mark_fails(vault):
    text = LINKEDIN_NOTE.replace("m'intrigue.", "m'intrigue !")

    _, run = _form_answer(vault, text, maxlength=250)

    assert run.body["code"] == "E504"
    [failure] = _failures(run)
    assert failure["rule"] == "exclamation_mark"
    assert "2 exclamation marks" in failure["hint"]


def test_two_sentences_opening_with_the_same_word_fail(vault):
    pid = _application(vault, poster_type="cabinet")
    text = AGENCY_REPLY.replace("Mon CV est en pièce jointe.", "Je joins mon CV.")

    run = _write(vault, pid, _draft(vault, format="agency_reply", text=text))

    assert run.body["code"] == "E504"
    [failure] = _failures(run)
    assert failure["rule"] == "repeated_opening"
    assert "«je» (2×)" in failure["hint"]


def test_every_failing_rule_is_listed_with_its_own_hint(vault):
    text = FORM_FIELD + " Valeur ajoutée garantie !!"

    _, run = _form_answer(vault, text, maxlength=300)

    rules = {failure["rule"]: failure for failure in _failures(run)}
    assert set(rules) == {"over_maxlength", "banned_phrase", "exclamation_mark"}
    assert run.body["code"] == "E503"
    assert all(failure["hint"] for failure in rules.values())


def _set_fill_ratio(vault, ratio: str) -> None:
    rules = vault.root / ".agents/skills/application-voice/banned-phrases.yaml"
    text = rules.read_text(encoding="utf-8")
    start = text.index("  target_fill_ratio:")
    end = text.index("\n", start)
    rules.write_text(text[:start] + f"  target_fill_ratio: {ratio}" + text[end:], encoding="utf-8")


def test_the_fill_ratio_comes_from_the_skill_list(vault):
    _set_fill_ratio(vault, "{ min: 0.50, ideal_max: 0.60, hard_max: 1.0 }")

    pid, run = _form_answer(vault, FORM_FIELD, maxlength=500)  # 319 of 500: 64%

    assert run.exit_code == 0
    [warning] = run.body["data"]["warnings"]
    assert "250–300" in warning["hint"]


def test_a_form_answer_over_its_maxlength_fails_whatever_the_list_allows(vault):
    _set_fill_ratio(vault, "{ min: 0.85, ideal_max: 0.90, hard_max: 1.2 }")

    _, run = _form_answer(vault, FORM_FIELD, maxlength=300)  # 319 characters

    assert run.body["code"] == "E503"
    assert "19 over the maxlength of 300" in _failures(run)[0]["hint"]


def test_an_exclamation_mark_in_the_subject_counts_too(vault):
    pid = _application(vault)
    text = DIRECT_EMAIL_TEXT.replace("Belle journée,", "Belle journée !")

    run = _write(vault, pid, _draft(vault, subject="Intégrateur no-code — vos relances !",
                                    text=text))

    assert run.body["code"] == "E504"
    [failure] = _failures(run)
    assert failure["rule"] == "exclamation_mark"
    assert "2 exclamation marks" in failure["hint"]


def test_an_emoji_in_the_subject_fails(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault, subject="Intégrateur no-code 🚀"))

    assert run.body["code"] == "E504"
    assert [f["rule"] for f in _failures(run)] == ["emoji"]


ENGLISH_EMAIL = (
    "Hello Claire,\n\nYour job post mentions client reminders that the team still sends by "
    "hand in HubSpot, and that is exactly the kind of work I enjoy automating.\n\n"
    "Last year I built a reminder system with Make that saved the team about six hours of "
    "manual work every week.\n\nMy CV is attached, and I would be glad to show you one of "
    "these workflows in a short call.\n\nBest regards,\n{{FIRST_NAME}}"
)


def test_a_draft_not_in_the_requested_language_fails_with_a_hint(vault):
    pid = _application(vault)  # a French Posting

    run = _write(vault, pid, _draft(vault, subject="Make reminders", text=ENGLISH_EMAIL))

    assert run.exit_code == 2
    [failure] = _failures(run)
    assert failure["rule"] == "language"
    assert "French" in failure["hint"]


def test_a_draft_in_the_requested_language_passes_the_language_check(vault):
    pid = _application(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"language": "en"})

    run = _write(vault, pid, _draft(vault, language="en", subject="Make reminders",
                                    text=ENGLISH_EMAIL))

    assert run.exit_code == 0, run.stdout


# ---------- CV facts in the Posting's language ----------

ENGLISH_FACT = "Built n8n workflows linking a CRM to invoicing for a joinery"


def _english_cv_facts(vault) -> str:
    """The Profile's English CV facts on file too; returns the one fact's id."""
    cv = vault.root / "2-profiles" / "menuisier" / "cv"
    (cv / "source" / "cv--en.md").write_text(f"# Experience\n\n- {ENGLISH_FACT}\n",
                                             encoding="utf-8")
    run = vault.run(ANONYMISE, "--profile", "menuisier", "--language", "en")
    assert run.exit_code == 0, run.stdout
    [fact] = vault.note(cv / "cv_facts--en.md")["facts"]
    return fact["id"]


def test_an_english_posting_gets_the_english_cv_facts(vault):
    pid = _application(vault)
    english = _english_cv_facts(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"language": "en"})

    data = vault.run(BRIEF, "--posting-id", pid).body["data"]

    assert [fact["id"] for fact in data["cv_facts"]] == [english]
    assert data["cv_facts_language"] == "en"
    assert data["cv_fallback"] is None


def test_a_french_posting_keeps_the_french_cv_facts_when_english_ones_exist(vault):
    pid = _application(vault)
    _english_cv_facts(vault)

    data = vault.run(BRIEF, "--posting-id", pid).body["data"]

    assert [fact["id"] for fact in data["cv_facts"]] == _fact_ids(vault)
    assert data["cv_facts_language"] == "fr"


def test_a_posting_whose_language_has_no_cv_facts_gets_the_other_language_and_is_flagged(vault):
    pid = _application(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"language": "en"})

    data = vault.run(BRIEF, "--posting-id", pid).body["data"]
    run = _write(vault, pid, _draft(vault, language="en", subject="Make reminders",
                                    text=ENGLISH_EMAIL))

    assert [fact["id"] for fact in data["cv_facts"]] == _fact_ids(vault)
    assert data["cv_facts_language"] == "fr"
    assert "English" in data["cv_fallback"] and "French" in data["cv_fallback"]
    assert run.exit_code == 0, run.stdout
    assert _app(vault, pid)["cv_fallback"] == data["cv_fallback"]


def test_a_claim_tied_to_a_fact_of_the_other_language_is_refused(vault):
    pid = _application(vault)
    english = _english_cv_facts(vault)

    run = _write(vault, pid, _draft(vault, claims=[{"claim": "built n8n workflows",
                                                    "cv_fact_id": english}]))

    assert run.body["code"] == "E505"


# ---------- The rewrite loop ----------

BANNED = DIRECT_EMAIL_TEXT.replace("Mon CV est en pièce jointe.",
                                   "N'hésitez pas à me contacter, mon CV est en pièce jointe.")


def test_a_failed_check_keeps_the_application_in_drafting_and_hints_a_rewrite(vault):
    pid = _application(vault)

    run = _write(vault, pid, _draft(vault, text=BANNED))

    assert run.exit_code == 2
    assert run.body["next_step"] == "fix_request"
    assert "2 rewrite(s) left" in run.body["hint"]
    application = _app(vault, pid)
    assert application["status"] == "drafting"
    assert application["drafts"][0]["qa_attempts"] == 1
    assert BANNED in _app_text(vault, pid)  # the Candidate can read what failed


def test_a_rewrite_that_passes_replaces_the_draft_and_moves_to_to_approve(vault):
    pid = _application(vault)
    _write(vault, pid, _draft(vault, text=BANNED))

    run = _write(vault, pid, _draft(vault))

    assert run.exit_code == 0, run.stdout
    text = _app_text(vault, pid)
    assert text.count("## Draft: initial") == 1
    assert BANNED not in text and DIRECT_EMAIL_TEXT in text
    application = _app(vault, pid)
    assert application["status"] == "to_approve"
    [entry] = application["drafts"]
    assert entry["qa_attempts"] == 2
    assert entry["qa_flagged"] is False


def test_the_third_failed_check_gives_e507_and_goes_to_approval_flagged(vault):
    pid = _application(vault)
    first = _write(vault, pid, _draft(vault, text=BANNED))
    second = _write(vault, pid, _draft(vault, text=BANNED))

    third = _write(vault, pid, _draft(vault, text=BANNED))

    assert (first.body["code"], second.body["code"]) == ("E504", "E504")
    assert "1 rewrite(s) left" in second.body["hint"]
    assert third.exit_code == 5
    assert third.body["code"] == "E507"
    assert third.body["next_step"] == "escalate"
    assert third.body["data"]["failures"][0]["rule"] == "banned_phrase"
    application = _app(vault, pid)
    assert application["status"] == "to_approve"
    [entry] = application["drafts"]
    assert entry["qa_attempts"] == 3
    assert entry["qa_flagged"] is True


def test_a_flagged_draft_takes_no_further_rewrite(vault):
    pid = _application(vault)
    for _ in range(3):
        _write(vault, pid, _draft(vault, text=BANNED))

    run = _write(vault, pid, _draft(vault))

    assert run.body["code"] == "E002"
    assert _app(vault, pid)["drafts"][0]["qa_attempts"] == 3


def test_qa_results_are_recorded_per_draft(vault):
    pid = _application(vault)
    _write(vault, pid, _draft(vault, text=BANNED))
    _write(vault, pid, _draft(vault))

    [entry] = _app(vault, pid)["drafts"]

    assert [result["attempt"] for result in entry["qa"]] == [1, 2]
    failed, passed = entry["qa"]
    assert failed["passed"] is False
    assert [(f["code"], f["rule"]) for f in failed["failures"]] == [("E504", "banned_phrase")]
    assert "n'hésitez pas à" in failed["failures"][0]["hint"].casefold()
    assert passed["passed"] is True and passed["failures"] == []
    assert failed["ts"] == passed["ts"] == "2026-11-29T07:00:00Z"


def test_the_follow_up_draft_keeps_its_own_qa_record_beside_the_initial_one(vault):
    pid = _application(vault)
    _write(vault, pid, _draft(vault, text=BANNED))
    _write(vault, pid, _draft(vault))
    vault.set_frontmatter(f"6-job-applications/{pid}.md",
                          {"current_draft": "follow_up", "status": "drafting"})

    _write(vault, pid, _draft(vault, format="follow_up", subject=None, text=FOLLOW_UP))

    initial, follow_up = _app(vault, pid)["drafts"]
    assert (initial["kind"], initial["qa_attempts"]) == ("initial", 2)
    assert (follow_up["kind"], follow_up["qa_attempts"]) == ("follow_up", 1)
    text = _app_text(vault, pid)
    assert "## Draft: initial" in text and "## Draft: follow-up" in text


# ---------- One banned-phrases list ----------

REPO = PRODUCT_VAULT.parents[1]
# Local-only folders: virtualenvs, caches, and the gitignored reference material.
SKIP_DIRS = {".venv", "node_modules", ".pytest_cache", ".mypy_cache", "uncommitted", ".scratch",
             "worktrees"}


def _repo_files(name_start: str) -> list[str]:
    found = []
    for folder, dirs, files in os.walk(REPO):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".git")]
        found += [str((Path(folder) / f).relative_to(REPO)) for f in files
                  if f.startswith(name_start)]
    return found


def test_the_banned_phrases_list_exists_in_exactly_one_file():
    assert _repo_files("banned-phrases") == [
        "src/get-hired-obsidian-vault/.agents/skills/application-voice/banned-phrases.yaml"
    ]
    skill = (PRODUCT_VAULT / ".agents/skills/application-voice/SKILL.md").read_text(encoding="utf-8")
    assert "banned-phrases.yaml" in skill


def test_the_code_check_reads_the_skill_list(vault):
    pid = _application(vault)
    rules = vault.root / ".agents/skills/application-voice/banned-phrases.yaml"
    text = rules.read_text(encoding="utf-8")
    rules.write_text(text.replace("\nen:\n", '\nen:\n  - pattern: "hubspot"\n    severity: block\n'),
                     encoding="utf-8")

    run = _write(vault, pid, _draft(vault))

    assert run.body["code"] == "E504"
    assert "hubspot" in run.body["data"]["failures"][0]["hint"].casefold()


def test_a_missing_banned_phrases_list_is_escalated_not_skipped(vault):
    pid = _application(vault)
    (vault.root / ".agents/skills/application-voice/banned-phrases.yaml").unlink()

    run = _write(vault, pid, _draft(vault))

    assert run.body["code"] == "E003"
    assert run.body["next_step"] == "escalate"
    assert _app(vault, pid)["drafts"] == []


# ---------- Channel and format (MVP rules) ----------

UNVERIFIED = {**VALID_CONTACT, "verified": "catch_all"}


@pytest.mark.parametrize(
    ("poster_type", "contact", "channel", "fmt"),
    [
        ("direct", VALID_CONTACT, "email", "direct_email"),
        ("direct", UNVERIFIED, "form", "form_field"),
        ("direct", None, "form", "form_field"),
        ("unknown", VALID_CONTACT, "email", "direct_email"),
        ("unknown", None, "form", "form_field"),
        ("cabinet", VALID_CONTACT, "email", "agency_reply"),
        ("cabinet", None, "form", "agency_reply"),
        # Only a Cabinet gets an agency_reply: an ESN is the Employer, an Interim
        # employs the Candidate too.
        ("interim", VALID_CONTACT, "email", "direct_email"),
        ("interim", None, "form", "form_field"),
        ("esn", VALID_CONTACT, "email", "direct_email"),
        ("esn", UNVERIFIED, "form", "form_field"),
    ],
)
def test_channel_and_format_follow_the_mvp_rules_for_each_poster_type(
    vault, poster_type, contact, channel, fmt,
):
    pid = _application(vault, poster_type=poster_type, contact=contact)

    run = vault.run(BRIEF, "--posting-id", pid)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert (run.body["data"]["channel"], run.body["data"]["format"]) == (channel, fmt)


def test_a_follow_up_keeps_its_channel_and_uses_the_follow_up_format(vault):
    pid = _application(vault, poster_type="cabinet", contact=None)
    vault.set_frontmatter(f"6-job-applications/{pid}.md",
                          {"current_draft": "follow_up", "channel": "form"})

    run = vault.run(BRIEF, "--posting-id", pid)

    assert (run.body["data"]["kind"], run.body["data"]["channel"],
            run.body["data"]["format"]) == ("follow_up", "form", "follow_up")


def test_the_brief_gives_the_writer_only_anonymised_inputs_and_the_shared_list(vault):
    pid = _application(vault, contact=None)

    run = vault.run(BRIEF, "--posting-id", pid, "--maxlength", "400")

    data = run.body["data"]
    assert data["maxlength"] == 400
    assert data["language"] == "fr"
    assert data["posting"]["title"] == "Intégrateur Make"
    assert [fact["id"] for fact in data["cv_facts"]] == _fact_ids(vault)
    assert data["skill"] == ".agents/skills/application-voice/SKILL.md"
    assert data["banned_phrases"] == ".agents/skills/application-voice/banned-phrases.yaml"
    assert "{{FIRST_NAME}}" in data["placeholders"]
    for value in ("Camille", "Durand", "camille.durand", "12 34 56 78"):
        assert value not in run.stdout


def test_the_brief_passes_back_the_last_failed_checks_as_qa_feedback(vault):
    pid = _application(vault)
    _write(vault, pid, _draft(vault, text=BANNED))

    data = vault.run(BRIEF, "--posting-id", pid).body["data"]

    assert data["qa_attempts_left"] == 2
    assert [item["code"] for item in data["qa_feedback"]] == ["E504"]


def test_the_channel_is_recorded_in_the_application_when_the_draft_is_written(vault):
    pid = _application(vault, poster_type="cabinet", contact=None)

    run = _write(vault, pid, _draft(vault, format="agency_reply", subject=None, text=AGENCY_REPLY))

    assert run.exit_code == 0, run.stdout
    application = _app(vault, pid)
    assert application["channel"] == "form"
    assert application["drafts"][0]["format"] == "agency_reply"


def test_a_draft_in_another_format_than_the_rule_gives_is_refused(vault):
    pid = _application(vault, contact=None)  # form_field

    run = _write(vault, pid, _draft(vault, format="direct_email"))

    assert run.body["code"] == "E002"
    assert "form_field" in run.body["hint"]
    assert _app(vault, pid)["drafts"] == []


def test_a_broken_application_note_is_for_the_candidate_to_fix(vault):
    pid = _application(vault)
    (vault.root / "6-job-applications" / f"{pid}.md").write_text(
        "---\nstatus: [drafting\n---\n", encoding="utf-8")

    run = vault.run(BRIEF, "--posting-id", pid)

    assert run.body["code"] == "E003"
    assert run.body["next_step"] == "escalate"
