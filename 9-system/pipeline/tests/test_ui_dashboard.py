"""The Dashboard's tiles: good applications sent against the goal, what waits today,
and the last and next run, read from the vault and under the Profile filter."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from jobpipe.ui.shell import local_time


def _number(page: str, testid: str) -> str:
    found = re.search(rf'data-testid="{testid}"[^>]*>([^<]*)<', page)
    assert found, testid
    return found.group(1).strip()


def _posting(vault, pid: str, profile: str, status: str = "to_triage", **fields) -> None:
    vault.write_note(f"5-job-postings/{pid}.md", {
        "id": pid, "title": f"Job {pid}", "status": status, "profile": profile, **fields})


def _application(vault, pid: str, profile: str, status: str, current: str = "initial",
                 drafts: list | None = None) -> None:
    vault.write_note(f"6-job-applications/{pid}.md", {
        "posting": f"[[5-job-postings/{pid}]]", "posting_id": pid, "profile": profile,
        "status": status, "current_draft": current,
        "drafts": drafts if drafts is not None else [{"kind": "initial"}], "events": []})


def _trace(vault, *lines: dict) -> None:
    logs = vault.root / "9-system/logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "trace-2026-11-28.jsonl").open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps({"stage": "agent", "attempt": 1, "duration_ms": 9,
                                     "cost_eur": 0.0, "posting_id": None, **line}) + "\n")


def _summary(vault, run_id: str, dry_run: bool) -> None:
    runs = vault.root / "9-system/logs/runs"
    runs.mkdir(parents=True, exist_ok=True)
    safe = run_id.replace(":", "-")
    (runs / f"{safe}-attempt-1.json").write_text(
        json.dumps({"run_id": run_id, "attempt": 1, "dry_run": dry_run, "summary": {}}),
        encoding="utf-8")


def test_an_empty_vault_shows_zeros_the_default_goal_and_no_run(ui):
    page = ui.get("/").text
    assert "Good applications sent" in page
    assert _number(page, "sent") == "0"
    assert _number(page, "goal") == "10"
    assert [_number(page, key) for key in ("to-approve", "to-label", "follow-ups")] == \
        ["0", "0", "0"]
    assert "No run yet" in page
    # conftest's NOW is 07:00 UTC; the schedule's 07:30 is local time, later today
    # or tomorrow depending on the zone the tests run in.
    assert "Next run 07:30" in page


def test_the_tiles_count_what_the_vault_holds(ui, vault):
    _application(vault, "a-sent", "menuisier", "sent",
                 drafts=[{"kind": "initial", "sent_at": "2026-11-20T09:00:00Z"}])
    _application(vault, "a-replied", "hybrid", "replied")
    _application(vault, "a-closed", "menuisier", "closed")  # withdrawn before sending
    _application(vault, "a-approve", "menuisier", "to_approve")
    _application(vault, "a-follow", "hybrid", "drafting", current="follow_up",
                 drafts=[{"kind": "initial", "sent_at": "2026-11-10T09:00:00Z"},
                         {"kind": "follow_up"}])
    _posting(vault, "p-new", "menuisier")
    _posting(vault, "p-new2", "hybrid")
    _posting(vault, "p-labelled", "menuisier", label="apply")
    _posting(vault, "p-archived", "menuisier", status="archived")
    (vault.root / "5-job-postings/p-broken.md").write_text("---\ntitle: [\n---\n",
                                                           encoding="utf-8")

    page = ui.get("/").text
    assert _number(page, "sent") == "3"  # a-sent, a-replied, a-follow
    assert _number(page, "to-approve") == "1"
    assert _number(page, "to-label") == "2"
    assert _number(page, "follow-ups") == "1"

    menuisier = ui.get("/", params={"profile": "menuisier"}).text
    assert _number(menuisier, "sent") == "1"
    assert _number(menuisier, "to-approve") == "1"
    assert _number(menuisier, "to-label") == "1"
    assert _number(menuisier, "follow-ups") == "0"
    assert 'href="/triage?profile=menuisier"' in menuisier


def test_the_goal_comes_from_the_ui_settings_note(ui, vault):
    vault.write_note("3-settings/ui.md", {"goal_sent": 25})
    assert _number(ui.get("/").text, "goal") == "25"
    vault.write_note("3-settings/ui.md", {"goal_sent": "lots"})
    assert _number(ui.get("/").text, "goal") == "10"


def test_the_last_run_strip_shows_the_latest_run_and_skips_the_kill_switch(ui, vault):
    _summary(vault, "2026-11-28T07:30:00", dry_run=True)
    _trace(vault,
           {"ts": "2026-11-28T07:30:05Z", "run_id": "2026-11-28T07:30:00",
            "tool": "fetch_france_travail", "stage": "sourcing", "exit": 0, "code": None},
           {"ts": "2026-11-28T07:42:00Z", "run_id": "2026-11-28T07:30:00", "tool": "run",
            "exit": 0, "code": None},
           # jobpipe-run --kill and --release: no summary, so not runs
           {"ts": "2026-11-28T09:00:00Z", "run_id": "2026-11-28T09:00:00", "tool": "run",
            "exit": 0, "code": None})
    strip = _strip(ui.get("/").text)
    ended = local_time(datetime(2026, 11, 28, 7, 42, tzinfo=timezone.utc))
    assert f"Last run {ended}" in strip
    assert "dry run" in strip and "OK" in strip


def test_a_failed_run_shows_its_error_code(ui, vault):
    _summary(vault, "2026-11-28T07:30:00", dry_run=False)
    _trace(vault,
           {"ts": "2026-11-28T07:42:00Z", "run_id": "2026-11-28T07:30:00", "tool": "run",
            "exit": 0, "code": None},
           {"ts": "2026-11-28T10:00:00Z", "run_id": "2026-11-28T10:00:00", "tool": "run",
            "exit": 3, "code": "E606"})
    strip = _strip(ui.get("/").text)
    assert "failed E606" in strip
    assert "dry run" not in strip


def _strip(page: str) -> str:
    start = page.index('data-testid="last-run"')
    return re.sub(r"\s+", " ", page[start:page.index("</section>", start)])


def test_front_cache_reparses_only_a_changed_note(tmp_path, monkeypatch):
    from jobpipe.ui import data

    note = tmp_path / "5-job-postings" / "a.md"
    note.parent.mkdir()
    note.write_text("---\nstatus: to_triage\n---\nbody\n", encoding="utf-8")
    reads = []
    real = data.read_note
    monkeypatch.setattr(data, "read_note", lambda path: reads.append(path) or real(path))

    data.front(tmp_path, "5-job-postings/a.md")
    assert data.front(tmp_path, "5-job-postings/a.md") == {"status": "to_triage"}
    assert len(reads) == 1

    note.write_text("---\nstatus: to_approve\n---\nbody longer\n", encoding="utf-8")
    assert data.front(tmp_path, "5-job-postings/a.md") == {"status": "to_approve"}
    assert len(reads) == 2
