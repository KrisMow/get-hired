"""The Runs screen: the job cards with Start / Stop, the live log, the caps, the kill
switch and its release, Source health from the trace and the run history from the
run summaries."""

from __future__ import annotations

import json
import re

from jobpipe import markers
from jobpipe.ui.runner import Runner
from test_run_wrapper import wait_for
from test_ui_runner import _fake

HX = {"HX-Request": "true"}


def _trace(vault, *lines: dict) -> None:
    logs = vault.root / "9-system/logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "trace-2026-11-28.jsonl").open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps({"stage": "agent", "attempt": 1, "duration_ms": 9000,
                                     "cost_eur": 0.0, "posting_id": None, "code": None,
                                     **line}) + "\n")


def _summary(vault, run_id: str, dry_run: bool = False, **summary) -> None:
    runs = vault.root / "9-system/logs/runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{run_id.replace(':', '-')}-attempt-1.json").write_text(json.dumps({
        "run_id": run_id, "attempt": 1, "dry_run": dry_run,
        "summary": {"counts": {"sourcing": 12, "score": 9}, "exit_codes": {"0": 21},
                    "cost_eur": 0.42, **summary},
        "measured": {"tool_calls": 21, "tokens": 30000, "cost_eur": 0.3}}),
        encoding="utf-8")


def _card(page: str, title: str) -> str:
    found = re.search(rf'<article class="job-card[^"]*"[^>]*>\s*<div[^>]*>\s*'
                      rf'<a[^>]*>{re.escape(title)}</a>.*?</article>', page, re.DOTALL)
    assert found, title
    return found.group(0)


def test_the_runs_screen_lists_the_jobs_idle(ui):
    page = ui.get("/runs").text
    for title in ("Daily run", "Prepare Send packs now", "Check replies", "Send digest",
                  "Fetch alert emails"):
        assert "IDLE" in _card(page, title)
    assert "Fetch HelloWork" not in page  # switched off in the fixture
    assert "Kill switch" in page
    assert "No run yet" in page


def test_the_daily_run_says_dry_run_when_it_is_on(ui, vault):
    vault.set_frontmatter("3-settings/run.md", {"dry_run": True})
    assert "IDLE" in _card(ui.get("/runs").text, "Daily run (dry run)")


def test_the_kill_switch_and_its_release(ui, vault):
    assert ui.post("/runs/kill").status_code == 403  # not from the UI's own page
    answer = ui.post("/runs/kill", headers=HX)
    assert answer.status_code == 200 and answer.headers["HX-Redirect"].startswith("/runs")
    assert (vault.root / "9-system/data/kill-switch").is_file()
    page = ui.get("/runs").text
    assert "Kill switch ON" in page
    assert 'hx-post="/runs/release"' in page

    assert ui.post("/runs/release", headers=HX).status_code == 200
    page = ui.get("/runs").text
    assert "Kill switch ON" not in page
    assert 'hx-post="/runs/kill"' in page


def test_start_shows_the_job_running_with_its_log_and_stop_ends_it(ui, vault):
    job = _fake(vault, key="fake", seconds=30)
    ui.app.state.runner = Runner(vault.root, jobs=[job])
    started = ui.post("/runs/start/fake", headers=HX)
    try:
        assert started.headers["HX-Redirect"] == "/runs?job=fake"
        assert "RUNNING" in _card(ui.get("/runs").text, "Fake job")
        wait_for(lambda: "E104" in ui.get("/runs/log", params={"job": "fake"}).text)
        log = ui.get("/runs/log", params={"job": "fake"}).text
        assert "20 offers" in log
        assert re.search(r'class="log-line warn".*E104', log)
        assert 'hx-trigger="every 2s"' in log  # polled while it runs

        again = ui.post("/runs/start/fake", headers=HX)
        assert "already running" in again.text and "HX-Redirect" not in again.headers
    finally:
        stopped = ui.post("/runs/stop/fake", headers=HX)
    assert stopped.headers["HX-Redirect"] == "/runs?job=fake"
    assert "IDLE" in _card(ui.get("/runs").text, "Fake job")


def test_source_health_reads_the_last_fetch_of_each_source(ui, vault):
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"france_travail": {"enabled": True}}})
    _trace(vault,
           {"ts": "2026-11-28T07:31:00Z", "run_id": "r1", "tool": "fetch_alerts", "exit": 0},
           {"ts": "2026-11-28T07:32:00Z", "run_id": "r1", "tool": "fetch_france_travail",
            "exit": 5, "code": "E104"})
    for number, source in enumerate(("apec_alert", "apec_alert", "france_travail")):
        vault.write_note(f"5-job-postings/p-{number}.md", {
            "id": f"p-{number}", "sources": [source],
            "first_seen": "2026-11-28T07:31:30Z", "status": "archived"})
    health = ui.get("/runs").text.split('id="source-health"')[1].split("</section>")[0]
    apec = re.search(r"APEC alerts.*?</tr>", health, re.DOTALL).group(0)
    assert "2 new" in apec and ">OK<" in apec
    france = re.search(r"France Travail.*?</tr>", health, re.DOTALL).group(0)
    assert "1 new" in france and "E104" in france
    assert "Not fetched yet" not in apec


def test_the_run_history_shows_the_last_runs_and_opens_a_summary(ui, vault):
    for day in range(20, 29):
        run_id = f"2026-11-{day}T07:30:00"
        _summary(vault, run_id)
        _trace(vault, {"ts": f"2026-11-{day}T07:42:00Z", "run_id": run_id, "tool": "run",
                       "exit": 0 if day != 27 else 6,
                       "code": None if day != 27 else "E806"})
    page = ui.get("/runs").text
    history = page.split('id="run-history"')[1].split("</section>")[0]
    dots = re.findall(r'class="run-dot (ok|failed)"', history)
    assert dots == ["ok"] * 5 + ["failed", "ok"]  # the last 7, oldest first
    assert "2026-11-21T07:30:00" not in history

    summary = ui.get("/runs/summary", params={"run": "2026-11-27T07:30:00"}).text
    assert "E806" in summary and "sourcing" in summary and "12" in summary
    assert "0.42" in summary


def test_the_caps_show_the_last_runs_limits_and_spending(ui, vault):
    page = ui.get("/runs").text
    caps = page.split('id="caps"')[1].split("</section>")[0]
    assert "€1.00" in caps and "25" in caps  # the defaults, before any run
    path = markers.record_path(vault.root, "run")
    markers.write_record(path, {
        "run_id": "r", "pid": 1, "started": "2026-11-28T07:30:00Z",
        "ended": "2026-11-28T07:34:00Z", "ok": True, "code": None, "dry_run": False,
        "limits": {"max_calls": 40, "max_tokens": 60000, "posting_seconds": 300.0,
                   "repeats": 3, "max_cost_eur": 2.0, "run_tokens": None},
        "tool_calls": 38, "tokens": 51000, "cost_eur": 0.42})
    caps = ui.get("/runs").text.split('id="caps"')[1].split("</section>")[0]
    assert "€0.42" in caps and "€2.00" in caps
    assert "38" in caps and "40" in caps
    assert "4m" in caps


def test_source_health_reloads_once_a_job_the_cards_saw_running_has_ended(ui, vault):
    page = ui.get("/runs").text
    health = page.split('id="source-health"')[1].split(">")[0]
    assert 'hx-trigger="run-ended from:body"' in health
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"france_travail": {"enabled": True}}})
    assert "Not fetched yet" in ui.get("/runs/health").text

    ended = ui.get("/runs/jobs", params={"was_running": "1"}, headers=HX)
    assert ended.headers["HX-Trigger"] == "run-ended"  # nothing runs now
    assert "HX-Trigger" not in ui.get("/runs/jobs", headers=HX).headers

    _trace(vault, {"ts": "2026-11-28T07:32:00Z", "run_id": "r1",
                   "tool": "fetch_france_travail", "exit": 0})
    france = re.search(r"France Travail.*?</tr>", ui.get("/runs/health").text,
                       re.DOTALL).group(0)
    assert ">OK<" in france and "Not fetched yet" not in france


def test_the_cards_of_a_running_job_poll_saying_so(ui, vault):
    job = _fake(vault, key="fake", seconds=30)
    ui.app.state.runner = Runner(vault.root, jobs=[job])
    ui.post("/runs/start/fake", headers=HX)
    try:
        cards = ui.get("/runs/jobs", params={"job": "fake"}, headers=HX)
        assert "was_running=1" in cards.text
        assert "HX-Trigger" not in cards.headers
    finally:
        ui.post("/runs/stop/fake", headers=HX)
