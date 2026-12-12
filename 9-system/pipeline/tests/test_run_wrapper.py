"""The run wrapper, run as a subprocess around a fake agent that replays a recorded
stream of tool calls. No real headless agent is ever started."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

WRAPPER = "jobpipe.run"
FAKE_AGENT = Path(__file__).resolve().parent / "support_tools" / "fake_agent.py"
AGENT_RECORDINGS = Path(__file__).resolve().parent / "recordings" / "agent"
RUN_ID = "2026-11-29T07:00:00"


class FakeAgent:
    """Points the wrapper at the fake agent and reads back what the fake did."""

    def __init__(self, vault) -> None:
        prompts = vault.root / "9-system/prompts"
        prompts.mkdir(parents=True, exist_ok=True)
        (prompts / "alerts_run.md").write_text("# Alert emails\n\nRead them.\n", encoding="utf-8")
        (prompts / "drafts_run.md").write_text("# Drafts\n\nWrite them.\n", encoding="utf-8")
        # One Application waits for a Draft: the Draft agent starts.
        vault.write_note("6-job-applications/p-1.md", {
            "posting_id": "p-1", "status": "drafting", "profile": "menuisier"})
        self.log = vault.scratch / "agent-log.jsonl"
        # The wrapper runs the fetches before the agent: an empty inbox for the alerts.
        self.recordings = vault.scratch / "recordings"
        (self.recordings / "gmail").mkdir(parents=True)
        (self.recordings / "gmail" / "inbox.json").write_text(
            json.dumps({"status": 200, "body": []}), encoding="utf-8")

    def env(self, recording: str, **extra: str) -> dict[str, str]:
        script = AGENT_RECORDINGS / f"{recording}.json"
        return {
            "JOBPIPE_AGENT_CMD": json.dumps([sys.executable, str(FAKE_AGENT), str(script)]),
            "JOBPIPE_RUN_ID": RUN_ID,
            "FAKE_AGENT_LOG": str(self.log),
            "JOBPIPE_RECORDINGS_DIR": str(self.recordings),
            **extra,
        }

    def events(self, kind: str | None = None) -> list[dict]:
        if not self.log.exists():
            return []
        events = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return [event for event in events if kind is None or event["event"] == kind]

    def finished(self) -> bool:
        return bool(self.events("end"))


@pytest.fixture
def agent(vault) -> FakeAgent:
    return FakeAgent(vault)


def test_agent_over_the_tool_call_budget_is_stopped_with_e801(vault, agent):
    run = vault.run(WRAPPER, env=agent.env("over-call-budget"))

    assert run.exit_code == 5, run.stderr
    body = run.body
    assert body["code"] == "E801"
    assert body["stage"] == "agent"
    assert body["next_step"] == "escalate"
    assert body["posting_id"] == "p-1"
    assert "25" in body["detail"]
    assert len(agent.events("step")) <= 25
    assert not agent.finished()


def test_agent_over_the_token_budget_is_stopped_with_e801(vault, agent):
    # 25k new tokens per call (cache reads are not counted): the 3rd call crosses 60k.
    run = vault.run(WRAPPER, "--max-tokens", "60000", env=agent.env("over-token-budget"))

    assert run.exit_code == 5, run.stderr
    assert run.body["code"] == "E801"
    assert run.body["posting_id"] == "p-2"
    assert "60000" in run.body["detail"]
    assert len(agent.events("step")) == 2
    assert not agent.finished()


def test_the_draft_agents_own_budget_before_its_first_posting_is_run_tokens(vault, agent):
    # 22k new tokens per call, before any Posting.
    run = vault.run(WRAPPER, "--retries", "0", env=agent.env("run-scope-tokens"))

    assert run.exit_code == 5, run.stderr
    assert run.body["code"] == "E801"
    assert run.body["posting_id"] is None
    assert "the run: 44000 tokens (limit 35000)" in run.body["detail"]


def test_the_agents_stream_is_saved_with_its_token_usage(vault, agent):
    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 0, run.stdout + run.stderr
    [saved] = (vault.root / "9-system/logs" / "streams").glob("*-attempt-1.drafts.jsonl")
    events = [json.loads(line) for line in saved.read_text(encoding="utf-8").splitlines()]
    assert [event["type"] for event in events][0] == "system"
    assert sum(1 for event in events if "usage" in event.get("message", {})) == 2
    assert events[-1]["type"] == "result"


def test_what_the_tools_report_spending_counts_against_the_cost_cap(vault, agent):
    # Each score_postings call reports €0.60 of Jev calls: the 2nd crosses the €1 cap.
    run = vault.run(WRAPPER, "--max-cost-eur", "1", env=agent.env("over-cost-budget"))

    assert run.exit_code == 5, run.stderr
    assert run.body["code"] == "E801"
    assert "1.2" in run.body["detail"] and "cost" in run.body["detail"]
    assert run.body["cost_eur"] == pytest.approx(1.2)
    assert len(agent.events("step")) == 2
    assert not agent.finished()


def test_agent_repeating_the_same_call_3_times_is_stopped_with_e802(vault, agent):
    run = vault.run(WRAPPER, env=agent.env("loop"))

    assert run.exit_code == 5, run.stderr
    assert run.body["code"] == "E802"
    assert run.body["next_step"] == "escalate"
    assert "triage_sweep" in run.body["detail"]
    assert len(agent.events("step")) == 2
    assert not agent.finished()
    assert [line["code"] for line in vault.trace_lines() if line["tool"] == "run"] == ["E802", "E802"]


def test_agent_over_the_time_per_posting_is_stopped_with_e803(vault, agent):
    started = time.monotonic()
    run = vault.run(
        WRAPPER, "--posting-seconds", "0.5", "--retries", "0", env=agent.env("slow-posting"),
    )

    assert run.exit_code == 3, run.stderr
    assert run.body["code"] == "E803"
    assert run.body["next_step"] == "wait"
    assert run.body["retry_after"] > 0
    assert run.body["posting_id"] == "p-3"
    assert time.monotonic() - started < 10
    assert not agent.finished()


@pytest.mark.parametrize("recording", ["ignores-give-up", "ignores-escalate"])
def test_agent_retrying_after_give_up_or_escalate_is_flagged_e804(vault, agent, recording):
    run = vault.run(WRAPPER, env=agent.env(recording))

    assert run.exit_code == 5, run.stderr
    body = run.body
    assert body["code"] == "E804"
    assert body["posting_id"] == "p-5"
    assert "enrich_company" in body["detail"]
    assert body["data"]["flags"][0]["code"] == "E804"
    assert agent.finished()  # flagged, not stopped
    assert any(line["code"] == "E804" and line["stage"] == "agent"
               for line in vault.trace_lines())


@pytest.mark.parametrize("recording", ["invalid-summary", "no-summary"])
def test_an_invalid_final_report_is_flagged_e805(vault, agent, recording):
    run = vault.run(WRAPPER, env=agent.env(recording))

    assert run.exit_code == 2, run.stderr
    body = run.body
    assert body["code"] == "E805"
    assert body["next_step"] == "fix_request"
    assert "escalations" in body["hint"]


def test_the_wrapper_writes_the_run_summary_and_the_run_succeeds(vault, agent):
    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 0, run.stdout + run.stderr
    body = run.body
    assert body["ok"] is True
    # The agent's two calls, and the wrapper's fixed commands (its fetches not counted).
    assert body["data"]["summary"]["counts"] == {
        "sourcing": 1, "normalise": 1, "send": 2, "track": 1, "score": 2, "dedup": 1}
    # What the run cost: the agent's own spend (0.05 USD) plus its tools' (0.001 EUR).
    assert body["cost_eur"] == pytest.approx(0.05 * 0.86 + 0.001)
    [saved] = (vault.root / "9-system/logs" / "runs").glob("*.json")
    record = json.loads(saved.read_text(encoding="utf-8"))
    assert record["run_id"] == RUN_ID
    # A live run with no address in the identity note: the digest escalates (exit 5).
    assert record["summary"]["exit_codes"] == {"0": 7, "5": 1}
    assert [item["code"] for item in record["summary"]["escalations"]] == ["E003"]
    assert record["summary"]["notes"] == "Quiet day."
    assert record["summary"]["cost_eur"] == pytest.approx(body["cost_eur"])
    assert record["measured"]["tool_calls"] == 2
    # The agent reports its cost in USD; the run reports euros, as the contract says.
    assert "cost_usd" not in record["measured"]
    assert 0 < record["measured"]["cost_eur"] < 0.05
    [line] = [line for line in vault.trace_lines() if line["tool"] == "run"]
    assert line["tool"] == "run" and line["stage"] == "agent" and line["exit"] == 0


def wait_for(condition, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def test_the_kill_switch_stops_a_running_agent_at_once(vault, agent):
    wrapper = vault.start(WRAPPER, env=agent.env("hangs"))
    try:
        wait_for(lambda: agent.events("start"))
        time.sleep(0.3)  # the agent is now inside its 30s tool call

        killed_at = time.monotonic()
        assert vault.run(WRAPPER, "--kill").exit_code == 0
        stdout, stderr = wrapper.communicate(timeout=10)
        stopped_in = time.monotonic() - killed_at
    finally:
        wrapper.kill()

    assert stopped_in < 3
    assert wrapper.returncode == 3, stderr
    assert json.loads(stdout)["code"] == "E606"
    assert not agent.events("step")

    refused = vault.run(WRAPPER, env=agent.env("valid-summary"))
    assert refused.exit_code == 3
    assert refused.body["code"] == "E606"
    assert refused.body["retry_after"] > 0
    assert len(agent.events("start")) == 1  # no new agent was started

    assert vault.run(WRAPPER, "--release").exit_code == 0
    assert vault.run(WRAPPER, env=agent.env("valid-summary")).exit_code == 0


def test_dry_run_is_passed_to_the_agent_and_no_send_pack_is_built(vault, agent):
    run = vault.run(WRAPPER, "--dry-run", env=agent.env("valid-summary"))

    assert run.exit_code == 0, run.stderr
    assert run.body["data"]["dry_run"] is True
    [start] = agent.events("start")
    assert start["env"]["JOBPIPE_DRY_RUN"] == "1"
    assert start["prompt"].startswith("DRY RUN")
    assert "Write them." in start["prompt"]
    [saved] = (vault.root / "9-system/logs" / "runs").glob("*.json")
    assert json.loads(saved.read_text(encoding="utf-8"))["dry_run"] is True
    assert not (vault.root / "4-outbox").exists()


def test_the_run_settings_note_switches_dry_run_on(vault, agent):
    vault.set_frontmatter("3-settings/run.md", {"dry_run": True})

    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 0, run.stderr
    assert run.body["data"]["dry_run"] is True
    [start] = agent.events("start")
    assert start["env"]["JOBPIPE_DRY_RUN"] == "1"
    assert start["prompt"].startswith("DRY RUN")


def test_a_missing_run_settings_note_starts_no_run(vault, agent):
    (vault.root / "3-settings" / "run.md").unlink()

    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 5
    assert run.body["code"] == "E003"
    assert "3-settings/run.md" in run.body["detail"]
    assert not agent.events()


def test_a_live_run_does_not_tell_the_agent_it_is_dry(vault, agent):
    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 0, run.stderr
    assert run.body["data"]["dry_run"] is False
    [start] = agent.events("start")
    assert start["env"]["JOBPIPE_DRY_RUN"] is None
    assert not start["prompt"].startswith("DRY RUN")


@pytest.fixture
def codex(vault, agent):
    """`agent: codex`, and the fake agent speaking Codex's stream."""
    vault.set_frontmatter("3-settings/run.md", {"agent": "codex"})
    return lambda recording, *args: vault.run(
        WRAPPER, *args, env=agent.env(recording, FAKE_AGENT_FORMAT="codex"))


def test_codex_over_the_token_budget_is_stopped_with_e801(codex, agent):
    # 125k new tokens, reported once at the end: over the run's own 35k and 60k for
    # the one Posting it worked on.
    run = codex("over-token-budget", "--max-tokens", "60000")

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E801"
    assert "125000 tokens (limit 95000" in run.body["detail"]


def test_codex_repeating_the_same_command_3_times_is_stopped_with_e802(codex, agent):
    run = codex("loop")

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E802"
    assert "triage_sweep" in run.body["detail"]
    assert len(agent.events("step")) == 2
    assert not agent.finished()


def test_the_agent_finds_the_pipeline_commands_on_its_path(vault, agent):
    run = vault.run(WRAPPER, env={**agent.env("valid-summary"), "PATH": "/usr/bin"})

    assert run.exit_code == 0, run.stderr
    [start] = agent.events("start")
    first, *rest = start["env"]["PATH"].split(os.pathsep)
    assert Path(first) == Path(sys.executable).parent
    assert "/usr/bin" in rest


@pytest.mark.skipif(sys.platform == "win32", reason="the fake claude is a shell script")
def test_the_default_agent_is_allowed_only_the_pipeline_commands_and_its_scratch_folder(vault, agent):
    # A fake `claude` on PATH: headless Claude Code ignores a vault's own allow
    # rules until someone trusts the folder, so the wrapper passes them itself.
    script = AGENT_RECORDINGS / "valid-summary.json"
    bin_dir = vault.scratch / "bin"
    bin_dir.mkdir()
    claude = bin_dir / "claude"
    claude.write_text(f"#!/bin/sh\nexec {sys.executable} {FAKE_AGENT} {script} \"$@\"\n",
                      encoding="utf-8")
    claude.chmod(0o755)
    env = {**agent.env("valid-summary"), "PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin"}
    del env["JOBPIPE_AGENT_CMD"]

    run = vault.run(WRAPPER, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    [start] = agent.events("start")
    argv = start["argv"]
    assert argv[:2] == ["-p", "--model"]
    assert argv[argv.index("--model") + 1] == "sonnet"
    allowed = argv[argv.index("--allowedTools") + 1].split(",")
    # The Draft agent: its two commands, and nothing of the wrapper's or the alert agent's.
    assert sorted(allowed) == ["Bash(jobpipe-draft-brief:*)", "Bash(jobpipe-write-draft:*)",
                               "Edit(./9-system/data/agent/**)"]
    # JSON hand-offs go through files: Claude Code's Bash guard refuses inline JSON.
    assert "Edit(./9-system/data/agent/**)" in allowed
    assert all(rule.startswith("Bash(jobpipe-") for rule in allowed
               if rule != "Edit(./9-system/data/agent/**)")
    assert not any("jobpipe-run" in rule or "schedule" in rule for rule in allowed)


def test_each_attempt_starts_with_an_empty_agent_folder(vault, agent):
    # Claude Code's Write tool will not overwrite a file it has not read, so a
    # hand-off file left by yesterday's run would block today's.
    stale = vault.root / "9-system/data" / "agent" / "draft-p-1-1.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}", encoding="utf-8")

    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 0, run.stderr
    assert (vault.root / "9-system/data" / "agent").is_dir()
    assert not stale.exists()


def test_temporary_failures_are_retried_by_the_wrapper_in_a_new_attempt(vault, agent):
    run = vault.run(WRAPPER, "--retry-waits", "0.2,0.4,0.8",
                    env=agent.env("transient-then-ok"))

    assert run.exit_code == 0, run.stdout + run.stderr
    first, second = agent.events("start")
    assert first["env"]["JOBPIPE_ATTEMPT"] == "1"
    assert second["env"]["JOBPIPE_ATTEMPT"] == "2"
    assert second["env"]["JOBPIPE_MAX_ATTEMPTS"] == "4"
    assert "Retry: attempt 2 of 4" in second["prompt"]
    assert "--posting-id p-4" in second["prompt"]
    assert [a["waited_seconds"] for a in run.body["data"]["attempts"]] == [0.0, 0.2]


def test_retries_stop_after_3_with_increasing_waits(vault, agent):
    run = vault.run(WRAPPER, "--retry-waits", "0.1,0.2,0.3",
                    env=agent.env("always-transient"))

    assert run.exit_code == 5, run.stderr
    assert run.body["code"] == "E806"  # not E801: no step or token budget was used up
    assert run.body["next_step"] == "escalate"
    assert run.body["stage"] == "agent"
    assert "3 retries" in run.body["detail"]
    assert len(agent.events("start")) == 4
    assert [a["waited_seconds"] for a in run.body["data"]["attempts"]] == [0.0, 0.1, 0.2, 0.3]
    # The body reports the whole run, not the wrapper's own first attempt.
    assert (run.body["attempt"], run.body["max_attempts"]) == (4, 4)
    assert run.body["cost_eur"] == pytest.approx(4 * 0.01 * 0.86)


def test_the_run_reports_its_progress_on_stderr_and_keeps_stdout_for_the_body(vault, agent):
    run = vault.run(WRAPPER, "--retry-waits", "0.1,0.2,0.3",
                    env=agent.env("always-transient"))

    assert "attempt 1/4 started" in run.stderr
    assert "→ python -m jobpipe.tools.fetch_alerts" in run.stderr
    assert "← python: E101 next_step wait" in run.stderr
    assert "waiting 0.1s before attempt 2/4" in run.stderr
    assert "drafts agent finished: 1 tool calls" in run.stderr
    assert "attempt 4 finished: the drafts agent" in run.stderr
    assert run.body["code"] == "E806"  # stdout is still one JSON body


def test_a_run_with_no_judgement_left_still_runs_every_fixed_command_and_saves_its_summary(
        vault, agent):
    from jobpipe.run import FIXED_COMMANDS
    from jobpipe.run_summary import check_summary

    vault.write_identity()
    (vault.root / "6-job-applications" / "p-1.md").unlink()  # nothing waits for a Draft

    run = vault.run(WRAPPER, "--dry-run", env=agent.env("no-judgement"))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert not agent.events("start")  # no email to read, no Draft to write: no agent
    assert "no Application in drafting: no Draft agent" in run.stderr
    [attempt] = run.body["data"]["attempts"]
    assert attempt["by"] == "wrapper"
    fixed = [(rerun["command"], rerun["exit_code"]) for rerun in attempt["reruns"]
             if not rerun["command"].startswith("jobpipe-fetch-")]
    assert fixed == [(command, 0) for command in FIXED_COMMANDS]  # in the run's order
    assert list((vault.root / "9-system" / "digests").glob("*.md"))
    [saved] = (vault.root / "9-system/logs" / "runs").glob("*.json")
    record = json.loads(saved.read_text(encoding="utf-8"))
    summary, problems = check_summary(json.dumps(record["summary"]))
    assert summary is not None, problems
    assert summary["counts"] == {"send": 2, "track": 1, "score": 2, "dedup": 1}
    assert summary["exit_codes"] == {"0": 6}
    assert summary["escalations"] == []


def test_a_fixed_command_that_says_wait_is_rerun_by_the_wrapper_without_an_agent(vault, agent):
    vault.write_identity()
    vault.write_env({"GMAIL_ADDRESS": "pipeline@example.com", "GMAIL_APP_PASSWORD": "x"})
    # Gmail cannot be reached: the digest says `wait` (E101), every time.
    (agent.recordings / "gmail" / "send.json").write_text(
        json.dumps({"status": 503, "body": {}}), encoding="utf-8")

    run = vault.run(WRAPPER, "--retries", "1", "--retry-waits", "0.1",
                    env=agent.env("no-judgement"))

    assert run.body["code"] == "E806", run.stdout + run.stderr
    assert len(agent.events("start")) == 1
    first, second = run.body["data"]["attempts"]
    assert first["reruns"][-1] == {"command": "jobpipe-send-digest", "exit_code": 3,
                                   "code": "E101", "next_step": "wait"}
    assert second["by"] == "wrapper"
    assert second["reruns"] == [first["reruns"][-1]]
    assert "jobpipe-send-digest (rerun by the wrapper)" in run.stderr


def test_an_e402_from_score_postings_is_in_the_run_summarys_escalations():
    from jobpipe.run import DRAFTS, Attempt, Rerun, Session, run_summary

    unsure = {"code": "E402", "posting_id": "p-7", "next_step": "escalate",
              "gates": ["too_senior"], "detail": "unsure Gate"}
    score = Rerun({"command": "jobpipe-score-postings"}, 0,
                  {"ok": True, "data": {"problems": [unsure]}, "cost_eur": 0.02})
    attempt = Attempt(1, reruns=[score],
                      sessions=[Session(DRAFTS, summary={"escalations": [{"code": "E507"}]})])

    summary = run_summary([attempt])

    assert [(item["code"], item.get("posting_id")) for item in summary["escalations"]] == [
        ("E402", "p-7"), ("E507", None)]
    assert summary["counts"] == {"score": 1}
    assert summary["cost_eur"] == pytest.approx(0.02)


def test_a_missing_run_prompt_needs_the_candidate(vault, agent):
    (vault.root / "9-system/prompts" / "drafts_run.md").unlink()

    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 5
    assert run.body["code"] == "E003"
    assert not agent.events()


FT_RECORDED = Path(__file__).resolve().parent / "recordings" / "france_travail"


def _france_travail(vault, search_status: int = 200) -> dict[str, str]:
    """Switch France Travail on, answered by its recordings (the first search page
    with `search_status`); returns the env that points the fetcher at them."""
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"france_travail": {"enabled": True}}})
    folder = vault.scratch / "recordings" / "france_travail"
    folder.mkdir(parents=True)
    for recorded in FT_RECORDED.glob("*.json"):
        folder.joinpath(recorded.name).write_bytes(recorded.read_bytes())
    if search_status != 200:
        folder.joinpath("search-m18-31555-30-0.json").write_text(
            json.dumps({"status": search_status, "body": "<html>Service indisponible</html>"}),
            encoding="utf-8")
    return {"JOBPIPE_RECORDINGS_DIR": str(folder.parent), "JOBPIPE_HOST_DELAY": "0"}


def test_a_waiting_fetch_is_rerun_by_the_wrapper_without_starting_the_agent_again(vault, agent):
    # France Travail is off in the sample vault: the rerun succeeds and brings nothing.
    run = vault.run(WRAPPER, "--retry-waits", "0.1,0.2,0.3",
                    env=agent.env("fetch-transient-then-follow-up"))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert len(agent.events("start")) == 1
    first, second = run.body["data"]["attempts"]
    assert (first["by"], second["by"]) == ("agent", "wrapper")
    assert second["reruns"] == [{"command": "jobpipe-fetch-france-travail", "exit_code": 0,
                                 "code": None, "next_step": "continue"}]
    assert run.body["cost_eur"] == pytest.approx(0.01 * 0.86)  # one agent, not two
    assert "jobpipe-fetch-france-travail (rerun by the wrapper)" in run.stderr
    assert "attempt 2 finished by the wrapper alone" in run.stderr


def test_the_draft_agent_is_given_the_applications_and_no_fetch_body(vault, agent):
    env = _france_travail(vault)

    run = vault.run(WRAPPER, env={**agent.env("valid-summary"), **env})

    assert run.exit_code == 0, run.stdout + run.stderr
    assert vault.postings()  # written before the agent started, by the wrapper
    [start] = agent.events("start")
    assert start["agent"] == "drafts"
    prompt = start["prompt"]
    assert prompt.startswith("# Drafts")
    assert prompt.endswith("## The Applications waiting for a Draft\n\n- p-1\n")
    assert "jobpipe-fetch" not in prompt and '"created"' not in prompt
    # No alert email came: no alert agent.
    assert "no alert email to read: no alert agent" in run.stderr
    [first] = run.body["data"]["attempts"]
    assert [rerun["command"] for rerun in first["reruns"]][3:11] == [
        "jobpipe-fetch-alerts", "jobpipe-fetch-france-travail", "jobpipe-fetch-hellowork",
        "jobpipe-fetch-meteojob", "jobpipe-fetch-free-work", "jobpipe-fetch-wttj",
        "jobpipe-fetch-apec", "jobpipe-fetch-full-text"]
    assert run.stderr.index("→ jobpipe-score-postings") < run.stderr.index(
        "drafts agent started") < run.stderr.index("→ jobpipe-send-digest")


def test_unparsed_alert_emails_start_the_alert_agent_before_scoring_and_drafts(vault, agent):
    run = vault.run(WRAPPER, env={**agent.env("alerts-then-drafts"),
                                  **vault.inbox("unknown")})

    assert run.exit_code == 0, run.stdout + run.stderr
    alerts, drafts = agent.events("start")
    assert (alerts["agent"], drafts["agent"]) == ("alerts", "drafts")
    assert "## The alert emails to read" in alerts["prompt"]
    assert "Applications waiting" not in alerts["prompt"]
    assert "alert emails to read" not in drafts["prompt"]
    # It added Sightings: full text again, then merge and score, then the Draft agent.
    order = [run.stderr.rindex(line) for line in (
        "alerts agent started", "→ jobpipe-fetch-full-text (run by the wrapper)",
        "→ jobpipe-merge-duplicates", "→ jobpipe-score-postings", "drafts agent started",
        "→ jobpipe-send-digest")]
    assert order == sorted(order)
    assert run.stderr.count("→ jobpipe-fetch-full-text") == 2
    assert run.body["data"]["summary"]["counts"]["normalise"] == 1  # the agent's add-sightings


def test_the_alert_agent_is_shown_at_most_5_emails():
    from jobpipe.run import _emails_note

    emails = [{"message_id": f"m-{n}", "text": f"email {n}"} for n in range(7)]

    note = _emails_note(emails)

    assert '"m-4"' in note and '"m-5"' not in note
    assert "the other 2 stay pending" in note


def test_a_fetch_rerun_that_brings_postings_is_merged_and_scored_before_drafts(
        vault, agent):
    env = _france_travail(vault, search_status=500)
    search = vault.scratch / "recordings" / "france_travail" / "search-m18-31555-30-0.json"

    wrapper = vault.start(WRAPPER, "--retry-waits", "2,2,2",
                          env={**agent.env("sweep-then-score"), **env})
    try:
        wait_for(agent.finished)  # the first agent is done; the wrapper waits 2s
        search.write_bytes((FT_RECORDED / search.name).read_bytes())  # the site is back
        stdout, stderr = wrapper.communicate(timeout=30)
    finally:
        wrapper.kill()

    assert wrapper.returncode == 0, stdout + stderr
    first, second = agent.events("start")
    # The new Postings were merged and scored: the Draft agent is started again.
    assert second["agent"] == "drafts"
    assert "## The Applications waiting for a Draft" in second["prompt"]
    assert "Retry:" not in second["prompt"]  # it left nothing to retry
    assert vault.postings()  # the wrapper's rerun wrote them
    attempts = json.loads(stdout)["data"]["attempts"]
    # What the rerun brought is merged and scored by the wrapper, before the agent.
    assert [(rerun["command"], rerun["exit_code"]) for rerun in attempts[1]["reruns"]] == [
        ("jobpipe-fetch-france-travail", 0), ("jobpipe-merge-duplicates", 0),
        ("jobpipe-score-postings", 0)]


def test_a_fetch_that_keeps_failing_is_retried_by_the_wrapper_alone_up_to_the_limit(vault, agent):
    env = _france_travail(vault, search_status=500)

    run = vault.run(WRAPPER, "--retry-waits", "0.1,0.1,0.1",
                    env={**agent.env("fetch-transient-then-follow-up"), **env})

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E806"
    assert len(agent.events("start")) == 1
    attempts = run.body["data"]["attempts"]
    assert [a["by"] for a in attempts] == ["agent", "wrapper", "wrapper", "wrapper"]
    assert all(a["reruns"][0]["code"] == "E101" for a in attempts[1:])
    assert run.body["cost_eur"] == pytest.approx(0.01 * 0.86)


def test_a_fetch_inside_a_longer_command_line_is_left_to_the_agent(vault, agent):
    from jobpipe.run import _wrapper_reruns

    def bash(command: str) -> dict:
        return {"command": command}

    assert _wrapper_reruns(bash("jobpipe-fetch-full-text --posting-id p-1"))
    assert not _wrapper_reruns(bash("cd vault && jobpipe-fetch-alerts"))
    assert not _wrapper_reruns(bash("jobpipe-fetch-alerts; rm -rf data"))
    assert _wrapper_reruns(bash("jobpipe-score-postings"))  # a fixed command
    assert not _wrapper_reruns(bash("jobpipe-write-draft --posting-id p-1 --input d.json"))
    assert not _wrapper_reruns({"call": "the same Read call"})


FAKE_FETCH = """#!{python}
import json, os, sys, time
name = os.path.basename(sys.argv[0])
config = json.load(open(os.environ["FAKE_FETCH_CONFIG"], encoding="utf-8"))

def log(event):
    with open(config["log"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps({{"event": event, "name": name, "at": time.time(),
                                  "pid": os.getpid()}}) + "\\n")

log("start")
sys.stderr.write("working\\n")
sys.stderr.flush()
time.sleep(config["sleep"].get(name, 0))
log("end")
print(json.dumps({{"ok": True, "data": {{"fetched": name}}}}))
"""


class FakeFetches:
    """Every fetch the wrapper runs, as a fake command on PATH that logs when it
    starts and ends, sleeps as long as the test says, and prints an ok body."""

    def __init__(self, vault, sleep: dict[str, float]) -> None:
        from jobpipe.run import FETCH_COMMANDS

        self.vault = vault
        self.log = vault.scratch / "fetch-log.jsonl"
        bin_dir = vault.scratch / "fetch-bin"
        bin_dir.mkdir()
        for command in FETCH_COMMANDS:
            script = bin_dir / command
            script.write_text(FAKE_FETCH.format(python=sys.executable), encoding="utf-8")
            script.chmod(0o755)
        config = vault.scratch / "fetch-config.json"
        config.write_text(json.dumps({"log": str(self.log), "sleep": sleep}), encoding="utf-8")
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin",
                    "FAKE_FETCH_CONFIG": str(config)}

    def run(self, max_parallel: int | None = None):
        from jobpipe.run import _run_fetches

        return _run_fetches(self.vault.root, self.env, max_parallel)

    def events(self, kind: str) -> list[dict]:
        if not self.log.exists():
            return []
        return [event for event in map(json.loads, self.log.read_text().splitlines())
                if event["event"] == kind]

    def at(self, kind: str, name: str) -> float:
        [event] = [event for event in self.events(kind) if event["name"] == name]
        return float(event["at"])

    def most_at_once(self) -> int:
        moves = sorted([(event["at"], 1) for event in self.events("start")]
                       + [(event["at"], -1) for event in self.events("end")])
        running = most = 0
        for _, move in moves:
            running += move
            most = max(most, running)
        return most


SOURCE_FETCHES = ("jobpipe-fetch-alerts", "jobpipe-fetch-france-travail",
                  "jobpipe-fetch-hellowork", "jobpipe-fetch-meteojob",
                  "jobpipe-fetch-free-work", "jobpipe-fetch-wttj", "jobpipe-fetch-apec")
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="the fake fetches are scripts")


@posix_only
def test_the_source_fetches_run_at_the_same_time_and_full_text_after_them(vault, capsys):
    from jobpipe.run import FETCH_COMMANDS

    # The first fetch takes longest: they finish in the reverse of their order.
    sleep = {name: 0.2 + 0.1 * (len(SOURCE_FETCHES) - at)
             for at, name in enumerate(SOURCE_FETCHES)}
    fetches = FakeFetches(vault, sleep)

    started = time.monotonic()
    results = fetches.run()
    took = time.monotonic() - started

    assert took < sum(sleep.values())
    last_source_start = max(fetches.at("start", name) for name in SOURCE_FETCHES)
    first_source_end = min(fetches.at("end", name) for name in SOURCE_FETCHES)
    assert last_source_start < first_source_end  # all running at once
    assert fetches.at("start", "jobpipe-fetch-full-text") >= max(
        fetches.at("end", name) for name in SOURCE_FETCHES)
    # The results keep FETCH_COMMANDS' order.
    assert results is not None
    assert [result.command for result in results] == list(FETCH_COMMANDS)
    assert [result.body["data"]["fetched"] for result in results] == list(FETCH_COMMANDS)
    # Interleaved progress stays readable: each line names its fetch.
    stderr = capsys.readouterr().err
    assert "7 fetches at once" in stderr
    for command in FETCH_COMMANDS:
        assert f"→ {command} (run by the wrapper)" in stderr
        assert f"← {command}: ok" in stderr
        assert f"  {command}: working" in stderr


@posix_only
def test_max_parallel_fetches_caps_how_many_run_at_once(vault, capsys):
    fetches = FakeFetches(vault, {name: 0.3 for name in SOURCE_FETCHES})

    results = fetches.run(max_parallel=2)

    assert results is not None and len(results) == 8
    assert fetches.most_at_once() == 2
    assert "7 fetches, 2 at once" in capsys.readouterr().err


@posix_only
def test_the_kill_switch_stops_every_running_fetch(vault):
    from jobpipe import runmode

    fetches = FakeFetches(vault, {name: 30 for name in SOURCE_FETCHES})
    switch = runmode.kill_switch_path(vault.root)

    def kill_when_all_started() -> None:
        wait_for(lambda: len(fetches.events("start")) == len(SOURCE_FETCHES))
        switch.parent.mkdir(parents=True, exist_ok=True)
        switch.write_text("now\n", encoding="utf-8")

    import threading
    killer = threading.Thread(target=kill_when_all_started)
    killer.start()
    started = time.monotonic()
    results = fetches.run()
    killer.join()

    assert results is None
    assert time.monotonic() - started < 10
    for event in fetches.events("start"):
        with pytest.raises(ProcessLookupError):
            os.kill(event["pid"], 0)
    assert not fetches.events("end")
    assert "jobpipe-fetch-full-text" not in {event["name"] for event in fetches.events("start")}


@posix_only
def test_each_parallel_fetch_keeps_its_own_timeout(vault, monkeypatch):
    from jobpipe import run as wrapper

    monkeypatch.setattr(wrapper, "RERUN_TIMEOUT_S", 0.5)
    fetches = FakeFetches(vault, {**{name: 30 for name in SOURCE_FETCHES},
                                  "jobpipe-fetch-alerts": 0})

    started = time.monotonic()
    results = fetches.run()

    assert time.monotonic() - started < 5  # not 7 timeouts one after another
    assert results is not None
    assert results[0].body["ok"] is True
    assert all(result.body["code"] == "E001" and "no JSON body" in result.body["detail"]
               for result in results[1:7])
    assert results[7].body["ok"] is True  # full text still ran


def test_max_parallel_fetches_must_be_a_positive_number(vault, agent):
    vault.set_frontmatter("3-settings/run.md", {"max_parallel_fetches": 0})

    run = vault.run(WRAPPER, env=agent.env("valid-summary"))

    assert run.exit_code == 5
    assert run.body["code"] == "E003"
    assert "max_parallel_fetches" in run.body["detail"]
    assert not agent.events()


SUPPORT_TOOLS = Path(__file__).resolve().parent / "support_tools"


def test_a_harness_that_cannot_enforce_privacy_starts_only_when_the_candidate_accepts_it(
        vault, agent):
    vault.set_frontmatter("3-settings/run.md", {"agent": "unguarded"})

    refused = vault.run("with_unguarded_harness", WRAPPER, env=agent.env("valid-summary"),
                        pythonpath=SUPPORT_TOOLS)

    assert refused.exit_code == 5, refused.stdout + refused.stderr
    assert refused.body["code"] == "E004"
    assert "agent_privacy: unenforced" in refused.body["hint"]
    assert agent.events("start") == []

    vault.set_frontmatter("3-settings/run.md", {"agent_privacy": "unenforced"})
    accepted = vault.run("with_unguarded_harness", WRAPPER, env=agent.env("valid-summary"),
                         pythonpath=SUPPORT_TOOLS)

    assert accepted.exit_code == 0, accepted.stdout + accepted.stderr
    assert len(agent.events("start")) == 1


@pytest.fixture
def gemini(vault, agent):
    """`agent: gemini`, and the fake agent speaking Gemini CLI's stream."""
    vault.set_frontmatter("3-settings/run.md", {"agent": "gemini"})
    return lambda recording, *args: vault.run(
        WRAPPER, *args, env=agent.env(recording, FAKE_AGENT_FORMAT="gemini"))


def test_gemini_over_the_token_budget_is_stopped_with_e801(gemini, agent):
    # Like Codex: 125k new tokens, reported once at the end, over the run's own 35k and
    # 60k for the one Posting it worked on.
    run = gemini("over-token-budget", "--max-tokens", "60000")

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E801"
    assert "125000 tokens (limit 95000" in run.body["detail"]


def test_gemini_repeating_the_same_command_3_times_is_stopped_with_e802(gemini, agent):
    run = gemini("loop")

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E802"
    assert "triage_sweep" in run.body["detail"]
    assert len(agent.events("step")) == 2
    assert not agent.finished()
