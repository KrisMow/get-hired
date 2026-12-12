"""jobpipe-profiles and the Profiles screen's New Profile and Remove: uploads stay in the
private uploads folder, the documents become the anonymised background, the CV PDF
reaches the Profile's cv/ folder when it is written, and removing a Profile refuses
while one of its Applications is in progress."""

from __future__ import annotations

from jobpipe import layout
from test_write_profile import PAYLOAD, _write

TOOL = "jobpipe.tools.profiles"
SLUG = PAYLOAD["slug"]  # atelier-bois
STORY = "# Mon parcours\n\nMenuiserie agencement depuis 2015, puis 40 workflows n8n.\n"
PDF = b"%PDF-1.4\n% a CV\n"


def _files(vault):
    vault.write_identity()
    story = vault.scratch / "parcours.md"
    story.write_text(STORY, encoding="utf-8")
    cv = vault.scratch / "cv.pdf"
    cv.write_bytes(PDF)
    return story, cv


def test_add_keeps_the_uploads_private_and_the_written_profile_takes_its_cv(vault):
    story, cv = _files(vault)

    run = vault.run(TOOL, "add", SLUG, "--file", str(story), "--cv", f"fr={cv}")

    assert run.exit_code == 0, run.stdout + run.stderr
    uploads = layout.upload_dir(SLUG)
    assert layout.is_private(f"{uploads}/documents/parcours.md")
    assert (vault.root / uploads / "send" / "cv--fr.pdf").read_bytes() == PDF
    assert "40 workflows n8n" in (vault.root / layout.BACKGROUND_NOTE).read_text("utf-8")
    assert not layout.is_profile(vault.root, SLUG)  # no half-built Profile to load
    assert (vault.root / layout.profile_request(SLUG)).is_file()

    written = _write(vault, PAYLOAD)

    assert written.exit_code == 0, written.stdout + written.stderr
    assert written.body["data"]["uploaded_cvs"] == ["fr"]
    [pdf] = (vault.root / layout.cv_dir(SLUG)).glob("cv--fr--v1--*.pdf")
    assert pdf.read_bytes() == PDF
    assert not (vault.root / uploads).exists()
    assert not (vault.root / layout.profile_request(SLUG)).exists()


def test_add_refuses_a_taken_name_or_a_cv_that_is_no_pdf_and_keeps_nothing(vault):
    story, _ = _files(vault)
    taken = vault.run(TOOL, "add", "menuisier", "--file", str(story))
    not_pdf = vault.run(TOOL, "add", SLUG, "--file", str(story), "--cv", f"en={story}")

    assert taken.body["code"] == "E002" and taken.body["param"] == "slug"
    assert not_pdf.body["code"] == "E002" and not_pdf.body["param"] == "cv"
    assert not (vault.root / layout.upload_dir(SLUG)).exists()
    assert not (vault.root / layout.profile_request(SLUG)).exists()


def test_remove_refuses_while_an_application_is_in_progress_then_deletes(vault):
    vault.write_note(f"{layout.APPLICATIONS}/p-000000000001.md", {
        "posting_id": "p-000000000001", "profile": "menuisier", "status": "to_approve"})

    refused = vault.run(TOOL, "remove", "menuisier")

    assert refused.body["code"] == "E002"
    assert refused.body["data"]["applications"] == ["p-000000000001"]
    assert layout.is_profile(vault.root, "menuisier")

    vault.set_frontmatter(f"{layout.APPLICATIONS}/p-000000000001.md", {"status": "sent"})
    removed = vault.run(TOOL, "remove", "menuisier")

    assert removed.exit_code == 0, removed.stdout + removed.stderr
    assert not layout.is_profile(vault.root, "menuisier")


def test_the_profiles_screen_adds_a_profile_from_uploads_and_removes_it(ui, vault):
    vault.write_identity()
    added = ui.post("/profiles/new", data={"slug": SLUG}, headers={"HX-Request": "true"},
                    files=[("documents", ("parcours.md", STORY.encode(), "text/markdown")),
                           ("cv_fr", ("cv.pdf", PDF, "application/pdf")),
                           ("cv_en", ("", b"", "application/octet-stream"))])

    assert added.headers.get("HX-Redirect") == f"/profiles?added={SLUG}", added.text
    page = ui.get(f"/profiles?added={SLUG}").text
    assert f'id="waiting-{SLUG}"' in page and "Waiting for setup" in page
    assert (vault.root / layout.upload_dir(SLUG) / "send" / "cv--fr.pdf").is_file()

    wrong = ui.post("/profiles/remove", data={"slug": SLUG},
                    headers={"HX-Request": "true", "HX-Prompt": "oops"})
    assert "was not removed" in wrong.text
    assert (vault.root / layout.profile_request(SLUG)).is_file()

    removed = ui.post("/profiles/remove", data={"slug": SLUG},
                      headers={"HX-Request": "true", "HX-Prompt": SLUG})
    assert removed.headers.get("HX-Redirect") == f"/profiles?removed={SLUG}"
    assert not (vault.root / layout.upload_dir(SLUG)).exists()
    assert f'id="waiting-{SLUG}"' not in ui.get("/profiles").text
