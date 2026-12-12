# When something went wrong

Work from the outside in, and stop at the first layer that explains it.

1. **The overview** (`scripts/overview.py`): `kill_switch`, `run.marker` (`ok`, `code` of the last run that took the marker), `last_summary` (`escalations_by_code`, `notes`). A run that never started has no new marker: check the schedule with `jobpipe-schedule show`.
2. **The run summary**: the file `last_summary.file` names, in `9-system/logs/runs/`. One file per attempt of a run; `escalations` lists each problem with its `posting_id` and `detail`.
3. **The trace**: `9-system/logs/trace-<day>.jsonl`, one JSON line per command call (its tool, stage, exit code, code, posting). Filter it with `grep` on the `run_id` or the `posting_id`; it is too long to read whole.
4. **An agent's stream**: `9-system/logs/streams/`, the raw events of each headless agent the run started (E801, E802, E804, E805 are judged from these).
5. **One note**: a Posting's `events`, `gates`, `score_answers`; an Application's `drafts` → `qa`, `rejections`.

Done when you can name, for each failure, its code, the command that raised it, and the Posting or setting it concerns.

## What a code means

Each code's title and exit code are in `9-system/pipeline/src/jobpipe/errors.py` (`grep -n 'E606' 9-system/pipeline/src/jobpipe/errors.py`). The body's `detail` and `hint` say more than the title: quote them to the Candidate.

The ones the Candidate usually meets, and what fixes them:

| Code | Fix |
|---|---|
| E003 | A settings note is missing or holds a value the pipeline refuses: the body names the note and the key. Change it with `jobpipe-settings`, or tell the Candidate the line to fix in Obsidian. |
| E004 | No Harness, several without `agent:` in `3-settings/run.md`, or a schedule or UI service that could not be installed. |
| E005 | A decision the note's state does not allow: the `detail` lists what is allowed. Report it; the state is the truth. |
| E102, E604 | A login expired (Gmail app password, a Source's token): only the Candidate can renew it, in `.env`. |
| E104, E105 | A Source returned nothing or changed its pages: a reader needs fixing. Report it; meanwhile the Candidate may switch that Source off. |
| E106 | The headless browser is missing: in `9-system/pipeline`, `uv sync --locked --extra browser`, then `uv run python -m camoufox fetch`. |
| E203, E402, E302 | Jev was unsure: nothing is broken, the Posting waits in Triage for the Candidate. |
| E406, E509 | An Application's Profile is gone, or the Profile has no CV PDF named `cv--<lang>--v<n>--<date>.pdf` in its `cv/` folder: only the Candidate can add it. |
| E507, QA_FLAGGED | A Draft reached Approval flagged: the Candidate reads it extra carefully. |
| E606 | The kill switch is on. |
| E801–E806 | A headless agent hit a run limit, looped or ignored its instructions: its stream shows why. The run's limits are `jobpipe-run` flags. |
| E001 | A bug. |

## Bugs

An exit 1 (E001) or a command that contradicts its own `--help` is a bug in the pipeline. Report the command, the body and the trace line to the Candidate as a bug, so whoever maintains the system can fix it in the repository. The pipeline code, `9-system/prompts/` and the Bases stay as they are.
