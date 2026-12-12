"""The Applications screen: the tiles and table of the Applications Base's views, under
the Profile filter; the side panel's timeline from the Application's events; and the
steps after sending (Mark sent, In discussion, Close), run through jobpipe-decide."""

from __future__ import annotations

import builtins
import re
from datetime import datetime, timezone
from pathlib import Path

from jobpipe import layout
from jobpipe.ui.shell import local_time

HTMX = {"HX-Request": "true", "Origin": "http://localhost:8080"}
# conftest's NOW is Sun 29 Nov 2026, 07:00 UTC.
SENT_20 = "2026-11-20T09:00:00Z"  # a Friday: 9 days ago, its Follow-up due on the 27th
SENT_27 = "2026-11-27T09:00:00Z"  # a Friday: 2 days ago, its Follow-up due on 4 Dec


def _pid(n: int) -> str:
    return f"p-{n:012x}"


def _posting(vault, pid: str, title: str, company: str) -> None:
    vault.write_note(f"5-job-postings/{pid}.md", {
        "id": pid, "title": title, "company_raw": company, "status": "shortlisted"})


def _application(vault, pid: str, profile: str, status: str, *, title: str | None = None,
                 company: str = "Atelier Bois", current: str = "initial",
                 drafts: list | None = None, events: list | None = None,
                 **fields) -> None:
    _posting(vault, pid, title or f"Job {pid[-2:]}", company)
    vault.write_note(f"6-job-applications/{pid}.md", {
        "posting": f"[[5-job-postings/{pid}]]", "posting_id": pid, "profile": profile,
        "channel": "form", "contact": None, "status": status, "outcome": None,
        "current_draft": current, "drafts": drafts if drafts is not None else [],
        "rejections": [], "rejection_reason": None, "warning": None, "send_pack": None,
        "cv_file": None, "cv_fallback": None,
        "events": events if events is not None else [
            {"ts": "2026-11-18T07:30:00Z", "type": "created", "detail": "score"}],
        **fields}, body="# Application\n")


def _sent(at: str = SENT_20) -> list[dict]:
    return [{"kind": "initial", "approved_at": "2026-11-19T07:30:00Z", "sent_at": at}]


def _seed(vault) -> None:
    """Applications in every status, under two Profiles."""
    _application(vault, _pid(1), "menuisier", "drafting", company="BTP Solutions")
    _application(vault, _pid(2), "menuisier", "to_approve", company="Charpente Plus")
    _application(vault, _pid(3), "menuisier", "approved", company="EcoHabitat",
                 drafts=[{"kind": "initial", "approved_at": "2026-11-28T07:30:00Z",
                          "sent_at": None}],
                 send_pack="4-outbox/p-000000000003/initial",
                 cv_file="2-profiles/menuisier/cv/cv--fr--v2--2026-11-25.pdf")
    _application(vault, _pid(4), "menuisier", "sent", company="ProBuild", drafts=_sent(),
                 cv_file="2-profiles/menuisier/cv/cv--fr--v2--2026-11-25.pdf")
    _application(vault, _pid(5), "hybrid", "sent", company="RenoExpert",
                 drafts=_sent(SENT_27))
    _application(vault, _pid(6), "hybrid", "followed_up", company="Domo",
                 current="follow_up",
                 drafts=[*_sent("2026-11-10T09:00:00Z"),
                         {"kind": "follow_up", "sent_at": "2026-11-18T09:00:00Z"}])
    _application(vault, _pid(7), "hybrid", "replied", company="Habitat Sud",
                 drafts=_sent())
    _application(vault, _pid(8), "menuisier", "in_discussion", company="Bois & Co",
                 drafts=_sent())
    _application(vault, _pid(9), "menuisier", "closed", company="Menuiz",
                 drafts=_sent(), outcome="rejected")
    _application(vault, _pid(10), "hybrid", "drafting", company="Toits",
                 current="follow_up",
                 drafts=[*_sent("2026-11-12T09:00:00Z"), {"kind": "follow_up"}])


def _tile(page: str, testid: str) -> str:
    found = re.search(rf'data-testid="{testid}"[^>]*>([^<]*)<', page)
    assert found, testid
    return found.group(1).strip()


def _tiles(page: str) -> list[str]:
    return [_tile(page, key) for key in ("tile-sent", "tile-awaiting", "tile-follow-ups",
                                         "tile-closed")]


def _rows(page: str) -> dict[str, str]:
    """Each table row's text (tags dropped, spaces squeezed), by Posting id."""
    found = {}
    for pid, html in re.findall(r'<tr id="row-(p-[0-9a-f]+)"[^>]*>(.*?)</tr>', page, re.S):
        found[pid] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()
    return found


def _panel(page: str) -> str:
    start = page.index('id="app-panel"')
    return page[start:page.index("<!-- /panel -->", start)]


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def test_an_empty_vault_shows_zeros_and_the_gdpr_footnote(ui):
    page = ui.get("/applications").text
    assert _tiles(page) == ["0", "0", "0", "0"]
    assert "No Application yet" in page
    assert "Recruiter data is wiped on close (GDPR)" in page


def test_the_tiles_follow_the_bases_views_for_all_and_one_profile(ui, vault):
    _seed(vault)
    page = ui.get("/applications").text
    # Sent: a Draft went out (4..9, 10); Awaiting reply: the Sent and Followed up
    # views (4, 5, 6); Follow-ups due: 4 (5 working days passed) and 10 (written,
    # not sent yet); Closed: the Closed view (9).
    assert _tiles(page) == ["7", "3", "2", "1"]
    assert len(_rows(page)) == 10

    menuisier = ui.get("/applications", params={"profile": "menuisier"}).text
    assert _tiles(menuisier) == ["3", "1", "1", "1"]
    assert set(_rows(menuisier)) == {_pid(n) for n in (1, 2, 3, 4, 8, 9)}
    assert f'href="/applications?profile=menuisier&amp;row={_pid(4)}"' in menuisier


def test_the_table_shows_job_company_profile_status_cv_days_follow_up_and_outcome(ui, vault):
    _seed(vault)
    rows = _rows(ui.get("/applications").text)
    assert rows[_pid(4)].split(" ")[:1] == ["Job"]
    assert "ProBuild" in rows[_pid(4)] and "menuisier" in rows[_pid(4)]
    assert "sent" in rows[_pid(4)] and "fr v2" in rows[_pid(4)]
    assert "9 days" in rows[_pid(4)] and "due now" in rows[_pid(4)]
    assert "2 days" in rows[_pid(5)] and "due Fri 04 Dec" in rows[_pid(5)]
    # The Base's Days since sent counts from the last Draft sent: the Follow-up.
    assert "11 days" in rows[_pid(6)] and "sent Wed 18 Nov" in rows[_pid(6)]
    assert "being written" in rows[_pid(10)]
    assert "waiting approval" in rows[_pid(2)]
    assert "rejected" in rows[_pid(9)]
    assert rows[_pid(1)].count("-") >= 3  # no CV, never sent, no outcome


def test_the_panel_timeline_follows_the_events_in_order(ui, vault):
    pid = _pid(4)
    events = [
        {"ts": "2026-11-18T07:30:00Z", "type": "created", "detail": "score"},
        {"ts": "2026-11-18T07:35:00Z", "type": "qa_failed", "detail": "initial draft, QA attempt 1"},
        {"ts": "2026-11-18T07:36:00Z", "type": "qa_passed", "detail": "initial draft, QA attempt 2"},
        {"ts": "2026-11-18T20:00:00Z", "type": "decided",
         "detail": "status: to_approve -> approved"},
        {"ts": "2026-11-19T07:30:00Z", "type": "send_pack_built", "detail": "initial draft"},
        {"ts": "2026-11-20T09:00:00Z", "type": "sent", "detail": "initial draft, sent by hand"},
    ]
    _application(vault, pid, "menuisier", "sent", title="Menuisier poseur", drafts=_sent(),
                 events=events)
    panel = _panel(ui.get("/applications", params={"row": pid}).text)
    assert "Menuisier poseur" in panel
    stages = re.findall(r'<li class="stage (done|todo)"[^>]*>\s*<span[^>]*></span>\s*'
                        r'<div><b>([^<]+)</b>', panel)
    assert stages == [("done", "Posting found"), ("done", "Draft"), ("done", "QA passed"),
                      ("done", "Approved"), ("done", "Send pack built"), ("done", "Sent"),
                      ("todo", "Follow-up"), ("todo", "Replied"), ("todo", "In discussion"),
                      ("todo", "Closed")]
    text = _text(panel)
    for ts in ("2026-11-18T07:30:00", "2026-11-18T07:35:00", "2026-11-18T20:00:00",
               "2026-11-19T07:30:00", "2026-11-20T09:00:00"):
        moment = datetime.fromisoformat(ts).replace(tzinfo=timezone.utc)
        assert local_time(moment) in text
    assert "due now" in text  # the Follow-up stage says when
    # Every event, oldest first.
    listed = re.findall(r'<li class="event"><time[^>]*>[^<]*</time> <b>([a-z_]+)</b>', panel)
    assert listed == [event["type"] for event in events]


def test_the_panel_names_and_links_the_send_pack_and_cv_without_reading_them(ui, vault,
                                                                             monkeypatch):
    _seed(vault)
    pack = vault.root / "4-outbox/p-000000000003/initial"
    pack.mkdir(parents=True)
    (pack / "message.md").write_text("Bonjour, SECRET-LETTER", encoding="utf-8")
    cv = vault.root / "2-profiles/menuisier/cv/cv--fr--v2--2026-11-25.pdf"
    cv.write_bytes(b"%PDF SECRET-CV")
    read: list[str] = []
    real_open, real_read_text = builtins.open, Path.read_text

    def spy_open(file, *args, **kwargs):
        read.append(str(file))
        return real_open(file, *args, **kwargs)

    def spy_read_text(self, *args, **kwargs):
        read.append(str(self))
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(Path, "read_text", spy_read_text)
    page = ui.get("/applications", params={"row": _pid(3)}).text
    panel = _panel(page)
    assert "SECRET" not in page
    assert "message.md" in panel and "cv--fr--v2--2026-11-25.pdf" in panel
    assert ("obsidian://open?vault=vault&amp;file=4-outbox%2Fp-000000000003%2Finitial"
            "%2Fmessage.md") in panel
    assert "file=2-profiles%2Fmenuisier%2Fcv%2Fcv--fr--v2--2026-11-25.pdf" in panel
    assert f"file=6-job-applications%2F{_pid(3)}.md" in panel  # Open in Obsidian
    root = vault.root.resolve()
    inside = [Path(name).resolve().relative_to(root).as_posix() for name in read
              if Path(name).resolve().is_relative_to(root)]
    assert inside and not [name for name in inside if layout.is_private(name)]


def test_only_the_steps_the_status_allows_are_offered(ui, vault):
    _seed(vault)

    def actions(n: int) -> list[str]:
        panel = _panel(ui.get("/applications", params={"row": _pid(n)}).text)
        return re.findall(r'name="action" value="([a-z-]+)"', panel)

    assert actions(3) == ["sent"]  # approved
    assert actions(4) == ["in-discussion", "close"]  # sent
    assert actions(7) == ["in-discussion", "close"]  # replied
    assert actions(8) == ["close"]  # in discussion
    for n in (1, 2, 9, 10):  # drafting, to approve, closed
        assert actions(n) == []
    panel = _panel(ui.get("/applications", params={"row": _pid(4)}).text)
    for outcome in ("offer", "rejected", "no_reply", "withdrawn"):
        assert f'value="{outcome}"' in panel


def test_the_panel_follows_the_profile_filter(ui, vault):
    _seed(vault)
    page = ui.get("/applications", params={"row": _pid(5), "profile": "menuisier"}).text
    assert _pid(5) not in _panel(page)
    # With no row asked for, the first row of the table is shown.
    page = ui.get("/applications", params={"profile": "hybrid"}).text
    first = next(iter(_rows(page)))
    assert first in _panel(page)


def test_mark_sent_runs_jobpipe_decide_and_rerenders_the_row_and_panel(ui, vault):
    _seed(vault)
    pid = _pid(3)
    answer = ui.post(f"/applications/{pid}/decide", data={"action": "sent"}, headers=HTMX)
    assert answer.status_code == 200
    assert vault.note(vault.root / f"6-job-applications/{pid}.md")["status"] == "sent"
    assert "Marked sent" in answer.text and "next run" in answer.text
    row = re.search(rf'<tr id="row-{pid}"[^>]*hx-swap-oob="true"', answer.text)
    assert row, "the row is swapped in too"
    assert "sent" in _rows(answer.text)[pid]
    assert re.findall(r'name="action" value="([a-z-]+)"', answer.text) == \
        ["in-discussion", "close"]
    assert 'id="tiles" hx-swap-oob="true"' in answer.text


def test_close_sets_the_outcome(ui, vault):
    _seed(vault)
    pid = _pid(8)
    answer = ui.post(f"/applications/{pid}/decide",
                     data={"action": "close", "outcome": "offer"}, headers=HTMX)
    assert answer.status_code == 200
    note = vault.note(vault.root / f"6-job-applications/{pid}.md")
    assert (note["status"], note["outcome"]) == ("closed", "offer")
    assert "offer" in _rows(answer.text)[pid]


def test_a_refused_step_shows_the_commands_detail_and_hint(ui, vault):
    _seed(vault)
    pid = _pid(1)  # drafting, as when the page was shown before a Follow-up began
    before = (vault.root / f"6-job-applications/{pid}.md").read_text(encoding="utf-8")
    answer = ui.post(f"/applications/{pid}/decide", data={"action": "sent"}, headers=HTMX)
    assert answer.status_code == 200
    text = _text(answer.text)
    assert "sent is allowed only from approved" in text
    assert "Refresh: the Application may have moved on" in text
    assert (vault.root / f"6-job-applications/{pid}.md").read_text(encoding="utf-8") == before

    answer = ui.post(f"/applications/{_pid(4)}/decide", data={"action": "close"},
                     headers=HTMX)
    assert "close needs an --outcome" in _text(answer.text)

    # Asking for what the note already says changes nothing.
    answer = ui.post(f"/applications/{_pid(4)}/decide", data={"action": "sent"},
                     headers=HTMX)
    assert "Nothing to change" in _text(answer.text)


def test_a_step_needs_htmx_a_known_application_and_a_known_action(ui, vault):
    _seed(vault)
    assert ui.post(f"/applications/{_pid(3)}/decide", data={"action": "sent"}).status_code \
        == 403
    assert ui.post("/applications/p-ffffffffffff/decide", data={"action": "sent"},
                   headers=HTMX).status_code == 404
    assert ui.post("/applications/..%2F.env/decide", data={"action": "sent"},
                   headers=HTMX).status_code in (403, 404)
    assert ui.post(f"/applications/{_pid(3)}/decide", data={"action": "approve"},
                   headers=HTMX).status_code == 400
    assert vault.note(vault.root / f"6-job-applications/{_pid(3)}.md")["status"] == \
        "approved"
