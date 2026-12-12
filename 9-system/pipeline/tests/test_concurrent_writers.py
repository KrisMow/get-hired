"""Every pipeline writer of a Posting or an Application note holds the matching lock
(`postings`, `applications`) for each read-modify-write, so a decision made from the UI
while a run is going is never lost.

Each race runs the tool as its own process (forked, as the wrapper's tools are processes)
against a second writer standing in for jobpipe-decide: it waits until the tool has read
the note and is about to write it back, then sets a property of its own under the same
lock. Held, the lock makes the second writer wait for the tool's write and both changes
are kept; swapped for a no-op, the tool writes back what it read and the decision is lost,
so each race also shows it can see the bug it guards against.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable

import pytest

from conftest import NOW, RECORDINGS_DIR
from jobpipe import locks, notes, triage
from jobpipe.notes import read_note
from jobpipe.tools import (
    enrich_company, merge_duplicates, process_approvals, score_postings, track_applications,
    triage_sweep, write_draft,
)
from test_enrich_company import _company, _posting as _poster_posting, _register
from test_merge_duplicates import AGENCY, DIRECT, _posting as _sighted
from test_process_approvals import _process, _set_status, _to_approve
from test_score_postings import _answers, _jev, _posting as _scorable
from test_triage_sweep import _label, _posting
from test_write_draft import _application, _draft

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="the writers are forked, which Windows cannot do")

SLOW_WRITE_S = 0.4
DECIDED = "decided_meanwhile"  # the property the stand-in for jobpipe-decide sets


def _posting_note(vault, pid: str) -> Path:
    return vault.root / "5-job-postings" / f"{pid}.md"


def _application_note(vault, pid: str) -> Path:
    return vault.root / "6-job-applications" / f"{pid}.md"


def _slow_at(target: Path, reached: Any) -> Callable[[Path, dict[str, Any], str], None]:
    """write_note, which, for the raced note, says the tool is about to write and waits."""
    def write(path: Path, front: dict[str, Any], body: str) -> None:
        if path == target:
            reached.set()
            time.sleep(SLOW_WRITE_S)
        notes.write_note(path, front, body)
    return write


def _run_tool(tool: Any, argv: list[str]) -> None:
    sys.exit(tool.main(argv))


def _decide(root: Path, lock: str, path: Path, reached: Any) -> None:
    """jobpipe-decide's read-modify-write of `path`, once the tool is about to write it."""
    if not reached.wait(timeout=30):
        sys.exit(3)
    with locks.vault_lock(root, lock):
        front, body = read_note(path)
        front[DECIDED] = True
        notes.write_note(path, front, body)


def _race(monkeypatch: pytest.MonkeyPatch, vault, module: Any, tool: Any, argv: list[str],
          lock: str, target: Path, env: dict[str, str] | None = None) -> list[int | None]:
    fork = multiprocessing.get_context("fork")
    reached = fork.Event()
    # Patched before the fork, so the tool's process inherits it.
    monkeypatch.setattr(module, "write_note", _slow_at(target, reached))
    for key in [key for key in os.environ if key.startswith("JOBPIPE_")]:
        monkeypatch.delenv(key)
    for key, value in {"VAULT_PATH": str(vault.root), "JOBPIPE_NOW": NOW,
                       "JOBPIPE_RECORDINGS_DIR": str(RECORDINGS_DIR), **(env or {})}.items():
        monkeypatch.setenv(key, value)
    writers = [fork.Process(target=_run_tool, args=(tool, argv)),
               fork.Process(target=_decide, args=(vault.root, lock, target, reached))]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(timeout=60)
    return [writer.exitcode for writer in writers]


@pytest.fixture(params=["held", "no-op"])
def lock_held(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> bool:
    """The vault locks as they are, or swapped for a no-op (the bug the races guard)."""
    if request.param == "no-op":
        monkeypatch.setattr(locks, "_acquire", lambda handle: None)
        monkeypatch.setattr(locks, "_release", lambda handle: None)
    return request.param == "held"


def _kept(path: Path, lock_held: bool) -> dict[str, Any]:
    """The note after the race: the decision is kept exactly when the lock is held."""
    front, _ = read_note(path)
    assert (front.get(DECIDED) is True) == lock_held, front.get(DECIDED)
    return front


# --- Postings ---------------------------------------------------------------------


def test_the_triage_sweep_keeps_a_decision_made_while_it_runs(vault, monkeypatch, lock_held):
    pid = _posting(vault)
    _label(vault, pid, "no")

    exits = _race(monkeypatch, vault, triage, triage_sweep.TOOL, [], "postings",
                  _posting_note(vault, pid))

    assert exits == [0, 0]
    assert _kept(_posting_note(vault, pid), lock_held)["status"] == "archived"


def test_scoring_keeps_a_decision_made_while_it_runs(vault, monkeypatch, lock_held):
    pid = _scorable(vault)
    env = _jev(vault, {pid: _answers(training_funnel=0.92)})

    exits = _race(monkeypatch, vault, score_postings, score_postings.TOOL, [], "postings",
                  _posting_note(vault, pid), env)

    assert exits == [0, 0]
    front = _kept(_posting_note(vault, pid), lock_held)
    assert front["archive_reason"] == "training_funnel"


def test_scoring_leaves_a_posting_labelled_while_jev_was_asked(vault, monkeypatch):
    """The Candidate labelled the Posting while it was being scored: their Label wins,
    the score is not written over it (it is no longer waiting for a score)."""
    pid = _scorable(vault)
    env = _jev(vault, {pid: _answers(fit=0.95)})
    real_record = score_postings._record

    def labelled_first(path: Path, *args: Any) -> Any:
        _label(vault, pid, "no")
        return real_record(path, *args)

    monkeypatch.setattr(score_postings, "_record", labelled_first)
    for key, value in {"VAULT_PATH": str(vault.root), "JOBPIPE_NOW": NOW,
                       "JOBPIPE_RECORDINGS_DIR": env["JOBPIPE_RECORDINGS_DIR"],
                       "JOBPIPE_HOST_DELAY": "0"}.items():
        monkeypatch.setenv(key, value)

    assert score_postings.TOOL.main([]) == 0

    front = vault.postings()[pid]
    assert (front["label"], front["status"], front["score"]) == ("no", "to_triage", None)
    assert not _application_note(vault, pid).exists()


def test_merging_duplicates_keeps_a_decision_made_while_it_runs(vault, monkeypatch, lock_held):
    kept = _sighted(vault, DIRECT, at="2026-11-20T07:00:00+00:00")
    absorbed = _sighted(vault, AGENCY)

    exits = _race(monkeypatch, vault, merge_duplicates, merge_duplicates.TOOL, [], "postings",
                  _posting_note(vault, absorbed))

    assert exits == [0, 0]
    front = _kept(_posting_note(vault, absorbed), lock_held)
    assert front["archive_reason"] == "duplicate"
    assert sorted(vault.postings()[kept]["sources"]) == ["apec_alert", "jobboard_hebdo_alert"]


def test_enriching_a_company_keeps_a_decision_made_while_it_runs(vault, monkeypatch, lock_held):
    pid = _poster_posting(vault, "Garonne Logistique")
    env = _register(vault, "Garonne Logistique",
                    [_company("Garonne Logistique", "812345678", "52.29A", "11")])

    exits = _race(monkeypatch, vault, enrich_company, enrich_company.TOOL,
                  ["--posting-id", pid], "postings", _posting_note(vault, pid), env)

    assert exits == [0, 0]
    assert _kept(_posting_note(vault, pid), lock_held)["company_siren"] == "812345678"


# --- Applications ------------------------------------------------------------------


def test_process_approvals_keeps_a_decision_made_while_it_runs(vault, monkeypatch, lock_held):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")

    exits = _race(monkeypatch, vault, process_approvals, process_approvals.TOOL, [],
                  "applications", _application_note(vault, pid))

    assert exits == [0, 0]
    assert _kept(_application_note(vault, pid), lock_held)["send_pack"]


def test_process_approvals_keeps_a_posting_decision_made_while_it_labels(
        vault, monkeypatch, lock_held):
    pid = _to_approve(vault)
    vault.set_frontmatter(f"5-job-postings/{pid}.md", {"label": None})
    _set_status(vault, pid, "approved")

    exits = _race(monkeypatch, vault, process_approvals, process_approvals.TOOL, [],
                  "postings", _posting_note(vault, pid))

    assert exits == [0, 0]
    assert _kept(_posting_note(vault, pid), lock_held)["label_source"] == "implicit"


def test_tracking_keeps_a_decision_made_while_it_runs(vault, monkeypatch, lock_held):
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault)
    vault.set_frontmatter(f"6-job-applications/{pid}.md",
                          {"status": "closed", "outcome": "rejected"})

    exits = _race(monkeypatch, vault, track_applications, track_applications.TOOL, [],
                  "applications", _application_note(vault, pid))

    assert exits == [0, 0]
    assert _kept(_application_note(vault, pid), lock_held)["contact"] is None


def test_writing_a_draft_keeps_a_decision_made_while_it_runs(vault, monkeypatch, lock_held):
    pid = _application(vault)
    draft = vault.scratch / "draft.json"
    draft.write_text(json.dumps(_draft(vault), ensure_ascii=False), encoding="utf-8")

    exits = _race(monkeypatch, vault, write_draft, write_draft.TOOL,
                  ["--posting-id", pid, "--input", str(draft)], "applications",
                  _application_note(vault, pid))

    assert exits == [0, 0]
    assert _kept(_application_note(vault, pid), lock_held)["status"] == "to_approve"


# --- The lock order ----------------------------------------------------------------


def test_postings_then_applications_is_the_order(vault):
    with locks.postings_lock(vault.root), locks.applications_lock(vault.root):
        pass


def test_applications_then_postings_is_refused_rather_than_risking_a_deadlock(vault):
    with locks.applications_lock(vault.root):
        with pytest.raises(RuntimeError, match="postings before applications"):
            with locks.postings_lock(vault.root):
                pass  # pragma: no cover


def test_asking_again_for_a_held_lock_is_refused_rather_than_hanging(vault):
    with locks.postings_lock(vault.root):
        with pytest.raises(RuntimeError, match="not reentrant"):
            with locks.postings_lock(vault.root):
                pass  # pragma: no cover
    with locks.postings_lock(vault.root):  # released, so free again
        pass


def test_a_decision_during_the_sweep_and_process_approvals_completes(vault):
    """No deadlock: jobpipe-decide, the sweep and process_approvals run at once, as a
    UI decision during a run does, and all four finish."""
    pid = _to_approve(vault)
    other = _posting(vault, url="https://jobboard-hebdo.example/jobs/4242")
    _label(vault, other, "apply", "menuisier")
    _set_status(vault, pid, "approved")

    started = [vault.start("jobpipe.tools.triage_sweep"),
               vault.start("jobpipe.tools.process_approvals"),
               vault.start("jobpipe.tools.decide", "label", "--posting-id", other, "maybe"),
               vault.start("jobpipe.tools.decide", "application", "--posting-id", pid,
                           "reject-bad-fit")]
    for process in started:
        process.communicate(timeout=60)
    codes = [process.returncode for process in started]

    assert codes[:2] == [0, 0]
    assert all(code in (0, 2) for code in codes[2:])  # refused when the sweep moved first


def test_rebase_keeps_what_another_writer_changed_and_adds_this_writers_changes(tmp_path):
    path = tmp_path / "note.md"
    read = ({"status": "sent", "contact": {"name": "Claire"}, "gone": 1,
             "events": [{"type": "created"}]}, "body\n")
    notes.write_note(path, {**read[0], "label": "apply",
                            "events": [{"type": "created"}, {"type": "decided"}]}, "body\n")
    changed = ({"status": "replied", "contact": {"name": "Claire"},
                "events": [{"type": "created"}, {"type": "replied"}]}, "body\n")

    front, body = notes.rebase(path, read, changed)

    assert front == {"status": "replied", "contact": {"name": "Claire"}, "label": "apply",
                     "events": [{"type": "created"}, {"type": "decided"},
                                {"type": "replied"}]}
    assert body == "body\n"
