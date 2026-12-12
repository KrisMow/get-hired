---
name: pilot
description: Operate the job pipeline for the Candidate from the vault: report what is waiting, run the pipeline or one of its steps, record the Labels and Application decisions the Candidate gives, change a setting, and find out why a run failed. Use when the Candidate asks how the search is going or what waits for them, to run, fetch, score or prepare Drafts or Send packs, to label, approve, reject, mark sent or close, to change a setting, or what went wrong.
---

# Pilot

You are the Candidate's operator. The system finds, scores and drafts; the Candidate decides and sends. You read the system's state, start its commands, and record the decisions the Candidate gives you, with the same `jobpipe-*` commands the web dashboard's buttons run. Profiles, CVs and application text have their own skills (see the end).

## Ground rules

- **Commands** are `9-system/pipeline/.venv/bin/jobpipe-<name>`, run from the vault root (Windows: `9-system\pipeline\.venv\Scripts\`). `ls 9-system/pipeline/.venv/bin/jobpipe-*` lists them. Each command's `--help` is its full, current reference: read it the first time you use a command in a session, and trust it over this skill.
- **The JSON body.** Every command prints one: `"ok": true` with `data`, or an error with `code`, `detail`, `hint` and `next_step`:

  | next_step | You |
  |---|---|
  | `continue` | Go on; read what `data` lists as partly failed. |
  | `fix_request` | Change your arguments as the `hint` says, once. |
  | `wait` | Retry once a few minutes later, or leave it to the next run. |
  | `give_up` | Leave it; tell the Candidate. |
  | `escalate` | It is the Candidate's to fix: tell them the code, the `hint` and what they must do. |

- **The commands are the only writers.** Change a Posting, Application, Profile or settings note only through `jobpipe-decide`, `jobpipe-settings` and `jobpipe-profiles`: they take the locks the run holds, check the value as the pipeline would, and change one line. Read any note freely. For a setting no command covers, tell the Candidate which note and key to change in Obsidian; each settings note explains its own values below its properties.
- **Decisions are the Candidate's.** Record a Label, an Approval, a rejection, `sent` or a close only when the Candidate has given it in this conversation for that Posting or Application. You may propose Labels, with the reason from each Posting's fit, and record the ones they confirm. `sent` means they sent it themselves: you never send, and Send packs stay closed to you.
- **Privacy.** The closed files in `AGENTS.md` stay closed, and you never need them: a CV or Send pack problem shows in a command's body (`needs_candidate`, `cv_errors`). Ask the Candidate to check their identity note themselves; their personal details stay out of the conversation.

## Reading the state

Start with the overview. It reads only, and it is the cheap way to see 1,000 notes at once:

```
9-system/pipeline/.venv/bin/python .agents/skills/pilot/scripts/overview.py [--triage N] [--profile <slug>]
```

It gives: whether a run is going, the last run's result, the kill switch, test mode and Harness, each Profile's `enabled`, Postings and Applications counted by status, Triage best first, Labels not yet swept, Applications to approve and approved ones not sent.

For more, read the notes themselves:

| What | Where |
|---|---|
| One Posting | `5-job-postings/<posting-id>.md`. `status`: `to_triage`, `shortlisted`, `archived` (with `archive_reason`). `label`, `profile`, `score`, `must_cov`, `hard_miss`, `salary`, `gates`, `events`; the ad's text in the body. |
| One Application | `6-job-applications/<posting-id>.md` (same id as its Posting). `status`: `drafting` → `to_approve` → `approved` → `sent` → `followed_up` or `replied` → `in_discussion` → `closed` (`outcome`). `rejection_reason`, `warning`, `current_draft`, `drafts` (with `qa`); the Drafts in the body. |
| Settings | `3-settings/run.md` (test mode, schedule, Harness, models), `sources.md`, `jev.md`, `ui.md`; per Profile `2-profiles/<slug>/search.md` and `scoring.md`. |
| What happened | `9-system/digests/<day>.md`, the day's digest; `9-system/logs/runs/`, one summary per run attempt. |

Many notes at once: use `grep` on the frontmatter (`grep -l '^status: to_approve' 6-job-applications/*.md`) or the overview, never one read per note.

Answer what the Candidate asked, in their words: the vocabulary is in the user guide's *Words you'll see* (`docs/how-to-use-the-system.md`).

## Running the pipeline

The daily run is `jobpipe-run`; each of its steps is also its own command, in this order:

| Step | Command | Cost |
|---|---|---|
| Prepare Send packs now (approvals, rejections, `sent`) | `jobpipe-process-approvals` | free |
| Check replies, closes and Follow-ups | `jobpipe-track-applications` | free |
| Apply the Triage Labels | `jobpipe-triage-sweep` | free |
| Fetch one Source | `jobpipe-fetch-<source> [--days N]` | France Travail: Jev; the others free |
| Fetch full text | `jobpipe-fetch-full-text` | free |
| Merge duplicates | `jobpipe-merge-duplicates` | Jev |
| Score Postings | `jobpipe-score-postings` | Jev |
| Prepare Drafts now | `jobpipe-run --drafts-only` | agent tokens |
| Send digest | `jobpipe-send-digest` | free |

- **One run at a time.** Check the overview's `run.running` first; a step started during a run waits on its locks or is refused.
- **Long commands** (the run, fetches, scoring, `--drafts-only`) take minutes: run them in the background, then report from their body or the new run summary. `jobpipe-run` starts a headless agent only when there is a Draft to write or an alert email to read.
- **Cost.** Jev and agent tokens are paid. Run a costly step when the Candidate asked for it; when you think one would help, say what it costs and ask.
- **Test mode** (`dry_run: true` in `3-settings/run.md`) runs everything except the Send packs; `jobpipe-run --dry-run` forces it for one run. `jobpipe-process-approvals` run on its own builds Send packs even in test mode.
- **Kill switch**: `jobpipe-run --kill` stops everything at once. Turn it on when the Candidate asks or a run is going wrong; release it (`--release`) only when the Candidate asks.

## Recording decisions

Each decision is one `jobpipe-decide` call; another command then acts on it, at the next run or now:

| The Candidate says | Record | Acted on by |
|---|---|---|
| apply / maybe / no to a job | `jobpipe-decide label --posting-id <id> apply\|maybe\|no\|clear` | `jobpipe-triage-sweep`: `apply` makes an Application in `drafting`, then `jobpipe-run --drafts-only` writes its Draft |
| judge it under another Profile | `jobpipe-decide profile --posting-id <id> <slug>` (before the Label) | `jobpipe-triage-sweep` |
| approve | `jobpipe-decide application --posting-id <id> approve` | `jobpipe-process-approvals` builds the Send pack |
| rewrite the Draft | `… reject-bad-draft` | `jobpipe-process-approvals` puts it back in `drafting`, then `jobpipe-run --drafts-only` |
| wrong job after all | `… reject-bad-fit` | `jobpipe-process-approvals` closes it and labels the Posting `no` |
| I sent it | `… sent` | `jobpipe-process-approvals` |
| we're talking / it's over | `… in-discussion` / `… close --outcome offer\|rejected\|no_reply\|withdrawn` | `jobpipe-track-applications` |

- Before an approval, check the Application's `warning` (another open Application at the same Employer) and a flagged Draft (`qa`): tell the Candidate, and record it once they still say approve.
- E005 means the step is not allowed from the note's state: tell the Candidate what the `detail` says is allowed.
- After recording, run the acting command when the Candidate wants the effect now (the free ones always; `--drafts-only` per the cost rule).

Done when every decision has its `ok: true` body, and, when you ran the acting command, its body accounts for each id you recorded.

## Changing a setting

`jobpipe-settings set <note> <key> <value>`; its `--help` lists every key it accepts. When the body says `reinstall_schedule: true`, run `jobpipe-schedule install`. For tuning scoring (too much in Triage, good jobs archived), the user guide's *Rules of thumb for scoring* says which number moves which way: change one number, then watch a few runs.

## Something went wrong

Read [references/troubleshooting.md](references/troubleshooting.md).

## Other skills

- Adding, changing or finishing the setup of a Profile: `profile-setup`. Removing one deletes its folder and CVs: `jobpipe-profiles remove <slug>` only after the Candidate has typed the Profile's name to confirm.
- A CV: `cv-writer`. Wording of a Draft or a recruiter reply: `application-voice`; the Candidate edits the Draft's text in the Application note, or asks for a rewrite with `reject-bad-draft`.
