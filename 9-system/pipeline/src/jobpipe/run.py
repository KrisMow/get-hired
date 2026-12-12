"""The run wrapper: run the pipeline's fixed commands itself, and start a headless
agent only when there is judgement to do, with a prompt that holds only that work;
enforce the run limits on each agent, so a confused run cannot burn budget.

  python -m jobpipe.run [--dry-run]     start a run (the schedule calls this)
  python -m jobpipe.run --kill          turn the kill switch on: stops a run at once
  python -m jobpipe.run --release       turn the kill switch off again

The run, in order:
1. jobpipe-process-approvals, jobpipe-track-applications, jobpipe-triage-sweep.
2. The fetches (FETCH_COMMANDS, below), then jobpipe-fetch-full-text.
3. The alert agent (ALERTS_PROMPT_NOTE), only when jobpipe-fetch-alerts left emails
   no parser understood (`data.unparsed`): it is shown those (UNPARSED_SHOWN at
   most) and hands their Sightings to jobpipe-add-sightings. When it added any, the
   wrapper runs jobpipe-fetch-full-text again.
4. jobpipe-merge-duplicates, then jobpipe-score-postings.
5. The Draft agent (DRAFTS_PROMPT_NOTE), only when an Application is in `drafting`
   (the wrapper reads 6-job-applications itself): it is given their Posting ids.
6. jobpipe-send-digest, last.
With no email to read and no Draft to write, no agent starts. --drafts-only
("Prepare Drafts now") runs jobpipe-triage-sweep, then the Draft agent: no fetch, no
digest.

Each fixed command (FIXED_COMMANDS) is its own process, run like a fetch: same
timeout, same progress lines. A `wait` is retried like a fetch's; an escalate, crash or
fix_request (no agent is there to fix it), and the problems the Candidate must see
(ESCALATED_CODES), go to the run summary; E606 stops the run.

Each agent runs in the Harness `agent:` in 3-settings/run.md names, or the only
supported one on PATH (jobpipe.harness; E004 when there are none or several, or when
it cannot enforce the privacy rules and `agent_privacy: unenforced` is not set). Its
adapter's command line allows only that agent's own pipeline commands and its
hand-off folder; JOBPIPE_AGENT_CMD (a JSON list or a shell-style string) replaces the
command line, and JOBPIPE_AGENT names which agent it is. It gets its prompt on
stdin, runs in the vault, and streams its events on stdout, which the adapter turns
into neutral events. The wrapper reads every command, file write, tool body and
token count as they happen and kills the agent as soon as a limit is crossed (see run_limits):
E801 budget (calls, tokens, or the cost the tools report, --max-cost-eur), E802
loop, E803 time per Posting. Each agent has its own budget: the Draft agent
--max-tokens per Posting and --run-tokens before its first one; the alert agent,
which names no Posting, --alert-tokens. They are sized from the Draft part of the
2026-12-04 run (16k tokens for its largest Posting, the skill's references
included). It flags E804 when an agent ignores next_step and E805 when its final
report (its escalations and notes) fails its schema (run_summary).

The wrapper writes the run summary itself, agent or not (run_summary): counts and
exit codes by stage (STAGES) over its fixed commands and the pipeline commands it
saw the agents run, the cost of every body and of the agents, the escalations of
both; after each attempt it is saved to 9-system/logs/runs/, the whole run so far.
Every agent's raw stream (each message with its token usage, each tool body) is
saved to 9-system/logs/streams/, to see what used the budget.

Retries belong to the wrapper: when an attempt ends with temporary failures
(a tool said `wait`, or E803), it waits (30s, 2m, 10m) and tries again, at
most 3 times; when they still fail, the run ends with E806 (retry limit
reached). A fetch or fixed command that said `wait` (one plain command line) the
wrapper runs again itself, with no agent and so no token cost; a fetch that now
brings Postings is followed by merge and score again. It starts an agent again,
of the kind that left the work and told what to retry, only when there is work no
command can do: another call of that agent to retry, a timed-out Posting (E803),
alert emails a fetch now brought, or Applications in `drafting` after a new score.

The fetches run all at the same time (each reads its own host;
`max_parallel_fetches` in 3-settings/run.md caps how many run at once):
jobpipe-fetch-alerts, jobpipe-fetch-france-travail and the job boards' fetches
(jobpipe-fetch-hellowork, jobpipe-fetch-meteojob, jobpipe-fetch-free-work,
jobpipe-fetch-wttj, jobpipe-fetch-apec). When they have all ended it runs
jobpipe-fetch-full-text, which fills the Postings they created. Each is its own
process with its own timeout; the kill switch stops every one still running. They
wait seconds between requests to one host and can take half an hour, far longer
than an agent's command tool waits. Fetches that write the same Posting at the same
time take turns (jobpipe.locks). Every limit or contract event gets its own trace
line; the run gets one more, as any tool. The run body's `cost_eur` is what every
attempt cost: the agents, their tools and the wrapper's own commands.

While it runs, the wrapper prints one progress line per attempt, agent, tool call,
result and wait on stderr (the journal, for a scheduled run); stdout keeps
only the final JSON body. While it runs, it holds the run marker (jobpipe.markers,
RUN_MARKER): its PID, run id, start time, dry run, the Draft agent's limits and what
the attempts spent, then how the run ended. The web UI reads it to show a run
started anywhere as running.

`--days N` hands its fetches a window of N days (JOBPIPE_FETCH_DAYS, see
jobpipe.fetch_window) instead of each fetch's own.

Dry run (`dry_run: true` in 3-settings/run.md, --dry-run or JOBPIPE_DRY_RUN=1;
any one of them is enough) is a live run with sending off: the
agents and every tool see JOBPIPE_DRY_RUN=1 and the prompts say so.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import IO, Any, Iterator

from jobpipe import clock, layout, markers, runmode
from jobpipe.applications import APPLICATIONS_DIR
from jobpipe.errors import CODES, ToolError
from jobpipe.fetch_window import FETCH_DAYS_ENV, days_value
from jobpipe.harness import (
    AGENT_FOLDER, ALERTS, DRAFTS, Call, CommandRun, FileWritten, Final,
    Harness, OtherCall, ToolResult, Usage, agent_command, choose,
)
from jobpipe.money import usd_to_eur
from jobpipe.notes import NoteFormatError, read_note
from jobpipe.numbers import is_number
from jobpipe.run_limits import Breach, Limits, Watchdog
from jobpipe.run_summary import AGENT_HINT, check_agent_report
from jobpipe.settings import load_run_settings
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.trace import write_trace
from jobpipe.vault import vault_root

# The two agents (ALERTS, DRAFTS), each with its prompt note; the only commands each
# may run (AGENT_COMMANDS) and its hand-off folder (AGENT_FOLDER) are in jobpipe.harness.
ALERTS_PROMPT_NOTE = f"{layout.PROMPTS}/alerts_run.md"
DRAFTS_PROMPT_NOTE = f"{layout.PROMPTS}/drafts_run.md"
PROMPT_NOTES = {ALERTS: ALERTS_PROMPT_NOTE, DRAFTS: DRAFTS_PROMPT_NOTE}
RUNS_DIR = f"{layout.LOGS}/runs"
# The marker the wrapper holds while a run is in progress (jobpipe.markers).
RUN_MARKER = "run"
STREAMS_DIR = f"{layout.LOGS}/streams"
# Each agent's token budget (new tokens; cache reads are not counted), from the Draft
# part of the 2026-12-04 run: its largest Posting used 16k, the skill's references
# included. The Draft agent's own work before its first Posting is its prompt and the
# skill; the alert agent's whole session is its prompt, up to 5 emails and their
# Sightings.
TOKENS_PER_POSTING = 30_000
DRAFT_RUN_TOKENS = 35_000
ALERT_TOKENS = 50_000
# The fetches the wrapper runs itself, and again on a retry when they said `wait`:
# every one but full text at the same time, then full text (it fills the Postings the
# others create). Their results keep this order.
FETCH_COMMANDS = tuple(f"jobpipe-{name}" for name in (
    "fetch-alerts", "fetch-france-travail", "fetch-hellowork", "fetch-meteojob",
    "fetch-free-work", "fetch-wttj", "fetch-apec", "fetch-full-text"))
ALERTS_FETCH = "jobpipe-fetch-alerts"
FULL_TEXT_FETCH = "jobpipe-fetch-full-text"
# The fixed commands: they need no judgement, so the wrapper runs them itself, one
# after another, in this order: these three before the fetches, merge and score
# after them (and after the alert agent), the digest last, after any agent.
BEFORE_FETCHES = tuple(f"jobpipe-{name}" for name in (
    "process-approvals", "track-applications", "triage-sweep"))
AFTER_FETCHES = ("jobpipe-merge-duplicates", "jobpipe-score-postings")
DIGEST = "jobpipe-send-digest"
# "Prepare Drafts now" (--drafts-only): only the sweep, which creates the Applications.
DRAFTS_ONLY_BEFORE = ("jobpipe-triage-sweep",)
FIXED_COMMANDS = (*BEFORE_FETCHES, *AFTER_FETCHES, DIGEST)
RERUN_COMMANDS = frozenset((*FETCH_COMMANDS, *FIXED_COMMANDS))
# The run summary's stage of each pipeline command (the agents' included).
STAGES = {
    "process-approvals": "send", "track-applications": "track", "triage-sweep": "score",
    "fetch-alerts": "sourcing", "fetch-france-travail": "sourcing",
    "fetch-hellowork": "sourcing", "fetch-meteojob": "sourcing",
    "fetch-free-work": "sourcing", "fetch-wttj": "sourcing", "fetch-apec": "sourcing",
    "add-sightings": "normalise", "fetch-full-text": "normalise",
    "merge-duplicates": "dedup", "enrich-company": "enrich", "score-postings": "score",
    "draft-brief": "draft", "write-draft": "draft_qa", "send-digest": "send",
}
# What the Candidate must look at even when the body's next_step says otherwise:
# reported under a body's `data.problems` (E702: a reply matched to no Application,
# E405/E406: a Profile switch refused or missing, E203: an unclear duplicate, E302:
# several companies of that name, E402: an unsure Gate).
ESCALATED_CODES = frozenset({"E702", "E405", "E406", "E203", "E302", "E402"})
# The exit code each next_step goes with (error contract), for a body an agent saw.
_STEP_EXIT = {"continue": 6, "fix_request": 2, "wait": 3, "give_up": 4, "escalate": 5}
# The alert emails the alert agent reads in one run; the others stay pending for the
# next run, so the run keeps within its budget.
UNPARSED_SHOWN = 5
# Characters that make a command line more than one plain command.
_SHELL_CHARS = set(";|&<>$`\\\n(){}*?~")
RERUN_TIMEOUT_S = 1800
POLL_SECONDS = 0.05
# A run refused or stopped by the kill switch: ask again in an hour.
KILL_SWITCH_RETRY_AFTER = 3600
DRY_RUN_NOTICE = (
    "DRY RUN: sending is off. Do your part as usual; nothing is sent.\n\n"
)


@dataclass
class Session:
    """One agent: the alert agent or the Draft agent, in one attempt."""
    kind: str
    breach: Breach | None = None
    killed: bool = False
    final: Final | None = None
    exit_code: int | None = None
    watchdog: Watchdog | None = None
    summary: dict[str, Any] | None = None  # its final report (escalations, notes)
    summary_problems: list[str] = field(default_factory=list)
    commands: dict[str, str] = field(default_factory=dict)  # call id -> what it ran
    results: list[tuple[str | None, dict[str, Any]]] = field(
        default_factory=list)  # each body it got, with what it ran

    @property
    def own_cost_eur(self) -> float | None:
        return usd_to_eur(self.final.cost_usd) if self.final else None

    @property
    def cost_eur(self) -> float:
        """The agent and the tools it ran."""
        watched = self.watchdog.tool_cost_eur if self.watchdog else 0.0
        return (self.own_cost_eur or 0.0) + watched

    @property
    def waits(self) -> list[dict[str, Any]]:
        """Its calls that said `wait`, each marked with the agent that made it."""
        return [{**wait, "agent": self.kind}
                for wait in (self.watchdog.waits if self.watchdog else [])]

    @property
    def added_sightings(self) -> bool:
        return any(_pipeline_name(command) == "add-sightings" and _exit_code(body) in (0, 6)
                   for command, body in self.results)

    def report(self) -> dict[str, Any]:
        dog = self.watchdog
        return {
            "agent": self.kind,
            "outcome": "killed" if self.killed else (self.breach.code if self.breach else "finished"),
            "tool_calls": dog.calls if dog else 0,
            "tokens": dog.tokens if dog else 0,
            "cost_eur": self.own_cost_eur,
            "summary_valid": self.summary is not None,
        }


@dataclass
class Attempt:
    number: int
    killed: bool = False
    sessions: list[Session] = field(default_factory=list)  # the agents it started
    reruns: list[Rerun] = field(default_factory=list)  # every command the wrapper ran
    pending: list[dict[str, Any]] = field(default_factory=list)  # calls that said `wait`
    waited_seconds: float = 0.0

    @property
    def by_agent(self) -> bool:
        return bool(self.sessions)

    @property
    def breach(self) -> Breach | None:
        return next((session.breach for session in self.sessions if session.breach), None)

    @property
    def breached(self) -> Session | None:
        return next((session for session in self.sessions if session.breach), None)

    @property
    def needs_retry(self) -> bool:
        breach = self.breach
        if self.killed or (breach and breach.code != "E803"):
            return False
        return breach is not None or bool(self.pending)

    @property
    def cost_eur(self) -> float:
        """The agents, the tools they ran, and the commands the wrapper ran."""
        return (sum(session.cost_eur for session in self.sessions)
                + sum(_cost(rerun.body) for rerun in self.reruns))

    @property
    def watchdogs(self) -> list[Watchdog]:
        return [session.watchdog for session in self.sessions if session.watchdog]

    def report(self) -> dict[str, Any]:
        own = [session.own_cost_eur for session in self.sessions
               if session.own_cost_eur is not None]
        return {
            "attempt": self.number,
            "by": "agent" if self.by_agent else "wrapper",
            "agents": [session.report() for session in self.sessions],
            "reruns": [rerun.report() for rerun in self.reruns],
            "outcome": "killed" if self.killed else (self.breach.code if self.breach else "finished"),
            "tool_calls": sum(dog.calls for dog in self.watchdogs),
            "tokens": sum(dog.tokens for dog in self.watchdogs),
            "cost_eur": sum(own) if own else None,
            "waits": len(self.pending),
            "waited_seconds": self.waited_seconds,
            "summary_valid": (all(session.summary is not None for session in self.sessions)
                              if self.sessions else None),
        }


@dataclass
class Rerun:
    """One command the wrapper ran itself: a fetch, a fixed command, or one of them
    that said `wait` run again."""
    wait: dict[str, Any]
    exit_code: int
    body: dict[str, Any]

    @property
    def command(self) -> str:
        return str(self.wait["command"])

    @property
    def next_step(self) -> str:
        return "continue" if self.body.get("ok") is True else str(
            self.body.get("next_step", "escalate"))

    @property
    def wait_again(self) -> dict[str, Any]:
        """The call, as a `wait` to retry: with the code it said `wait` with."""
        return {**self.wait, "code": self.body.get("code"),
                "posting_id": self.body.get("posting_id")}

    @property
    def brought_postings(self) -> bool:
        """Whether it created Postings or filled their full text: to merge and score."""
        data = self.body.get("data")
        postings = data.get("postings") if isinstance(data, dict) else None
        return isinstance(postings, dict) and bool(
            postings.get("created") or postings.get("filled"))

    @property
    def unparsed(self) -> list[Any]:
        """The alert emails no parser understood, from jobpipe-fetch-alerts."""
        data = self.body.get("data")
        unparsed = data.get("unparsed") if isinstance(data, dict) else None
        return unparsed if isinstance(unparsed, list) else []

    def report(self) -> dict[str, Any]:
        return {"command": self.command, "exit_code": self.exit_code,
                "code": self.body.get("code"), "next_step": self.next_step}


@dataclass
class _Run:
    """What every step of a run needs."""
    vault: Path
    run_id: str
    harness: Harness
    model: str  # the model the Harness runs (`models:` in 3-settings/run.md)
    env: dict[str, str]
    prompts: dict[str, str]  # agent kind -> its prompt
    limits: dict[str, Limits]  # agent kind -> its limits
    max_parallel: int | None
    max_attempts: int


def run(args: argparse.Namespace) -> Success:
    vault = vault_root()
    if args.kill:
        switch = runmode.kill_switch_path(vault)
        switch.parent.mkdir(parents=True, exist_ok=True)
        switch.write_text(clock.iso(clock.now()) + "\n", encoding="utf-8", newline="\n")
        return Success({"kill_switch": "on"}, checks=["kill_switch_written"])
    if args.release:
        runmode.kill_switch_path(vault).unlink(missing_ok=True)
        return Success({"kill_switch": "off"}, checks=["kill_switch_removed"])
    if runmode.kill_switch_on(vault):
        raise ToolError(
            "E606", f"The kill switch is on ({runmode.KILL_SWITCH}); no run was started.",
            hint="The Candidate turns it off with `python -m jobpipe.run --release`.",
            retry_after=KILL_SWITCH_RETRY_AFTER,
        )

    settings = load_run_settings(vault)  # checked even when a switch already says dry
    harness = choose(settings.agent, settings.agent_privacy)
    dry_run = args.dry_run or runmode.dry_run() or settings.dry_run
    kinds = (DRAFTS,) if args.drafts_only else (ALERTS, DRAFTS)
    prompts = {kind: _prompt(vault, PROMPT_NOTES[kind], dry_run) for kind in kinds}
    base = Limits(args.max_calls, args.max_tokens, args.posting_seconds, args.repeats,
                  args.max_cost_eur)
    limits = {ALERTS: Limits(**{**asdict(base), "run_tokens": args.alert_tokens}),
              DRAFTS: Limits(**{**asdict(base), "run_tokens": args.run_tokens})}
    waits = args.retry_waits
    run_id = os.environ["JOBPIPE_RUN_ID"]
    max_attempts = args.retries + 1

    with _run_marker(vault, run_id, dry_run, limits[DRAFTS]) as held:
        attempts: list[Attempt] = []
        for number in range(1, max_attempts + 1):
            waited = 0.0
            ctx = _Run(vault, run_id, harness, settings.models[harness.name],
                       _attempt_env(vault, run_id, number, max_attempts, dry_run,
                                    args.days),
                       prompts, limits, settings.max_parallel_fetches, max_attempts)
            if not attempts:
                progress(f"attempt {number}/{max_attempts} started"
                         + (" (dry run)" if dry_run else ""))
                attempt = _first_attempt(ctx, number, args.drafts_only)
            else:
                previous = attempts[-1]
                waited = waits[min(number - 2, len(waits) - 1)]
                progress(f"waiting {waited:g}s before attempt {number}/{max_attempts} "
                         "(Ctrl-C or `jobpipe-run --kill` stops it)")
                if not _sleep_unless_killed(vault, waited):
                    attempts.append(Attempt(number, killed=True))
                    break
                progress(f"attempt {number}/{max_attempts} started"
                         + (" (dry run)" if dry_run else ""))
                attempt = _retry_attempt(ctx, number, previous)
            attempt.waited_seconds = waited
            attempts.append(attempt)
            progress(_attempt_line(attempt))
            _trace_events(vault, run_id, attempt)
            _save_summary(vault, run_id, attempts, dry_run)
            if held is not None:
                held.update(**_spent(attempts))
            if attempt.killed or not attempt.needs_retry:
                break
        return _outcome(attempts, run_id, dry_run, max_attempts)


def _first_attempt(ctx: _Run, number: int, drafts_only: bool) -> Attempt:
    attempt = Attempt(number)
    attempt.killed = _first_steps(ctx, attempt, drafts_only)
    _collect_waits(attempt)
    return attempt


def _first_steps(ctx: _Run, attempt: Attempt, drafts_only: bool) -> bool:
    """The run's steps, in order. True when the run was stopped."""
    done = attempt.reruns
    if drafts_only:
        return _run_fixed(ctx, DRAFTS_ONLY_BEFORE, done) or _drafts(ctx, attempt)
    if _run_fixed(ctx, BEFORE_FETCHES, done):
        return True
    fetches, killed = _run_together(ctx.vault, [_call(command) for command in FETCH_COMMANDS],
                                    ctx.env, "run by the wrapper", ctx.max_parallel)
    done += fetches
    return (killed or _alerts(ctx, attempt, _unparsed(fetches))
            or _run_fixed(ctx, AFTER_FETCHES, done) or _drafts(ctx, attempt)
            or _run_fixed(ctx, (DIGEST,), done))


def _retry_attempt(ctx: _Run, number: int, previous: Attempt) -> Attempt:
    """Run again what said `wait`: the wrapper's own commands by the wrapper (merge and
    score again when new Postings came in, the digest last), and an agent only for the
    work no command can do, of the kind that left it."""
    attempt = Attempt(number)
    attempt.killed = _retry_steps(ctx, attempt, previous)
    _collect_waits(attempt)
    return attempt


def _retry_steps(ctx: _Run, attempt: Attempt, previous: Attempt) -> bool:
    waits = [wait for wait in previous.pending if _wrapper_reruns(wait)]
    left = {kind: [wait for wait in previous.pending
                   if not _wrapper_reruns(wait) and wait.get("agent", DRAFTS) == kind]
            for kind in (ALERTS, DRAFTS)}
    breached = previous.breached
    if breached is not None:  # E803: the work on that Posting is left to retry
        left[breached.kind].append({"breach": breached.breach})
    done = attempt.reruns
    reruns, killed = _run_together(ctx.vault, [wait for wait in waits if not _is_fixed(wait)],
                                   ctx.env, "rerun by the wrapper", ctx.max_parallel)
    done += reruns
    if killed or runmode.kill_switch_on(ctx.vault):
        return True
    emails = _unparsed(reruns)
    if (left[ALERTS] or emails) and ALERTS in ctx.prompts and _alerts(
            ctx, attempt, emails, _retry_note(left[ALERTS], attempt.number, ctx.max_attempts)):
        return True
    fixed = [wait for wait in waits if _is_fixed(wait) and _plain_argv(wait)[0] != DIGEST]
    if any(rerun.brought_postings for rerun in done):  # a fetch's, or the alert agent's
        fixed += [_call(command) for command in AFTER_FETCHES]
    fixed = _in_run_order(fixed)
    if _run_fixed(ctx, fixed, done):
        return True
    # A fixed command that ran again may have put Applications in `drafting`.
    if (left[DRAFTS] or fixed) and _drafts(
            ctx, attempt, _retry_note(left[DRAFTS], attempt.number, ctx.max_attempts)):
        return True
    return _run_fixed(ctx, [wait for wait in waits if _plain_argv(wait)[0] == DIGEST][:1], done)


def _collect_waits(attempt: Attempt) -> None:
    attempt.pending = [rerun.wait_again for rerun in attempt.reruns
                       if rerun.next_step == "wait"]
    attempt.pending += [wait for session in attempt.sessions for wait in session.waits]


def _alerts(ctx: _Run, attempt: Attempt, emails: list[Any], retry: str = "") -> bool:
    """The alert agent, when there are emails to read (or a retry of its work); then
    full text for the Sightings it added. True when the run was stopped."""
    if not emails and not retry:
        progress("no alert email to read: no alert agent")
        return False
    session = _run_session(ctx, ALERTS, ctx.prompts[ALERTS] + _emails_note(emails) + retry,
                           attempt.number)
    attempt.sessions.append(session)
    if session.killed:
        return True
    if session.added_sightings:
        return _run_fixed(ctx, (FULL_TEXT_FETCH,), attempt.reruns)
    return False


def _drafts(ctx: _Run, attempt: Attempt, retry: str = "") -> bool:
    """The Draft agent, when an Application is in `drafting`. True when the run was
    stopped."""
    waiting = drafting(ctx.vault)
    if not waiting:
        progress("no Application in drafting: no Draft agent")
        return False
    session = _run_session(ctx, DRAFTS, ctx.prompts[DRAFTS] + _drafting_note(waiting) + retry,
                           attempt.number)
    attempt.sessions.append(session)
    return session.killed


def drafting(vault: Path) -> list[str]:
    """The Posting ids of the Applications in `drafting`, in name order. A note that
    cannot be read is left out: the commands report it."""
    found = []
    for path in sorted((vault / APPLICATIONS_DIR).glob("*.md")):
        try:
            front, _ = read_note(path)
        except (NoteFormatError, OSError, UnicodeDecodeError):
            continue
        if front.get("status") == "drafting":
            found.append(path.stem)
    return found


def _unparsed(reruns: list[Rerun]) -> list[Any]:
    return [email for rerun in reruns if _plain_argv(rerun.wait)[:1] == [ALERTS_FETCH]
            for email in rerun.unparsed]


def _emails_note(emails: list[Any]) -> str:
    """The alert emails to read, for the alert agent's prompt: UNPARSED_SHOWN at most."""
    if not emails:
        return ""
    lines = ["\n\n## The alert emails to read\n",
             f"`jobpipe-fetch-alerts` left {len(emails)} email(s) no parser understood."]
    if len(emails) > UNPARSED_SHOWN:
        lines.append(f"Read these {UNPARSED_SHOWN}; the other {len(emails) - UNPARSED_SHOWN} "
                     "stay pending for the next run.")
    lines.append("```json\n" + json.dumps(emails[:UNPARSED_SHOWN], ensure_ascii=False, indent=1)
                 + "\n```")
    return "\n".join(lines) + "\n"


def _drafting_note(ids: list[str]) -> str:
    return ("\n\n## The Applications waiting for a Draft\n\n"
            + "\n".join(f"- {pid}" for pid in ids) + "\n")


def _run_fixed(ctx: _Run, calls: tuple[str, ...] | list[dict[str, Any]],
               done: list[Rerun]) -> bool:
    """Run fixed commands one after another, adding what each printed to `done`.
    True when the kill switch stopped the run (or a command said E606)."""
    for call in calls:
        rerun = _rerun(ctx.vault, _call(call) if isinstance(call, str) else call, ctx.env,
                       "run by the wrapper" if isinstance(call, str) else "rerun by the wrapper")
        if rerun is None:
            return True
        done.append(rerun)
        if rerun.body.get("code") == "E606":
            return True
    return False


@contextmanager
def _run_marker(vault: Path, run_id: str, dry_run: bool,
                limits: Limits) -> Iterator[markers.Held | None]:
    """Hold the run marker for the run (the web UI shows a run started anywhere as
    running, with its limits) and record how the run ended: ok, or its error code."""
    values = {"run_id": run_id, "dry_run": dry_run, "limits": asdict(limits)}
    with markers.hold(vault, RUN_MARKER, values) as held:
        if held is None:
            progress("another run holds the run marker; this one runs without it")
        outcome: dict[str, Any] = {"ok": True, "code": None}
        try:
            yield held
        except ToolError as error:
            outcome = {"ok": False, "code": error.error.code}
            raise
        except BaseException:  # stopped: Ctrl-C, SIGTERM
            outcome = {"ok": False, "code": None, "stopped": True}
            raise
        finally:
            if held is not None:
                held.update(ended=markers.now_iso(), **outcome)


def _spent(attempts: list[Attempt]) -> dict[str, Any]:
    """What the run's attempts spent so far, for the run marker (the UI's caps)."""
    dogs = [dog for attempt in attempts for dog in attempt.watchdogs]
    return {"attempt": len(attempts),
            "tool_calls": sum(dog.calls for dog in dogs),
            "tokens": sum(dog.tokens for dog in dogs),
            "cost_eur": round(sum(attempt.cost_eur for attempt in attempts), 6)}


def _attempt_env(
    vault: Path, run_id: str, number: int, max_attempts: int, dry_run: bool,
    days: int | None = None,
) -> dict[str, str]:
    """The environment of an attempt's agents and of every command they or the
    wrapper run."""
    env = dict(os.environ)
    env.update({
        "JOBPIPE_RUN_ID": run_id, "JOBPIPE_ATTEMPT": str(number),
        "JOBPIPE_MAX_ATTEMPTS": str(max_attempts), "VAULT_PATH": str(vault),
        "PATH": _path_with_pipeline_commands(env.get("PATH", "")),
    })
    if dry_run:
        env[runmode.DRY_RUN_ENV] = "1"
    else:
        env.pop(runmode.DRY_RUN_ENV, None)
    if days is not None:
        env[FETCH_DAYS_ENV] = str(days)
    return env


def _call(command: str) -> dict[str, Any]:
    """A command line, as a call that said `wait` is kept."""
    return {"command": command}


def _is_fixed(wait: dict[str, Any]) -> bool:
    argv = _plain_argv(wait)
    return bool(argv) and argv[0] in FIXED_COMMANDS


def _in_run_order(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each fixed command once, in the order the run gives them."""
    by_command = {_plain_argv(call)[0]: call for call in reversed(calls)}
    return [by_command[command] for command in FIXED_COMMANDS if command in by_command]


def _wrapper_reruns(wait: dict[str, Any]) -> bool:
    """Whether a call that said `wait` is one the wrapper runs again itself: one plain
    command line of a fetch or a fixed command, nothing else."""
    argv = _plain_argv(wait)
    return bool(argv) and argv[0] in RERUN_COMMANDS


def _plain_argv(wait: dict[str, Any]) -> list[str]:
    command = wait.get("command")
    if not isinstance(command, str) or _SHELL_CHARS & set(command):
        return []
    try:
        return shlex.split(command)
    except ValueError:
        return []


def _run_fetches(vault: Path, env: dict[str, str],
                 max_parallel: int | None = None) -> list[Rerun] | None:
    """Run every fetch, in FETCH_COMMANDS' order. None when the kill switch stopped them."""
    fetches, killed = _run_together(vault, [_call(command) for command in FETCH_COMMANDS],
                                    env, "run by the wrapper", max_parallel)
    return None if killed else fetches


def _run_together(vault: Path, waits: list[dict[str, Any]], env: dict[str, str], how: str,
                  max_parallel: int | None) -> tuple[list[Rerun], bool]:
    """Run fetches the wrapper's way: every one but full text at the same time (at most
    `max_parallel` at once, all when None), then the full-text ones one after another.
    Returns what ended, in the order of `waits`, and whether the kill switch stopped them."""
    ended: dict[int, Rerun] = {}
    sources = [(at, wait) for at, wait in enumerate(waits) if not _is_full_text(wait)]
    killed = _run_at_once(vault, sources, env, how, max_parallel, ended)
    for at, wait in enumerate(waits):
        if killed or not _is_full_text(wait):
            continue
        rerun = _rerun(vault, wait, env, how)
        if rerun is None:
            killed = True
        else:
            ended[at] = rerun
    return [ended[at] for at in sorted(ended)], killed


def _is_full_text(wait: dict[str, Any]) -> bool:
    return _plain_argv(wait)[:1] == [FULL_TEXT_FETCH]


def _run_at_once(vault: Path, waits: list[tuple[int, dict[str, Any]]], env: dict[str, str],
                 how: str, max_parallel: int | None, ended: dict[int, Rerun]) -> bool:
    """Run the fetches at the same time, each in its own thread and process; put each
    result in `ended` under its index. True when the kill switch stopped them."""
    if not waits:
        return False
    workers = min(len(waits), max_parallel or len(waits))
    if len(waits) > 1:
        progress(f"{len(waits)} fetches at once" if workers == len(waits)
                 else f"{len(waits)} fetches, {workers} at once")
    stop = threading.Event()  # set when the wrapper itself is stopped (Ctrl-C, SIGTERM)

    def one(wait: dict[str, Any]) -> Rerun | None:
        if stop.is_set() or runmode.kill_switch_on(vault):
            return None
        return _rerun(vault, wait, env, how, stop)

    killed = False
    with ThreadPoolExecutor(max_workers=workers) as pool:
        running = {pool.submit(one, wait): at for at, wait in waits}
        try:
            for future in as_completed(running):
                rerun = future.result()
                if rerun is None:
                    killed = True
                else:
                    ended[running[future]] = rerun
        except BaseException:
            stop.set()  # every fetch still running is killed before the pool closes
            raise
    return killed


def _rerun(vault: Path, wait: dict[str, Any], env: dict[str, str],
           how: str = "rerun by the wrapper",
           stop: threading.Event | None = None) -> Rerun | None:
    """Run a fetch, as the agent would have run it, without a shell. None when
    the kill switch (or `stop`) stopped it. Its stderr lines are shown under its name:
    other fetches may be running at the same time."""
    argv = _plain_argv(wait)
    started = time.monotonic()
    progress(f"→ {' '.join(argv)} ({how})")
    try:
        process = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=vault, env=env, text=True, encoding="utf-8", errors="replace",
            **_own_process_group(),
        )
    except OSError as missing:
        failed: dict[str, Any] = {"ok": False, "code": "E001", "next_step": "escalate",
                "detail": f"the wrapper could not start {argv[0]}: {missing}"}
        progress(f"← {_describe_result(argv[0], failed)}")
        return Rerun(wait, 1, failed)
    name = Path(argv[0]).name
    output: queue.Queue[str | None] = queue.Queue()
    threading.Thread(target=_pump, args=(process.stdout, output), daemon=True).start()
    threading.Thread(target=_copy_stderr, args=(process.stderr, f"  {name}: "),
                     daemon=True).start()
    deadline = time.monotonic() + RERUN_TIMEOUT_S
    try:
        while process.poll() is None:
            if runmode.kill_switch_on(vault) or (stop is not None and stop.is_set()):
                return None
            if time.monotonic() > deadline:
                break
            time.sleep(POLL_SECONDS)
    finally:
        _kill(process)
    process.wait()
    body = _last_json(output)
    if body is None:
        body = {"ok": False, "code": "E001", "next_step": "escalate",
                "detail": f"{argv[0]} gave no JSON body (exit {process.returncode})"}
    progress(f"← {_describe_result(argv[0], body)} ({time.monotonic() - started:.0f}s)")
    return Rerun(wait, process.returncode if process.returncode is not None else 1, body)


def _last_json(lines: queue.Queue[str | None]) -> dict[str, Any] | None:
    """The tool's JSON body: the last line on its stdout that is a JSON object."""
    body: dict[str, Any] | None = None
    while True:
        try:
            line = lines.get(timeout=1.0)
        except queue.Empty:
            return body
        if line is None:
            return body
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            body = parsed


def _run_session(ctx: _Run, kind: str, prompt: str, number: int) -> Session:
    """One agent, watched until it ends or crosses a limit."""
    session = Session(kind)
    _empty_agent_folder(ctx.vault)
    progress(f"{kind} agent started")
    env = {**ctx.harness.environment(), **ctx.env, "JOBPIPE_AGENT": kind}
    process = subprocess.Popen(
        agent_command(ctx.harness, kind, ctx.model), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, cwd=ctx.vault, env=env, text=True, encoding="utf-8",
        errors="replace", **_own_process_group(),
    )
    lines: queue.Queue[str | None] = queue.Queue()
    threading.Thread(target=_pump, args=(process.stdout, lines), daemon=True).start()
    threading.Thread(target=_copy_stderr, args=(process.stderr,), daemon=True).start()
    watchdog = Watchdog(ctx.limits[kind], time.monotonic())
    session.watchdog = watchdog
    # Every line as it came: the messages with their token usage, and the tool bodies.
    stream = _run_file(ctx.vault, STREAMS_DIR, ctx.run_id, number, f"{kind}.jsonl").open(
        "w", encoding="utf-8", newline="\n")
    try:
        _send_prompt(process, prompt)
        while True:
            if runmode.kill_switch_on(ctx.vault):
                session.killed = True
                break
            breach = watchdog.on_tick(time.monotonic())
            if breach is None:
                try:
                    line = lines.get(timeout=POLL_SECONDS)
                except queue.Empty:
                    continue
                if line is None:
                    break
                stream.write(line if line.endswith("\n") else line + "\n")
                stream.flush()
                breach = _feed(ctx.harness, watchdog, session, line)
            if breach is not None:
                session.breach = breach
                break
    finally:
        _kill(process)
        stream.close()
    session.exit_code = process.returncode
    if not session.killed and session.breach is None:
        summary, problems = check_agent_report(session.final.text if session.final else "")
        session.summary = summary
        session.summary_problems = (problems if session.final
                                    else ["the agent ended without a final message"])
    progress(_session_line(session))
    return session


def _feed(harness: Harness, watchdog: Watchdog, session: Session,
          line: str) -> Breach | None:
    for event in harness.parse_line(line):
        breach: Breach | None = None
        if isinstance(event, (CommandRun, FileWritten, OtherCall)):
            session.commands[event.call_id] = _describe_call(event)
            progress(f"→ {session.commands[event.call_id]}")
            breach = watchdog.on_call(event, time.monotonic())
        elif isinstance(event, ToolResult):
            if event.body is not None:
                command = session.commands.get(event.call_id)
                session.results.append((command, event.body))
                progress(f"← {_describe_result(command, event.body)}")
            breach = watchdog.on_result(event)
        elif isinstance(event, Usage):
            breach = watchdog.on_usage(event)
        elif isinstance(event, Final):
            session.final = event
        if breach is not None:
            return breach
    return None


def _outcome(attempts: list[Attempt], run_id: str, dry_run: bool, max_attempts: int) -> Success:
    last = attempts[-1]
    flags = [flag for attempt in attempts for dog in attempt.watchdogs for flag in dog.flags]
    report = {
        "run_id": run_id,
        "dry_run": dry_run,
        "attempts": [attempt.report() for attempt in attempts],
        "flags": [{"code": flag.code, "detail": flag.detail, "posting_id": flag.posting_id}
                  for flag in flags],
        "summary": run_summary(attempts),
    }
    cost = round(sum(attempt.cost_eur for attempt in attempts), 6)
    # Every error body reports the whole run: its cost and how many attempts it took.
    totals: dict[str, Any] = {"cost_eur": cost, "attempt": len(attempts),
                              "max_attempts": max_attempts}
    if last.killed:
        raise ToolError("E606", "The kill switch stopped the run.", data=report,
                        hint="The Candidate turns it off with `python -m jobpipe.run --release`.",
                        retry_after=KILL_SWITCH_RETRY_AFTER, **totals)
    breach = last.breach
    if breach is not None and not last.needs_retry:
        raise _breach_error(breach, report, totals)
    if last.needs_retry:
        if breach is not None:
            raise _breach_error(breach, report, totals, f" (after {len(attempts)} attempts)")
        raise ToolError(
            "E806",
            f"Retry limit reached: temporary failures persisted after "
            f"{max_attempts - 1} retries.",
            data=report, posting_id=_waiting_posting(last),
            hint="Look at the trace for the calls that kept failing.", **totals,
        )
    if flags:
        first = flags[0]
        raise ToolError("E804", first.detail + _more(flags), hint=first.hint,
                        data=report, posting_id=first.posting_id, **totals)
    # The last report of each agent: one that crossed no limit must be valid.
    told = {session.kind: session for attempt in attempts for session in attempt.sessions}
    invalid = next((session for session in told.values()
                    if session.breach is None and session.summary is None), None)
    if invalid is not None:
        raise ToolError(
            "E805", f"The {invalid.kind} agent's final report failed its schema check: "
            + "; ".join(invalid.summary_problems) + ".",
            hint=AGENT_HINT, data={**report, "summary_text": _final_text(invalid)}, **totals,
        )
    return Success(report, checks=["within_limits", "summary_schema"], cost_eur=cost)


def _session_line(session: Session) -> str:
    dog = session.watchdog
    return (f"{session.kind} agent {session.report()['outcome']}: "
            f"{dog.calls if dog else 0} tool calls, {dog.tokens if dog else 0} tokens, "
            f"€{session.cost_eur:.4f}")


def _attempt_line(attempt: Attempt) -> str:
    outcome = attempt.report()["outcome"]
    agents = (" and ".join(f"the {session.kind} agent" for session in attempt.sessions)
              if attempt.sessions else "no agent")
    line = (f"attempt {attempt.number} {outcome}: {agents}, "
            f"{len(attempt.reruns)} command(s) by the wrapper, €{attempt.cost_eur:.4f}")
    if not attempt.sessions:
        line = line.replace(f"{outcome}: ", f"{outcome} by the wrapper alone: ", 1)
    if attempt.needs_retry:
        line += f", {len(attempt.pending)} call(s) to retry"
    return line


def _waiting_posting(attempt: Attempt) -> str | None:
    return next((wait["posting_id"] for wait in attempt.pending if wait.get("posting_id")),
                None)


def _final_text(session: Session) -> str:
    return session.final.text[:2000] if session.final else ""


def _trace_events(vault: Path, run_id: str, attempt: Attempt) -> None:
    for session in attempt.sessions:
        events = list(session.watchdog.flags) if session.watchdog else []
        if session.breach is not None:
            events.append(session.breach)
        for event in events:
            write_trace(
                vault, run_id=run_id, posting_id=event.posting_id, stage="agent", tool="run",
                exit_code=CODES[event.code].exit_code, code=event.code,
                attempt=attempt.number, duration_ms=0, cost_eur=0.0,
            )


def run_summary(attempts: list[Attempt]) -> dict[str, Any]:
    """The run summary (run_summary's schema) of the attempts so far: `counts` and
    `exit_codes` over the wrapper's commands (not the fetches) and the pipeline commands
    the agents ran, `cost_eur` over everything, `escalations` from the wrapper's commands
    (the fetches' too) and the agents' reports."""
    counts: Counter[str] = Counter()
    exit_codes: Counter[str] = Counter()
    escalations: list[dict[str, Any]] = []
    notes: list[str] = []
    for attempt in attempts:
        for rerun in attempt.reruns:
            name = _pipeline_name(rerun.command)
            escalations += _escalations_in(name, rerun.exit_code, rerun.body)
            if f"jobpipe-{name}" not in FETCH_COMMANDS:
                counts[STAGES.get(name or "", "agent")] += 1
                exit_codes[str(rerun.exit_code)] += 1
        for session in attempt.sessions:
            for command, body in session.results:
                name = _pipeline_name(command)
                if name is not None:
                    counts[STAGES.get(name, "agent")] += 1
                    exit_codes[str(_exit_code(body))] += 1
            if session.summary is not None:
                escalations += session.summary.get("escalations", [])
                if session.summary.get("notes"):
                    notes.append(str(session.summary["notes"]))
    summary: dict[str, Any] = {
        "counts": dict(counts), "exit_codes": dict(exit_codes),
        "cost_eur": round(sum(attempt.cost_eur for attempt in attempts), 6),
        "escalations": escalations}
    if notes:
        summary["notes"] = " ".join(notes)
    return summary


def _save_summary(vault: Path, run_id: str, attempts: list[Attempt], dry_run: bool) -> None:
    """Save the run summary as it stands after the last attempt: the Runs screen reads
    each run's last record."""
    attempt = attempts[-1]
    record = {"run_id": run_id, "attempt": attempt.number, "dry_run": dry_run,
              "summary": run_summary(attempts), "written_by": "wrapper",
              "measured": attempt.report()}
    path = _run_file(vault, RUNS_DIR, run_id, attempt.number, "json")
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def _prompt(vault: Path, note: str, dry_run: bool) -> str:
    path = vault / note
    if not path.is_file():
        raise ToolError("E003", f"The run prompt {note} is missing.", param=note,
                        hint=f"Ask the Candidate to restore {note}.")
    text = path.read_text(encoding="utf-8")
    return (DRY_RUN_NOTICE + text) if dry_run else text


def _retry_note(left: list[dict[str, Any]], number: int, max_attempts: int) -> str:
    """What an agent of the previous attempt left to retry: its calls that said `wait`,
    and the Posting it ran out of time on (E803)."""
    if not left:
        return ""
    lines = [f"\n\n## Retry: attempt {number} of {max_attempts}\n",
             "The previous attempt ended with temporary failures. The other work is "
             "done; retry only these:"]
    for item in left:
        breach = item.get("breach")
        if isinstance(breach, Breach):
            if breach.posting_id:
                lines.append(f"- {breach.code}: the work on Posting {breach.posting_id}")
        else:
            lines.append(f"- {item.get('code')}: {item.get('command') or item.get('call')}")
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("run", description=__doc__)
    switch = parser.add_mutually_exclusive_group()
    switch.add_argument("--kill", action="store_true", help="turn the kill switch on")
    switch.add_argument("--release", action="store_true", help="turn the kill switch off")
    parser.add_argument("--dry-run", action="store_true", help="a live run with sending off")
    parser.add_argument("--drafts-only", action="store_true",
                        help="no fetches: apply the Labels and write the Drafts that wait "
                             f"(prompt {DRAFTS_PROMPT_NOTE})")
    parser.add_argument("--days", type=days_value, default=None,
                        help="the days back each fetch looks (jobpipe.fetch_window); "
                             "blank: each fetch's own window")
    parser.add_argument("--max-calls", type=int, default=Limits.max_calls)
    parser.add_argument("--max-tokens", type=int, default=TOKENS_PER_POSTING,
                        help="the Draft agent's tokens per Posting")
    parser.add_argument("--run-tokens", type=int, default=DRAFT_RUN_TOKENS,
                        help="the Draft agent's tokens before its first Posting")
    parser.add_argument("--alert-tokens", type=int, default=ALERT_TOKENS,
                        help="the alert agent's tokens")
    parser.add_argument("--posting-seconds", type=float, default=Limits.posting_seconds)
    parser.add_argument("--repeats", type=int, default=Limits.repeats)
    parser.add_argument("--max-cost-eur", type=float, default=Limits.max_cost_eur)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--retry-waits", type=_seconds_list, default=[30.0, 120.0, 600.0])
    return parser


def _breach_error(
    breach: Breach, report: dict[str, Any], totals: dict[str, Any], suffix: str = "",
) -> ToolError:
    return ToolError(breach.code, breach.detail + suffix, hint=breach.hint,
                     data=report, posting_id=breach.posting_id,
                     retry_after=breach.retry_after, **totals)


# One line at a time on stderr: fetches running at the same time all write there.
_STDERR = threading.Lock()


def progress(text: str) -> None:
    """One progress line on stderr, so a person (or the journal) sees the run move."""
    _write_stderr(f"[jobpipe-run {clock.now().strftime('%H:%M:%S')}] {text}\n")


def _write_stderr(line: str) -> None:
    with _STDERR:
        sys.stderr.write(line)
        sys.stderr.flush()


def _describe_call(call: Call) -> str:
    if isinstance(call, CommandRun):
        return " ".join(call.command.split())[:160]
    if isinstance(call, FileWritten):
        return f"write {call.path}"
    return call.tool


def _describe_result(command: str | None, body: dict[str, Any]) -> str:
    name = (command or "call").split(" ")[0]
    if body.get("ok") is True:
        return f"{name}: ok"
    return (f"{name}: {body.get('code')} next_step {body.get('next_step')}"
            f" - {str(body.get('detail', ''))[:160]}")


def _more(flags: list[Breach]) -> str:
    return f" ({len(flags) - 1} more in the report)" if len(flags) > 1 else ""


def _run_file(vault: Path, folder: str, run_id: str, number: int, suffix: str) -> Path:
    """Where one attempt's record goes, its folder made."""
    (vault / folder).mkdir(parents=True, exist_ok=True)
    safe_id = "".join(char if char.isalnum() or char in "-_" else "-" for char in run_id)
    return vault / folder / f"{safe_id}-attempt-{number}.{suffix}"


def _pipeline_name(command: str | None) -> str | None:
    """The pipeline command a command line runs (`score-postings`), or None."""
    try:
        argv = shlex.split(command or "")
    except ValueError:
        return None
    for part in argv:
        if Path(part).name.startswith("jobpipe-"):
            return Path(part).name[len("jobpipe-"):]
        if part.startswith("jobpipe.tools."):
            return part[len("jobpipe.tools."):].replace("_", "-")
    return None


def _exit_code(body: dict[str, Any]) -> int:
    """The exit code a body the agent saw went with (the error contract's)."""
    if body.get("ok") is True:
        return 0
    known = CODES.get(str(body.get("code")))
    return known.exit_code if known else _STEP_EXIT.get(str(body.get("next_step")), 1)


def _escalations_in(name: str | None, exit_code: int, body: dict[str, Any]) -> list[dict[str, Any]]:
    """What the Candidate must look at in a body of the wrapper's: a crash, an
    `escalate`, a `fix_request` (no agent is there to fix it), and the problems listed
    to escalate."""
    found = []
    code = body.get("code")
    if body.get("ok") is not True and code != "E606" and (
            exit_code == 1 or code in ESCALATED_CODES
            or body.get("next_step") in ("escalate", "fix_request")):
        found.append(_escalation(name, body))
    data = body.get("data")
    problems = data.get("problems") if isinstance(data, dict) else None
    for problem in problems if isinstance(problems, list) else []:
        if isinstance(problem, dict) and isinstance(problem.get("code"), str) and (
                problem["code"] in ESCALATED_CODES or problem.get("next_step") == "escalate"):
            found.append(_escalation(name, problem))
    return found


def _escalation(name: str | None, item: dict[str, Any]) -> dict[str, Any]:
    escalation: dict[str, Any] = {"code": str(item.get("code") or "E001")}
    if isinstance(item.get("posting_id"), str):
        escalation["posting_id"] = item["posting_id"]
    detail = str(item.get("detail") or item.get("title") or "")
    escalation["detail"] = f"jobpipe-{name}: {detail}"[:240] if name else detail[:240]
    return escalation


def _cost(body: dict[str, Any]) -> float:
    cost = body.get("cost_eur")
    return float(cost) if is_number(cost) and cost > 0 else 0.0


def _empty_agent_folder(vault: Path) -> None:
    # A Harness may refuse to overwrite a file the agent has not read in its own
    # session, so hand-off files from an earlier attempt or run must go.
    folder = vault / AGENT_FOLDER
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)


def _path_with_pipeline_commands(path: str) -> str:
    # The jobpipe-* commands sit next to this interpreter (the vault's virtual
    # environment, bin/ or Scripts/), so the prompt can name them on every OS.
    # Not resolved: a venv's python is a link to the system one.
    commands = str(Path(sys.executable).parent)
    return os.pathsep.join([commands, *(part for part in path.split(os.pathsep) if part)])


def _own_process_group() -> dict[str, Any]:
    # The agent runs tools as child processes; killing must reach all of them.
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _kill(process: subprocess.Popen[str]) -> None:
    if process.poll() is None:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                           capture_output=True, check=False)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    process.wait()


def _send_prompt(process: subprocess.Popen[str], prompt: str) -> None:
    assert process.stdin is not None
    try:
        process.stdin.write(prompt)
        process.stdin.close()
    except (BrokenPipeError, OSError):
        pass  # the agent ended before reading its prompt; its output tells why


def _pump(stream: IO[str] | None, lines: queue.Queue[str | None]) -> None:
    if stream is not None:
        for line in stream:
            lines.put(line)
    lines.put(None)


def _copy_stderr(stream: IO[str] | None, prefix: str = "") -> None:
    if stream is not None:
        for line in stream:
            _write_stderr(prefix + line)


def _sleep_unless_killed(vault: Path, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if runmode.kill_switch_on(vault):
            return False
        time.sleep(min(POLL_SECONDS, max(deadline - time.monotonic(), 0)))
    return not runmode.kill_switch_on(vault)


def _seconds_list(text: str) -> list[float]:
    try:
        values = [float(part) for part in text.split(",") if part.strip()]
    except ValueError as error:
        raise argparse.ArgumentTypeError("a comma-separated list of seconds") from error
    if not values or any(value < 0 for value in values):
        raise argparse.ArgumentTypeError("a comma-separated list of seconds >= 0")
    return values


TOOL = Tool("run", "agent", _parser(), run)


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("JOBPIPE_RUN_ID", clock.now().strftime("%Y-%m-%dT%H:%M:%S"))
    # A stopped wrapper must not leave the agent running: SIGTERM unwinds like Ctrl-C.
    signal.signal(signal.SIGTERM, _raise_interrupt)
    return TOOL.main(argv)


def _raise_interrupt(_signum: int, _frame: Any) -> None:
    raise KeyboardInterrupt


if __name__ == "__main__":
    sys.exit(main())
