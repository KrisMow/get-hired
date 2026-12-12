"""Once a day the Candidate gets one digest email: what waits in Triage, in
Approval and in Replies, grouped by Profile, with links into the vault. It only notifies: it decides nothing, and it
goes to the Candidate's own address only, through the Gmail adapter.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from conftest import IDENTITY

DIGEST = "jobpipe.tools.send_digest"
DAY = "2026-11-29"  # the day of conftest's NOW


def _write_note(path: Path, front: dict, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    dumped = yaml.safe_dump(front, allow_unicode=True, sort_keys=False)
    path.write_text(f"---\n{dumped}---\n{body}", encoding="utf-8", newline="\n")


def _posting(vault, pid: str, title: str, company: str, status: str = "to_triage",
             **fields) -> None:
    _write_note(vault.root / "5-job-postings" / f"{pid}.md", {
        "id": pid, "title": title, "company_raw": company, "status": status, **fields,
    })


def _application(vault, pid: str, title: str, company: str, status: str = "to_approve",
                  flagged: bool = False, **fields) -> None:
    _posting(vault, pid, title, company, status="shortlisted")
    _write_note(vault.root / "6-job-applications" / f"{pid}.md", {
        "posting": f"[[5-job-postings/{pid}]]", "posting_id": pid, "profile": "menuisier",
        "channel": "form",
        "contact": None, "status": status, "outcome": None, "current_draft": "initial",
        "drafts": [{"kind": "initial", "format": "form_field", "qa_attempts": 3 if flagged else 1,
                    "qa_flagged": flagged}],
        "rejections": [], "send_pack": None, "events": [], **fields,
    }, f"# Application: {title}\n")


def _gmail(vault, status: int = 200) -> tuple[dict[str, str], Path]:
    """A recorded Gmail that accepts the send; returns the env and the file where the
    fake adapter keeps every message it was asked to send."""
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    (recordings / "gmail").mkdir(parents=True)
    (recordings / "gmail" / "send.json").write_text(
        json.dumps({"status": status, "body": {"id": "<digest@example>"}}), encoding="utf-8")
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings)}, recordings / "gmail" / "send.calls.jsonl"


def _sent(outbox: Path) -> list[dict]:
    if not outbox.is_file():
        return []
    return [json.loads(line) for line in outbox.read_text(encoding="utf-8").splitlines()]


def _digest(vault, env: dict | None = None, expect: int = 0):
    run = vault.run(DIGEST, env=env)
    assert run.exit_code == expect, run.stdout + run.stderr
    return run


def _digest_note(vault) -> Path:
    return vault.root / "9-system/digests" / f"{DAY}.md"


def _live(env: dict[str, str]) -> dict[str, str]:
    return {**env, "JOBPIPE_DRY_RUN": "0"}


def test_the_digest_lists_triage_and_approval_with_links_into_the_vault(vault):
    vault.write_identity()
    _posting(vault, "p-make", "Intégrateur Make", "Violette Conseil", score=0.81)
    _posting(vault, "p-n8n", "Développeur n8n", "Garonne Logistique", score=0.64)
    _posting(vault, "p-old", "Archivé", "Ailleurs", status="archived")
    _application(vault, "a-rpa", "Consultant RPA", "Brique Rose")
    _application(vault, "a-done", "Déjà envoyé", "Autre", status="sent")
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    text = message["text"]
    assert "Triage (2)" in text and "Approval (1)" in text
    assert "Intégrateur Make" in text and "Violette Conseil" in text
    assert "Développeur n8n" in text and "Consultant RPA" in text
    assert "Archivé" not in text and "Déjà envoyé" not in text
    assert "obsidian://open?vault=vault&file=5-job-postings%2Fp-make.md" in text
    assert "obsidian://open?vault=vault&file=6-job-applications%2Fa-rpa.md" in text
    assert 'href="obsidian://open?vault=vault&amp;file=6-job-applications%2Fa-rpa.md"' in message["html"]
    assert "2 in Triage, 1 in Approval" in message["subject"]
    data = run.body["data"]
    assert data["triage"] == ["p-make", "p-n8n"]
    assert data["approval"] == ["a-rpa"]
    assert data["sent"] is True
    note = _digest_note(vault).read_text(encoding="utf-8")
    assert "[[5-job-postings/p-make|Intégrateur Make]]" in note
    assert "[[6-job-applications/a-rpa|Consultant RPA]]" in note
    assert vault.note(_digest_note(vault))["sent_at"] == "2026-11-29T07:00:00Z"


def test_the_digest_goes_only_to_the_candidates_address(vault):
    vault.write_identity()
    _application(vault, "a-rpa", "Consultant RPA", "Brique Rose",
                 contact={"name": "Claire", "email": "claire@brique.example", "verified": "valid"})
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    assert message["to"] == [IDENTITY["email"]]
    assert "claire@brique.example" not in json.dumps(message)
    assert IDENTITY["email"] not in run.stdout  # the agent never sees the address


def test_a_flagged_draft_and_a_same_employer_warning_stand_out(vault):
    vault.write_identity()
    _application(vault, "a-flag", "Consultant RPA", "Brique Rose", flagged=True)
    _application(vault, "a-twin", "Intégrateur Make", "Violette Conseil")
    _application(vault, "a-other", "Intégrateur Make (H/F)", "Cabinet Ailleurs", status="drafting")
    for pid in ("a-twin", "a-other"):
        vault.set_frontmatter(f"5-job-postings/{pid}.md", {"company_siren": "552100554"})
    _application(vault, "a-calm", "Développeur n8n", "Garonne Logistique")
    warned = vault.run("jobpipe.tools.process_approvals")  # the same-Employer warning
    assert warned.body["data"]["warnings"] == {"a-twin": ["a-other"]}, warned.stdout
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    flagged, twin, calm = (message["text"].split(f"- {title}")[1].split("\n- ")[0]
                           for title in ("Consultant RPA", "Intégrateur Make", "Développeur n8n"))
    assert "E507" in flagged
    assert "Same Employer (SIREN 552100554)" in twin and "E507" not in twin
    assert "E507" not in calm and "warning" not in calm
    assert "E507" in message["html"] and "SIREN 552100554" in message["html"]
    assert "1 flagged" in message["subject"] and "1 warning" in message["subject"]
    assert (run.body["data"]["flagged"], run.body["data"]["warnings"]) == (1, 1)
    note = _digest_note(vault).read_text(encoding="utf-8")
    assert "E507" in note and "SIREN 552100554" in note


def test_a_draft_flagged_by_the_qa_loop_is_shown_flagged(vault):
    from test_write_draft import BANNED, _application as drafting, _draft, _write

    pid = drafting(vault)
    for _ in range(3):
        _write(vault, pid, _draft(vault, text=BANNED))
    env, outbox = _gmail(vault)

    _digest(vault, _live(env))

    [message] = _sent(outbox)
    assert "Approval (1)" in message["text"]
    assert "E507" in message["text"]


def test_a_draft_flagged_because_jev_was_unsure_says_which_check(vault):
    from test_jev_qa import _good, _jev
    from test_write_draft import _application as drafting, _draft, _write

    pid = drafting(vault)
    _write(vault, pid, _draft(vault), env=_jev(vault, pid, _good(sendable_anywhere=0.5)))
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    assert "Jev was unsure" in message["text"] and "not generic" in message["text"]
    assert "E507" not in message["text"]
    assert run.body["data"]["flagged"] == 1


def test_in_dry_run_the_digest_is_written_but_not_sent(vault):
    vault.write_identity()
    _posting(vault, "p-make", "Intégrateur Make", "Violette Conseil")
    env, outbox = _gmail(vault)

    run = _digest(vault, {**env, "JOBPIPE_DRY_RUN": "1"})

    assert _sent(outbox) == []
    assert run.body["data"]["dry_run"] is True
    assert run.body["data"]["sent"] is False
    note = vault.note(_digest_note(vault))
    assert note["dry_run"] is True and note["sent_at"] is None
    assert "Intégrateur Make" in _digest_note(vault).read_text(encoding="utf-8")


def test_an_empty_queue_still_gets_a_short_digest(vault):
    vault.write_identity()
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    assert "0 in Triage, 0 in Approval" in message["subject"]
    assert "Nothing is waiting" in message["text"]
    assert run.body["data"]["sent"] is True
    assert "Nothing is waiting" in _digest_note(vault).read_text(encoding="utf-8")


def test_only_one_digest_is_sent_a_day(vault):
    vault.write_identity()
    env, outbox = _gmail(vault)
    _digest(vault, _live(env))

    again = _digest(vault, _live(env))

    assert len(_sent(outbox)) == 1
    assert again.body["data"]["already_sent"] is True
    tomorrow = _digest(vault, {**_live(env), "JOBPIPE_NOW": "2026-11-30T07:00:00+00:00"})
    assert tomorrow.body["data"]["sent"] is True
    assert len(_sent(outbox)) == 2


def test_the_digest_changes_no_posting_or_application(vault):
    vault.write_identity()
    _posting(vault, "p-make", "Intégrateur Make", "Violette Conseil", label="apply")
    _application(vault, "a-rpa", "Consultant RPA", "Brique Rose", flagged=True)
    notes = sorted([*(vault.root / "5-job-postings").glob("*.md"),
                    *(vault.root / "6-job-applications").glob("*.md")])
    before = {path: path.read_bytes() for path in notes}
    env, _ = _gmail(vault)

    _digest(vault, _live(env))

    assert {path: path.read_bytes() for path in notes} == before


def test_no_digest_is_sent_while_the_kill_switch_is_on(vault):
    vault.write_identity()
    (vault.root / "9-system/data").mkdir(parents=True, exist_ok=True)
    (vault.root / "9-system/data" / "kill-switch").write_text("", encoding="utf-8")
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env), expect=3)

    assert run.body["code"] == "E606"
    assert _sent(outbox) == []


def test_without_the_candidates_address_nothing_is_sent(vault):
    vault.write_identity({"first_name": "Camille", "last_name": "Durand"})
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env), expect=5)

    assert run.body["code"] == "E003"
    assert _sent(outbox) == []
    assert _digest_note(vault).is_file()  # still written, for the vault


def test_a_refused_gmail_login_is_e604(vault):
    vault.write_identity()
    env, _ = _gmail(vault, status=401)

    run = _digest(vault, _live(env), expect=4)

    assert run.body["code"] == "E604"
    assert vault.note(_digest_note(vault))["sent_at"] is None


# Grouped by Profile (spec user story 39)

def _section(text: str, heading: str) -> str:
    """The digest text from a Profile heading to the next one."""
    after = text.split(f"== {heading}")[1]
    return after.split("\n== ")[0]


def test_the_digest_groups_what_waits_by_profile(vault):
    vault.write_identity()
    _posting(vault, "p-make", "Intégrateur Make", "Violette Conseil", profile="hybrid", score=0.8)
    _posting(vault, "p-atelier", "Menuisier atelier", "Bois Doré", profile="menuisier")
    _application(vault, "a-rpa", "Consultant RPA", "Brique Rose", profile="hybrid")
    _application(vault, "a-pose", "Poseur agenceur", "Chêne Clair")  # menuisier
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    hybrid = _section(message["text"], "hybrid")
    menuisier = _section(message["text"], "menuisier")
    assert "Intégrateur Make" in hybrid and "Consultant RPA" in hybrid
    assert "Menuisier atelier" not in hybrid and "Poseur agenceur" not in hybrid
    assert "Menuisier atelier" in menuisier and "Poseur agenceur" in menuisier
    assert "Intégrateur Make" not in menuisier
    assert "== creative" not in message["text"]  # nothing waits for it
    assert "2 in Triage, 2 in Approval" in message["subject"]
    assert run.body["data"]["profiles"] == {
        "hybrid": {"triage": ["p-make"], "approval": ["a-rpa"], "replies": []},
        "menuisier": {"triage": ["p-atelier"], "approval": ["a-pose"], "replies": []},
    }
    note = _digest_note(vault).read_text(encoding="utf-8")
    assert note.index("## hybrid") < note.index("[[5-job-postings/p-make|") < note.index(
        "## menuisier") < note.index("[[5-job-postings/p-atelier|")
    assert "<h3>hybrid" in message["html"] and "<h3>menuisier" in message["html"]


def test_a_paused_profile_with_open_applications_still_appears(vault):
    vault.write_identity()  # the fixture's creative Profile is paused
    _application(vault, "a-affiche", "Graphiste affiche", "Atelier Pop", profile="creative")
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    assert "Graphiste affiche" in _section(message["text"], "creative (paused)")
    assert run.body["data"]["profiles"] == {"creative": {"triage": [], "approval": ["a-affiche"],
                                                           "replies": []}}
    assert "## creative (paused)" in _digest_note(vault).read_text(encoding="utf-8")


def test_postings_with_no_profile_yet_come_last(vault):
    vault.write_identity()
    _posting(vault, "p-open", "Poste ouvert", "Partout", profile=None, score=0.9)
    _posting(vault, "p-make", "Intégrateur Make", "Violette Conseil", profile="hybrid")
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    text = message["text"]
    assert text.index("== hybrid") < text.index("== no Profile yet") < text.index("Poste ouvert")
    assert "Poste ouvert" not in _section(text, "hybrid")
    assert run.body["data"]["triage"] == ["p-open", "p-make"]
    assert list(run.body["data"]["profiles"]) == ["hybrid"]


def test_replies_and_follow_ups_wait_under_their_profile(vault):
    vault.write_identity()
    _application(vault, "a-reply", "Consultant RPA", "Brique Rose", status="replied",
                 profile="hybrid")
    _application(vault, "a-relance", "Intégrateur Make", "Violette Conseil", profile="hybrid",
                 current_draft="follow_up",
                 drafts=[{"kind": "initial", "format": "email", "qa_attempts": 1},
                         {"kind": "follow_up", "format": "email", "qa_attempts": 1}])
    _application(vault, "a-wait", "Poseur agenceur", "Chêne Clair", status="sent")
    env, outbox = _gmail(vault)

    run = _digest(vault, _live(env))

    [message] = _sent(outbox)
    hybrid = _section(message["text"], "hybrid")
    assert "Approval (1)" in hybrid and "Replies (1)" in hybrid
    assert "follow-up Draft" in hybrid.split("- Intégrateur Make")[1]
    assert "Consultant RPA" in hybrid.split("Replies (1)")[1]
    assert "Poseur agenceur" not in message["text"]  # sent, nothing to do yet
    assert "1 replied" in message["subject"]
    assert run.body["data"]["replies"] == ["a-reply"]
    assert run.body["data"]["profiles"] == {
        "hybrid": {"triage": [], "approval": ["a-relance"], "replies": ["a-reply"]}}
    note = _digest_note(vault)
    assert "### Replies (1)" in note.read_text(encoding="utf-8")
    assert vault.note(note)["replies"] == 1


def test_each_profiles_triage_opens_that_profiles_own_triage_view(vault):
    vault.write_identity()
    _posting(vault, "p-make", "Intégrateur Make", "Violette Conseil", profile="hybrid")
    _posting(vault, "p-open", "Poste ouvert", "Partout", profile=None)
    env, outbox = _gmail(vault)

    _digest(vault, _live(env))

    [message] = _sent(outbox)
    hybrid = _section(message["text"], "hybrid")
    assert "file=2-profiles%2Fhybrid%2Ftriage.md" in hybrid
    assert "job-postings.base" not in hybrid
    # Postings no Profile has scored yet are in the combined view only
    assert "file=1-bases%2Fjob-postings.base" in _section(message["text"], "no Profile yet")
    note = _digest_note(vault).read_text(encoding="utf-8")
    assert "Open: [[2-profiles/hybrid/triage.md]]" in note


def test_while_privacy_is_unenforced_every_digest_says_so(vault):
    vault.write_identity()
    vault.set_frontmatter("3-settings/run.md", {"agent_privacy": "unenforced"})
    env, outbox = _gmail(vault)

    _digest(vault, _live(env))

    [message] = _sent(outbox)
    assert "Privacy is not enforced" in message["text"]
    assert "Privacy is not enforced" in message["html"]
    assert "Privacy is not enforced" in _digest_note(vault).read_text(encoding="utf-8")
