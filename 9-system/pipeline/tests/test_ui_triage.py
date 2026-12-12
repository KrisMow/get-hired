"""The Triage screen: the tiles, the table of Postings in Triage as the Base shows
them (under the Profile filter, best first), the Label and Profile buttons that run
jobpipe-decide, and the side panel of the selected Posting."""

from __future__ import annotations

import re

HX = {"HX-Request": "true"}

# conftest's NOW is 2026-11-29T07:00:00Z.
P_TOP = "p-000000000001"
P_MID = "p-000000000002"
P_NEW = "p-000000000003"
P_OLD = "p-000000000004"
P_UNSCORED = "p-000000000005"
P_HYBRID = "p-000000000006"
P_ARCHIVED = "p-000000000007"
P_SHORT = "p-000000000008"


def _entry(score=0.6, unsure=(), must_cov=0.5, hard_miss=0, flags=None, gates=None,
           priority="same"):
    return {
        "score": score, "priority": score if priority == "same" else priority,
        "confidence": 0.9, "route": "triage", "archive_reason": None,
        "gates": gates if gates is not None else {"lead_role": 0.99, "vivier": 0.97},
        "unsure_gates": list(unsure), "score_answers": {}, "must_cov": must_cov,
        "hard_miss": hard_miss, "nice_cov": None, "flags": flags or {},
    }


def _posting(vault, pid: str, profile: str | None = "menuisier", *,
             profiles: dict | None = None, found_by: list | None = None,
             status: str = "to_triage", first_seen: str = "2026-11-28T08:00:00Z",
             label: str | None = None, events: list | None = None, body: str = "",
             **fields) -> None:
    judged = profiles if profiles is not None else {profile: _entry()} if profile else {}
    shown = judged.get(profile) or {}
    vault.write_note(f"5-job-postings/{pid}.md", {
        "id": pid, "url": f"https://jobs.example.org/{pid}",
        "sources": ["france_travail"],
        "found_by": found_by if found_by is not None else sorted(judged) or ["menuisier"],
        "first_seen": first_seen, "title": f"Job {pid[-1]}",
        "company_raw": f"Company {pid[-1]}", "poster_type": "direct",
        "location_raw": "31 - Toulouse", "remote": "unknown", "contract": "cdi",
        "salary_net_min": 1950, "salary_net_max": None,
        "text": f"The ad of {pid}: menuisier poseur, Toulouse.",
        "score": shown.get("score"), "priority": shown.get("priority"),
        "status": status, "profile": profile, "profiles": judged,
        "label": label, "label_source": None, "label_profile": None,
        "events": events if events is not None else
        [{"ts": first_seen, "type": "sighted", "detail": "france_travail"}],
        **fields,
    }, body)


def _rows(page: str) -> list[str]:
    return re.findall(r'<tr[^>]*data-posting="(p-[0-9a-f]{12})"', page)


def _row(page: str, pid: str) -> str:
    found = re.search(rf'<tr[^>]*data-posting="{pid}".*?</tr>', page, re.S)
    assert found, pid
    return found.group(0)


def _tile(page: str, testid: str) -> str:
    found = re.search(rf'data-testid="{testid}"[^>]*>([^<]*)<', page)
    assert found, testid
    return found.group(1).strip()


def _seed(vault) -> None:
    _posting(vault, P_TOP, profiles={"menuisier": _entry(0.66), "hybrid": _entry(0.41)})
    _posting(vault, P_MID, profiles={"menuisier": _entry(0.5)})
    # Same priority (none): the newer one first.
    _posting(vault, P_NEW, profiles={"menuisier": _entry(None, must_cov=None)},
             first_seen="2026-11-28T09:00:00Z")
    _posting(vault, P_OLD, profiles={"menuisier": _entry(None, must_cov=None)},
             first_seen="2026-11-20T09:00:00Z")
    # No Profile scored it; found by menuisier and hybrid.
    _posting(vault, P_UNSCORED, None, found_by=["hybrid", "menuisier"])
    _posting(vault, P_HYBRID, "hybrid", profiles={"hybrid": _entry(0.6)})
    _posting(vault, P_ARCHIVED, status="archived")
    _posting(vault, P_SHORT, status="shortlisted")


# ---------- The table ----------

def test_the_table_shows_the_postings_in_triage_best_first_as_the_base_does(ui, vault):
    _seed(vault)
    page = ui.get("/triage").text
    assert _rows(page) == [P_TOP, P_HYBRID, P_MID, P_NEW, P_UNSCORED, P_OLD]

    menuisier = ui.get("/triage", params={"profile": "menuisier"}).text
    # Its own Postings, and the unscored one it found (the Profile triage view).
    assert _rows(menuisier) == [P_TOP, P_MID, P_NEW, P_UNSCORED, P_OLD]
    hybrid = ui.get("/triage", params={"profile": "hybrid"}).text
    assert _rows(hybrid) == [P_HYBRID, P_UNSCORED]
    assert _rows(ui.get("/triage", params={"profile": "creative"}).text) == []


def test_a_row_shows_the_posting_fit_pay_and_other_profiles(ui, vault):
    _seed(vault)
    row = _row(ui.get("/triage").text, P_TOP)
    for shown in ("Job 1", "Company 1", "Toulouse", "direct", "0.66", "1 950"):
        assert shown in row, shown
    assert 'data-testid="other-scores"' in row and "hybrid 0.41" in row
    # The Profile select offers the Profiles that found it, its own chosen.
    assert re.search(r'<option value="menuisier" selected', row)
    assert '<option value="hybrid"' in row
    assert "31 - " not in row  # the department number is left out of the town


def test_why_in_triage_is_said_in_plain_words(ui, vault):
    _posting(vault, P_TOP, profiles={"menuisier": _entry(0.8, unsure=["lead_role"])})
    _posting(vault, P_MID, profiles={"menuisier": _entry(None, must_cov=None)})
    _posting(vault, P_NEW, profiles={"menuisier": _entry(0.72, hard_miss=3)})
    _posting(vault, P_OLD, profiles={"menuisier": _entry(0.5)})
    _posting(vault, P_UNSCORED, None, found_by=["hybrid", "menuisier"])
    page = ui.get("/triage").text

    def why(pid: str) -> str:
        found = re.search(r'data-testid="why"[^>]*>(.*?)</td>', _row(page, pid), re.S)
        assert found, pid
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", found.group(1))).strip()

    assert why(P_TOP) == "Jev unsure: lead role"
    assert why(P_MID) == "No score: no must-haves"
    assert why(P_NEW) == "3 must-haves missed"
    assert why(P_OLD) == "Fit between the lines"
    assert why(P_UNSCORED) == "Not scored: found by 2 Profiles"


def test_an_empty_triage_says_so(ui):
    page = ui.get("/triage").text
    assert _rows(page) == []
    assert "Nothing waits in Triage" in page


# ---------- The tiles ----------

def test_the_tiles_count_to_label_maybe_expiring_and_labelled_this_week(ui, vault):
    _posting(vault, P_TOP)  # to label
    _posting(vault, P_MID)  # to label
    # maybe, first seen by the sweep 6 days ago: archived as stale in 1 day
    _posting(vault, P_NEW, label="maybe", events=[
        {"ts": "2026-11-23T07:30:00Z", "type": "labelled", "detail": "maybe"}])
    # maybe, seen 2 days ago: 5 days left
    _posting(vault, P_OLD, label="maybe", events=[
        {"ts": "2026-11-27T07:30:00Z", "type": "labelled", "detail": "maybe"}])
    # labelled in the UI, not swept yet
    _posting(vault, P_UNSCORED, label="apply", events=[
        {"ts": "2026-11-28T10:00:00Z", "type": "decided", "detail": "label: none -> apply"}])
    # labelled no 3 days ago, archived since: still labelled this week
    _posting(vault, P_ARCHIVED, status="archived", label="no", events=[
        {"ts": "2026-11-26T07:30:00Z", "type": "labelled", "detail": "no"}])
    # labelled a month ago
    _posting(vault, P_SHORT, status="shortlisted", label="apply", events=[
        {"ts": "2026-10-26T07:30:00Z", "type": "labelled", "detail": "apply"}])
    _posting(vault, P_HYBRID, "hybrid", profiles={"hybrid": _entry()})  # to label

    page = ui.get("/triage").text
    assert _tile(page, "to-label") == "3"
    assert _tile(page, "maybe-expiring") == "1"
    assert _tile(page, "labelled-week") == "4"

    hybrid = ui.get("/triage", params={"profile": "hybrid"}).text
    assert _tile(hybrid, "to-label") == "1"
    assert _tile(hybrid, "maybe-expiring") == "0"
    assert _tile(hybrid, "labelled-week") == "0"


# ---------- The buttons ----------

def test_a_label_button_sets_the_label_through_jobpipe_decide(ui, vault):
    _seed(vault)
    answer = ui.post(f"/triage/{P_TOP}/label", data={"value": "apply"}, headers=HX)
    assert answer.status_code == 200
    assert vault.postings()[P_TOP]["label"] == "apply"
    assert vault.postings()[P_TOP]["events"][-1]["type"] == "decided"
    row = _row(answer.text, P_TOP)
    assert re.search(r'class="[^"]*\bchosen\b[^"]*"[^>]*value="apply"', row) or \
        re.search(r'value="apply"[^>]*class="[^"]*\bchosen\b', row)
    # The tiles come along, out of band.
    assert 'hx-swap-oob="true"' in answer.text
    assert _tile(answer.text, "to-label") == "5"

    ui.post(f"/triage/{P_TOP}/label", data={"value": "clear"}, headers=HX)
    assert vault.postings()[P_TOP]["label"] is None


def test_a_refused_label_shows_the_hint(ui, vault):
    _seed(vault)
    page = ui.get("/triage").text
    assert P_ARCHIVED not in page
    # The Posting left Triage since the page was shown.
    answer = ui.post(f"/triage/{P_ARCHIVED}/label", data={"value": "maybe"}, headers=HX)
    assert answer.status_code == 200
    assert "only while the Posting waits in Triage" in answer.text
    assert vault.postings()[P_ARCHIVED]["label"] is None


def test_an_unknown_label_or_posting_is_refused(ui, vault):
    _seed(vault)
    assert ui.post(f"/triage/{P_TOP}/label", data={"value": "yes"},
                   headers=HX).status_code == 400
    missing = ui.post("/triage/p-0000000000ff/label", data={"value": "no"}, headers=HX)
    assert "Pass the id of a Posting the vault holds" in missing.text
    assert ui.post("/triage/not-an-id/label", data={"value": "no"},
                   headers=HX).status_code == 404


def test_the_buttons_need_htmx(ui, vault):
    _seed(vault)
    assert ui.post(f"/triage/{P_TOP}/label", data={"value": "apply"}).status_code == 403
    assert vault.postings()[P_TOP]["label"] is None


def test_the_profile_select_switches_the_profile_through_jobpipe_decide(ui, vault):
    _seed(vault)
    answer = ui.post(f"/triage/{P_TOP}/profile", data={"slug": "hybrid"}, headers=HX)
    assert vault.postings()[P_TOP]["profile"] == "hybrid"
    row = _row(answer.text, P_TOP)
    # The row shows the new Profile's score at once, before the sweep moves it flat.
    assert "0.41" in row and "menuisier 0.66" in row
    assert re.search(r'<option value="hybrid" selected', row)


def test_a_refused_profile_switch_shows_the_hint(ui, vault):
    _seed(vault)
    answer = ui.post(f"/triage/{P_MID}/profile", data={"slug": "creative"}, headers=HX)
    assert "Pick one of the Profiles that found it" in answer.text
    assert vault.postings()[P_MID]["profile"] == "menuisier"


# ---------- The side panel ----------

def test_the_side_panel_shows_the_ad_gates_coverage_and_flags(ui, vault):
    _posting(vault, P_TOP, profiles={"menuisier": _entry(
        0.66, unsure=["too_senior"], must_cov=0.75, hard_miss=1,
        gates={"lead_role": 0.99, "vivier": 0.12, "too_senior": 0.5},
        flags={"heavy_physical": {"answer": 0.94, "version": 1},
               "family": {"answer": "menuisier_pose", "version": 1}})})
    panel = ui.get(f"/triage/{P_TOP}/panel").text
    assert "<html" not in panel  # an HTMX fragment
    assert f"The ad of {P_TOP}" in panel
    assert f'href="https://jobs.example.org/{P_TOP}"' in panel
    assert "obsidian://open?vault=vault&amp;file=5-job-postings%2Fp-000000000001.md" in panel
    gates = re.search(r'data-testid="gates".*?</table>', panel, re.S)
    assert gates
    gate_text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", gates.group(0)))
    assert "Lead role Yes" in gate_text
    assert "Too senior Unsure" in gate_text
    assert "CV collection No" in gate_text
    assert "75%" in panel and "1 missed" in panel
    assert "Heavy physical" in panel and "94%" in panel
    assert "menuisier pose" in panel


def test_the_page_opens_the_panel_of_the_row_asked_for_or_the_first(ui, vault):
    _seed(vault)
    first = ui.get("/triage").text
    assert re.search(r'id="triage-panel"[^>]*>.*?The ad of ' + P_TOP, first, re.S)
    chosen = ui.get("/triage", params={"row": P_MID}).text
    assert re.search(r'id="triage-panel"[^>]*>.*?The ad of ' + P_MID, chosen, re.S)
    assert ui.get("/triage/p-0000000000ff/panel").status_code == 404
