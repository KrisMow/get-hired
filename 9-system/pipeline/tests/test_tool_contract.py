"""The error contract, exercised through the sample tool run as a subprocess."""

from __future__ import annotations

import json
from pathlib import Path

TOOL = "jobpipe.tools.sample_fetch"

TRACE_FIELDS = {
    "ts", "run_id", "method", "posting_id", "stage", "tool",
    "exit", "code", "attempt", "duration_ms", "cost_eur",
}


def test_success_exits_0_with_checked_body_and_one_trace_line(vault):
    run = vault.run(
        TOOL, "--posting-id", "p-8841", "--request", "full-posting",
        env={"JOBPIPE_RUN_ID": "2026-11-29T07:00"},
    )

    assert run.exit_code == 0, run.stderr
    body = run.body
    assert body["ok"] is True
    assert body["data"]["posting_id"] == "p-8841"
    assert body["data"]["text"].startswith("Automation engineer, Toulouse.")
    assert body["checks"]

    [line] = vault.trace_lines()
    assert TRACE_FIELDS <= line.keys()
    assert line["run_id"] == "2026-11-29T07:00"
    assert line["method"] == "agentic"
    assert line["posting_id"] == "p-8841"
    assert line["stage"] == "sourcing"
    assert line["tool"] == "sample_fetch"
    assert line["exit"] == 0
    assert line["code"] is None


ERROR_FIELDS = {
    "type", "title", "status", "detail", "instance",
    "code", "stage", "next_step", "hint", "retry_after",
    "attempt", "max_attempts", "run_id", "posting_id", "cost_eur",
}


def test_truncated_text_is_a_fix_request_with_exit_2(vault):
    run = vault.run(
        TOOL, "--posting-id", "p-8841", "--request", "short-posting",
        env={"JOBPIPE_RUN_ID": "2026-11-29T07:00",
             "JOBPIPE_ATTEMPT": "2", "JOBPIPE_MAX_ATTEMPTS": "3"},
    )

    assert run.exit_code == 2
    body = run.body
    assert ERROR_FIELDS <= body.keys()
    assert body["code"] == "E403"
    assert body["type"].endswith("/E403")
    assert body["status"] == 422
    assert body["stage"] == "sourcing"
    assert body["next_step"] == "fix_request"
    assert body["hint"]
    assert body["attempt"] == 2
    assert body["max_attempts"] == 3
    assert body["run_id"] == "2026-11-29T07:00"
    assert body["posting_id"] == "p-8841"

    [line] = vault.trace_lines()
    assert line["exit"] == 2
    assert line["code"] == "E403"
    assert line["attempt"] == 2


def test_unreachable_service_is_transient_with_exit_3_and_retry_after(vault):
    run = vault.run(TOOL, "--posting-id", "p-8841", "--request", "service-down")

    assert run.exit_code == 3
    body = run.body
    assert ERROR_FIELDS <= body.keys()
    assert body["code"] == "E101"
    assert body["next_step"] == "wait"
    assert body["retry_after"] > 0
    assert vault.trace_lines()[0]["code"] == "E101"


def test_bad_arguments_still_return_an_error_body(vault):
    run = vault.run(TOOL, "--request", "full-posting")

    assert run.exit_code == 2
    body = run.body
    assert ERROR_FIELDS <= body.keys()
    assert body["next_step"] == "fix_request"
    assert "posting-id" in body["detail"]
    assert vault.trace_lines()[0]["exit"] == 2


def test_unhandled_crash_exits_1_with_an_error_body_and_a_trace_line(vault):
    run = vault.run(TOOL, "--posting-id", "p-8841", "--request", "malformed")

    assert run.exit_code == 1
    body = run.body
    assert ERROR_FIELDS <= body.keys()
    assert body["code"] == "E001"
    assert body["status"] == 500
    assert body["next_step"] == "escalate"
    assert body["posting_id"] == "p-8841"
    assert "Traceback" in run.stderr
    assert "Traceback" not in run.stdout
    [line] = vault.trace_lines()
    assert line["exit"] == 1
    assert line["code"] == "E001"


FAKE_KEY = "sk-test-9f3c2a7e41d8"


def test_secrets_from_the_env_file_never_reach_stdout_stderr_or_trace(vault):
    vault.write_env({"SAMPLE_API_KEY": FAKE_KEY})

    run = vault.run(TOOL, "--posting-id", "p-8841", "--request", "rejects-key")

    assert run.exit_code == 4
    body = run.body
    assert body["code"] == "E102"
    assert body["next_step"] == "give_up"
    assert "Invalid API key" in body["detail"]
    assert "Invalid API key" in run.stderr
    for output in (run.stdout, run.stderr, vault.trace_text()):
        assert FAKE_KEY not in output
    assert "[REDACTED:SAMPLE_API_KEY]" in body["detail"]


SUPPORT_TOOLS = Path(__file__).resolve().parent / "support_tools"


def test_success_without_output_checks_is_refused_as_a_bug(vault):
    run = vault.run("unchecked_tool", pythonpath=SUPPORT_TOOLS)

    assert run.exit_code == 1
    assert run.body["code"] == "E001"
    assert vault.trace_lines()[0]["exit"] == 1


def test_failing_trace_log_still_returns_a_consistent_error_body(vault):
    (vault.root / "9-system").mkdir(exist_ok=True)
    (vault.root / "9-system/logs").write_text("not a folder", encoding="utf-8")

    run = vault.run(TOOL, "--posting-id", "p-8841", "--request", "full-posting")

    assert run.exit_code == 1
    assert run.body["code"] == "E001"
    assert "Traceback" in run.stderr


def test_secrets_with_json_special_characters_are_still_redacted(vault):
    tricky = 'sk-"quoted"\\key-41d8'
    vault.write_env({"SAMPLE_API_KEY": "'" + tricky + "'"})

    run = vault.run(TOOL, "--posting-id", "p-8841", "--request", "rejects-tricky-key")

    assert run.exit_code == 4
    assert "[REDACTED:SAMPLE_API_KEY]" in run.body["detail"]
    for output in (run.stdout, run.stderr, vault.trace_text()):
        assert tricky not in output
        assert json.dumps(tricky)[1:-1] not in output
