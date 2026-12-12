"""The run marker: the run wrapper holds it while a run is in progress, so the web UI
sees a run started from the terminal or the schedule. The system releases it when
the wrapper ends, even killed."""

from __future__ import annotations

import os
import signal
import sys

import pytest

from jobpipe import markers
from test_run_wrapper import RUN_ID, WRAPPER, FakeAgent, wait_for


@pytest.fixture
def agent(vault) -> FakeAgent:
    return FakeAgent(vault)


def test_a_running_run_holds_the_marker_and_the_kill_switch_ends_it(vault, agent):
    assert markers.current(vault.root, "run") is None
    wrapper = vault.start(WRAPPER, env=agent.env("hangs"))
    try:
        wait_for(lambda: agent.events("start"))
        held = markers.current(vault.root, "run")
        assert held is not None
        assert held["pid"] == wrapper.pid
        assert held["run_id"] == RUN_ID
        assert held["dry_run"] is False
        assert held["started"].endswith("Z")
        assert held["limits"]["max_calls"] == 25 and held["limits"]["max_cost_eur"] == 1.0

        assert vault.run(WRAPPER, "--kill").exit_code == 0
        wrapper.communicate(timeout=10)
    finally:
        wrapper.kill()

    assert markers.current(vault.root, "run") is None
    ended = markers.record(vault.root, "run")
    assert ended is not None
    assert ended["ended"] and ended["ok"] is False and ended["code"] == "E606"


def test_a_finished_run_records_how_it_ended(vault, agent):
    run = vault.run(WRAPPER, "--dry-run", env=agent.env("valid-summary"))
    assert run.exit_code == 0, run.stderr
    ended = markers.record(vault.root, "run")
    assert ended is not None
    assert ended["run_id"] == RUN_ID
    assert ended["ok"] is True and ended["code"] is None and ended["dry_run"] is True
    assert ended["ended"] >= ended["started"]
    assert ended["tool_calls"] == 2  # what the attempts spent, for the caps
    assert markers.current(vault.root, "run") is None


def test_the_kill_switch_and_its_release_take_no_marker(vault):
    assert vault.run(WRAPPER, "--kill").exit_code == 0
    assert vault.run(WRAPPER, "--release").exit_code == 0
    assert markers.record(vault.root, "run") is None


@pytest.mark.skipif(sys.platform == "win32", reason="SIGKILL")
def test_a_killed_wrapper_leaves_no_marker_held(vault, agent):
    wrapper = vault.start(WRAPPER, env=agent.env("hangs"))
    try:
        wait_for(lambda: agent.events("start"))
        assert markers.is_held(vault.root, "run")
        os.kill(wrapper.pid, signal.SIGKILL)
        wrapper.wait(timeout=10)
    finally:
        wrapper.kill()  # its agent, in its own process group, ends with its 30 s call
    assert not markers.is_held(vault.root, "run")
    assert markers.current(vault.root, "run") is None


def test_a_marker_held_elsewhere_is_not_taken(vault):
    with markers.hold(vault.root, "job", {"what": "first"}) as first:
        assert first is not None
        with markers.hold(vault.root, "job", {"what": "second"}, wait=0.1) as second:
            assert second is None
        first.update(step=2)
        assert markers.current(vault.root, "job") == {
            **markers.record(vault.root, "job"), "what": "first", "step": 2}
    assert markers.current(vault.root, "job") is None
    assert markers.record(vault.root, "job")["what"] == "first"
