"""E-codes and the error contract's exit codes (docs/reference/error-contract-spec.md).

Each E-code has one stable meaning, exit code and next_step. The body reports
the stage of the tool that raised it. Never reuse a code.
E303 and E508 are info results (exit 0) and are not raised as errors.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ERROR_TYPE_BASE = "https://jobpipe.local/errors/"

# Exit codes
OK = 0
UNHANDLED = 1
INVALID_REQUEST = 2
TRANSIENT = 3
PERMANENT = 4
NEEDS_HUMAN = 5
PARTIAL = 6

_NEXT_STEP = {
    UNHANDLED: "escalate",
    INVALID_REQUEST: "fix_request",
    TRANSIENT: "wait",
    PERMANENT: "give_up",
    NEEDS_HUMAN: "escalate",
    PARTIAL: "continue",
}

_HTTP_STATUS = {
    UNHANDLED: 500,
    INVALID_REQUEST: 422,
    TRANSIENT: 503,
    PERMANENT: 410,
    NEEDS_HUMAN: 409,
    PARTIAL: 207,
}

DEFAULT_RETRY_AFTER = 30


@dataclass(frozen=True)
class ErrorCode:
    code: str
    title: str
    exit_code: int
    http_status: int | None = None

    @property
    def next_step(self) -> str:
        return _NEXT_STEP[self.exit_code]

    @property
    def status(self) -> int:
        return self.http_status or _HTTP_STATUS[self.exit_code]


def _codes(*entries: ErrorCode) -> dict[str, ErrorCode]:
    return {entry.code: entry for entry in entries}


CODES: dict[str, ErrorCode] = _codes(
    # E0xx: the contract itself (any stage; the tool's stage is reported)
    ErrorCode("E001", "Unhandled error (a bug)", UNHANDLED),
    ErrorCode("E002", "Invalid tool arguments", INVALID_REQUEST, 400),
    ErrorCode("E003", "Settings note missing or invalid", NEEDS_HUMAN),
    ErrorCode("E004", "Daily schedule, UI service or agent Harness could not be set up", NEEDS_HUMAN),
    ErrorCode("E005", "Decision not allowed in the note's current state", INVALID_REQUEST, 409),
    # E1xx sourcing
    ErrorCode("E101", "Source unreachable or API error", TRANSIENT),
    ErrorCode("E102", "Auth failed or token expired", PERMANENT, 401),
    ErrorCode("E103", "Rate limited", TRANSIENT, 429),
    ErrorCode("E104", "Suspicious empty result", NEEDS_HUMAN),
    ErrorCode("E105", "Source layout changed", NEEDS_HUMAN),
    ErrorCode("E106", "Headless browser not installed", NEEDS_HUMAN),
    # E2xx normalise / dedup
    ErrorCode("E201", "Required field missing", INVALID_REQUEST),
    ErrorCode("E202", "Could not fetch the Posting's full text", TRANSIENT),
    ErrorCode("E203", "Duplicate match unclear", NEEDS_HUMAN),
    ErrorCode("E204", "Postings in the batch failed in different ways", PARTIAL),
    # E3xx enrichment
    ErrorCode("E301", "Company not found in the register", PARTIAL),
    ErrorCode("E302", "Several possible company matches", NEEDS_HUMAN),
    ErrorCode("E304", "Contact email failed verification", PARTIAL),
    # E4xx scoring
    ErrorCode("E401", "Jev timeout or API error", TRANSIENT),
    ErrorCode("E402", "Low confidence on a hard-gate question", NEEDS_HUMAN),
    ErrorCode("E403", "Score input too short", INVALID_REQUEST),
    ErrorCode("E404", "Personal detail in what would be sent to Jev", NEEDS_HUMAN),
    ErrorCode("E405", "Profile switch refused: the Posting has an Application", NEEDS_HUMAN),
    ErrorCode("E406", "No Profile to apply under", NEEDS_HUMAN),
    ErrorCode("E407", "Too few Postings labelled under the Profile to probe", NEEDS_HUMAN),
    # E5xx draft and QA
    ErrorCode("E501", "Empty or truncated draft", INVALID_REQUEST),
    ErrorCode("E502", "Leftover template text", INVALID_REQUEST),
    ErrorCode("E503", "Over the field's maxlength", INVALID_REQUEST),
    ErrorCode("E504", "Banned phrase or AI-writing tell", INVALID_REQUEST),
    ErrorCode("E505", "Claim not backed by the CV", INVALID_REQUEST),
    ErrorCode("E506", "Too generic", INVALID_REQUEST),
    ErrorCode("E507", "Rewrite limit reached", NEEDS_HUMAN),
    ErrorCode("E509", "CV could not be read", NEEDS_HUMAN),
    ErrorCode("E510", "Personal detail in a Draft", INVALID_REQUEST),
    # E6xx send
    ErrorCode("E601", "Already sent (send key exists)", PERMANENT, 409),
    ErrorCode("E602", "Email bounced", PERMANENT),
    ErrorCode("E603", "Send returned OK but no message ID", NEEDS_HUMAN),
    ErrorCode("E604", "Gmail or LinkedIn auth expired", PERMANENT, 401),
    ErrorCode("E605", "Daily send or invite limit reached", TRANSIENT, 429),
    ErrorCode("E606", "Kill switch is on", TRANSIENT),
    # E7xx tracking
    ErrorCode("E701", "Inbox check failed", TRANSIENT),
    ErrorCode("E702", "Reply could not be matched", NEEDS_HUMAN),
    # E8xx agent run
    ErrorCode("E801", "Step or token budget used up", NEEDS_HUMAN),
    ErrorCode("E802", "Loop: same call repeated", NEEDS_HUMAN),
    ErrorCode("E803", "Time limit for one posting exceeded", TRANSIENT),
    ErrorCode("E804", "Agent ignored next_step", NEEDS_HUMAN),
    ErrorCode("E805", "Agent output failed its schema check", INVALID_REQUEST),
    ErrorCode("E806", "Retry limit reached", NEEDS_HUMAN),
)


class ToolError(Exception):
    """Raise from a tool to exit with an E-code and a recovery instruction."""

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        hint: str | None = None,
        param: str | None = None,
        retry_after: int | None = None,
        data: Any = None,
        posting_id: str | None = None,
        cost_eur: float = 0.0,
        attempt: int | None = None,
        max_attempts: int | None = None,
    ) -> None:
        if code not in CODES:
            raise ValueError(f"Unknown E-code: {code}")
        super().__init__(f"{code}: {detail}")
        self.error = CODES[code]
        self.detail = detail
        self.hint = hint
        self.param = param
        if retry_after is None and self.error.next_step == "wait":
            retry_after = DEFAULT_RETRY_AFTER
        self.retry_after = retry_after
        # Work the tool finished before the error (an RFC 7807 extension member),
        # so an escalation does not hide what the agent still has to act on.
        self.data = data
        # The Posting the error is about, when the tool's arguments do not name it.
        self.posting_id = posting_id
        # What the tool spent before failing (the run wrapper: every attempt's agent).
        self.cost_eur = cost_eur
        # Set by a tool that counts its own attempts (the run wrapper), in place
        # of the ones the pipeline passed in through the environment.
        self.attempt = attempt
        self.max_attempts = max_attempts
