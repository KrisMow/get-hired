"""The CV anonymiser: placeholder-only CV text plus CV facts with stable ids."""

from __future__ import annotations

import re

from conftest import IDENTITY

TOOL = "jobpipe.tools.anonymise_cv"

# The fixture CV's Candidate, with the details the default identity leaves out.
CANDIDATE = {
    **IDENTITY,
    "address": "12 rue des Lilas, 31000 Toulouse",
    "linkedin": "https://www.linkedin.com/in/camille-durand-example",
    "github": "github.com/camdurand-example",
    "website": "https://camille-durand.example.net",
}


MENUISIER_FR = ("--profile", "menuisier", "--language", "fr")


def _anonymise(vault, *args, identity=CANDIDATE, profile=MENUISIER_FR):
    vault.write_identity(identity)
    return vault.run(TOOL, *profile, *args)


def _outputs(vault):
    text = (vault.root / "2-profiles" / "menuisier" / "cv" / "cv-anonymised--fr.md").read_text(encoding="utf-8")
    facts = vault.note(vault.root / "2-profiles" / "menuisier" / "cv" / "cv_facts--fr.md")["facts"]
    return text, facts


def test_anonymising_the_cv_gives_anonymised_text_and_cv_facts_with_ids(vault):
    run = _anonymise(vault)

    assert run.exit_code == 0, run.stdout + run.stderr
    body = run.body
    assert body["ok"] is True
    assert "no_personal_details" in body["checks"]
    text, facts = _outputs(vault)
    assert "Built 40 n8n workflows linking a CRM to invoicing" in text
    assert "{{FULL_NAME}}" in text
    claims = {fact["text"]: fact for fact in facts}
    built = claims["Built 40 n8n workflows linking a CRM to invoicing, saving 6 hours a week"]
    assert re.fullmatch(r"cvf-[0-9a-f]{8}", built["id"])
    assert built["section"] == "Expérience > Intégratrice no-code, Atelier Fictif (2022 – 2025)"
    assert "n8n, Make.com, Zapier, REST APIs, Python, SQL" in claims
    assert len({fact["id"] for fact in facts}) == len(facts)
    assert body["data"]["facts"] == len(facts)
    # Lines that only hold personal details are not claims.
    assert not any(fact["text"].startswith("{{") for fact in facts)


def test_no_identity_value_appears_in_either_output(vault):
    run = _anonymise(vault)

    assert run.exit_code == 0, run.stdout + run.stderr
    text, facts = _outputs(vault)
    facts_note = (vault.root / "2-profiles" / "menuisier" / "cv" / "cv_facts--fr.md").read_text(encoding="utf-8")
    for output in (text, facts_note, run.stdout):
        folded = output.casefold()
        for value in CANDIDATE.values():
            assert value.casefold() not in folded, value
        assert "camille" not in folded and "durand" not in folded
        assert "12 34 56 78" not in output and "12.34.56.78" not in output


def test_every_personal_detail_is_replaced_by_its_placeholder_including_links(vault):
    run = _anonymise(vault)

    assert run.exit_code == 0, run.stdout + run.stderr
    text, _ = _outputs(vault)
    assert text.startswith("---\n")
    lines = text.split("---\n", 2)[2].splitlines()
    assert lines[0] == "# {{FULL_NAME}}"
    assert "{{EMAIL}} · {{PHONE}} · {{ADDRESS}}" in lines
    assert "[LinkedIn]({{LINKEDIN_URL}}) · {{GITHUB_URL}} · {{WEBSITE_URL}}" in lines
    assert "Contact : {{FULL_NAME}}, {{PHONE}}" in lines
    # Product names that look like domains are skills, not links.
    assert "- Trained 12 colleagues on Make.com scenarios" in lines


def test_links_and_contact_details_missing_from_the_identity_note_are_still_replaced(vault):
    run = _anonymise(vault, identity=IDENTITY)  # no address or links on file

    assert run.exit_code == 0, run.stdout + run.stderr
    text, _ = _outputs(vault)
    assert "[LinkedIn]({{LINKEDIN_URL}}) · {{GITHUB_URL}} · {{WEBSITE_URL}}" in text
    assert "{{ADDRESS}}" in text and "rue des Lilas" not in text


def test_fact_ids_stay_the_same_when_the_cv_is_anonymised_again(vault):
    first = _anonymise(vault)
    _, facts_before = _outputs(vault)
    second = vault.run(TOOL, *MENUISIER_FR)
    _, facts_after = _outputs(vault)

    assert first.exit_code == second.exit_code == 0, second.stdout + second.stderr
    assert facts_after == facts_before


def test_a_fact_keeps_its_id_when_other_lines_of_the_cv_change(vault):
    _anonymise(vault)
    _, before = _outputs(vault)
    source = vault.root / "2-profiles" / "menuisier" / "cv" / "source" / "cv--fr.md"
    source.write_text(
        source.read_text(encoding="utf-8").replace(
            "## Formation", "## Formation\n\n- Certification n8n (2024)"
        ),
        encoding="utf-8",
    )
    vault.run(TOOL, *MENUISIER_FR)
    _, after = _outputs(vault)

    ids_after = {fact["text"]: fact["id"] for fact in after}
    assert all(ids_after[fact["text"]] == fact["id"] for fact in before)
    assert len(after) == len(before) + 1


def test_a_cv_file_named_after_the_candidate_does_not_leak_the_name(vault):
    source = vault.root / "2-profiles" / "menuisier" / "cv" / "source"
    (source / "cv--fr.md").rename(source / "CV-Camille-Durand.md")

    run = _anonymise(vault, "--cv", "2-profiles/menuisier/cv/source/CV-Camille-Durand.md")

    assert run.exit_code == 0, run.stdout + run.stderr
    text, _ = _outputs(vault)
    assert "camille" not in (text + run.stdout).casefold()


def _assert_valid_cv_error(run, vault):
    assert run.exit_code == 5, run.stdout + run.stderr
    body = run.body
    assert body["code"] == "E509"
    assert body["stage"] == "draft"
    assert body["next_step"] == "escalate"
    assert body["param"] == "cv"
    assert body["hint"]
    assert not (vault.root / "2-profiles" / "menuisier" / "cv" / "cv_facts--fr.md").exists()
    assert not (vault.root / "2-profiles" / "menuisier" / "cv" / "cv-anonymised--fr.md").exists()


def test_a_missing_cv_gives_an_error_body_instead_of_empty_output(vault):
    (vault.root / "2-profiles" / "menuisier" / "cv" / "source" / "cv--fr.md").unlink()

    _assert_valid_cv_error(_anonymise(vault), vault)


def test_an_empty_cv_gives_an_error_body(vault):
    (vault.root / "2-profiles" / "menuisier" / "cv" / "source" / "cv--fr.md").write_text("  \n\n", encoding="utf-8")

    _assert_valid_cv_error(_anonymise(vault), vault)


def test_a_binary_cv_gives_an_error_body(vault):
    pdf = vault.root / "2-profiles" / "menuisier" / "cv" / "source" / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.7\n\xff\xfe\x00\x01 binary")

    run = _anonymise(vault, "--cv", "2-profiles/menuisier/cv/source/cv.pdf")

    _assert_valid_cv_error(run, vault)
    assert "Markdown" in run.body["hint"]


def test_a_cv_that_is_not_utf8_text_gives_an_error_body(vault):
    (vault.root / "2-profiles" / "menuisier" / "cv" / "source" / "cv--fr.md").write_bytes(b"Exp\xe9rience\x00\xff")

    _assert_valid_cv_error(_anonymise(vault), vault)


def test_the_error_body_does_not_leak_personal_details_from_the_file_name(vault):
    run = _anonymise(vault, "--cv", "2-profiles/menuisier/cv/source/CV-Camille-Durand.md")

    _assert_valid_cv_error(run, vault)
    assert "camille" not in run.stdout.casefold()


def test_without_an_identity_note_the_cv_is_not_anonymised(vault):
    run = vault.run(TOOL, *MENUISIER_FR)

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert run.body["param"] == "2-profiles/identity.md"
    assert not (vault.root / "2-profiles" / "menuisier" / "cv" / "cv-anonymised--fr.md").exists()


def test_each_language_of_a_profile_gets_its_own_cv_facts(vault):
    cv = vault.root / "2-profiles" / "menuisier" / "cv"
    (cv / "source" / "cv--en.md").write_text(
        "# Experience\n\n- Built n8n workflows linking a CRM to invoicing for a joinery\n",
        encoding="utf-8")
    assert _anonymise(vault).exit_code == 0
    french = (cv / "cv_facts--fr.md").read_bytes()

    run = _anonymise(vault, profile=("--profile", "menuisier", "--language", "en"))

    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["cv_facts"] == "2-profiles/menuisier/cv/cv_facts--en.md"
    assert run.body["data"]["anonymised_cv"] == "2-profiles/menuisier/cv/cv-anonymised--en.md"
    facts = vault.note(cv / "cv_facts--en.md")["facts"]
    assert [fact["text"] for fact in facts] == [
        "Built n8n workflows linking a CRM to invoicing for a joinery"]
    assert (cv / "cv_facts--fr.md").read_bytes() == french


def test_an_unknown_profile_is_refused(vault):
    run = _anonymise(vault, profile=("--profile", "hybrid-ai", "--language", "fr"))

    assert run.exit_code != 0
    assert run.body["code"] == "E002"
    assert run.body["param"] == "profile"


def test_a_language_other_than_french_or_english_is_refused(vault):
    run = _anonymise(vault, profile=("--profile", "menuisier", "--language", "de"))

    assert run.exit_code != 0
    assert run.body["code"] == "E002"
