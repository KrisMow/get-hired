"""Replies and silence are both handled once an Application is sent.

`track_applications` matches replies in the inbox to their Application
(`replied`), purges the recruiter's contact data from every closed
Application, and after 5 working days without a reply has one Follow-up
drafted: the Application goes back to `drafting` with current_draft
`follow_up`, the agent writes it through the usual QA loop, and it reaches
`to_approve`. A second Follow-up is never drafted.
"""

from __future__ import annotations

from test_process_approvals import _process, _set_status, _to_approve
from test_write_draft import FOLLOW_UP, _app, _app_text, _draft, _write

TRACK = "jobpipe.tools.track_applications"
SENT_ON_FRIDAY = "2026-11-27T09:00:00+00:00"


def _sent(vault, when: str = SENT_ON_FRIDAY) -> str:
    """An Application whose initial Draft was approved and sent by hand at `when`."""
    pid = _to_approve(vault)
    _set_status(vault, pid, "approved")
    _process(vault, env={"JOBPIPE_NOW": when})
    _set_status(vault, pid, "sent")
    _process(vault, env={"JOBPIPE_NOW": when})
    return pid


def _track(vault, now: str, *emails: str, expect: int = 0):
    env = {"JOBPIPE_NOW": now, **vault.inbox(*emails)}
    run = vault.run(TRACK, env=env)
    assert run.exit_code == expect, run.stdout + run.stderr
    return run


def test_a_recorded_reply_from_the_contact_moves_its_application_to_replied(vault):
    pid = _sent(vault)

    run = _track(vault, "2026-11-30T18:00:00+00:00", "apec", "reply-claire")

    assert _app(vault, pid)["status"] == "replied"
    assert run.body["data"]["replies"]["matched"] == {pid: "<CAF7x2-reply-20261127@violette.example>"}
    assert _app(vault, pid)["events"][-1]["type"] == "replied"


def test_a_reply_from_another_address_is_matched_by_the_sent_subject(vault):
    pid = _sent(vault)

    _track(vault, "2026-11-30T18:00:00+00:00", "reply-forwarded-thread")

    assert _app(vault, pid)["status"] == "replied"


def test_a_reply_matching_no_application_is_escalated_once_and_changes_nothing(vault):
    pid = _sent(vault)

    run = _track(vault, "2026-11-30T18:00:00+00:00", "reply-unknown", expect=5)

    assert run.body["code"] == "E702"
    [unmatched] = run.body["data"]["replies"]["unmatched"]
    assert unmatched["message_id"] == "<reply-unknown-20261130@ailleurs.example>"
    assert _app(vault, pid)["status"] == "sent"
    _track(vault, "2026-11-30T19:00:00+00:00", "reply-unknown")  # reported once


def test_an_email_older_than_the_send_is_not_its_reply(vault):
    pid = _sent(vault, when="2026-12-01T09:00:00+00:00")

    _track(vault, "2026-12-01T18:00:00+00:00", "reply-claire")

    assert _app(vault, pid)["status"] == "sent"


def test_an_application_the_candidate_moved_to_in_discussion_is_left_alone(vault):
    pid = _sent(vault)
    _set_status(vault, pid, "in_discussion")

    run = _track(vault, "2026-12-08T18:00:00+00:00", "reply-claire")

    assert _app(vault, pid)["status"] == "in_discussion"
    assert run.body["data"]["inbox_read"] is False
    assert run.body["data"]["follow_ups"]["due"] == []


# ---------- Closing ----------

def test_closing_with_an_outcome_purges_the_contact_data_from_the_application(vault):
    pid = _sent(vault)
    _track(vault, "2026-11-30T18:00:00+00:00", "reply-claire")
    _set_status(vault, pid, "in_discussion")
    _track(vault, "2026-12-01T07:00:00+00:00")
    assert _app(vault, pid)["contact"]["email"] == "claire@violette.example"
    vault.set_frontmatter(f"6-job-applications/{pid}.md", {"status": "closed", "outcome": "offer"})

    run = _track(vault, "2026-12-10T07:00:00+00:00")

    application = _app(vault, pid)
    assert application["contact"] is None
    assert (application["status"], application["outcome"]) == ("closed", "offer")
    assert "claire" not in _app_text(vault, pid).casefold()
    assert run.body["data"]["closed"]["contact_purged"] == [pid]
    assert _track(vault, "2026-12-11T07:00:00+00:00").body["data"]["closed"] == {
        "contact_purged": []}


def test_a_close_without_a_valid_outcome_is_left_for_the_candidate(vault):
    pid = _sent(vault)
    _set_status(vault, pid, "closed")

    run = _track(vault, "2026-11-30T07:00:00+00:00")

    assert "outcome" in run.body["data"]["needs_candidate"][pid]
    assert _app(vault, pid)["contact"] is None  # purged all the same


# ---------- Follow-up after 5 working days ----------

THURSDAY_AFTER = "2026-12-03T07:00:00+00:00"  # 6 days on, but 4 working days
FRIDAY_AFTER = "2026-12-04T07:00:00+00:00"  # 5 working days


def _follow_up_drafted(vault, pid: str) -> None:
    """The agent writes the Follow-up through write_draft and its QA loop."""
    run = _write(vault, pid, _draft(vault, format="follow_up", subject=None, text=FOLLOW_UP),
                 env={"JOBPIPE_NOW": FRIDAY_AFTER})
    assert run.exit_code == 0, run.stdout


def test_weekends_do_not_count_toward_the_five_working_days(vault):
    pid = _sent(vault)

    run = _track(vault, THURSDAY_AFTER)

    assert run.body["data"]["follow_ups"]["due"] == []
    assert (_app(vault, pid)["status"], _app(vault, pid)["current_draft"]) == ("sent", "initial")


def test_after_five_working_days_without_reply_one_follow_up_is_drafted_for_approval(vault):
    pid = _sent(vault)

    run = _track(vault, FRIDAY_AFTER)

    assert run.body["data"]["follow_ups"]["due"] == [pid]
    application = _app(vault, pid)
    assert (application["status"], application["current_draft"]) == ("drafting", "follow_up")
    _follow_up_drafted(vault, pid)
    application = _app(vault, pid)
    assert (application["status"], application["current_draft"]) == ("to_approve", "follow_up")
    assert [entry["kind"] for entry in application["drafts"]] == ["initial", "follow_up"]
    assert application["drafts"][1]["format"] == "follow_up"


def _follow_up_sent(vault, pid: str) -> None:
    """The Follow-up is approved, built into a Send pack and sent by hand."""
    _set_status(vault, pid, "approved")
    _process(vault, env={"JOBPIPE_NOW": FRIDAY_AFTER})
    _set_status(vault, pid, "sent")
    _process(vault, env={"JOBPIPE_NOW": FRIDAY_AFTER})


def test_the_follow_up_is_approved_into_a_send_pack_through_the_same_approval_path(vault):
    pid = _sent(vault)
    _track(vault, FRIDAY_AFTER)
    _follow_up_drafted(vault, pid)
    _set_status(vault, pid, "approved")

    run = _process(vault, env={"JOBPIPE_NOW": FRIDAY_AFTER})

    assert run.body["data"]["send_packs"]["built"] == [pid]
    application = _app(vault, pid)
    assert application["send_pack"] == f"4-outbox/{pid}/follow_up"
    message = (vault.root / application["send_pack"] / "message.md").read_text(encoding="utf-8")
    assert "To: claire@violette.example" in message
    assert "Je me permets de revenir vers vous" in message
    assert "Camille" in message and "{{" not in message
    initial, follow_up = application["drafts"]
    assert follow_up["approved_at"] == "2026-12-04T07:00:00Z" and follow_up["send_key"]
    assert follow_up["send_key"] != initial["send_key"]


def test_once_the_follow_up_is_sent_the_application_is_followed_up(vault):
    pid = _sent(vault)
    _track(vault, FRIDAY_AFTER)
    _follow_up_drafted(vault, pid)

    _follow_up_sent(vault, pid)

    application = _app(vault, pid)
    assert application["status"] == "followed_up"
    assert application["drafts"][1]["sent_at"] == "2026-12-04T07:00:00Z"
    assert application["drafts"][0]["sent_at"] == "2026-11-27T09:00:00Z"


def test_a_second_follow_up_is_never_drafted_even_after_the_first_is_sent(vault):
    pid = _sent(vault)
    first = _track(vault, FRIDAY_AFTER)
    again = _track(vault, "2026-12-04T09:00:00+00:00")  # same day, not yet written
    _follow_up_drafted(vault, pid)
    _follow_up_sent(vault, pid)

    later = _track(vault, "2026-12-21T07:00:00+00:00")
    # Even with the Application put back to `sent` on its initial Draft by hand.
    vault.set_frontmatter(f"6-job-applications/{pid}.md",
                          {"status": "sent", "current_draft": "initial"})
    by_hand = _track(vault, "2026-12-22T07:00:00+00:00")

    assert first.body["data"]["follow_ups"]["due"] == [pid]
    for run in (again, later, by_hand):
        assert run.body["data"]["follow_ups"]["due"] == []
    assert _app(vault, pid)["current_draft"] == "initial"
    assert [entry["kind"] for entry in _app(vault, pid)["drafts"]] == ["initial", "follow_up"]


def test_a_reply_before_the_follow_up_is_due_means_no_follow_up(vault):
    pid = _sent(vault)
    _track(vault, "2026-11-30T18:00:00+00:00", "reply-claire")

    run = _track(vault, FRIDAY_AFTER)

    assert run.body["data"]["follow_ups"]["due"] == []
    assert _app(vault, pid)["status"] == "replied"


def test_a_reply_to_a_pending_follow_up_moves_the_application_to_replied(vault):
    pid = _sent(vault)
    _track(vault, FRIDAY_AFTER)
    _follow_up_drafted(vault, pid)

    _track(vault, "2026-12-04T15:00:00+00:00", "reply-claire")

    assert _app(vault, pid)["status"] == "replied"


def test_no_follow_up_is_scheduled_while_the_inbox_cannot_be_read(vault):
    pid = _sent(vault)
    env = {"JOBPIPE_NOW": FRIDAY_AFTER, **vault.inbox(status=503)}

    run = vault.run(TRACK, env=env)

    assert run.body["code"] == "E701"
    assert run.body["next_step"] == "wait"
    assert run.body["data"]["follow_ups"]["due"] == []
    assert _app(vault, pid)["status"] == "sent"
