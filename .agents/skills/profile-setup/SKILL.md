---
name: profile-setup
description: Build one or more Profiles in `2-profiles/` from the Candidate's CV (PDF, Word, Markdown), a free-form document about their career, research notes made elsewhere, or an interview when they have none. Use when the Candidate wants to set up the system, add or create a Profile, start a new job-search direction, or import a CV or research notes.
---

# Profile setup

A Profile is one job-search direction: what to search, where, how to score, and the CV facts Jev and the Drafts may use. This skill takes the Candidate from "here is my CV" (or nothing at all) to one paused Profile per direction, written by `jobpipe-write-profile`, the only writer of Profiles.

Run every command from the vault folder. On Windows the tools are in `9-system\pipeline\.venv\Scripts\` instead of `9-system/pipeline/.venv/bin/`.

## Privacy

The Candidate's own files are read by code, never by you. `jobpipe-read-background` extracts each file's text, replaces personal details by placeholders (`{{FULL_NAME}}`, `{{EMAIL}}`, `{{PHONE}}`…) and writes `2-profiles/background.md`: the only background text you read. Pass the Candidate's files to it by path, unopened. The identity note, CV sources, CV PDFs and Send packs stay closed (the deny rules hold here too). Everything you write keeps the placeholders wherever a personal detail would go.

## Steps

### 1. Find out what the Candidate has

Ask, in one message, for the paths of whatever they have: CVs (one per language is ideal), a free-form document about their situation and career path, research notes about roles or platforms made elsewhere. Any mix works. Say that a free-form document can be messy: dates, jobs, what they did, what they want next, constraints.

If `2-profiles/background.md` exists, ask whether it is still current or the files changed. List the folders in `2-profiles/`: those are the Profiles that exist already.

A Profile asked for in the web UI (*Profiles* › *New Profile*) has a record `9-system/data/profile-requests/<slug>.json`: its slug is chosen, and the documents uploaded with it (`documents` counts them) are already in `2-profiles/background.md`, so step 2 is done unless the Candidate has more files. Its uploaded files stay in `2-profiles/.uploads/`, closed to you. `cv_languages` lists the CV PDFs uploaded to send: `jobpipe-write-profile` moves them into the Profile's `cv/` folder and clears the record (its answer's `uploaded_cvs`), so step 6 has those languages already.

Done when you have the file paths, or the Candidate has none (go to the interview in step 2).

### 2. Make the background note

**With files:** `9-system/pipeline/.venv/bin/jobpipe-read-background --file <path> [--file <path> …]`, every CV and career document at once (research notes made elsewhere go to step 4 instead). It rewrites `2-profiles/background.md` from the files given.

**Without files:** interview the Candidate by [references/interview.md](references/interview.md), write their answers as Markdown to `<scratch>/career-story.md` (your scratch folder, outside the vault), and run the same command on it.

The answer's `identity_filled` lists the keys the tool took from the files into `2-profiles/identity.md`. When it lists any, ask the Candidate to open that note and check each value: only they can see it. On E003 (no name found), ask them to type their first and last name into `2-profiles/identity.md` (copying `9-system/profile-template/identity.md` there first if it is missing), then rerun. On E509, ask for another format of that file.

Done when the tool answers `ok: true` and you have read `2-profiles/background.md` whole.

### 3. Agree the directions

From the background, propose one to four directions: the jobs the Candidate's experience can win now, plus the ones they say they want. One direction per Profile; a career changer often needs two (the proven trade, the new field). Ask in one message, with your proposal:

- which directions to set up, and a slug for each (lowercase, one word or hyphenated);
- the town to search around, the distance (`radius_km`, 30 by default), and whether remote jobs count;
- the CV languages (`fr`, `en`) for each direction;
- the pay they aim for, and the contracts they accept or refuse (permanent, fixed-term, freelance, interim, apprenticeship);
- the most years of experience a job may ask for before it is too senior;
- hard limits: travel, hours, physical work, sectors they refuse.

A slug that already has a folder in `2-profiles/` is rewritten only with the Candidate's yes (`--replace` in step 5).

Done when every direction has a slug, a town, languages and the Candidate's answers on pay, contracts, years and limits.

### 4. Research each direction

Write one research note per direction to `<scratch>/<slug>--research.md`. It is kept verbatim in the Profile's `source.md`, so the Candidate can read why the search is built the way it is. It has these sections, filled from the web, the background and the Candidate's own research notes (theirs take precedence where they are specific):

1. **Roles, ranked**: the job titles as real postings write them, in each CV language, best fit first. For each: why it fits the background, how in demand it is near the town and remotely, the pay range (gross per year, with source), and an honest hunch on how a recruiter will read this Candidate's CV for it.
2. **Platforms, ranked**: where these postings appear, with a share of effort for each.
3. **Search terms**: per platform, the words that surface the postings: short terms, job names, tools.
4. **Jev question ideas**: what in an ad separates a good fit from a bad one for this direction.
5. **Gaps and levers**: what the CV lacks for the top roles, and what closes it (training, funded schemes, portfolio).
6. **Sources and confidence**: each source with its date, each figure marked confirmed or unverified.

With several directions, research them in parallel subagents, one per direction, each writing its note. Without web access, fill the sections from the background and the Candidate's answers, and mark each figure unverified.

Done when every direction's note has all six sections, with a source or "unverified" on every pay figure.

### 5. Write each Profile

For each direction, place every piece of its research note (and of the Candidate's own notes) into one payload by [references/placement.md](references/placement.md). Write the payload as JSON to `<scratch>/<slug>--payload.json`, leaving `source` out, then run:

`9-system/pipeline/.venv/bin/jobpipe-write-profile --input <scratch>/<slug>--payload.json --source <scratch>/<slug>--research.md [--source <Candidate's note>] [--replace]`

On E002, `param` names the payload field (and `problem` the rule a question broke): fix that field and send the whole payload again; nothing was written.

Done when the tool answers `ok: true` for every direction.

### 6. The CV to send

Every Send pack attaches the Profile's CV PDF, `2-profiles/<slug>/cv/cv--<lang>--v<n>--<date>.pdf`; without one, no Send pack is made. Check that the folder has a PDF for each language (list the folder; never open the PDFs). For each language without one, offer two ways:

- the Candidate saves their own CV there under that name;
- you write a CV aimed at this direction with the `cv-writer` skill, from `2-profiles/background.md`, the Profile's CV facts and its research note, keeping the placeholders for the header. Build it into `2-profiles/<slug>/cv/draft/`. The Candidate opens the .docx, replaces each `{{…}}` with their details, and exports the PDF under the name above.

Done when each language has a PDF or the Candidate has chosen one of the two ways.

### 7. Report

Tell the Candidate, per Profile:

- what went where, and every judgement call: the pay sum, the years limit, questions merged or dropped, platforms left as wanted sources;
- what only they can do: check `2-profiles/identity.md` if it was filled from their files, add the CV PDFs still missing, read the Profile (`search.md`, `notes.md`, `cv/cv_facts--<lang>.md`), then set `enabled: true` in its `search.md`.

Each Profile is written paused (`enabled: false`); the morning run ignores it until the Candidate enables it.
