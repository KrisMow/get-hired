"""The Dashboard's charts: Postings per day by Source, the routing outcome, the funnel
and the agent cost per run, read from the vault, under the Profile filter, and drawn
by the page from the figures it is given."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from jobpipe.ui import charts

NOW = datetime(2026, 11, 29, 7, 0, tzinfo=timezone.utc)  # conftest's NOW


def _posting(vault, pid: str, first_seen: str = "2026-11-20T09:00:00Z", *,
             sources=("france_travail",), found_by=("menuisier",), route="triage",
             status="to_triage", profile=None, profiles=None) -> None:
    vault.write_note(f"5-job-postings/{pid}.md", {
        "id": pid, "title": f"Job {pid}", "sources": list(sources),
        "found_by": list(found_by), "first_seen": first_seen, "route": route,
        "status": status, "profile": profile, "profiles": profiles or {}})


def _application(vault, pid: str, profile: str, status: str, drafts: list | None = None) -> None:
    vault.write_note(f"6-job-applications/{pid}.md", {
        "posting": f"[[5-job-postings/{pid}]]", "posting_id": pid, "profile": profile,
        "status": status, "current_draft": "initial", "drafts": drafts or [], "events": []})


def _summary(vault, run_id: str, attempt: int, cost: float, agent: float | None = None,
             dry_run: bool = True) -> None:
    runs = vault.root / "9-system/logs/runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{run_id.replace(':', '-')}-attempt-{attempt}.json").write_text(json.dumps({
        "run_id": run_id, "attempt": attempt, "dry_run": dry_run,
        "summary": {"counts": {}, "exit_codes": {}, "cost_eur": cost},
        "measured": {"attempt": attempt, "cost_eur": agent}}), encoding="utf-8")


def _trace(vault, *lines: dict) -> None:
    logs = vault.root / "9-system/logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "trace-2026-11-28.jsonl").open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps({"stage": "agent", "attempt": 1, "duration_ms": 9,
                                     "posting_id": None, "code": None, **line}) + "\n")


# ---------- Postings per day ----------

def test_postings_per_day_counts_each_posting_on_its_first_day_under_its_first_source(vault):
    _posting(vault, "p-1", "2026-11-20T09:00:00Z", sources=("france_travail", "apec"))
    _posting(vault, "p-2", "2026-11-20T10:00:00Z", sources=("apec",))
    _posting(vault, "p-3", "2026-11-28T10:00:00Z", sources=("apec",))
    _posting(vault, "p-old", "2026-10-01T10:00:00Z")  # before the last 30 days
    _posting(vault, "p-unseen", first_seen="")  # no date: not drawn

    per_day = charts.postings_per_day(vault.root, None, NOW)
    assert len(per_day["days"]) == 30
    assert per_day["days"][-1] == "2026-11-29"
    by_source = {series["source"]: series for series in per_day["series"]}
    assert set(by_source) == {"france_travail", "apec"}
    assert by_source["apec"]["label"] == "APEC"
    day = per_day["days"].index("2026-11-20")
    assert by_source["france_travail"]["counts"][day] == 1
    assert by_source["apec"]["counts"][day] == 1
    assert by_source["apec"]["counts"][per_day["days"].index("2026-11-28")] == 1
    assert sum(sum(series["counts"]) for series in per_day["series"]) == 3
    assert per_day["total"] == 3


def test_a_source_keeps_its_colour_whatever_the_profile_filter(vault):
    _posting(vault, "p-1", sources=("apec_alert",), found_by=("hybrid",))
    _posting(vault, "p-2", sources=("france_travail",), found_by=("menuisier",))

    every = charts.postings_per_day(vault.root, None, NOW)
    menuisier = charts.postings_per_day(vault.root, "menuisier", NOW)
    colours = {series["source"]: series["colour"] for series in every["series"]}
    assert len(set(colours.values())) == 2
    assert [series["source"] for series in menuisier["series"]] == ["france_travail"]
    assert menuisier["series"][0]["colour"] == colours["france_travail"]
    assert menuisier["total"] == 1


def test_sources_past_the_palette_fold_into_other(vault):
    names = ["apec_alert", "indeed_alert", "linkedin_alert", "wttj_alert",
             "hellowork_alert", "france_travail", "apec"]
    for number, name in enumerate(names):
        _posting(vault, f"p-{number}", sources=(name,))
    series = charts.postings_per_day(vault.root, None, NOW)["series"]
    assert len(series) == len(charts.SOURCE_COLOURS) + 1
    assert series[-1]["source"] == "other" and series[-1]["label"] == "Other Sources"
    assert sum(series[-1]["counts"]) == len(names) - len(charts.SOURCE_COLOURS)
    assert len({entry["colour"] for entry in series}) == len(series)


def test_no_posting_gives_an_empty_per_day_chart(vault):
    per_day = charts.postings_per_day(vault.root, None, NOW)
    assert per_day["series"] == [] and per_day["total"] == 0


# ---------- Routing outcome ----------

def test_routing_counts_each_route_and_with_a_profile_that_profiles_own(vault):
    _posting(vault, "p-1", route="archive", profiles={
        "menuisier": {"route": "archive"}, "hybrid": {"route": "draft"}})
    _posting(vault, "p-2", route="draft", profiles={"menuisier": {"route": "draft"}})
    _posting(vault, "p-3", route="triage")  # not scored yet: no Profile's route
    _posting(vault, "p-4", route="archive", profiles={"hybrid": {"route": "archive"}})

    every = charts.routing(vault.root, None)
    assert {s["route"]: s["count"] for s in every["slices"]} == \
        {"archive": 2, "triage": 1, "draft": 1}
    assert [s["label"] for s in every["slices"]] == ["Archived", "Triage", "Shortlisted"]
    assert every["total"] == 4

    menuisier = charts.routing(vault.root, "menuisier")
    assert {s["route"]: s["count"] for s in menuisier["slices"]} == \
        {"archive": 1, "triage": 0, "draft": 1}
    assert menuisier["total"] == 2
    assert charts.routing(vault.root, "creative")["total"] == 0


# ---------- Funnel ----------

def test_the_funnel_follows_postings_to_sent_applications(vault):
    for number in range(6):
        _posting(vault, f"p-{number}", found_by=("menuisier", "hybrid"))
    _posting(vault, "p-short", status="shortlisted", profile="menuisier")
    _posting(vault, "p-hybrid", found_by=("hybrid",), status="shortlisted", profile="hybrid")
    _application(vault, "p-0", "menuisier", "drafting")  # no Draft yet
    _application(vault, "p-1", "menuisier", "to_approve", [{"kind": "initial"}])
    _application(vault, "p-2", "menuisier", "approved",
                 [{"kind": "initial", "approved_at": "2026-11-21T09:00:00Z"}])
    _application(vault, "p-3", "menuisier", "sent",
                 [{"kind": "initial", "approved_at": "2026-11-21T09:00:00Z",
                   "sent_at": "2026-11-22T09:00:00Z"}])
    _application(vault, "p-4", "hybrid", "replied", [{"kind": "initial"}])

    every = charts.funnel(vault.root, None)
    assert [step["label"] for step in every["steps"]] == \
        ["Sighted", "Shortlisted", "Drafted", "Approved", "Sent"]
    assert [step["count"] for step in every["steps"]] == [8, 7, 4, 3, 2]

    menuisier = charts.funnel(vault.root, "menuisier")
    assert [step["count"] for step in menuisier["steps"]] == [7, 5, 3, 2, 1]


# ---------- Agent cost per run ----------

def test_cost_per_run_takes_the_wrappers_total_and_falls_back_to_the_summaries(vault):
    _summary(vault, "2026-11-26T07:30:00", 1, cost=0.10, agent=0.20)
    _summary(vault, "2026-11-27T07:30:00", 1, cost=0.05, agent=0.15)
    _summary(vault, "2026-11-27T07:30:00", 2, cost=0.05, agent=0.25)
    _trace(vault,
           {"ts": "2026-11-26T07:30:09Z", "run_id": "2026-11-26T07:30:00",
            "tool": "fetch_apec", "exit": 0, "cost_eur": 0.0},
           {"ts": "2026-11-26T07:41:00Z", "run_id": "2026-11-26T07:30:00", "tool": "run",
            "exit": 0, "cost_eur": 0.31},
           # a failed run saves no summary but still cost something
           {"ts": "2026-11-28T07:35:00Z", "run_id": "2026-11-28T07:30:00", "tool": "run",
            "exit": 3, "code": "E802", "cost_eur": 0.07},
           # jobpipe-run --kill: no summary, not a run
           {"ts": "2026-11-28T09:00:00Z", "run_id": "2026-11-28T09:00:00", "tool": "run",
            "exit": 0, "cost_eur": 0.0})

    runs = charts.cost_per_run(vault.root)["runs"]
    assert [run["run_id"] for run in runs] == \
        ["2026-11-26T07:30:00", "2026-11-27T07:30:00", "2026-11-28T07:30:00"]
    assert [run["cost_eur"] for run in runs] == [0.31, 0.5, 0.07]
    assert [run["ok"] for run in runs] == [True, True, False]
    assert runs[0]["ended"] == "2026-11-26T07:41:00Z"
    assert runs[1]["ended"] == "2026-11-27T07:30:00Z"  # no trace line: when it started
    assert runs[0]["dry_run"] is True


def test_no_run_gives_an_empty_cost_chart(vault):
    assert charts.cost_per_run(vault.root)["runs"] == []


# ---------- The page ----------

def _chart_data(page: str) -> dict:
    found = re.search(r'<script type="application/json" id="chart-data">(.*?)</script>',
                      page, re.DOTALL)
    assert found, "no chart data on the page"
    return json.loads(found.group(1))


def test_the_dashboard_draws_the_charts_offline_from_inline_figures(ui, vault):
    _posting(vault, "p-1", route="archive", found_by=("hybrid",),
             profiles={"hybrid": {"route": "archive"}})
    _posting(vault, "p-2", route="draft", status="shortlisted", profile="menuisier",
             profiles={"menuisier": {"route": "draft"}})
    page = ui.get("/").text
    assert '<script src="/static/echarts.min.js"' in page
    assert "/static/dashboard-charts.css" in page
    assert "https://" not in re.sub(r'href="https://[^"]*"', "", page.split("<main")[1])
    figures = _chart_data(page)
    assert set(figures) == {"per_day", "routing", "funnel", "cost"}
    assert figures["routing"]["total"] == 2
    for key in ("per-day", "routing", "funnel"):
        assert f'id="chart-{key}"' in page
    assert 'id="chart-cost"' not in page and "No run has finished yet." in page

    menuisier = _chart_data(ui.get("/", params={"profile": "menuisier"}).text)
    assert menuisier["routing"]["total"] == 1
    assert [step["count"] for step in menuisier["funnel"]["steps"]][:2] == [1, 1]


def test_an_empty_vault_shows_a_calm_empty_state_for_each_chart(ui):
    page = ui.get("/").text
    figures = _chart_data(page)
    assert figures["per_day"]["total"] == 0 and figures["cost"]["runs"] == []
    assert page.count('class="chart-empty"') == 4
    assert "No Postings in the last 30 days yet." in page
    assert "No run has finished yet." in page
