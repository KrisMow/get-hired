"""The Sources screen (spec §6): a card per Source of 3-settings/sources.md, busiest
first, with its on/off switch (jobpipe-settings), its limits, its last fetch and
failure badge from the trace and its Postings per day; the Source health strip from
the last run's escalations; and the platforms the Profiles want that have no reader."""

from __future__ import annotations

import json
import re

import yaml

HX = {"HX-Request": "true"}
SOURCES_NOTE = "3-settings/sources.md"


def _front(vault, note: str) -> dict:
    return yaml.safe_load((vault.root / note).read_text(encoding="utf-8").split("---", 2)[1])


def _trace(vault, *lines: dict) -> None:
    logs = vault.root / "9-system/logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "trace-2026-11-28.jsonl").open("a", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps({"stage": "sourcing", "attempt": 1, "duration_ms": 900,
                                     "cost_eur": 0.0, "posting_id": None, "code": None,
                                     "method": "agentic", **line}) + "\n")


def _posting(vault, number: int, source: str, first_seen: str, **front) -> None:
    vault.write_note(f"5-job-postings/p-{number}.md", {
        "id": f"p-{number}", "sources": [source], "first_seen": first_seen,
        "status": "archived", **front})


def _run(vault, run_id: str, escalations: list[dict]) -> None:
    runs = vault.root / "9-system/logs/runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{run_id.replace(':', '-')}-attempt-1.json").write_text(json.dumps({
        "run_id": run_id, "attempt": 1, "dry_run": False,
        "summary": {"counts": {"sourcing": 3}, "exit_codes": {"0": 3}, "cost_eur": 0.1,
                    "escalations": escalations}}), encoding="utf-8")
    _trace(vault, {"ts": f"{run_id}Z", "run_id": run_id, "tool": "run",
                   "stage": "agent", "exit": 0})


def _cards(page: str) -> list[str]:
    return re.findall(r'<article class="source-card[^"]*" data-source="([a-z_]+)"', page)


def _card(page: str, name: str) -> str:
    found = re.search(rf'<article class="source-card[^"]*" data-source="{name}".*?</article>',
                      page, re.DOTALL)
    assert found, name
    return found.group(0)


def _section(page: str, id_: str) -> str:
    return page.split(f'id="{id_}"')[1].split("</section>")[0]


def test_every_source_has_a_card_with_its_state_kind_and_limits(ui, vault):
    page = ui.get("/sources").text
    configured = _front(vault, SOURCES_NOTE)["sources"]
    assert sorted(_cards(page)) == sorted(configured)
    for name, config in configured.items():
        switch = re.search(r'<button[^>]*class="switch"[^>]*>', _card(page, name)).group(0)
        assert f'aria-checked="{"true" if config["enabled"] else "false"}"' in switch
    france = _card(page, "france_travail")
    assert "France Travail" in france and "300" in france and "Off" in france
    hellowork = _card(page, "hellowork")
    assert "Job board" in hellowork and "40" in hellowork and "2" in hellowork
    alerts = _card(page, "apec_alert")
    assert "Alert email" in alerts and "jobs-alerts" in alerts and "14 days" in alerts
    assert "Not fetched yet" in alerts


def test_the_switch_turns_a_source_on_through_jobpipe_settings(ui, vault):
    before = (vault.root / SOURCES_NOTE).read_text(encoding="utf-8")
    page = ui.get("/sources").text
    switch = re.search(r'<button[^>]*class="switch"[^>]*>', _card(page, "hellowork")).group(0)
    assert 'hx-post="/sources/toggle"' in switch and '"value": "true"' in switch

    answer = ui.post("/sources/toggle", data={"source": "hellowork", "value": "true"},
                     headers=HX)
    assert answer.status_code == 200
    assert answer.headers["HX-Redirect"].startswith("/sources?")
    front = _front(vault, SOURCES_NOTE)
    assert front["sources"]["hellowork"] == {"enabled": True, "max_offers": 40,
                                             "max_pages": 2}
    after = (vault.root / SOURCES_NOTE).read_text(encoding="utf-8")
    assert after.split("---", 2)[2] == before.split("---", 2)[2]  # the body is kept

    page = ui.get(answer.headers["HX-Redirect"]).text
    assert "Saved to 3-settings/sources.md" in page
    switch = re.search(r'<button[^>]*class="switch"[^>]*>', _card(page, "hellowork")).group(0)
    assert 'aria-checked="true"' in switch


def test_a_refused_switch_shows_the_commands_words_and_the_note_is_untouched(ui, vault):
    before = (vault.root / SOURCES_NOTE).read_bytes()
    answer = ui.post("/sources/toggle", data={"source": "monster", "value": "true"},
                     headers=HX)
    assert answer.status_code == 200 and "HX-Redirect" not in answer.headers
    assert "sources.monster.enabled cannot be set" in answer.text
    assert 'class="notice error"' in answer.text
    assert (vault.root / SOURCES_NOTE).read_bytes() == before


def test_the_last_fetch_and_its_badge_come_from_the_trace(ui, vault):
    vault.set_frontmatter(SOURCES_NOTE, {"sources": {"france_travail": {"enabled": True},
                                                     "hellowork": {"enabled": True}}})
    _trace(vault,
           {"ts": "2026-11-28T07:31:00Z", "run_id": "r1", "tool": "fetch_alerts", "exit": 0},
           {"ts": "2026-11-28T07:32:00Z", "run_id": "r1", "tool": "fetch_france_travail",
            "exit": 5, "code": "E104"},
           {"ts": "2026-11-27T07:32:00Z", "run_id": "r0", "tool": "fetch_hellowork",
            "exit": 0},
           {"ts": "2026-11-28T07:33:00Z", "run_id": "r1", "tool": "fetch_hellowork",
            "exit": 5, "code": "E105"})
    for number, source in enumerate(("apec_alert", "apec_alert", "france_travail")):
        _posting(vault, number, source, "2026-11-28T07:31:30Z")
    page = ui.get("/sources").text

    apec = _card(page, "apec_alert")
    assert "2 new" in apec and "fetch-badge" not in apec and "Not fetched yet" not in apec
    france = _card(page, "france_travail")
    assert "1 new" in france and "E104" in france and "Brought nothing" in france
    hellowork = _card(page, "hellowork")
    assert "E105" in hellowork and "Fetch failed" in hellowork
    assert "Source layout changed" in hellowork  # the code's meaning
    assert "Not fetched yet" in _card(page, "meteojob")


def test_the_busiest_source_comes_first_with_its_postings_per_day(ui, vault):
    for number in range(3):
        _posting(vault, number, "wttj_alert", "2026-11-27T08:00:00Z")
    _posting(vault, 3, "linkedin_alert", "2026-11-28T08:00:00Z")
    _posting(vault, 4, "linkedin_alert", "2026-09-01T08:00:00Z")  # older than 30 days
    page = ui.get("/sources").text
    alerts = [name for name in _cards(page) if name.endswith("_alert")]
    assert alerts[:2] == ["wttj_alert", "linkedin_alert"]
    assert page.index("Job boards") < page.index("Email alerts")
    figures = json.loads(re.search(r'<script type="application/json" id="sources-data">'
                                   r"(.*?)</script>", page, re.DOTALL).group(1))
    assert len(figures["days"]) == 30
    assert sum(figures["counts"]["wttj_alert"]) == 3
    assert sum(figures["counts"]["linkedin_alert"]) == 1
    assert 'id="per-day-wttj_alert"' in _card(page, "wttj_alert")


def test_the_profile_filter_counts_only_that_profiles_postings(ui, vault):
    _posting(vault, 0, "wttj_alert", "2026-11-27T08:00:00Z", found_by=["menuisier"])
    _posting(vault, 1, "wttj_alert", "2026-11-27T08:00:00Z", found_by=["hybrid"])
    page = ui.get("/sources", params={"profile": "hybrid"}).text
    figures = json.loads(re.search(r'id="sources-data">(.*?)</script>', page,
                                   re.DOTALL).group(1))
    assert sum(figures["counts"]["wttj_alert"]) == 1


def test_source_health_shows_the_last_runs_source_alerts(ui, vault):
    page = ui.get("/sources").text
    assert "No run yet" in _section(page, "source-health")

    _run(vault, "2026-11-28T07:30:00", [
        {"code": "E104", "detail": "france_travail has 0 Sightings today; usually 12"},
        {"code": "E105", "detail": "hellowork search page has no result cards"},
        {"code": "E402", "posting_id": "p-1", "detail": "unsure gate"}])
    health = _section(ui.get("/sources").text, "source-health")
    assert "E104" in health and "usually 12" in health
    assert "E105" in health and "no result cards" in health
    assert "E402" not in health and "No alerts" not in health

    _run(vault, "2026-11-28T08:30:00", [])
    assert "No alerts" in _section(ui.get("/sources").text, "source-health")


def _wanted(vault, slug: str, platforms: list[str]) -> None:
    vault.write_note(f"2-profiles/{slug}/wanted-sources.md", {"wanted_sources": platforms},
                     "# Wanted sources\n")


def test_the_wanted_list_counts_the_profiles_wanting_each_platform(ui, vault):
    _wanted(vault, "menuisier", ["Le Moniteur", "Leboncoin", "Le Moniteur"])
    _wanted(vault, "hybrid", ["le moniteur", "Adecco"])
    _wanted(vault, "creative", ["Le Moniteur", "Malt", "HelloWork", "APEC"])
    wanted = _section(ui.get("/sources").text, "wanted-sources")
    items = re.findall(r'<li class="wanted"[^>]*>\s*<span class="wanted-name">([^<]+)</span>'
                       r'\s*<span class="wanted-count">(\d+) Profiles?</span>', wanted)
    assert items[0] == ("Le Moniteur", "3")
    assert sorted(items[1:]) == [("Adecco", "1"), ("Leboncoin", "1"), ("Malt", "1")]
    # A platform that has a reader now (a Source of the sources note) is left out.
    assert "HelloWork" not in wanted and "APEC" not in wanted

    hybrid = _section(ui.get("/sources", params={"profile": "hybrid"}).text,
                      "wanted-sources")
    assert "Adecco" in hybrid and "Malt" not in hybrid and "Le Moniteur" in hybrid


def test_no_wanted_platform_says_so(ui):
    assert "No Profile lists a platform" in _section(ui.get("/sources").text,
                                                       "wanted-sources")
