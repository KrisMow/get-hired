#!/usr/bin/env python3
"""Turn a Markdown CV into a clean .docx + PDF and check how it actually lands on the page.

Usage: python3 build_cv.py <cv.md> [--out-dir DIR] [--pages 1] [--font Arial] [--size 10]
                                    [--margin-cm 1.6] [--accent 1F4E79]

Writes <name>.docx, <name>.pdf and <name>-page-N.png into DIR (default: next to the .md),
then prints pages, words, density and file paths so the layout can be checked and tightened.

Needs pandoc (Markdown -> .docx). PDF/PNG need wordcraft-cli or LibreOffice, and pdfcraft-cli
or poppler's pdftoppm; without them you still get the .docx.

Styling: one column, a common font that renders the same on every computer (Arial by default:
metric-twin Liberation Sans on Linux), no underlined or link-coloured headings, tight spacing,
A4 with modest margins. Headings: '#' name, '##' section, '###' job line.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def style(sid, name, ppr, rpr, based="Normal", kind="paragraph"):
    return (f'<w:style w:type="{kind}" w:customStyle="1" w:styleId="{sid}"><w:name w:val="{name}"/>'
            f'<w:basedOn w:val="{based}"/><w:qFormat/><w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')


def make_reference(dst: Path, font: str, size_pt: float, margin_cm: float, accent: str):
    code, _ = run(["pandoc", "-o", str(dst), "--print-default-data-file", "reference.docx"])
    if code != 0:
        sys.exit("pandoc could not produce its default reference.docx")
    half = int(round(size_pt * 2))
    fonts = f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}" w:eastAsia="{font}"/>'
    with zipfile.ZipFile(dst) as z:
        files = {n: z.read(n) for n in z.namelist()}
    s = files["word/styles.xml"].decode()
    s = re.sub(r"<w:docDefaults>.*?</w:docDefaults>",
               f'<w:docDefaults><w:rPrDefault><w:rPr>{fonts}<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>'
               '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="252" '
               'w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>', s, flags=re.S)
    plain = f'{fonts}<w:color w:val="1F2328"/>'
    new = {
        "BodyText": style("BodyText", "Body Text", '<w:spacing w:before="0" w:after="60"/>', plain),
        "FirstParagraph": style("FirstParagraph", "First Paragraph", '<w:spacing w:before="0" w:after="60"/>',
                                plain, based="BodyText"),
        "Compact": style("Compact", "Compact", '<w:spacing w:before="0" w:after="20"/>', plain, based="BodyText"),
        "Heading1": style("Heading1", "heading 1", '<w:keepNext/><w:spacing w:before="0" w:after="20"/>'
                          '<w:outlineLvl w:val="0"/>', f'{fonts}<w:b/><w:color w:val="1F2328"/>'
                          f'<w:sz w:val="{half + 16}"/><w:szCs w:val="{half + 16}"/>'),
        "Heading2": style("Heading2", "heading 2", '<w:keepNext/><w:spacing w:before="160" w:after="60"/>'
                          f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="{accent}"/></w:pBdr>'
                          '<w:outlineLvl w:val="1"/>', f'{fonts}<w:b/><w:caps/><w:color w:val="{accent}"/>'
                          f'<w:sz w:val="{half + 2}"/><w:szCs w:val="{half + 2}"/>'),
        "Heading3": style("Heading3", "heading 3", '<w:keepNext/><w:spacing w:before="100" w:after="20"/>'
                          '<w:outlineLvl w:val="2"/>', f'{fonts}<w:b/><w:color w:val="1F2328"/>'
                          f'<w:sz w:val="{half + 1}"/><w:szCs w:val="{half + 1}"/>'),
        "Hyperlink": style("Hyperlink", "Hyperlink", "", f'<w:color w:val="{accent}"/>', based="DefaultParagraphFont",
                           kind="character").replace("<w:pPr></w:pPr>", ""),
    }
    for sid, block in new.items():
        s, n = re.subn(rf'<w:style [^>]*w:styleId="{sid}".*?</w:style>', block, s, count=1, flags=re.S)
        if n == 0:
            s = s.replace("</w:styles>", block + "</w:styles>")
    # pandoc's code styles ask for Consolas; a CV has no code, so keep one font throughout
    s = re.sub(r'w:(ascii|hAnsi|cs|eastAsia)="Consolas"', rf'w:\1="{font}"', s)
    files["word/styles.xml"] = s.encode()
    for n in list(files):
        if n.startswith("word/theme/"):
            t = files[n].decode()
            t = re.sub(r'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*"', rf'\g<1>{font}"', t)
            files[n] = t.encode()
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)


def finish_docx(docx: Path, margin_cm: float):
    """pandoc ignores the reference's page setup and writes its own bullet indents: fix both."""
    with zipfile.ZipFile(docx) as z:
        files = {n: z.read(n) for n in z.namelist()}
    tw = int(margin_cm / 2.54 * 1440)
    sect = (f'<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="{tw}" w:right="{tw}" '
            f'w:bottom="{tw}" w:left="{tw}" w:header="0" w:footer="0" w:gutter="0"/></w:sectPr>')
    d = files["word/document.xml"].decode()
    d = re.sub(r"<w:sectPr\s*/>|<w:sectPr\b.*?</w:sectPr>", "", d, flags=re.S)
    d = d.replace("</w:body>", sect + "</w:body>")
    files["word/document.xml"] = d.encode()
    if "word/numbering.xml" in files:
        n = files["word/numbering.xml"].decode()
        # level 0 bullets sit close to the margin; deeper levels step by 0.5 cm
        n = re.sub(r'<w:ind w:left="(\d+)" w:hanging="\d+" ?/>',
                   lambda m: f'<w:ind w:left="{int(m.group(1)) // 720 * 284}" w:hanging="227"/>', n)
        files["word/numbering.xml"] = n.encode()
    with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)


def to_pdf(docx: Path, pdf: Path) -> bool:
    if shutil.which("wordcraft-cli") and run(["wordcraft-cli", "convert", str(docx), str(pdf)])[0] == 0:
        return True
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if office:
        run([office, "--headless", "--convert-to", "pdf", "--outdir", str(pdf.parent), str(docx)])
        return pdf.exists()
    return False


def pages_of(pdf: Path) -> int:
    if shutil.which("pdfcraft-cli"):
        code, out = run(["pdfcraft-cli", "info", str(pdf)])
        m = re.search(r'"pages":\s*(\d+)', out)
        if m:
            return int(m.group(1))
    code, out = run(["pdfinfo", str(pdf)])
    m = re.search(r"Pages:\s+(\d+)", out)
    return int(m.group(1)) if m else 0


def render(pdf: Path, n: int, png: Path):
    if shutil.which("pdfcraft-cli"):
        run(["pdfcraft-cli", "render", str(pdf), "--page", str(n), "--dpi", "100", "--out", str(png)])
    if not png.exists() and shutil.which("pdftoppm"):
        run(["pdftoppm", "-r", "100", "-png", "-f", str(n), "-l", str(n), "-singlefile", str(pdf),
             str(png.with_suffix(""))])
    return png.exists()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("md")
    ap.add_argument("--out-dir")
    ap.add_argument("--font", default="Arial")
    ap.add_argument("--size", type=float, default=10)
    ap.add_argument("--margin-cm", type=float, default=1.6)
    ap.add_argument("--accent", default="1F4E79")
    ap.add_argument("--pages", type=int, default=1, help="target page count (default 1)")
    a = ap.parse_args()
    if not shutil.which("pandoc"):
        sys.exit("pandoc is not installed: deliver the Markdown and tell the user how to convert it")
    md = Path(a.md).resolve()
    out = Path(a.out_dir).resolve() if a.out_dir else md.parent
    out.mkdir(parents=True, exist_ok=True)
    docx, pdf = out / f"{md.stem}.docx", out / f"{md.stem}.pdf"
    with tempfile.TemporaryDirectory() as tmp:
        ref = Path(tmp) / "reference.docx"
        make_reference(ref, a.font, a.size, a.margin_cm, a.accent)
        code, msg = run(["pandoc", str(md), "-f", "markdown-auto_identifiers", "-o", str(docx),
                         "--reference-doc", str(ref), "--resource-path", str(md.parent)])
        if code != 0:
            sys.exit(f"pandoc failed: {msg.strip()}")
    finish_docx(docx, a.margin_cm)
    print(f"docx: {docx}")
    text = re.sub(r"<!--.*?-->", "", md.read_text(), flags=re.S)
    words = len(re.sub(r"[#*_`>\[\]()|-]", " ", text).split())
    if not to_pdf(docx, pdf):
        print("no PDF converter found (wordcraft-cli or LibreOffice): check the .docx by eye")
        print(f"words: {words}")
        return
    n = pages_of(pdf)
    pngs = [str(out / f"{md.stem}-page-{i}.png") for i in range(1, n + 1)
            if render(pdf, i, out / f"{md.stem}-page-{i}.png")]
    wpp = words / max(n, 1)
    density = "airy" if wpp < 250 else "comfortable" if wpp <= 420 else "dense" if wpp <= 520 else "too dense"
    print(f"pdf:  {pdf}")
    print(f"pages: {n} (target {a.pages})   words: {words} ({round(wpp)}/page -> {density.upper()})")
    if n > a.pages:
        print(f"OVER TARGET: {n} pages for a {a.pages}-page CV. Cut content (aim ~{380 * a.pages} words), "
              "don't shrink fonts or margins.")
    elif density in ("dense", "too dense"):
        print("DENSE: fits, but reads as a wall of text. Cut or condense before delivering.")
    for p in pngs:
        print(f"page image: {p}")


if __name__ == "__main__":
    main()
