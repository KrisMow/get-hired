"""Sample tool: fetch a Posting's job text from a (recorded) external service.

It exists to prove the tool scaffold and the error contract end to end.
"""

from __future__ import annotations

import argparse
import sys

from jobpipe.adapters import ExternalService
from jobpipe.errors import ToolError
from jobpipe.secrets import get_secret
from jobpipe.tool import Success, Tool, argument_parser

MIN_TEXT_LENGTH = 300


class SampleService(ExternalService):
    name = "sample"


def fetch(args: argparse.Namespace) -> Success:
    response = SampleService(api_key=get_secret("SAMPLE_API_KEY")).call(args.request)
    if response.status in (401, 403):
        message = (response.body or {}).get("error", "no message")
        print(f"sample service rejected the key: {message}", file=sys.stderr)
        raise ToolError(
            "E102", f"Sample service refused the API key: {message}",
            hint="Do not retry. The Candidate must renew SAMPLE_API_KEY in .env.",
        )
    if response.status >= 500:
        raise ToolError(
            "E101", f"Sample service answered HTTP {response.status}.",
            hint="Retry after the wait; the service is down, not the request.",
        )
    text = (response.body or {}).get("text") or ""
    if len(text) < MIN_TEXT_LENGTH:
        raise ToolError(
            "E403",
            f"Job text is {len(text)} chars; at least {MIN_TEXT_LENGTH} are needed.",
            param="text",
            hint="Re-fetch the full job text from the Posting URL before scoring.",
        )
    return Success(
        data={"posting_id": args.posting_id, "text": text, "text_length": len(text)},
        checks=["text_present", "min_length"],
        posting_id=args.posting_id,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("sample_fetch", __doc__)
    parser.add_argument("--posting-id", required=True)
    parser.add_argument("--request", required=True, help="which request to send the service")
    return parser


TOOL = Tool(name="sample_fetch", stage="sourcing", parser=_parser(), handler=fetch)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
