"""jobpipe-decide sets the properties the user guide has the Candidate type in Obsidian
(a Posting's `label` and Triage `profile`, an Application's `status`,
`rejection_reason` and `outcome`), so the web UI never edits a note itself. It only
sets them: the Triage sweep and process_approvals act on them as on a hand edit."""

from __future__ import annotations

import multiprocessing
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from conftest import SKILLS_DIR, Vault, _find_fixture_vault
from jobpipe import notes, postings
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import PostingStore
from jobpipe.sightings import normalise
from jobpipe.state import State
from jobpipe.tools import decide
from test_process_approvals import PROCESS, _set_status, _to_approve
from test_triage_sweep import SIGHTING, _label, _posting, _sweep
from test_write_draft import _application

DECIDE = "jobpipe.tools.decide"


def _decide(vault, *args: str):
    return vault.run(DECIDE, *args)


def _posting_path(vault, pid: str) -> Path:
    return vault.root / "5-job-postings" / f"{pid}.md"


def _application_path(vault, pid: str) -> Path:
    return vault.root / "6-job-applications" / f"{pid}.md"


def _split(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("---", 2)
    return yaml.safe_load(front), body


def _assert_only(before: tuple[dict, str], path: Path, owned: set[str]) -> dict:
    """The note changed only in `owned` and one appended `decided` event: the body is
    the same bytes, every other property the same value in the same order."""
    front_before, body_before = before
    front, body = _split(path)
    assert body == body_before
    assert [key for key in front if key not in owned] == \
        [key for key in front_before if key not in owned]
    for key in front_before:
        if key not in owned and key != "events":
            assert front[key] == front_before[key], key
    events_before = front_before.get("events") or []
    assert front["events"][:len(events_before)] == events_before
    [added] = front["events"][len(events_before):]
    assert added["type"] == "decided"
    return front


def _refused(run, code: str, *allowed: str) -> None:
    assert run.exit_code != 0, run.stdout
    body = run.body
    assert body["code"] == code
    for word in allowed:
        assert word in body["detail"] + (body["hint"] or ""), (word, body)


# --- Labels ---------------------------------------------------------------------


def test_a_label_sets_only_the_label_and_an_event(vault):
    pid = _posting(vault)
    path = _posting_path(vault, pid)
    before = _split(path)

    run = _decide(vault, "label", "--posting-id", pid, "apply")

    assert run.exit_code == 0, run.stdout + run.stderr
    front = _assert_only(before, path, {"label"})
    assert front["label"] == "apply"
    assert front["events"][-1]["detail"] == "label: none -> apply"
    assert run.body["data"] == {
        "posting_id": pid, "note": f"5-job-postings/{pid}.md", "decision": "label",
        "changed": True, "changes": [{"property": "label", "old": None, "new": "apply"}],
        "acted_on_by": "jobpipe-triage-sweep",
    }


def test_clear_removes_the_label(vault):
    pid = _posting(vault)
    _label(vault, pid, "maybe")
    path = _posting_path(vault, pid)
    before = _split(path)

    run = _decide(vault, "label", "--posting-id", pid, "clear")

    assert run.exit_code == 0, run.stdout
    assert _assert_only(before, path, {"label"})["label"] is None
    assert run.body["data"]["changes"] == [{"property": "label", "old": "maybe", "new": None}]


def test_the_same_label_again_changes_nothing(vault):
    pid = _posting(vault)
    _decide(vault, "label", "--posting-id", pid, "maybe")
    text = _posting_path(vault, pid).read_text(encoding="utf-8")

    run = _decide(vault, "label", "--posting-id", pid, "maybe")

    assert run.exit_code == 0, run.stdout
    assert run.body["data"]["changed"] is False
    assert run.body["data"]["changes"] == []
    assert _posting_path(vault, pid).read_text(encoding="utf-8") == text


def test_a_label_on_a_posting_out_of_triage_is_refused_and_the_note_untouched(vault):
    pid = _posting(vault)
    _label(vault, pid, "no")
    _sweep(vault)  # archived as bad_fit
    text = _posting_path(vault, pid).read_text(encoding="utf-8")

    run = _decide(vault, "label", "--posting-id", pid, "apply")

    _refused(run, "E005", "archived", "to_triage")
    assert run.body["posting_id"] == pid
    assert _posting_path(vault, pid).read_text(encoding="utf-8") == text


def test_an_unknown_label_is_refused_naming_the_labels(vault):
    pid = _posting(vault)
    text = _posting_path(vault, pid).read_text(encoding="utf-8")

    run = _decide(vault, "label", "--posting-id", pid, "yes")

    _refused(run, "E002", "apply", "maybe", "no", "clear")
    assert _posting_path(vault, pid).read_text(encoding="utf-8") == text


def test_an_unknown_posting_is_refused(vault):
    run = _decide(vault, "label", "--posting-id", "p-000000000000", "apply")

    _refused(run, "E002", "p-000000000000")
    assert run.body["param"] == "posting_id"


def test_a_posting_id_that_is_not_one_is_refused_before_any_path_is_read(vault):
    run = _decide(vault, "label", "--posting-id", "../3-settings/run", "apply")

    _refused(run, "E002")
    assert run.body["param"] == "posting_id"


def test_a_decided_label_is_swept_as_one_typed_by_hand(vault, twin):
    by_hand, decided = _posting(twin), _posting(vault)
    _label(twin, by_hand, "apply", "menuisier")
    assert _decide(vault, "profile", "--posting-id", decided, "menuisier").exit_code == 0
    assert _decide(vault, "label", "--posting-id", decided, "apply").exit_code == 0

    _sweep(twin), _sweep(vault)

    assert by_hand == decided  # the same URL, so the same Posting
    assert _without_decided(vault.postings()[decided]) == twin.postings()[by_hand]
    assert (_application_path(vault, decided).read_text(encoding="utf-8")
            == _application_path(twin, by_hand).read_text(encoding="utf-8"))


# --- Profiles -------------------------------------------------------------------


def test_the_profile_switches_to_one_that_found_the_posting(vault):
    pid = _posting(vault)  # found by both enabled Profiles: hybrid and menuisier
    path = _posting_path(vault, pid)
    before = _split(path)

    run = _decide(vault, "profile", "--posting-id", pid, "hybrid")

    assert run.exit_code == 0, run.stdout + run.stderr
    assert _assert_only(before, path, {"profile"})["profile"] == "hybrid"
    assert run.body["data"]["changes"] == [{"property": "profile", "old": None, "new": "hybrid"}]


def test_a_profile_that_did_not_find_the_posting_is_refused_naming_those_that_did(vault):
    pid = _posting(vault)
    text = _posting_path(vault, pid).read_text(encoding="utf-8")

    for slug in ("creative", "nobody"):
        run = _decide(vault, "profile", "--posting-id", pid, slug)

        _refused(run, "E005", slug, "hybrid", "menuisier")
        assert _posting_path(vault, pid).read_text(encoding="utf-8") == text


def test_a_profile_switch_on_a_shortlisted_posting_is_refused(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")
    _sweep(vault)
    text = _posting_path(vault, pid).read_text(encoding="utf-8")

    run = _decide(vault, "profile", "--posting-id", pid, "hybrid")

    _refused(run, "E005", "shortlisted", "to_triage")
    assert _posting_path(vault, pid).read_text(encoding="utf-8") == text


# --- Applications ---------------------------------------------------------------


def test_approve_sets_only_the_status_and_an_event(vault):
    pid = _to_approve(vault)
    path = _application_path(vault, pid)
    before = _split(path)

    run = _decide(vault, "application", "--posting-id", pid, "approve")

    assert run.exit_code == 0, run.stdout + run.stderr
    assert _assert_only(before, path, {"status"})["status"] == "approved"
    assert run.body["data"] == {
        "posting_id": pid, "note": f"6-job-applications/{pid}.md", "decision": "application",
        "changed": True,
        "changes": [{"property": "status", "old": "to_approve", "new": "approved"}],
        "acted_on_by": "jobpipe-process-approvals",
    }


@pytest.mark.parametrize("action, reason", [("reject-bad-draft", "bad_draft"),
                                            ("reject-bad-fit", "bad_fit")])
def test_a_rejection_sets_only_the_rejection_reason(vault, action, reason):
    pid = _to_approve(vault)
    path = _application_path(vault, pid)
    before = _split(path)

    run = _decide(vault, "application", "--posting-id", pid, action)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert _assert_only(before, path, {"rejection_reason"})["rejection_reason"] == reason


def test_a_rejection_not_acted_on_yet_can_be_undone(vault):
    pid = _to_approve(vault)
    path = _application_path(vault, pid)
    _decide(vault, "application", "--posting-id", pid, "reject-bad-draft")
    before = _split(path)

    run = _decide(vault, "application", "--posting-id", pid, "undo-reject")

    assert run.exit_code == 0, run.stdout + run.stderr
    assert _assert_only(before, path, {"rejection_reason"})["rejection_reason"] is None


def test_switching_a_scored_posting_shows_the_new_profiles_score_at_once(vault):
    pid = _posting(vault)
    path = _posting_path(vault, pid)
    front, body = _split(path)
    front["profile"] = "menuisier"
    front["profiles"] = {"menuisier": {"score": 0.8, "priority": 0.8},
                         "hybrid": {"score": 0.4, "priority": 0.4}}
    path.write_text("---\n" + yaml.safe_dump(front, sort_keys=False) + "---" + body,
                    encoding="utf-8")

    run = _decide(vault, "profile", "--posting-id", pid, "hybrid")

    assert run.exit_code == 0, run.stdout + run.stderr
    after, _ = _split(path)
    assert (after["profile"], after["score"]) == ("hybrid", 0.4)
    assert [e["type"] for e in after["events"][-2:]] == ["profile_switched", "decided"]


def test_the_steps_after_approval_follow_the_guide(vault):
    pid = _application(vault)
    path = _application_path(vault, pid)
    _set_status(vault, pid, "approved")

    for action, status in (("sent", "sent"), ("in-discussion", "in_discussion")):
        before = _split(path)
        run = _decide(vault, "application", "--posting-id", pid, action)
        assert run.exit_code == 0, run.stdout + run.stderr
        assert _assert_only(before, path, {"status"})["status"] == status

    before = _split(path)
    run = _decide(vault, "application", "--posting-id", pid, "close", "--outcome", "offer")
    assert run.exit_code == 0, run.stdout + run.stderr
    front = _assert_only(before, path, {"status", "outcome"})
    assert (front["status"], front["outcome"]) == ("closed", "offer")
    assert run.body["data"]["changes"] == [
        {"property": "status", "old": "in_discussion", "new": "closed"},
        {"property": "outcome", "old": None, "new": "offer"}]


@pytest.mark.parametrize("status, action, allowed", [
    ("sent", "approve", "to_approve"),
    ("drafting", "approve", "to_approve"),
    ("sent", "reject-bad-draft", "approved"),
    ("to_approve", "sent", "approved"),
    ("approved", "in-discussion", "replied"),
    ("closed", "close", "in_discussion"),
])
def test_a_step_the_guide_does_not_allow_from_the_status_is_refused(vault, status, action,
                                                                    allowed):
    pid = _application(vault)
    _set_status(vault, pid, status)
    text = _application_path(vault, pid).read_text(encoding="utf-8")
    args = ["--outcome", "offer"] if action == "close" else []

    run = _decide(vault, "application", "--posting-id", pid, action, *args)

    _refused(run, "E005", status, allowed)
    assert _application_path(vault, pid).read_text(encoding="utf-8") == text


def test_approving_a_rejected_draft_is_refused(vault):
    pid = _to_approve(vault)
    assert _decide(vault, "application", "--posting-id", pid, "reject-bad-draft").exit_code == 0

    run = _decide(vault, "application", "--posting-id", pid, "approve")

    _refused(run, "E005", "bad_draft")


def test_close_needs_a_known_outcome_and_only_close_takes_one(vault):
    pid = _application(vault)
    _set_status(vault, pid, "in_discussion")

    _refused(_decide(vault, "application", "--posting-id", pid, "close"),
             "E002", "offer", "rejected", "no_reply", "withdrawn")
    _refused(_decide(vault, "application", "--posting-id", pid, "close", "--outcome", "won"),
             "E002", "offer")
    _set_status(vault, pid, "sent")
    _refused(_decide(vault, "application", "--posting-id", pid, "in-discussion",
                     "--outcome", "offer"), "E002", "close")


def test_a_posting_without_an_application_is_refused(vault):
    pid = _posting(vault)

    run = _decide(vault, "application", "--posting-id", pid, "approve")

    _refused(run, "E002", pid)


def test_a_decided_approval_is_processed_as_one_typed_by_hand(vault, twin):
    by_hand, decided = _to_approve(twin), _to_approve(vault)
    _set_status(twin, by_hand, "approved")
    assert _decide(vault, "application", "--posting-id", decided, "approve").exit_code == 0

    for each in (twin, vault):
        run = each.run(PROCESS)
        assert run.exit_code == 0, run.stdout + run.stderr

    assert by_hand == decided
    assert (_without_send_keys(_without_decided(vault.note(_application_path(vault, decided))))
            == _without_send_keys(twin.note(_application_path(twin, by_hand))))
    assert vault.postings() == twin.postings()
    assert ((vault.root / "4-outbox" / decided / "initial" / "message.md").read_text("utf-8")
            == (twin.root / "4-outbox" / by_hand / "initial" / "message.md").read_text("utf-8"))


# --- Locks ----------------------------------------------------------------------

pytest_fork = pytest.mark.skipif(
    sys.platform == "win32", reason="the writers are forked, which Windows cannot do")
SLOW_WRITE_S = 0.3
NOW = "2026-11-29T07:00:00+00:00"


def _slow_write_note(path: Path, front: dict[str, Any], body: str) -> None:
    time.sleep(SLOW_WRITE_S)
    notes.write_note(path, front, body)


@pytest.fixture
def slow_writes(monkeypatch: pytest.MonkeyPatch, vault) -> None:
    # Patched before the fork, so every writer inherits it.
    monkeypatch.setattr(postings, "write_note", _slow_write_note)
    monkeypatch.setattr(decide, "write_note", _slow_write_note)
    monkeypatch.setenv("VAULT_PATH", str(vault.root))
    monkeypatch.setenv("JOBPIPE_NOW", NOW)


def _decide_in_process(args: list[str], start: Any) -> None:
    start.wait()
    sys.exit(decide.tool_for(args).main(args))


def _found_again(root: Path, url: str, profile: str, start: Any) -> None:
    with State(root) as state:
        store = PostingStore(root, state, NOW, IdentityRedactor({}))
        start.wait()
        store.found_again(url, [profile])


def _race(*runs: tuple[Any, tuple[Any, ...]]) -> list[int | None]:
    fork = multiprocessing.get_context("fork")
    start = fork.Barrier(len(runs))
    writers = [fork.Process(target=target, args=(*args, start)) for target, args in runs]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(timeout=30)
    return [writer.exitcode for writer in writers]


@pytest_fork
def test_a_label_and_a_fetch_writing_the_same_posting_both_keep_their_change(
        vault, slow_writes):
    pid = _posting(vault)
    url = normalise(SIGHTING).url

    exits = _race((_decide_in_process, (["label", "--posting-id", pid, "apply"],)),
                  (_found_again, (vault.root, url, "creative")))

    assert exits == [0, 0]

    front = vault.postings()[pid]
    assert front["label"] == "apply"
    assert "creative" in front["found_by"]


@pytest_fork
def test_two_decisions_on_the_same_application_both_keep_their_change(vault, slow_writes):
    pid = _to_approve(vault)

    exits = _race((_decide_in_process, (["application", "--posting-id", pid, "approve"],)),
                  (_decide_in_process, (["application", "--posting-id", pid, "reject-bad-fit"],)))

    # Either order is right, as long as the second saw the first's change: approved
    # then rejected, or rejected and the approval refused (a rejected Draft).
    front = vault.note(_application_path(vault, pid))
    assert ((exits, front["status"], front["rejection_reason"])
            in (([0, 0], "approved", "bad_fit"), ([2, 0], "to_approve", "bad_fit")))


# --- Helpers --------------------------------------------------------------------


@pytest.fixture
def twin(tmp_path: Path) -> Vault:
    """A second copy of the fixture vault, for the same steps done by hand."""
    root = tmp_path / "twin"
    shutil.copytree(_find_fixture_vault(), root)
    shutil.copytree(SKILLS_DIR, root / ".agents" / "skills")
    scratch = tmp_path / "twin-scratch"
    scratch.mkdir()
    return Vault(root, scratch)


def _without_send_keys(front: dict) -> dict:
    """Send keys are random, so two vaults never share one."""
    assert all(draft["send_key"] for draft in front["drafts"])
    return {**front, "drafts": [{**draft, "send_key": None} for draft in front["drafts"]]}


def _without_decided(front: dict) -> dict:
    return {**front, "events": [e for e in front["events"] if e["type"] != "decided"]}

