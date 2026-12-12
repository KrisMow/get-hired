---
title: How to use the system
tags:
  - guide
aliases:
  - User guide
  - How to use
---

# How to use the system

> [!info] Version française : [[guide-d-utilisation|Guide d'utilisation]]

This guide is for the person looking for a job. You don't need to know anything about code, and you only need a little Obsidian, which is explained below.

- **Using it every day?** Read [[#The whole idea]] to [[#Words you'll see]].
- **Setting it up for the first time?** Go to [[#First-time setup]]. It needs the terminal once; after that, everything happens in Obsidian.
- **Prefer buttons to typing properties?** See [[#The web dashboard]].
- **Rather just ask?** See [[#Asking your AI]].
- **Want to fine-tune it?** See [[#Power users - where to tweak things]].

---

## The whole idea

> [!abstract] Four lines
> 1. Every morning, the system finds new job ads and sorts them for you.
> 2. You say yes / maybe / no to the ones it isn't sure about.
> 3. It writes an application for each job you said yes to. You read it, fix it if needed, and approve it.
> 4. It prepares a ready-to-send pack. You send it yourself and tick it off as sent.
>
> Everything else (finding jobs, removing duplicates, scoring, writing, follow-ups) happens on its own.

---

## Your daily routine (10–20 minutes)

| Step | Where (in Obsidian) | What you do |
|---|---|---|
| 1 | Your email inbox | Read the **daily digest** email: how many jobs and applications are waiting. |
| 2 | `1-bases` › `job-postings` › **Triage** | Say `apply`, `maybe` or `no` to each job. |
| 3 | `1-bases` › `job-applications` › **To approve** | Read each application, edit it if you want, then approve or reject it. |
| 4 | `1-bases` › `job-applications` › **Approved** | Send each Send pack yourself, then mark it `sent`. |
| 5 | `1-bases` › `job-applications` › **Replied** | If a company answered, carry on the conversation and update the status. |

You don't have to do it every day. Nothing is lost if you skip a day: jobs and applications simply wait for you.

You can do steps 2 to 5 in the Bases, as this guide shows, with buttons in the [[#The web dashboard|web dashboard]], or by [[#Asking your AI|asking your AI]]. All three change the same notes, so you can mix them.

> [!tip] Your decisions take effect at the **next run** (normally the next morning). Set your answers today, see the result tomorrow. If you can't wait for Send packs, see [[#Getting Send packs without waiting]].

---

## Obsidian in two minutes

Obsidian is the app this system lives in. Here's all you need:

- **The vault** is the folder that holds everything. When you open Obsidian, you're inside it. Its files and folders are listed on the left.
- **A note** is one page. Every job ad is a note, and so is every application.
- **Properties** are the small fields at the top of a note (title, company, status…). You change things in this system by changing a property.
- **A Base** is a page that lists many notes at once as a table, cards or a board, like a spreadsheet. **This is where you work.**
- **A view** is one way of looking at a Base. The view's name is at the top left of the Base. Click it to switch to another view.

### What's in the file list

The folders are numbered so they're listed in the order you need them:

| Folder | What's in it |
|---|---|
| `1-bases` | The Bases. **This is where you work.** |
| `2-profiles` | Your identity note, and one folder per Profile (a job-search direction; `<profile>` in the paths below stands for its folder's name): what you're looking for, how jobs are scored, your CV files. |
| `3-settings` | The settings notes (see [[#Power users - where to tweak things]]). |
| `4-outbox` | The Send packs, ready to send. |
| `docs` | This guide and [[start-here|Start here]], in English and French. |

Three more folders exist but are hidden, because you never need to browse them: `5-job-postings` and `6-job-applications` hold one note per job and per application (you open those from the Bases), and `9-system` holds the system's own files. To see them anyway: *Settings* › *Appearance* › *CSS snippets* › turn off **hide-system-folders**.

### Finding your way: the breadcrumbs

In this guide, a path like `1-bases` › `job-postings` › **Triage** means:

1. In the file list on the left, open the **`1-bases`** folder,
2. click **`job-postings`** (it has a small table icon),
3. then pick the **Triage** view at the top left of the page.

Quick links: [[1-bases/job-postings.base|1-bases › job-postings]] · [[1-bases/job-applications.base|1-bases › job-applications]]

> [!tip] Pin them
> Right-click `job-postings` or `job-applications` inside `1-bases` and choose **Bookmark**. They'll then be one click away in the Bookmarks panel.

> [!tip] Recommended plugin: Nested Properties
> Some properties hold a list inside a list (for example an application's `drafts` and their quality checks). Obsidian's *Properties* box can't show those. The community plugin [Nested Properties](https://github.com/mnaoumov/obsidian-nested-properties) shows them as a tree you can open. You don't need it for daily use: everything you set yourself is a plain property.

### How to change a property

- **In a table:** click the cell and type the new value.
- **On a board:** drag the card to another column.
- **In a note:** open it, then change the value in the *Properties* box at the top.

> [!warning] Type values exactly as shown in this guide, in lowercase, with the underscore where there is one: `apply`, `to_approve`, `bad_fit`. A typo is simply ignored.

---

## Step 2 - Triage: which jobs are worth it?

**Go to:** `1-bases` › `job-postings` › **Triage**

These are the jobs the system wasn't sure about. Jobs that clearly fit skip this step, and jobs that clearly don't are put aside on their own.

The most promising jobs are at the top. For each one, look at *Fit*, *Company*, *Where*, *Contract*, *Salary* and *Summary*. Click the title to read the full ad, or *Link* to see the original on the job site.

Further right, three columns show how well your CV covers what the ad asks, requirement by requirement: *Must-haves met* (the share of the ad's must-haves your CV facts cover, 0 to 1), *Must-haves missed* (how many clear must-haves your CV facts don't cover) and *Nice-to-haves met*. They are empty for an ad with no requirement lines. *Must-haves met* is what the job's score is mostly made of, and a job with three or more *Must-haves missed* is never shortlisted on its own: it waits here for you. A job with no must-haves to check (or before your CV facts exist) has no score and waits here too.

Then set its **Label**:

| Label | Means | What happens at the next run |
|---|---|---|
| `apply` | I want to apply | An application is written for it. |
| `maybe` | Not sure yet | It stays here. After 7 days with no decision, it's put aside as "stale". |
| `no` | Not for me | It's put aside. The system learns from it. |

> [!tip] Three ways to look at the same jobs (switch at the top left)
> - **Triage**: the full table, best for deciding quickly.
> - **Triage cards**: one card per job with the start of the ad, best for reading.
> - **Triage board**: one column per Label. Drag a card into `apply`, `maybe` or `no`.

**Other views in `1-bases` › `job-postings`:**
- **Shortlisted**: jobs that already have an application, either because they scored high or because you said `apply`.
- **Archived**: jobs that were put aside, grouped by reason. Now and then, glance at the top of each group. If you see a good job there, the scoring needs adjusting (see [[#Power users - where to tweak things]]).
- **Pipeline**: every job on one board.

---

## Step 3 - Approve the applications

**Go to:** `1-bases` › `job-applications` › **To approve** (or **To approve cards**)

The oldest is at the top. Each row shows the job, its fit, the company, salary and a **Job ad** link to the original posting.

1. Click the job title to open the application note. The draft is under **Draft: initial** (or **Draft: follow-up** for a follow-up).
2. Read it. Most applications go through the company's **web form**, so the draft is just the text for the "message" box: no "Hello", no signature, because the form asks for your name and contact details separately.
   - Drafts meant to be **emailed** (and follow-ups) end with a signature. Instead of your real name they show a marker like `{{FIRST_NAME}}`. **That's on purpose**: your real details are only added at the very end, so the AI that writes the drafts never sees them. Leave markers as they are.
3. To change something, **edit the text directly in the note**. Your edits are what gets sent. Don't type your real name, email or phone into a draft: if you need them, use a marker (`{{FIRST_NAME}}`, `{{LAST_NAME}}`, `{{EMAIL}}`, `{{PHONE}}`).
4. Then decide:

| You want to… | Set this |
|---|---|
| Approve it | `status` → `approved` |
| Have it rewritten (the job is fine, the text isn't) | `rejection_reason` → `bad_draft` |
| Drop it (the job is wrong for you after all) | `rejection_reason` → `bad_fit` |

> [!warning] Two signs to pay attention to
> - **⚠ QA flagged** in the *QA* column: the automatic quality checks still weren't happy after two rewrites. Read this one extra carefully.
> - **Warning**: you already have an open application with the **same company** for a similar job. If a recruitment agency already put you forward, don't apply around them.

---

## Step 4 - Send it yourself

When you approve an application, the system prepares a **Send pack** in `4-outbox`: a folder holding **`message.md`**, with where to send it (*Apply at:* the link to the job ad, or *To:* an email address), the subject if any, **which CV to attach**, then the message with your real details filled in.

The CV isn't copied into the Send pack. `message.md` links to your current CV in `2-profiles/<profile>/cv/` (see [[#Your CV versions]]), so there's only ever one copy of each version.

**Go to:** `1-bases` › `job-applications` › **Approved**. *Message to send* opens `message.md`, *CV to attach* shows which CV version it uses, and *Job ad* opens the posting.

1. Open the message.
2. Follow its first lines:
   - **Apply at** (web form): open the link, fill in the form, paste the message into the message box, and attach the CV.
   - **To** (email): send it by email with the CV attached.
3. **Rename the CV before you upload it.** Your CV files are named by language and version (`cv--fr--v2--2026-12-02.pdf`), which an employer shouldn't see. The *Attachment* line gives the name to use, like `Firstname-Lastname-CV.pdf`: save a copy under that name (in your Downloads, for example) and upload that.
4. Back in Obsidian, set the application's `status` → `sent`.

> [!info] The system never sends anything on its own. That's deliberate for now: you stay in control of every application that leaves.

### Getting Send packs without waiting

Normally Send packs are made at the next morning run. To make them right away after approving, the person who set up the system (or you, if you're comfortable with the terminal) runs one command. It's in [[#Useful commands]] as *Prepare Send packs now*. It only handles your approvals, rejections and `sent` ticks, and it costs nothing to run.

> [!note] "Test mode" (dry run)
> At first, the system runs in test mode: the morning run does everything except make Send packs. If you approve something and no Send pack appears the next day, test mode is probably still on. *Prepare Send packs now* works even in test mode.

---

## Step 5 - After sending

- `1-bases` › `job-applications` › **Sent** and **Followed up** show *Days since sent*.
- **If a reply arrives** in your inbox, the system notices it and moves the application to **Replied**.
- **If nobody replies** within 5 working days, the system writes **one** polite follow-up and puts it back in **To approve**. Approve and send it like the first one. It never writes a second follow-up.
- **When you're talking with them**, set `status` → `in_discussion`. These appear as cards in **In discussion**.
- **When it's over**, set `status` → `closed` and `outcome` to one of:
  - `offer`: you got an offer 🎉
  - `rejected`: they said no
  - `no_reply`: they never answered
  - `withdrawn`: you stepped back

  When an application is closed, the recruiter's contact details are deleted from it (privacy law).

`1-bases` › `job-applications` › **Board** shows everything at once, one column per stage. Dragging a card to another column changes its status.

---

## The web dashboard

The web dashboard is a page in your browser that does the daily routine with buttons, and shows how the search is going. Open it at **http://localhost:8080**.

It works beside Obsidian, not instead of it. Your notes stay the only record: a button changes a note the same way you would in the Bases. So the daily routine can be done in either place, and both always show the same thing.

It only runs on your own computer. Nobody else can open it, and it never shows your identity note, your CVs or your Send packs: it names them and gives an **Open in Obsidian** link.

### Starting it

The setup installs it as a service that starts when you log on and starts again if it stops (see [[#First-time setup]], step 11). If http://localhost:8080 doesn't open, run `9-system/pipeline/.venv/bin/jobpipe-ui install` again, or start it by hand with `9-system/pipeline/.venv/bin/jobpipe-ui` (it stops when you close that terminal).

### Inside Obsidian

You can open the dashboard in an Obsidian tab with the **Custom Frames** community plugin:

1. *Settings* › *Community plugins* › *Browse*: find **Custom Frames**, install it and turn it on.
2. *Settings* › *Custom Frames*: add a frame. Name it `Job dashboard`, set its URL to `http://localhost:8080`, and turn on its ribbon icon.
3. Click the new icon on the left (or run *Custom Frames: Open Job dashboard* from the command palette).

### What each screen does

The list on the left has one screen per task. At the top, the **Profile** filter shows everything (*All*) or one Profile only. The status line says **Dry run** when test mode is on, and **Kill switch ON** in red when the kill switch is set.

| Screen | What you do there |
|---|---|
| **Dashboard** | See what's waiting today, with a button to each screen. Good applications sent against your goal, jobs found per day per Source, where jobs went, the funnel from found to sent, the cost of each run, and the last run. |
| **Runs** | Start or stop the daily run, or any one of its steps on its own, listed in the order the run does them: before fetching (*Prepare Send packs now*, *Check replies*, *Apply the Triage labels*), fetching (one fetch per Source, then *Fetch full text*), after fetching (*Merge duplicates*, *Score Postings*), *Prepare Drafts now* and *Send digest*. The daily run and each fetch have a **Days** list: how many days back to look for jobs. Leave it on *Auto* to use each fetch's own window (14 days the first time, then the days since the last fetch). Watch a job's log as it runs. The **Kill switch** and its release, and the **Dry run** switch. Each Source's last fetch, and the last 7 runs (click one for its summary). |
| **Triage** | Step 2. **Apply**, **Maybe** or **No** on each job, best first. Click a row to read the job ad, Jev's answers and which must-haves you meet. Change which Profile a job shows under. |
| **Approvals** | Step 3. Read each Draft and its quality check, then **Approve**, **Reject: bad draft** or **Reject: bad fit**. **Edit in Obsidian** opens the note to change the text. **Prepare Send packs now** makes the Send packs at once. |
| **Applications** | Steps 4 and 5. Each application's timeline. **Mark sent**, **In discussion**, and **Close** with its outcome. |
| **Sources** | Each Source's jobs found and last fetch, and a switch to turn it on or off. The platforms your Profiles want that have no reader yet. |
| **Profiles** | Each Profile's roles, town, searches, CV versions and thresholds, and a switch to pause it. Links to its notes. **+ New Profile** adds a job-search direction: give it a name and upload your CVs and career documents (and, if you have it, the CV PDF to send). The Profile then waits for setup until you ask your AI to set it up (see [[#First-time setup]], step 4). **Remove** deletes a Profile and its files, after you type its name; it refuses while one of its applications is being written, approved or waits for approval. |
| **Settings** | Test mode, the schedule time (then **Reinstall the schedule**), the model each agent program runs, each Profile's scoring numbers, and Jev on or off. Each change says which note it was saved to. |

Like a change in the Bases, a Label or an approval takes effect at the next run, or straight away for applications with *Prepare Send packs now*.

## Asking your AI

You can also run the system by talking to your AI. Start it in the vault folder (`claude`, `codex` or `gemini`) and ask in plain words. It uses the **pilot** skill and runs the same commands as the web dashboard's buttons, so your notes stay the only record here too.

Things you can ask:

- *"What's waiting for me?"* or *"How is the search going?"*: what's in Triage and To approve, what's approved but not sent, and how the last run went.
- *"Go through Triage with me."*: it suggests `apply`, `maybe` or `no` for each job, with its reason, and sets the Labels you agree to.
- *"Approve the application for …"*, *"Have it rewritten"*, *"I sent it"*, *"Close it, they said no"*: it records your decision (Steps 3 to 5).
- *"Prepare the Send packs now"*, *"Fetch HelloWork"*, *"Run the whole thing"*: it runs the run, or any one of its steps.
- *"Turn test mode off"*, *"Move the run to 8:00"*, *"Pause the `<profile>` Profile"*: it changes the setting.
- *"Why didn't the run work?"*: it reads the run summaries and logs, and tells you what went wrong and what to do.

> [!info] What it won't do
> It never decides for you: it sets a Label or approves an application only when you've said so. It never sends anything, and it can't open your identity note, your CVs or your Send packs. Before a step that costs money (scoring with Jev, writing Drafts), it says so, unless you asked for that step. It lifts the kill switch only when you ask.

---

## Words you'll see

| Word | Means |
|---|---|
| **Posting** | One job ad. If the same job was seen on several sites, it's still one Posting. |
| **Application** | Your application for one Posting. One per job, never two. |
| **Draft** | The text of an application, before you approve it. |
| **Label** | Your yes / maybe / no on a job (`apply` / `maybe` / `no`). |
| **Triage** | Sorting the jobs the system wasn't sure about. |
| **Shortlisted** | A job that has an application. |
| **Archived** | A job that was put aside, always with a reason. Nothing is deleted. |
| **Fit** | How well the job matches what you're looking for, as a percentage. |
| **Jev** | The tool that answers small yes/no questions about each job to work out the fit. |
| **Poster type** | Who published the ad: the employer itself (`direct`), a recruitment agency (`cabinet`), a temp agency (`interim`), an IT services firm (`esn`), or a training company. |
| **Send pack** | The finished application, with your real details and CV, ready to send. |
| **Digest** | The daily summary email. It only informs you. All decisions are made in Obsidian. |
| **Run** | One pass of the system: find, sort, write, prepare. Normally once each morning. |
| **Profile** | One job-search direction: what to search, where, how to score jobs, and the CV facts drafts may use. |

---

## Your privacy

- Your real name, email, phone and address live in **one** note (`2-profiles/identity.md`). Only the system's own code reads it, never the AI.
- Your CV and any document about your career are turned into an anonymous version by the system's code (`2-profiles/background.md`), and that's the only version the AI sees. The same code can fill your identity note from your CV, without showing it to the AI.
- The files you upload with **+ New Profile** stay in a private folder (`2-profiles/.uploads/`) that no AI reads.
- Your real details are only put back in the Send pack, just before you send.
- What does leave your computer: the job ads, the anonymous CV and the drafts (with markers, not your details). They go to the AI that writes the drafts and to Jev for scoring. Jev gets your anonymous CV facts to judge whether you meet each requirement of an ad, without any fact about age or health. If a CV fact still holds a value from your identity note, scoring stops with an error and nothing is sent. Your identity note, real CV and Send packs never do.

---

## When something looks wrong

| You notice… | What to do |
|---|---|
| No digest email this morning | The run probably didn't happen. Ask your AI *"Why didn't the run work?"* (see [[#Asking your AI]]), look in `9-system/logs/runs/`, or ask whoever set the system up. |
| Triage is empty | It may simply be a quiet day. If it lasts several days, mention it. |
| An application has **⚠ QA flagged** | Read it carefully, fix the text, or reject it with `bad_draft`. |
| An application shows a **Warning** | Check you haven't already applied to that company through an agency. |
| You approved something but no Send pack appeared | Test mode may still be on (see [[#Getting Send packs without waiting]]). There may be no CV file named by version (see [[#Your CV versions]]). Or the draft has a marker your identity note can't fill. |
| You want everything to stop right now | Use the **kill switch** (see [[#Useful commands]]). It stops the run at once, and nothing else happens until it's released. |

---

## First-time setup

> [!info] Done once, by whoever installs the system
> This part uses the terminal. Paths are shown for Linux and macOS. On Windows, replace `9-system/pipeline/.venv/bin/` with `9-system\pipeline\.venv\Scripts\`. Run every command from the vault folder. The easiest way to install it all is the one-line command in the vault's `README.md`.

### **What you need first**
- [ ] [Obsidian](https://obsidian.md) installed.
- [ ] Python and [uv](https://docs.astral.sh/uv/) installed.
- [ ] One supported AI agent program (a Harness), installed and logged in: [Claude Code](https://claude.com/claude-code) (the `claude` command), [Codex](https://developers.openai.com/codex) (the `codex` command) or [Gemini CLI](https://geminicli.com) (the `gemini` command). Its command must work in the terminal: it's the AI that runs each morning. See [[#Choosing the AI]].
- [ ] A Gmail address for the system, with an **app password** (Google Account › Security › App passwords). It sends the digest and reads replies (and job alert emails, if you turn those on).
- [ ] A [TypeSafe] (https://typesafe.ai/) account and its API key, for Jev. Without it, the system still works, but every job goes to Triage.

### **Choosing the AI**

The system works with Claude Code, Codex or Gemini CLI. With only one installed, it uses that one. With more than one, set `agent: claude`, `agent: codex` or `agent: gemini` in `3-settings/run.md`; until you do, the run and `jobpipe-schedule install` stop and ask you to.

Each one is kept away from your private files (`2-profiles/identity.md`, your CV sources and PDFs, the files uploaded for a new Profile, the Send packs, `.env`) by its own rule file in the vault: `.claude/settings.json` for Claude Code, `.codex/config.toml` for Codex, `.geminiignore` for Gemini CLI (and, in the morning run, a rule file per agent in `.gemini/run-policies/`). The first time you start `codex` or `gemini` in the vault, it asks whether to trust the folder: say yes, or the vault's settings are not loaded. The morning run trusts the vault itself.

To install Gemini CLI: `npm install -g @google/gemini-cli` (it needs [Node.js](https://nodejs.org) 20 or newer), then run `gemini` once in a terminal and choose *Sign in with Google*. If you use an API key instead, put `GEMINI_API_KEY` in your own shell settings, not in the vault's `.env`: Gemini CLI is told not to read that file.

The run refuses an AI that can't keep it away from these files. `agent_privacy: unenforced` in `3-settings/run.md` makes the run start it anyway, and every digest then says that your private files are not protected. Leave it out unless you accept that risk.

### **Steps**

1. **Open the vault.** In Obsidian: *Open folder as vault* → choose `get-hired-obsidian-vault`.

2. **Install the programs.** In a terminal, in the vault's `9-system/pipeline` folder: `uv sync --locked`
   - **On Windows, if you use Claude Code:** the skills live in `.agents/skills/`, and `.claude/skills/` only points to them through links that Windows usually checks out as small text files. Copy the skills over them once, in PowerShell from the vault folder: `Get-ChildItem .agents\skills -Directory | ForEach-Object { Remove-Item ".claude\skills\$($_.Name)" -Recurse -Force; Copy-Item $_.FullName ".claude\skills\$($_.Name)" -Recurse }`. Run it again after every update of the system, or a changed skill won't reach Claude Code. Codex and Gemini CLI read `.agents/skills/` themselves and need none of this.

3. **Add the keys.** Copy `.env.example` to `.env` and fill in `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` and `JEV_API_KEY`. The `.env` file is never shown to the AI.

4. **Make your profiles with the AI.** Each job-search direction is a Profile, a folder in `2-profiles` (a career changer often has two: the trade they know and the new field). In a terminal, in the vault folder, start your AI (`claude`, `codex` or `gemini`) and ask: *"Set up my profiles with the profile-setup skill"*. Have ready whatever you have: your CV (PDF, Word or text, French and/or English), a document where you describe your career and what you want next, however messy, or nothing at all: it then interviews you. 
	It:  
	- reads your files through a program that removes your name and contact details first, so the AI never sees them. If you haven't filled `2-profiles/identity.md` yet, that program fills it from your CV;  
	- suggests job directions and agrees them with you (town, distance, remote, pay, contracts, limits); 
	- researches each direction: the job titles employers use, the job sites and search words that find them, pay ranges, and what your CV lacks; 
	- writes one Profile per direction (sets it as **paused**): what to search on each job site, your pay target, your CV facts (the only things drafts may claim about you, honest gaps included) and its research in `notes.md`; 
	- offers to write a CV aimed at each direction.


5. **Finish each Profile yourself** (only you can see these files):
   - open `2-profiles/identity.md` and check every value: your real name, email, phone, address, links. Every Profile shares it, and only the system's code reads it.
   - put the CV you will send in the Profile's `cv/` folder, named `cv--<language>--v1--<today's date>.pdf`, for example `2-profiles/<profile>/cv/cv--fr--v1--2026-12-02.pdf`. Every Send pack links to it. **Without it, no Send pack can be made.** See [[#Your CV versions]].
   - read the Profile's `search.md`, `scoring.md` and `cv/cv_facts--<language>.md`, then set `enabled: true` in its `search.md`.

6. **Turn on the job sites** in `3-settings/sources.md` (shared by every Profile). Welcome to the Jungle and APEC are read with a headless browser, a one-time extra install: in `9-system/pipeline`, run `uv sync --locked --extra browser` (and keep `--extra browser` whenever you run `uv sync` again), then `uv run python -m camoufox fetch`. Job alert emails are switched off for now.
   - **When you set up a job alert** on a platform (APEC, Indeed, LinkedIn, Welcome to the Jungle, HelloWork), pick the platform's distance option closest to your `radius_km`: for 30 km, choose 30 km; for 25 km where the platform offers 20 or 30, choose 30. The system never checks distance itself: the platform's distance setting is the only thing that keeps jobs near your town, so no job is put aside for its location.

7. **Later, to add a direction or after changing your CV,** ask your AI again with the same skill. Or start from the web dashboard: *Profiles* › **+ New Profile** takes your documents and your CV PDF, then ask your AI *"Set up the Profile <name>"*: your documents are already read, and the CV PDF goes into the Profile's `cv/` folder once it is written. To make or change a Profile by hand instead, copy the notes of `9-system/profile-template` into `2-profiles/<name>/` (each explains its values: `search.md` for what to search on each job site, `scoring.md` for the pay target, `jev-questions.md` for your own questions to Jev), and turn a text CV into CV facts with `9-system/pipeline/.venv/bin/jobpipe-anonymise-cv --profile <name> --language fr` (the text CV in `2-profiles/<name>/cv/source/cv--fr.md`). A freelance day rate (TJM) is compared to the pay target as an estimated monthly net: × 16 billable days, − 28 % micro-entreprise charges.

8. **Try a run by hand:** `9-system/pipeline/.venv/bin/jobpipe-run`. It takes a few minutes and prints its progress. Then look at `1-bases` › `job-postings` › **Triage**.

9. **Start the morning schedule:** `9-system/pipeline/.venv/bin/jobpipe-schedule install`. The time is `schedule.time` in `3-settings/run.md` (07:30 by default). On Linux, also run `loginctl enable-linger` once, so runs happen even when you're not logged in.

10. **Leave test mode on for a few days** (`dry_run: true` in `3-settings/run.md`, or the **Dry run** switch on the web dashboard's Runs or Settings screen). When the jobs and drafts look right, set it to `false`.

11. **Start the web dashboard:** `9-system/pipeline/.venv/bin/jobpipe-ui install`. It starts now and every time you log on, and starts again if it stops. Open http://localhost:8080 (see [[#The web dashboard]], also for showing it inside Obsidian). `show` prints what it would install, `remove` takes it away, and `--port 8090` serves it on another port.

> [!tip] Optional: your writing voice
> Create `2-profiles/voice-settings.md` with any of these properties to change how drafts sound: `warmth`, `formality`, `creativity`, `directness`, `energy` (each 1–5), `length` (`xshort`, `short`, `medium`), `signoff_fr`, `signoff_en`. The defaults and what each dial does are in `.agents/skills/application-voice/references/voice-profile.md`.

---

## Your CV versions

Your CV files live in your Profile's `cv/` folder (`2-profiles/<profile>/cv/`), one file per language and version:

```
cv--fr--v1--2026-12-01.pdf
cv--fr--v2--2026-12-02.pdf   ← the highest number is the one used for French jobs
cv--en--v1--2026-12-02.pdf   ← and this one for English jobs
```

- A job ad in English gets your English CV and English CV facts; a French ad gets the French ones. If the ad's language has no CV, your other language is used and the application shows a *CV fallback* note, so you can decide.

- **To update your CV**, add a new file with the next number and today's date. Keep the old ones: each application records which version it was sent with (the *CV to attach* column).
- New Send packs use the new version straight away. Send packs not sent yet are updated at the next run.
- A file not named this way (like `cv.pdf` or `cv--v2--2026-12-02.pdf`) is ignored; the run lists it under `cv_errors` with the name it should have.
- If you also changed the text of your CV, update `2-profiles/<profile>/cv/source/cv--fr.md` (or `cv--en.md`) and run *Redo the anonymous CV* (see [[#Useful commands]]), so the drafts know about it.

---

## Power users - where to tweak things

> [!info] The system's files are in `9-system`, which is hidden in the file list. To see it, turn off the **hide-system-folders** CSS snippet (*Settings* › *Appearance* › *CSS snippets*).

Everything you'd want to change is a note or a text file in the vault. Each settings note explains its own values in plain words below its properties. Change one thing at a time, then watch a few days.

### Settings notes

| File | What you can tune |
|---|---|
| `2-profiles/<profile>/search.md` | `enabled` (pause the Profile: its queries are not sent), target roles and keywords, town, `radius_km`, `remote`, `max_years_required` for the "too senior" check, and `queries`: what the Profile searches on each Source (France Travail: `domaines`, `commune`; HelloWork: `metiers`, `ville`; Meteojob: `what`, `where`; Free-Work: `keywords`, `where`, optional `contracts`; Welcome to the Jungle: `metiers`, `ville`; APEC: `what`, `departement`). A query two Profiles list is sent once, and its jobs are judged by both. |
| `2-profiles/<profile>/scoring.md` | `weights.must_cov`: how much the share of must-haves your CV facts meet counts in the score, next to `salary.weight`. `thresholds.shortlist`: the bar to write an application automatically. `thresholds.archive`: the bar below which a job is put aside. `gate_thresholds`: how sure Jev must be that a hard rule fails before putting a job aside (`fail`), and that it passes before letting the job through (`pass`); in between, the job goes to Triage. `esn_penalty`. `poster_type_min_probability`: how sure Jev must be before its guess at the Poster type is kept (otherwise it stays `unknown`). `salary`: target and weight. |
| `3-settings/jev.md` | Shared by every Profile. `jev.enabled: false` sends everything to Triage. `jev.model`: the pinned Jev version. `same_job_min_probability`: how sure Jev must be that two look-alike jobs are the same one before merging them (and that they differ before keeping them apart; in between they are shown to you). |
| `3-settings/sources.md` | Each source on/off, shared by every Profile. France Travail `max_offers` (kept offers read per run, over every query) and `card_keep_line` (Jev's P(yes) that keeps a search card, 0.3); each job board's `max_offers` and `max_pages`. Gmail labels and how far back to look for alerts and replies. |
| `3-settings/run.md` | `dry_run` (test mode) and `schedule.time` (reinstall the schedule after changing the time). |
| `3-settings/ui.md` | `goal_sent`: how many good applications you aim to send (the Dashboard's ring). |
| `2-profiles/voice-settings.md` | The voice dials (see setup). |

**Rules of thumb for scoring**
- **Too much in Triage?** Lower `thresholds.shortlist` a little, or lower `gate_thresholds.pass` if many jobs wait on an unsure hard rule.
- **Good jobs in *Archived* › `low_score`?** Lower `thresholds.archive`.
- **Good jobs in *Archived* › `too_senior`?** The pipeline reads the years an ad asks for and compares them to `max_years_required` in `2-profiles/<profile>/search.md`: raise it. An ad that states no years is never archived for it.

### How drafts are written

All in `.agents/skills/application-voice/`:

| File | What it controls |
|---|---|
| `banned-phrases.yaml` | Phrases that fail the quality check (`block`) or only raise a hint (`warn`), in French and English. It's the only list: both the AI and the check read it. |
| `references/voice-profile.md` | The voice itself, the dial defaults, and French and English habits. Add real samples of your writing at the bottom: they override everything else. |
| `references/formats.md` | The shape of each kind of draft: web form text, direct email, agency reply, LinkedIn note, follow-up. |
| `references/anti-slop.md` | What makes text sound machine-written, and how to avoid it. |

### What the morning run does

The AI starts only when a run has judgement to do, with one of two instructions: `9-system/prompts/alerts_run.md` when alert emails came that no parser understood, and `9-system/prompts/drafts_run.md` when Applications wait for a Draft. Everything else in a run (approvals, replies, Triage sweep, fetches, duplicates, scoring, digest) is done by the run wrapper, without the AI. Change them carefully, and watch a test-mode run afterwards.

### The Bases

You can add columns, filters and views in Obsidian as you like (the ⚙ and view menus at the top of a Base). What each view is for is noted in `1-bases/README.md`.

### Where to look when you want to know what happened

| Place | What's there |
|---|---|
| `9-system/digests/` | Each day's digest, also when test mode didn't email it. |
| `9-system/logs/runs/` | One summary per run: counts per step, problems, cost. |
| `9-system/logs/trace-<date>.jsonl` | One line per step of every run, for detailed digging. |
| An Application's properties | `drafts` → `qa`: every quality check and why a draft was rewritten. `rejections`: your past rejections. |
| A Posting's properties | `gates`: Jev's answers to the hard rules. `score_answers`: the terms the score is made of (`must_cov`, `salary`). `confidence`: how sure Jev was of its least sure answer about the hard rules and the Poster type (0 is a coin-flip, 1 is certain); shown only, it never decides where a job goes. `must_cov`, `hard_miss`, `nice_cov`: how well your CV facts cover the ad's requirements. `events`: when it was seen, scored, labelled. |

### Useful commands

Run from the vault folder. On Windows, use `9-system\pipeline\.venv\Scripts\` instead of `9-system/pipeline/.venv/bin/`.

| What | Command |
|---|---|
| **Prepare Send packs now** (also records rejections and `sent`) | `9-system/pipeline/.venv/bin/jobpipe-process-approvals` |
| Run the whole pipeline now | `9-system/pipeline/.venv/bin/jobpipe-run` |
| Run it in test mode, whatever `3-settings/run.md` says | `9-system/pipeline/.venv/bin/jobpipe-run --dry-run` |
| Run it looking a set number of days back for jobs (1 to 90) | `9-system/pipeline/.venv/bin/jobpipe-run --days 7` (each fetch takes `--days` too, such as `jobpipe-fetch-hellowork --days 3`) |
| **Kill switch**: stop everything at once | `9-system/pipeline/.venv/bin/jobpipe-run --kill` |
| Release the kill switch | `9-system/pipeline/.venv/bin/jobpipe-run --release` |
| Install / show / remove the morning schedule | `9-system/pipeline/.venv/bin/jobpipe-schedule install` (or `show`, `remove`) |
| Install / show / remove the web dashboard's service (http://localhost:8080) | `9-system/pipeline/.venv/bin/jobpipe-ui install` (or `show`, `remove`; `--port 8090` for another port) |
| Start the web dashboard by hand, until you close the terminal | `9-system/pipeline/.venv/bin/jobpipe-ui` |
| Ask for a new Profile with your documents, or remove one | `9-system/pipeline/.venv/bin/jobpipe-profiles add <name> --file <your CV> --cv fr=<CV PDF to send>` · `9-system/pipeline/.venv/bin/jobpipe-profiles remove <name>` |
| Redo the anonymous CV after editing `cv--fr.md` | `9-system/pipeline/.venv/bin/jobpipe-anonymise-cv --profile <profile> --language fr` |
| Look up one company in the register | `9-system/pipeline/.venv/bin/jobpipe-enrich-company --posting-id p-…` |
| Set a job's Label (Step 2), as you would in Obsidian | `9-system/pipeline/.venv/bin/jobpipe-decide label --posting-id p-… apply` (or `maybe`, `no`, `clear`) |
| Show a job in Triage under another Profile that found it | `9-system/pipeline/.venv/bin/jobpipe-decide profile --posting-id p-… <profile>` |
| Approve, reject or move on an application (Steps 3–5) | `9-system/pipeline/.venv/bin/jobpipe-decide application --posting-id p-… approve` (or `reject-bad-draft`, `reject-bad-fit`, `sent`, `in-discussion`, `close --outcome offer`/`rejected`/`no_reply`/`withdrawn`) |
| Change one setting, as the web dashboard's switches do (test mode, the schedule time, an agent's model, a source on or off, a scoring number) | `9-system/pipeline/.venv/bin/jobpipe-settings set 3-settings/run.md dry_run true` (also `schedule.time 07:30`; `models.claude sonnet`; `3-settings/sources.md sources.hellowork.enabled true`; `2-profiles/<profile>/scoring.md thresholds.archive 0.4`). It checks the value as the run would and changes only that line of the note. |

`jobpipe-decide` only sets the property, as typing it in Obsidian does. It refuses a step the guide doesn't allow from where the job or application is now. The next run acts on it (or *Prepare Send packs now*, for applications).

Every command prints a short result. `"ok": true` means it worked. Otherwise the result has a `hint` explaining what to fix.

To stop or restart the web dashboard, uninstall the system, or clear the vault and start over, see the [[cheatsheet|Cheatsheet]].
