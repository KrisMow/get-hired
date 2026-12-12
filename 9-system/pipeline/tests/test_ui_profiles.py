"""The Profiles screen (spec §7): one card per Profile with its enabled toggle (saved by
jobpipe-settings), target roles and town, queries per Source, CV versions per language
(named from the folder listing, never read) and whether CV facts exist, thresholds and
salary target, counts, and Open in Obsidian links. A broken Profile shows its error on
its own card."""

from __future__ import annotations

import builtins
import re
from pathlib import Path

import yaml

from jobpipe import layout

HX = {"HX-Request": "true"}


def _card(page: str, slug: str) -> str:
    found = re.search(rf'<section[^>]*id="profile-{slug}".*?</section>', page, re.S)
    assert found, f"no card for {slug}"
    return found.group(0)


def _count(card: str, name: str) -> int:
    found = re.search(rf'data-count="{name}"[^>]*>\s*(\d+)', card)
    assert found, name
    return int(found.group(1))


def _switch(card: str) -> str:
    found = re.search(r'<button[^>]*role="switch"[^>]*>', card)
    assert found
    return found.group(0)


def _search(vault, slug: str) -> dict:
    text = (vault.root / layout.search_note(slug)).read_text(encoding="utf-8")
    return yaml.safe_load(text.split("---", 2)[1])


def _posting(vault, pid: str, found_by: list[str], profile: str | None,
             status: str = "to_triage") -> None:
    vault.write_note(f"{layout.POSTINGS}/{pid}.md", {
        "id": pid, "found_by": found_by, "profile": profile, "status": status,
        "title": f"Job {pid}"})


def test_every_profile_has_a_card_with_its_search(ui):
    page = ui.get("/profiles").text
    for slug in ("creative", "hybrid", "menuisier"):
        card = _card(page, slug)
        assert "Toulouse" in card
        assert re.search(r"France Travail\D*1 query", card)
    hybrid = _card(page, "hybrid")
    assert "Hybrid AI generalist" in hybrid and "Chef de projet IA" in hybrid
    assert 'aria-checked="true"' in _switch(hybrid)
    creative = _card(page, "creative")
    assert "Paused" in creative and 'aria-checked="false"' in _switch(creative)
    assert "Paused" not in hybrid


def test_a_card_shows_thresholds_and_salary_target(ui, vault):
    vault.set_frontmatter(layout.scoring_note("menuisier"), {
        "thresholds": {"shortlist": 0.7, "archive": 0.25},
        "salary": {"enabled": True, "target_net_monthly": 2100, "weight": 1}})
    card = _card(ui.get("/profiles").text, "menuisier")
    assert re.search(r"Shortlist at\D*0\.7", card)
    assert re.search(r"Archive below\D*0\.25", card)
    assert re.search(r"Pay target\D*2[,  ]?100", card)


def test_the_counts_follow_the_postings_and_applications(ui, vault):
    _posting(vault, "p-000000000001", ["menuisier", "hybrid"], "menuisier")
    _posting(vault, "p-000000000002", ["hybrid"], None)
    _posting(vault, "p-000000000003", ["menuisier"], "menuisier", status="shortlisted")
    _posting(vault, "p-000000000004", ["hybrid"], "hybrid", status="archived")
    vault.write_note(f"{layout.APPLICATIONS}/a-1.md",
                     {"posting_id": "p-000000000003", "profile": "menuisier",
                      "status": "to_approve"})
    page = ui.get("/profiles").text
    menuisier, hybrid, creative = (_card(page, slug)
                                   for slug in ("menuisier", "hybrid", "creative"))
    assert (_count(menuisier, "found"), _count(menuisier, "triage"),
            _count(menuisier, "applications")) == (2, 1, 1)
    assert (_count(hybrid, "found"), _count(hybrid, "triage"),
            _count(hybrid, "applications")) == (3, 1, 0)
    assert (_count(creative, "found"), _count(creative, "triage"),
            _count(creative, "applications")) == (0, 0, 0)


def test_the_toggle_pauses_and_resumes_a_profile(ui, vault):
    answer = ui.post("/profiles/enabled", data={"slug": "menuisier", "value": "false"},
                     headers=HX)
    assert answer.status_code == 200
    assert _search(vault, "menuisier")["enabled"] is False
    assert "Saved to 2-profiles/menuisier/search.md" in answer.text
    card = _card(answer.text, "menuisier")
    assert "Paused" in card and 'aria-checked="false"' in _switch(card)
    assert "<html" not in answer.text

    answer = ui.post("/profiles/enabled", data={"slug": "creative", "value": "true"},
                     headers=HX)
    assert _search(vault, "creative")["enabled"] is True
    card = _card(answer.text, "creative")
    assert "Paused" not in card and 'aria-checked="true"' in _switch(card)
    # The search note keeps its body and other properties.
    assert _search(vault, "creative")["target_roles"] == ["Creative AI designer"]
    assert "a paused Profile" in (vault.root / layout.search_note("creative")).read_text(
        encoding="utf-8")


def test_the_toggle_needs_htmx(ui, vault):
    answer = ui.post("/profiles/enabled", data={"slug": "menuisier", "value": "false"})
    assert answer.status_code == 403
    assert _search(vault, "menuisier")["enabled"] is True


def test_a_refused_toggle_shows_the_error(ui, vault):
    answer = ui.post("/profiles/enabled", data={"slug": "nobody", "value": "false"},
                     headers=HX)
    assert answer.status_code == 200
    assert 'class="notice error"' in answer.text and "Saved to" not in answer.text
    answer = ui.post("/profiles/enabled", data={"slug": "../3-settings", "value": "false"},
                     headers=HX)
    assert answer.status_code == 200
    assert 'class="notice error"' in answer.text


def test_a_broken_profile_shows_its_error_on_its_card(ui, vault):
    vault.set_frontmatter(layout.scoring_note("hybrid"), {"thresholds": {"shortlist": "high"}})
    answer = ui.get("/profiles")
    assert answer.status_code == 200
    hybrid = _card(answer.text, "hybrid")
    assert 'class="notice error"' in hybrid and "scoring.md" in hybrid
    # Its search still shows, and so do the other Profiles.
    assert "Hybrid AI generalist" in hybrid
    assert 'class="notice error"' not in _card(answer.text, "menuisier")
    assert "Automation engineer" in _card(answer.text, "menuisier")


def test_cv_versions_are_named_from_the_folder_never_read(ui, vault, monkeypatch):
    cv = vault.root / layout.cv_dir("menuisier")
    cv.mkdir(parents=True, exist_ok=True)
    for name in ("cv--fr--v1--2026-01-10.pdf", "cv--fr--v2--2026-03-02.pdf",
                 "cv--en--v1--2026-02-01.pdf", "my old cv.pdf"):
        (cv / name).write_bytes(b"%PDF-1.4 SECRET-PDF-CONTENT")
    vault.write_note(layout.cv_facts_note("menuisier", "fr"), {"facts": ["x"]})
    read: list[str] = []
    real_open, real_read_text, real_read_bytes = builtins.open, Path.read_text, Path.read_bytes

    def spy_open(file, *args, **kwargs):
        read.append(str(file))
        return real_open(file, *args, **kwargs)

    def spy_read_text(self, *args, **kwargs):
        read.append(str(self))
        return real_read_text(self, *args, **kwargs)

    def spy_read_bytes(self, *args, **kwargs):
        read.append(str(self))
        return real_read_bytes(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "read_text", spy_read_text)
    monkeypatch.setattr(Path, "read_bytes", spy_read_bytes)
    page = ui.get("/profiles").text
    monkeypatch.undo()
    card = _card(page, "menuisier")
    assert "cv--fr--v2--2026-03-02.pdf" in card and "cv--en--v1--2026-02-01.pdf" in card
    assert re.search(r"French\D*2 versions", card) and re.search(r"English\D*1 version", card)
    assert "my old cv.pdf" in card  # misnamed: named, with the name it should have
    assert "SECRET-PDF-CONTENT" not in page
    assert re.search(r'data-facts="fr"[^>]*>\s*CV facts', card)
    assert 'data-facts="en"' not in card
    root = vault.root.resolve()
    inside = [Path(name).resolve() for name in read
              if Path(name).resolve().is_relative_to(root)]
    assert not [path for path in inside
                if layout.is_private(path.relative_to(root).as_posix())]
    assert "No CV" in _card(page, "hybrid")


def test_cards_link_the_notes_in_obsidian_and_set_the_filter(ui, vault):
    page = ui.get("/profiles").text
    card = _card(page, "hybrid")
    for note in (layout.search_note("hybrid"), layout.scoring_note("hybrid"),
                 layout.triage_note("hybrid")):
        assert note.replace("/", "%2F") in card
    assert 'href="/profiles?profile=hybrid"' in card
    page = ui.get("/profiles", params={"profile": "hybrid"}).text
    assert "chosen" in _card(page, "hybrid") and "chosen" not in _card(page, "menuisier")
    assert 'href="/triage?profile=hybrid"' in _card(page, "hybrid")
