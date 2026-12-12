---
name: cv-writer
description: "Write a complete, interview-winning CV / résumé from whatever the user provides (a job offer, an old CV in any format, a LinkedIn dump, notes, a brain-dump or transcript) and deliver it as Markdown plus a clean one-column .docx and PDF that has been checked on the rendered page. Market-aware (France and international conventions, French or English), tailored to the target job's vocabulary, sized to fit one page without cramming, evidence-first and free of AI-sounding phrasing. Use whenever the user asks to write, build, draft, rewrite, redo, tailor, translate or adapt a CV, résumé or \"CV sur une page\", or to turn their experience, notes or a job offer into a CV, even if they don't say \"CV writer\". For critiquing an existing CV without rewriting it, prefer a CV review skill if one is installed."
compatibility: "Python 3 and pandoc for the .docx; wordcraft-cli or LibreOffice for the PDF; pdfcraft-cli or poppler for the page check. Without them it still delivers the Markdown CV."
---

# CV Writer

Turn whatever the user gives you into a CV that gets interviews. The CV is read by software first, then by a recruiter who decides in a few seconds, then by the person who'd manage the applicant. It has to parse cleanly, show at a glance that this person fits *this* job, and hold up when someone reads closely. Most weak CVs fail on the same few things, so this skill is built around avoiding them from the first draft:

- **Too dense.** A page crammed with 550+ words reads as a wall of text, and a human gives up before reaching the good parts. Plan the page before writing (step 4).
- **Written in the applicant's vocabulary, not the employer's.** Insider jargon and a job title nobody searches for make a strong profile invisible. Write in the target job's words (step 5).
- **Claims the applicant can't back up.** Invented numbers and offer keywords copied in as skills fall apart in the interview. Never invent; mark gaps visibly (step 3).
- **Never looked at on the page.** Markdown that looks fine can come out as two and a half pages in Word. Build it and check the page (step 6).

## 1. Read everything the user gave you

Input can be anything: a job offer (text, file or URL), an old CV (`.pdf`, `.docx`, `.odt`, `.md`, image), a LinkedIn export, notes, a transcript. Read it all before asking anything.

- `.docx` / `.odt`: `pandoc <file> -t markdown` (or `wordcraft-cli text <file>` if available).
- `.pdf`: `pdftotext -layout <file> -` (or `pdfcraft-cli text <file>`), or read it directly if your tools can.
- Images: read them visually.
- URLs: fetch with whatever web tool you have. If you can't fetch, ask the user to paste the offer.

## 2. Decide the target, the market and the language

Settle these before writing, because they change almost every line:

- **Target job.** One CV per target. If the user is aiming at two different jobs (say, a trade and a tech role), write two CVs rather than one hybrid that convinces neither reader. If there's a job offer, the CV is tailored to it; if not, to the typical offer for that job title.
- **Market.** The country decides the conventions: length, photo, personal details, the kind of certifications people list. Read `references/markets.md` for France and for international/English-language norms. If unclear, infer from the user's location and the offer, and say what you assumed.
- **Language.** Write the CV in the language of the target market or offer, whatever language the user writes to you in. Writing style differs by language: French CVs don't translate English verb-first bullets literally (see `references/anti-patterns.md`).

## 3. Ask for what's missing, once

Scan for the gaps that make or break the CV and ask for them in **one short message**, grouped and easy to answer:

- **Numbers** for the most important achievements (how many, how big, how often, how much saved, team size, clients). This is the most valuable question.
- **Proof links**: portfolio, GitHub, photos of work, published work.
- **Contact details** and location/mobility, availability.
- **Gaps in the dates**, especially the most recent period ("what have you been doing since 2024?"). A blank recent period is the first thing HR notices.
- **Skills from the offer the inputs don't mention**: ask whether the user has them ("Have you used a CNC machine? Which one?"). Don't assume.

If the user can't answer now (or you're running unattended), write the CV anyway with visible gaps: `[X] chantiers`, `[email]`, `[si c'est vrai : TopSolid Wood]`, and list every gap at delivery. Never fill a gap with a plausible invention, not even a small one ("structures bois", "déplacements acceptés", "~5 h/semaine économisées"). The applicant has to defend every word in an interview, and a fabricated detail is worse than a missing one.

## 4. Plan the page before writing

Decide what goes on the page and how much space each part gets. The default is **one page** (the norm in France and for most profiles under ~15 years of relevant experience; see `references/markets.md` for when two pages are right).

**One-page budget: about 350–450 words in total.** Around 380 reads comfortably; past ~500 it reads as dense whatever the formatting. Roughly:

| Block | Budget |
|---|---|
| Header: name, target job title, contact line | 2–3 lines |
| Summary | 2–3 lines, ~40–60 words |
| Skills | 3–5 lines, grouped, only skills the experience backs up |
| Most recent / most relevant role | 3–5 bullets, each at most 2 lines |
| Other relevant roles | 2–3 bullets each |
| Older or less relevant roles | 1 line each, or merged into one "Earlier experience / Parcours antérieur" line |
| Education & certifications | 1 line each, most relevant first |
| Languages / other | 1 line |

**Choosing what goes in.** For every item, ask: does this help *this* reader decide *this* applicant can do *this* job? Cut what doesn't, even if it's impressive. Old technology, unrelated jobs, generic soft-skill lists, hobbies that say nothing, duplicated information (languages listed three times), and health or personal details all lose. When space is short, cut or condense, never shrink the font or margins: a squeezed page is a dense page.

**Order.** Experience first when the experience matches the target. Skills or a "Projects" block first when the applicant is changing careers and the relevant proof isn't in their past job titles. Within experience, strict reverse-chronological order: an older block placed above a newer one, or a misplaced "earlier experience" section, reads as hiding something.

## 5. Write it

Read `references/cv-standards-2026.md` for the full content and format rules, and use `assets/cv-template.md` (English) or `assets/cv-template-fr.md` (French) as the skeleton. The essentials:

- **Title under the name = the target job title, in the offer's words.** It's the most-read line on the page and the first thing software matches. "Menuisier agenceur", not "Artisan bois passionné"; "Intégrateur IA & automatisation (n8n, Make, API LLM)", not "Concepteur d'outils IA non triviaux".
- **Summary**: who you are for this job + your strongest proof + (for a career change) the bridge. No adjectives without evidence.
- **Employer vocabulary, not insider jargon.** Translate what the applicant did into the words the offer and the recruiter use. "Réécrit un serveur MCP en CLI" means nothing to most recruiters; "Réduit les coûts d'API d'un outil IA en passant l'exécution en local" does. Keep one or two precise technical terms where the hiring manager would look for them.
- **Evidence over claims**: action + what + scale/result. Use real numbers wherever the user gave them; aim for most bullets of the recent roles to carry one. Where there's no number, a concrete detail (what, for whom, which machine or tool) beats a vague claim.
- **Offer keywords only where true.** Mirror the offer's terms where the applicant genuinely has the skill; otherwise put them in the questions, or in a `[si c'est vrai : …]` / `[if true: …]` marker.
- **Dates**: one format everywhere; month/year for recent and short roles; every period accounted for. If there's a recent gap, give it one honest line (training, career change project, freelance, family) rather than leaving it blank.
- **Contact line in the body**, never in a page header or footer: phone, email, city + mobility, one or two proof links.
- **Markdown structure the build script understands**: `#` name, a plain line for the target title (bold), a plain line for contact details, `##` section headings, `###` one line per job (title, employer, place, dates), `-` bullets. No tables, columns, images or HTML in the CV body.

Then audit the draft against `references/anti-patterns.md`: the tells that make a CV read as AI-written (buzzwords, every bullet starting the same way, uniform polish, em dashes) and the language-specific traps.

## 6. Build it and check the page

Build the real documents and look at them:

```bash
python3 <skill-dir>/scripts/build_cv.py <cv.md> --out-dir <dir> [--pages 1]
```

It writes `<name>.docx` and `<name>.pdf` (A4, one column, Arial 10 pt, clean headings, ~1.6 cm margins) plus a PNG of each page, and prints the page count, word count and density. Arial is used because it renders with the same widths on every computer (fonts like Aptos get substituted on machines without Microsoft 365, which changes line breaks and length).

Then:
1. **Look at every page image.** Does it fit the target length? Does it breathe? Is anything orphaned at the bottom or split awkwardly?
2. If the script says `OVER TARGET` or `DENSE`, **cut and rebuild**: condense older roles, merge overlapping bullets, drop skills the experience already proves, shorten the summary. Repeat until it fits and reads comfortably. Don't change the font size or margins to make it fit.
3. Confirm no placeholder you didn't intend is left (`[…]`), and that every `[à compléter]` gap is listed for the user.

If a CV review skill (e.g. `cv-review`) is installed, offer to run it on the result for a full multi-reader check.

## 7. Deliver

- Save into the folder the user named; otherwise next to their input files, or the current working directory. Use a professional file name: `CV-Prenom-Nom-Poste.md` (and the matching `.docx` / `.pdf`).
- In the reply, keep it short:
  - where the files are and the page/word count;
  - **the gaps to fill** (every `[…]` marker) and the questions that would strengthen it most;
  - **assumptions** you made (market, target title, what you cut and why);
  - for France, if the user wants a photo: add it in Word at the top right of the header (the build is photo-free for clean parsing), professional and recent.
- Recommend sending the **PDF** unless the offer asks for `.docx`.

## Reference files

- `references/cv-standards-2026.md`: content and format rules. Read before writing.
- `references/markets.md`: France vs international conventions, trades and tech specifics, career changes. Read in step 2.
- `references/anti-patterns.md`: AI tells and language-specific style traps. Read before the self-check.
- `assets/cv-template.md`, `assets/cv-template-fr.md`: Markdown skeletons.
- `scripts/build_cv.py`: Markdown → .docx + PDF + page images, with length and density checks.
