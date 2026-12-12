"""read_background: a CV or career document, anonymised in code into the background note,
with the identity note filled from it when the Candidate has not."""

from __future__ import annotations

import zipfile

from conftest import IDENTITY

TOOL = "jobpipe.tools.read_background"

CV = """\
# Camille Durand

camille.durand@example.org · +33 6 12 34 56 78 · 12 rue des Lilas, 31000 Toulouse
https://www.linkedin.com/in/camille-durand-example

## Expérience

- Built 40 n8n workflows linking a CRM to invoicing, saving 6 hours a week
- Menuisière agenceuse, Atelier Fictif (2015 – 2021)
"""


def _background(vault) -> str:
    return (vault.root / "2-profiles" / "background.md").read_text(encoding="utf-8")


def _identity(vault) -> dict:
    return vault.note(vault.root / "2-profiles" / "identity.md")


def _assert_anonymous(vault, run) -> str:
    text = _background(vault)
    for output in (text, run.stdout):
        folded = output.casefold()
        assert "camille" not in folded and "durand" not in folded
        assert "example.org" not in folded and "lilas" not in folded
        assert "12 34 56 78" not in output and "linkedin.com" not in folded
    return text


def test_a_cv_with_no_identity_note_fills_the_note_and_anonymises_the_background(vault):
    cv = vault.scratch / "cv-camille-durand.md"
    cv.write_text(CV, encoding="utf-8")
    (vault.root / "2-profiles" / "identity.md").unlink(missing_ok=True)

    run = vault.run(TOOL, "--file", str(cv))

    assert run.exit_code == 0, run.stdout + run.stderr
    identity = _identity(vault)
    assert identity["first_name"] == "Camille" and identity["last_name"] == "Durand"
    assert identity["email"] == "camille.durand@example.org"
    assert identity["phone"] == "+33 6 12 34 56 78"
    assert "linkedin.com/in/camille-durand-example" in identity["linkedin"]
    assert set(run.body["data"]["identity_filled"]) >= {"first_name", "last_name", "email",
                                                         "phone", "address", "linkedin"}
    text = _assert_anonymous(vault, run)
    assert "# {{FULL_NAME}}" in text
    assert "Built 40 n8n workflows linking a CRM to invoicing" in text
    assert "## cv-{{FULL_NAME}}" in text  # the file name is anonymised too


def test_values_already_in_the_identity_note_are_kept(vault):
    vault.write_identity({**IDENTITY, "email": "camille@other.example.org"})
    cv = vault.scratch / "cv.md"
    cv.write_text(CV, encoding="utf-8")

    run = vault.run(TOOL, "--file", str(cv))

    assert run.exit_code == 0, run.stdout + run.stderr
    identity = _identity(vault)
    assert identity["email"] == "camille@other.example.org"
    assert "email" not in run.body["data"]["identity_filled"]
    _assert_anonymous(vault, run)


def test_no_name_anywhere_stops_before_writing_the_background(vault):
    story = vault.scratch / "my-story.txt"
    story.write_text("I worked twelve years in joinery workshops, then moved to "
                     "automation.\nReach me at camille.durand@example.org\n", encoding="utf-8")
    (vault.root / "2-profiles" / "identity.md").unlink(missing_ok=True)

    run = vault.run(TOOL, "--file", str(story))

    assert run.exit_code != 0
    assert run.body["code"] == "E003"
    assert not (vault.root / "2-profiles" / "background.md").exists()
    assert _identity(vault)["email"] == "camille.durand@example.org"
    assert "example.org" not in run.stdout


def test_a_word_cv_is_read_with_its_header_headings_and_bullets(vault):
    docx = vault.scratch / "cv.docx"
    _write_docx(docx, header="Camille Durand · camille.durand@example.org", paragraphs=[
        ("Heading1", False, "Expérience"),
        ("", True, "Built 40 n8n workflows linking a CRM to invoicing"),
    ])
    (vault.root / "2-profiles" / "identity.md").unlink(missing_ok=True)
    vault.write_identity({"first_name": "Camille", "last_name": "Durand"})

    run = vault.run(TOOL, "--file", str(docx))

    assert run.exit_code == 0, run.stdout + run.stderr
    text = _assert_anonymous(vault, run)
    assert "## Expérience" in text
    assert "- Built 40 n8n workflows linking a CRM to invoicing" in text
    assert "{{EMAIL}}" in text


def test_a_pdf_cv_is_read(vault):
    pdf = vault.scratch / "cv.pdf"
    _write_pdf(pdf, ["Camille Durand", "camille.durand@example.org",
                     "Built 40 n8n workflows for invoicing"])
    (vault.root / "2-profiles" / "identity.md").unlink(missing_ok=True)

    run = vault.run(TOOL, "--file", str(pdf))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert _identity(vault)["last_name"] == "Durand"
    text = _assert_anonymous(vault, run)
    assert "Built 40 n8n workflows for invoicing" in text


def test_a_scanned_pdf_with_no_text_is_refused(vault):
    pdf = vault.scratch / "scan.pdf"
    _write_pdf(pdf, [])
    vault.write_identity()

    run = vault.run(TOOL, "--file", str(pdf))

    assert run.exit_code != 0
    assert run.body["code"] == "E509"
    assert not (vault.root / "2-profiles" / "background.md").exists()


# ---------- building test files ----------

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _write_docx(path, header: str, paragraphs: list[tuple[str, bool, str]]) -> None:
    body = ""
    for style, bullet, text in paragraphs:
        props = ""
        if style or bullet:
            props = "<w:pPr>"
            props += f'<w:pStyle w:val="{style}"/>' if style else ""
            props += '<w:numPr><w:numId w:val="1"/></w:numPr>' if bullet else ""
            props += "</w:pPr>"
        body += f"<w:p>{props}<w:r><w:t>{text}</w:t></w:r></w:p>"
    with zipfile.ZipFile(path, "w") as docx:
        docx.writestr("word/document.xml",
                      f'<w:document {_W}><w:body>{body}</w:body></w:document>')
        docx.writestr("word/header1.xml",
                      f"<w:hdr {_W}><w:p><w:r><w:t>{header}</w:t></w:r></w:p></w:hdr>")


def _write_pdf(path, lines: list[str]) -> None:
    """A one-page PDF with each line as text (none: a page with no text, as a scan)."""
    stream = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(
        f"({line}) Tj T*" for line in lines) + " ET" if lines else ""
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("latin-1"))
