"""The Harness adapters: each reads a stream recorded from a real headless run of its
Harness (free text, file contents and tool output removed) as the wrapper's neutral
events."""

from __future__ import annotations

from pathlib import Path

from jobpipe.harness import (
    HARNESSES, CommandRun, Event, FileWritten, Final, OtherCall, ToolResult, Usage,
)
from jobpipe.run_limits import Limits, Watchdog
from jobpipe.run_summary import check_agent_report

RECORDINGS = Path(__file__).resolve().parent / "recordings" / "harness"


def _events(name: str, recording: str) -> list[Event]:
    adapter = HARNESSES[name]
    lines = (RECORDINGS / recording).read_text(encoding="utf-8").splitlines()
    return [event for line in lines for event in adapter.parse_line(line)]


def test_a_recorded_claude_code_stream_reads_as_neutral_events():
    # The Draft part of the 2026-12-04 run: 17 commands, 7 hand-off files, 4 skill reads.
    events = _events("claude", "claude-stream.jsonl")

    commands = [event.command for event in events if isinstance(event, CommandRun)]
    assert len(commands) == 17
    assert commands[0] == "jobpipe-process-approvals"
    assert "jobpipe-write-draft --posting-id p-28db54bcad42 --input " \
           "9-system/data/agent/draft-p-28db54bcad42-3.json" in commands
    written = [event.path for event in events if isinstance(event, FileWritten)]
    assert len(written) == 7
    assert all("/9-system/data/agent/draft-" in path for path in written)
    assert [event.tool for event in events if isinstance(event, OtherCall)] == ["Read"] * 4
    bodies = [event.body for event in events if isinstance(event, ToolResult)]
    assert len(bodies) == 28 and sum(body is not None for body in bodies) == 16

    # Tokens: one message streamed as several events counts once, cache reads never.
    watchdog = Watchdog(Limits(max_tokens=10**9, run_tokens=10**9), 0.0)
    for event in events:
        if isinstance(event, Usage):
            watchdog.on_usage(event)
    assert watchdog.tokens == 95_600

    [final] = [event for event in events if isinstance(event, Final)]
    assert final.cost_usd == 0.6489932999999998
    report, problems = check_agent_report(final.text)
    assert problems == [] and report is not None
    assert len(report["escalations"]) == 28


def test_a_codex_stream_reads_as_neutral_events():
    # Built from the event types of `codex exec --json` (codex-cli 0.175,
    # codex-rs/exec/src/exec_events.rs), not yet recorded from a real run: two Drafts,
    # each rewritten once, a skill read and a read the sandbox refused.
    events = _events("codex", "codex-stream.jsonl")

    commands = [event.command for event in events if isinstance(event, CommandRun)]
    # Codex's shell wrapper is taken off: the run sees the command line itself.
    assert commands[:2] == ["sed -n 1,200p .agents/skills/application-voice/SKILL.md",
                            "cat 2-profiles/identity.md"]
    assert "jobpipe-write-draft --posting-id p-28db54bcad42 --input " \
           "9-system/data/agent/draft-p-28db54bcad42-2.json" in commands
    assert len(commands) == 8
    # A write is reported once, when it completed.
    written = [event.path for event in events if isinstance(event, FileWritten)]
    assert len(written) == 4 and len(set(written)) == 4
    assert all("/9-system/data/agent/draft-" in path for path in written)
    bodies = [event.body for event in events if isinstance(event, ToolResult)]
    assert len(bodies) == 8
    assert [body["next_step"] for body in bodies if body and "next_step" in body] == \
           ["fix_request"] * 2

    # One total, at the end, held against the whole agent's budgets: cached input is
    # not counted, reasoning is part of the output.
    [usage] = [event for event in events if isinstance(event, Usage)]
    assert usage.cumulative and usage.tokens == 412_863 - 371_200 + 9_418
    watchdog = Watchdog(Limits(max_tokens=20_000, run_tokens=12_000), 0.0)
    for event in events:
        if isinstance(event, (CommandRun, FileWritten)):
            watchdog.on_call(event, 0.0)
        elif isinstance(event, Usage):
            # 51,081 tokens: under 12k for the run + 20k for each of the 2 Postings.
            assert watchdog.on_usage(event) is None
    assert watchdog.tokens == 51_081

    # Every message is a Final: the run keeps the last one, the report.
    *_, final = [event for event in events if isinstance(event, Final)]
    assert final.cost_usd == 0.0
    report, problems = check_agent_report(final.text)
    assert problems == [] and report is not None


def test_codex_counts_the_whole_run_against_the_sum_of_its_budgets():
    watchdog = Watchdog(Limits(max_tokens=20_000, run_tokens=10_000), 0.0)
    watchdog.on_call(CommandRun("1", "jobpipe-draft-brief --posting-id p-1"), 0.0)

    assert watchdog.on_usage(Usage("", 30_000, cumulative=True)) is None
    breach = watchdog.on_usage(Usage("", 30_001, cumulative=True))

    assert breach is not None and breach.code == "E801" and breach.posting_id is None
    assert "30001 tokens (limit 30000" in breach.detail


def test_a_gemini_cli_stream_reads_as_neutral_events():
    # Built from the event types of `gemini --output-format stream-json` (gemini-cli
    # 0.73, its non-interactive loop), not yet recorded from a real run: two Drafts,
    # each rewritten once, a skill read and a read the policy refused.
    events = _events("gemini", "gemini-stream.jsonl")

    commands = [event.command for event in events if isinstance(event, CommandRun)]
    assert len(commands) == 6
    assert "jobpipe-write-draft --posting-id p-28db54bcad42 --input " \
           "9-system/data/agent/draft-p-28db54bcad42-2.json" in commands
    written = [event.path for event in events if isinstance(event, FileWritten)]
    assert len(written) == 4 and len(set(written)) == 4
    assert all(path.startswith("9-system/data/agent/draft-") for path in written)
    assert [(event.tool, event.args) for event in events if isinstance(event, OtherCall)] == [
        ("read_file", '{"file_path": ".agents/skills/application-voice/SKILL.md"}'),
        ("read_file", '{"file_path": "2-profiles/identity.md"}')]
    bodies = [event.body for event in events if isinstance(event, ToolResult)]
    assert len(bodies) == 12
    assert [body["next_step"] for body in bodies if body and "next_step" in body] == \
           ["fix_request"] * 2

    # One total, at the end, held against the whole agent's budgets; cached input is
    # not counted.
    [usage] = [event for event in events if isinstance(event, Usage)]
    assert usage.cumulative and usage.tokens == 431_912 - 371_200

    # The report is the agent's text after its last tool call, its deltas joined.
    [final] = [event for event in events if isinstance(event, Final)]
    assert final.cost_usd == 0.0
    report, problems = check_agent_report(final.text)
    assert problems == [] and report is not None
    assert len(report["escalations"]) == 1
