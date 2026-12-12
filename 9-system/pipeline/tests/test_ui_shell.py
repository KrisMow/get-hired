"""The web UI's shell: every screen answers inside the same page (sidebar, Profile
filter, status line), and the guards refuse foreign hosts, forged button presses and
private paths."""

from __future__ import annotations

import builtins
import re
from pathlib import Path

import pytest

from jobpipe import layout
from jobpipe.ui import data
from jobpipe.ui.shell import SCREENS

SCREEN_PATHS = [screen.path for screen in SCREENS]


@pytest.mark.parametrize("path", SCREEN_PATHS)
def test_every_screen_answers_with_the_filter_and_the_status_line(ui, path):
    page = ui.get(path)
    assert page.status_code == 200
    assert 'name="profile"' in page.text
    assert 'class="status-line"' in page.text
    for screen in SCREENS:
        assert f'href="{screen.path}"' in page.text


def test_the_sidebar_lists_the_nine_screens_in_order(ui):
    titles = re.findall(r'<a href="[^"]*" class="[^"]*"[^>]*>.*?<span>([^<]+)</span></a>',
                        ui.get("/").text, re.S)
    assert titles == ["Dashboard", "Runs", "Shortlist", "Manual Triage", "Approvals",
                      "Applications", "Sources", "Profiles", "Settings"]


def test_the_profile_filter_is_carried_by_every_link(ui):
    page = ui.get("/runs", params={"profile": "menuisier"}).text
    for screen in SCREENS:
        assert f'href="{screen.path}?profile=menuisier"' in page
    assert '<option value="menuisier" selected>' in page


def test_an_unknown_profile_shows_all(ui):
    page = ui.get("/triage", params={"profile": "nobody"}).text
    assert "?profile=nobody" not in page
    assert 'href="/runs"' in page


def test_the_sidebar_foot_shows_enabled_profiles_and_sources(ui):
    page = ui.get("/").text
    foot = page[page.index('class="sidebar-foot"'):page.index("</aside>")]
    assert "menuisier" in foot and "hybrid" in foot and "Toulouse" in foot
    assert "creative" not in foot  # paused
    assert "APEC alerts (live)" in foot
    assert "France Travail" in foot and "France Travail (live)" not in foot


def test_the_status_line_shows_dry_run_and_the_kill_switch(ui, vault):
    assert ">Live<" in ui.get("/").text
    vault.set_frontmatter("3-settings/run.md", {"dry_run": True})
    (vault.root / "9-system/data").mkdir(parents=True, exist_ok=True)
    (vault.root / "9-system/data/kill-switch").write_text("on\n", encoding="utf-8")
    page = ui.get("/sources").text
    assert "Dry run" in page
    assert "Kill switch ON" in page


def test_a_settings_note_the_pipeline_refuses_shows_as_a_problem(ui, vault):
    (vault.root / "3-settings/sources.md").write_text("---\nsources: [\n---\n",
                                                      encoding="utf-8")
    page = ui.get("/")
    assert page.status_code == 200
    assert "Settings problem" in page.text
    assert "3-settings/sources.md" in page.text


def test_a_foreign_host_is_refused(ui):
    assert ui.get("/", headers={"host": "evil.example:8080"}).status_code == 403
    assert ui.get("/", headers={"host": "localhost:9999"}).status_code == 403
    assert ui.get("/", headers={"host": "127.0.0.1:8080"}).status_code == 200


def test_a_post_needs_htmx_and_the_own_origin(ui):
    assert ui.post("/").status_code == 403
    assert ui.post("/", headers={"HX-Request": "true",
                                 "Origin": "http://evil.example"}).status_code == 403
    assert ui.post("/", headers={"HX-Request": "true",
                                 "Origin": "http://localhost:9999"}).status_code == 403
    # Past the guards (no route takes a POST here yet).
    assert ui.post("/", headers={"HX-Request": "true",
                                 "Origin": "http://localhost:8080"}).status_code == 405
    assert ui.post("/", headers={"HX-Request": "true"}).status_code == 405


@pytest.mark.parametrize("path", ["/.env", "/2-profiles/identity.md",
                                  "/4-outbox/p-1/initial/message.md",
                                  "/2-profiles/menuisier/cv/source/cv--fr.md",
                                  "/static/%2E%2E/.env"])
def test_private_paths_are_never_served(ui, vault, path):
    vault.write_env({"SECRET": "s3cret"})
    vault.write_identity()
    page = ui.get(path)
    assert page.status_code in (403, 404)
    assert "s3cret" not in page.text and "Camille" not in page.text


def test_the_readers_refuse_a_private_path(vault):
    vault.write_identity()
    for private in (".env", layout.IDENTITY_NOTE, "4-outbox/p-1/initial/message.md",
                    "5-job-postings/../2-profiles/identity.md", "../outside.md"):
        with pytest.raises(data.PrivatePath):
            data.front(vault.root, private)


def test_no_page_reads_a_private_file(ui, vault, monkeypatch):
    vault.write_env({"SECRET": "s3cret"})
    vault.write_identity()
    read: list[str] = []
    real_open = builtins.open
    real_read_text = Path.read_text

    def spy_open(file, *args, **kwargs):
        read.append(str(file))
        return real_open(file, *args, **kwargs)

    def spy_read_text(self, *args, **kwargs):
        read.append(str(self))
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "read_text", spy_read_text)
    for path in SCREEN_PATHS:
        assert ui.get(path).status_code == 200
    root = vault.root.resolve()
    inside = [Path(name).resolve() for name in read
              if Path(name).resolve().is_relative_to(root)]
    assert inside, "the spy saw no read of the vault"
    assert not [path for path in inside if layout.is_private(path.relative_to(root).as_posix())]


def test_every_asset_comes_from_the_ui_itself(ui):
    page = ui.get("/").text
    links = re.findall(r'(?:src|href)="([^"]*)"', page)
    assert "/static/htmx.min.js" in links
    assert all(link.startswith(("/", "obsidian://")) for link in links), links
    for asset in ("/static/htmx.min.js", "/static/echarts.min.js", "/static/app.css"):
        assert ui.get(asset).status_code == 200
