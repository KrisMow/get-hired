---
dry_run: true
schedule:
  time: 07:30
agent: claude
models:
  claude: sonnet
  codex: gpt-6.2-sol
  gemini: flash
---

# Daily run

Settings for the daily pipeline run. The run wrapper does the fixed steps itself
and starts the AI only for judgement, with
[[9-system/prompts/alerts_run|the alert emails prompt]] or
[[9-system/prompts/drafts_run|the Drafts prompt]].

**`dry_run`**: a dry run is a live run with sending off. Every stage runs as
usual, but no Send pack is built for sending. Keep it `true` for the first
days and watch a few runs:

- Postings appear in the Postings Base's Triage view;
- Drafts appear in the Applications Base's *to approve* view;
- `9-system/logs/trace-<day>.jsonl` holds one line per tool call;
- `9-system/logs/runs/` holds each run's summary.
- `9-system/digests/<day>.md` holds the day's digest, which a dry run does not email.

When you trust them, set it to `false`. Each run reads this note, so you do not
need to reinstall the schedule.

**`schedule.time`**: when the run starts each morning, local time, as
`"HH:MM"` (24-hour, quoted). After changing it, install the schedule again:

```
9-system/pipeline/.venv/bin/jobpipe-schedule install
```

(On Windows: `9-system\pipeline\.venv\Scripts\jobpipe-schedule install`.)
`jobpipe-schedule show` shows what it would install, and `jobpipe-schedule
remove` removes the schedule.

**`max_parallel_fetches`** (optional): the run first fetches every source at
the same time (each reads its own site), then the full text of the new
Postings. WTTJ and APEC each start a headless browser; on a computer short of
memory, set `max_parallel_fetches: 2` (or any whole number) to run at most that
many at once. Leave it out to run them all at once.

**`agent`** (optional): the agent program (Harness) the run starts when there
is judgement to do: `claude` (Claude Code), `codex` (Codex) or `gemini` (Gemini CLI). Leave it out to
use the only one installed; with several installed, the run and
`jobpipe-schedule install` ask you to set it.

**`models`** (optional): the model each agent program runs, one line per
program, as that program's own `--model` value. The defaults are `claude:
sonnet`, `codex: gpt-6.2-sol` and `gemini: flash`; leave a line out (or empty)
to use its default. Only the line for the `agent` in use matters. The web
dashboard's Settings screen changes them too.

**`agent_privacy`** (optional): leave it out. The run refuses a Harness that
cannot keep the agent out of your identity note, CV sources, Send packs and
`.env`. Setting `agent_privacy: unenforced` runs it anyway, and every digest
then says that privacy is not enforced.

To start a run now: `9-system/pipeline/.venv/bin/jobpipe-run`. To stop a run at once:
`9-system/pipeline/.venv/bin/jobpipe-run --kill`, then `--release` to allow runs again.
