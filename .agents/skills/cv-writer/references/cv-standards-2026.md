# CV Standards 2026 — Content & Format Rules

Apply these when writing the CV. The core question every recruiter and parser is answering:
**"Can this person do the job?"** Answer it explicitly, with proof — don't make them infer it from titles.

## Table of contents
1. The two readers
2. Content rules (what to write)
3. Format rules (ATS-friendly anatomy)
4. Strategy (tailoring)
5. Final checklist

---

## 1. The two readers
- **AI/ATS parser**: ~97% of companies use one; modern parsers read meaning and synonyms (ATS 2.0), not just exact keywords. Structure must be machine-readable.
- **Skeptical human**: skim-reads in seconds, distrusts words, demands evidence of competence. ~70% of applicants now use AI to write, so recruiters actively spot generic AI output.

ATS rarely auto-rejects — the real battle is **ranking** in a high-volume queue, then surviving the human skim. Genuine voice + verifiable wins do both.

---

## 2. Content rules (what to write)

### Lead with a value proposition, not an objective
A tight executive brief: years of experience + a quantified signature achievement + the value offered.
- ❌ "Seeking a challenging position where I can utilize my skills and grow."
- ✅ "Senior Project Manager with 7+ years leading cross-functional remote teams. Drove Agile transformation that cut delivery times 40%. Managed $5M+ budgets and 15-person distributed teams."

### Quantify with real numbers: the X-Y-Z formula
Google's structure: **"Accomplished [X] as measured by [Y], by doing [Z]."**
Aim for most bullets of the recent, relevant roles to carry a measurable result (%, €/$, time, volume, scale, team size), **using numbers the applicant gave you**. Ask for them; when they're unknown, leave a visible `[X]` gap or use a concrete detail (what, for whom, with which tool or machine). A made-up number is worse than none.
- ❌ "Responsible for sales strategies."
- ✅ "Designed a tiered sales strategy that generated **$1.2M in new revenue** (X) within Q3 (Y) by targeting under-serviced enterprise accounts (Z)."
- ✅ "Cut processing time **35%** by automating invoice reconciliation with Python and Zapier."

Shift task-based → impact-based: not "Managed social media," but "Grew engagement 40% and leads 25% in 6 months via a redesigned social strategy."

### Skills: short, grouped, proven
3-5 lines, grouped by category (trade skills, machines/tools/software, certifications, languages), in the offer's vocabulary. List only what the experience below proves or the applicant confirms; a long list of tools nobody can verify reads as padding and eats the page. Put Skills before Experience for career changes and hybrid profiles; after the summary but kept short otherwise.

### Show AI fluency when it's relevant and real
If the applicant uses AI tools in their work, show it with an outcome rather than a tool list. Don't add it to a CV where it isn't true or relevant to the job.
- Tools: ChatGPT, Claude, Copilot, Gemini, Midjourney
- Automation: Zapier, Make, Power Automate, n8n
- Meta-skills: prompt engineering, AI workflow design
- Example: "Cut research time **70%** by building Claude-powered competitive-analysis workflows."

### Deep-link proof
Recruiters expect to be one click from verification. Engineers → GitHub/live projects; designers → Figma/Dribbble; marketers → campaign analytics; PMs → roadmaps/retros; writers → published work.

### Use keywords semantically, not stuffed
Mirror the job posting's exact language *where it genuinely matches the applicant's experience*, woven into achievement bullets. Use the offer's job title as the title under the name. Translate insider jargon into the vocabulary the offer and recruiter use. Never hide white-text keywords or repeat a term 20× — systems flag and can ban this. Drop empty buzzwords ("hardworking," "team player," "go-getter").

---

## 3. Format rules (ATS-friendly anatomy)

The structure can erase you: perfect content in a flawed layout still gets dropped by the parser.

**Layout**
- **Single column** (highest-impact change vs. two-column).
- Margins about 1.5-2.5 cm. Recover space by cutting content, not by shrinking margins.
- Left-aligned text; no centred paragraphs (hard to read).
- Standard headers the ATS recognizes: *Work Experience, Education, Skills*. No clever custom headings.
- Standard bullets only — solid/open circles, squares, dashes. No checkmarks, arrows, or custom symbols.

**Fonts** (for the exported doc)
- Fonts that render the same on every computer: Arial (the build default), Helvetica, Calibri, Georgia, Times New Roman, Verdana. Aptos and designer fonts get replaced on machines without them, which changes line breaks and page count.
- Body 10-11 pt; name 16-18 pt; section headings 11-12 pt. Headings not underlined (they look like links).

**File**
- Send a **text-based PDF** (selectable text, exported by the applicant or by the build script) unless the posting asks for `.docx`; the PDF looks the same everywhere. File name: `CV-Prenom-Nom-Poste.pdf`.

**Never include**
- Content in **headers/footers** (name, email, phone must sit in the body — parsers skip header/footer zones)
- Tables, columns, grids
- Graphics, logos, charts, skill-rating bars (stars, %, gauges)
- A photo, except where the market expects or accepts one (France, Germany: see `markets.md`), and then only a professional one
- Text boxes or non-standard symbols

**Length and density**
- Length depends on the market and the career (see `markets.md`): one page is the norm in France and for most early/mid careers; two pages are fine in the UK, and for long careers where page two is all relevant.
- Density matters as much as length: about 350-450 words per page reads comfortably; past ~500 a page reads as a wall of text and gets skimmed. Older roles shrink to one line; bullets stay within 2 lines; 3-5 bullets for the main role.
- Don't pad; don't cram. When it doesn't fit, cut.

### Markdown note
This skill outputs Markdown as the source and builds the `.docx`/PDF with `scripts/build_cv.py`. Keep it structurally clean: `#` name, bold title line, contact line, `##` sections, `###` one line per job, `-` bullets, plain paragraphs. No Markdown tables, HTML, multi-column tricks or images in the CV body.

---

## 4. Strategy — tailoring
- **Tailor, don't spray.** 20 tailored applications beat 500 generic. Read each posting and mirror its real language.
- **Check before sending.** Compare the CV against the offer's must-haves (title, tools, certifications, permits): each one is either visible on the page or confirmed absent. Authenticity beats keyword stuffing.
- **Write for the human too.** Genuine voice + verifiable wins survive both the queue ranking and the skeptical skim.

---

## 5. Final checklist
- [ ] Single-column, standard headings, standard bullets
- [ ] Contact info in the body (not header/footer)
- [ ] No tables, columns, graphics or text boxes; photo only where the market expects it
- [ ] Title under the name = the target job title in the offer's words
- [ ] Value-proposition summary up top (not an objective), 2-3 lines
- [ ] Skills short, grouped, all backed by the experience
- [ ] Recent bullets carry real numbers or concrete details; nothing invented; gaps marked `[…]`
- [ ] Offer keywords used only where true
- [ ] Reverse-chronological, consistent dates, no unexplained recent gap
- [ ] Portfolio / proof links included
- [ ] Built and checked on the page: fits the target length, ~350-450 words per page, not dense
- [ ] No em dashes; style natural for the CV's language
