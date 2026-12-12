"""Look up one Posting's Poster in the company register and set its Poster type.

Fills company_siren, naf_code and company_size on 5-job-postings/<posting-id>.md. The
NAF rules set poster_type (78.10Z cabinet, 78.20Z interim, 62.02A esn); any
other code, or none, leaves poster_type as it is (`unknown` until Jev decides)
and the output says `poster_type_by: "jev"`.

E301 when no company in the register bears the Poster's name (the near names
the register offered are in `data.candidates`); E302 when several do. In both
cases the Posting's company fields stay empty: the enricher never guesses.
Every register response is saved under 9-system/data/raw/<day>/register/. The
fields are set under the `postings` lock on the note as it is after the lookup.

The daily run no longer calls this for every new Posting: score_postings looks up
only the Postings about to be shortlisted (jobpipe.enrichment). This tool stays
for looking up one Posting on request.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from jobpipe import clock
from jobpipe.companies import Company
from jobpipe.enrichment import COMPANY_FIELDS, apply, look_up
from jobpipe.errors import ToolError
from jobpipe.locks import postings_lock
from jobpipe.notes import NoteFormatError, read_note, write_note
from jobpipe.postings import POSTING_FIELDS, POSTINGS_DIR
from jobpipe.salary import NO_SALARY
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.vault import vault_root

_POSTING_ID = re.compile(r"^p-[0-9a-f]{12}$")


def enrich(args: argparse.Namespace) -> Success:
    pid = args.posting_id
    vault = vault_root()
    moment = clock.now()
    path = vault / POSTINGS_DIR / f"{pid}.md"
    if not _POSTING_ID.match(pid) or not path.is_file():
        raise ToolError("E002", f"No Posting {pid} in {POSTINGS_DIR}/.", param="posting_id",
                        hint="Pass the id of an existing Posting (p- and 12 hex digits).")
    try:
        front, body = read_note(path)
    except NoteFormatError as broken:
        raise ToolError("E002", str(broken), param="posting_id",
                        hint="The Posting note's frontmatter is broken; fix it in Obsidian.")
    poster = str(front.get("company_raw") or "").strip()
    if not poster:
        raise ToolError("E201", f"Posting {pid} has no company_raw to look up.",
                        param="company_raw", hint="Fill company_raw on the Posting, then retry.")

    company = look_up(vault, moment.date(), poster, pid)
    with postings_lock(vault):  # set on the note as it is after the lookup
        front, body = read_note(path)
        front = {**NO_SALARY, **front}  # a Posting written before the pay fields existed
        rule = apply(front, company, clock.iso(moment))
        write_note(path, front, body)
    _check(path, company, rule)
    return Success(
        data={
            "posting_id": pid,
            "company_siren": company.siren,
            "company_name": company.name,
            "naf_code": company.naf_code,
            "company_size": company.size,
            "poster_type": front["poster_type"],
            "poster_type_by": "naf_rule" if rule else "jev",
        },
        checks=["posting_follows_schema", "company_fields_written", "poster_type_by_rule"],
        posting_id=pid,
    )


def _check(path: Path, company: Company, rule: str | None) -> None:
    """Output check: the note still follows the schema and holds what was found."""
    front, _ = read_note(path)
    missing = [key for key in (*POSTING_FIELDS, *COMPANY_FIELDS) if key not in front]
    if missing:
        raise RuntimeError(f"{path.name} breaks the Posting schema: missing {missing}")
    if front["company_siren"] != company.siren or front["naf_code"] != company.naf_code:
        raise RuntimeError(f"{path.name} does not hold the company found")
    if rule and front["poster_type"] != rule:
        raise RuntimeError(f"{path.name} ignores the NAF rule {company.naf_code} -> {rule}")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("enrich_company", __doc__)
    parser.add_argument("--posting-id", required=True)
    return parser


TOOL = Tool(name="enrich_company", stage="enrich", parser=_parser(), handler=enrich)


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
