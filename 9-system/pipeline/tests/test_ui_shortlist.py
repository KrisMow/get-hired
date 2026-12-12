"""The Shortlist screen: the Postings the scorer shortlisted on its own, never those
an `apply` Label shortlisted through Manual Triage, with where their Application
stands."""

from __future__ import annotations

import re

from test_ui_triage import _posting, _rows, _tile

P_DIRECT = "p-00000000000a"
P_VIA_TRIAGE = "p-00000000000b"
P_IN_TRIAGE = "p-00000000000c"
P_OTHER_PROFILE = "p-00000000000d"


def _scored(ts: str, route: str = "draft") -> dict:
    return {"ts": ts, "type": "scored", "detail": route}


def test_only_postings_shortlisted_by_their_score_are_listed(ui, vault):
    _posting(vault, P_DIRECT, status="shortlisted",
             events=[_scored("2026-11-28T08:00:00Z")])
    _posting(vault, P_VIA_TRIAGE, status="shortlisted", label="apply",
             events=[_scored("2026-11-27T08:00:00Z", "triage"),
                     {"ts": "2026-11-28T06:00:00Z", "type": "shortlisted",
                      "detail": "triage"}])
    _posting(vault, P_IN_TRIAGE)
    _posting(vault, P_OTHER_PROFILE, profile="hybrid", status="shortlisted",
             events=[_scored("2026-11-20T08:00:00Z")])
    vault.write_note(f"6-job-applications/{P_DIRECT}.md",
                     {"posting_id": P_DIRECT, "profile": "menuisier",
                      "status": "to_approve"})

    page = ui.get("/shortlist").text
    assert _rows(page) == [P_DIRECT, P_OTHER_PROFILE]
    assert _tile(page, "shortlisted") == "2"
    assert _tile(page, "this-week") == "1"
    assert _tile(page, "no-draft-yet") == "1"
    direct = re.search(rf'data-posting="{P_DIRECT}".*?</tr>', page, re.S).group(0)
    assert "waiting approval" in direct and f"/approvals?row={P_DIRECT}" in direct

    assert _rows(ui.get("/shortlist", params={"profile": "menuisier"}).text) == [P_DIRECT]
    panel = ui.get(f"/shortlist/{P_DIRECT}/panel", headers={"HX-Request": "true"}).text
    assert f"The ad of {P_DIRECT}" in panel
