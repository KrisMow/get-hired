"""Two fetches running at the same time write the same Posting: the wrapper runs the
source fetches in parallel, and an alert email can link to the job a board also lists.
Each writer is a real process, as each fetch is; the note write is slowed so both
always reach the Posting before either has written it."""

from __future__ import annotations

import multiprocessing
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from jobpipe import notes, postings
from jobpipe.identity import IdentityRedactor
from jobpipe.postings import PostingStore
from jobpipe.sightings import normalise
from jobpipe.state import State

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="the writers are forked, which Windows cannot do")

NOW = "2026-11-29T07:00:00+00:00"
URL = "https://www.hellowork.com/fr-fr/emplois/12345.html"
SLOW_WRITE_S = 0.3


def _sighting(source: str, profile: str) -> Any:
    return normalise({"title": "Menuisier agenceur H/F", "company": "Atelier Bois",
                      "location": "Lyon", "url": URL, "source": source,
                      "text": "Fabrication et pose de mobilier sur mesure."},
                     profiles=[profile])


def _slow_write_note(path: Path, front: dict[str, Any], body: str) -> None:
    time.sleep(SLOW_WRITE_S)
    notes.write_note(path, front, body)


def _record(root: Path, source: str, profile: str, start: Any) -> None:
    with State(root) as state:
        store = PostingStore(root, state, NOW, IdentityRedactor({}))
        start.wait()
        store.record(_sighting(source, profile))
        store.check()


def _found_again(root: Path, profile: str, start: Any) -> None:
    with State(root) as state:
        store = PostingStore(root, state, NOW, IdentityRedactor({}))
        start.wait()
        store.found_again(URL, [profile])


def _race(target: Any, *runs: tuple[Any, ...]) -> None:
    fork = multiprocessing.get_context("fork")
    start = fork.Barrier(len(runs))
    writers = [fork.Process(target=target, args=(*args, start)) for args in runs]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(timeout=30)
    assert [writer.exitcode for writer in writers] == [0] * len(writers)


@pytest.fixture
def slow_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    # Patched before the fork, so both writers inherit it.
    monkeypatch.setattr(postings, "write_note", _slow_write_note)


def test_two_fetches_creating_the_same_posting_make_one_with_both_sources(vault, slow_writes):
    _race(_record, (vault.root, "hellowork", "menuisier"),
          (vault.root, "hellowork_alert", "hybrid"))

    [(pid, front)] = vault.postings().items()
    assert sorted(front["sources"]) == ["hellowork", "hellowork_alert"]
    assert front["found_by"] == ["hybrid", "menuisier"]
    assert [event["type"] for event in front["events"]] == ["sighted", "found_by", "sighted"]
    with State(vault.root) as state:
        assert state.posting_for(normalise({"title": "t", "company": "c", "url": URL,
                                            "source": "s"}).url) == pid


def test_two_fetches_finding_a_posting_again_both_add_their_profile(vault, slow_writes):
    with State(vault.root) as state:
        PostingStore(vault.root, state, NOW, IdentityRedactor({})).record(
            _sighting("hellowork", "creative"))

    _race(_found_again, (vault.root, "menuisier"), (vault.root, "hybrid"))

    [front] = vault.postings().values()
    assert front["found_by"] == ["creative", "hybrid", "menuisier"]
    assert [event["type"] for event in front["events"]] == ["sighted", "found_by", "found_by"]
