"""Triage sweep: apply the Labels the Candidate set in the Postings Base.

For every Posting in Triage with a Label: `apply` shortlists it, `no` archives
it with reason `bad_fit`, and `maybe` leaves it in Triage until 7 days after
the sweep first saw that Label, then archives it as `stale`. Each Label is
recorded with label_source `triage`, and against the Posting's `profile` as
`label_profile` (ADR 0004). The Candidate can switch `profile` in the Base before
setting the Label: the sweep then shows that Profile's score (`profiles_switched`);
a `profile` naming no Profile folder leaves the Posting untouched, listed under
`invalid_profiles`. Each Profile folder gets a triage note embedding the Base's
`Profile triage` view when it has none (`triage_notes_created`).

Then every shortlisted Posting without an Application gets exactly one
(6-job-applications/<posting-id>.md, status `drafting`), linked back to its Posting,
under the Posting's `profile`. Running the sweep again never creates a second
Application, whatever the Profile.

Listed under `problems` (escalate, never a batch failure):
  E405  the Candidate switched `profile` on a Posting that has an Application: the
        Application's Profile is put back on the Posting.
  E406  no Profile to apply under: an unscored Posting labelled `apply` found by
        several Profiles (one alone is taken) waits, Label not applied, until the
        Candidate sets `profile`; a shortlisted Posting without `profile` gets no
        Application until then.

A Label other than apply, maybe or no is left untouched and listed under
`invalid_labels`; a Posting note whose properties cannot be read is listed
under `unreadable`. Both are for the Candidate to fix in Obsidian.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from jobpipe import clock
from jobpipe.applications import ApplicationStore
from jobpipe.identity import IdentityRedactor
from jobpipe.state import State
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.triage import sweep, write_triage_notes
from jobpipe.vault import vault_root


def run(args: argparse.Namespace) -> Success:
    vault = vault_root()
    moment = clock.now()
    redact = IdentityRedactor.for_vault(vault)
    result = sweep(vault, moment)
    triage_notes = write_triage_notes(vault)
    with State(vault) as state:
        applications = ApplicationStore(vault, state, clock.iso(moment), redact)
        for front in result.postings:
            if front.get("status") == "shortlisted" and front.get("id"):
                # Shortlisted by the Candidate's Label, or else by its score.
                via = "triage" if front.get("label_source") == "triage" else "score"
                applications.ensure_for(front, via)
        applications.check()
    _check_postings_do_not_list_applications(result.postings)
    result.problems.extend(applications.problems())
    return Success(
        data={**result.summary(), "applications": {"created": applications.created},
              "triage_notes_created": triage_notes},
        checks=[
            "labels_recorded_with_source",
            "one_application_per_shortlisted_posting",
            "applications_link_back",
            "postings_do_not_list_applications",
            "no_personal_details",
        ],
    )


def _check_postings_do_not_list_applications(postings: list[dict[str, Any]]) -> None:
    """Output check (ADR 0001): no Posting's properties point at an Application.
    The sweep wrote these properties and the Application creator never touches
    Postings, so they are what is on disk."""
    for front in postings:
        if "6-job-applications/" in repr(front) or any("application" in str(key) for key in front):
            raise RuntimeError(f"Posting {front.get('id')} lists an Application in its properties")


def _parser() -> argparse.ArgumentParser:
    return argument_parser("triage_sweep", __doc__)


TOOL = Tool(name="triage_sweep", stage="score", parser=_parser(), handler=run)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
