"""Meteojob fetcher: new offers on Meteojob's keyword search become Postings.

A query is Meteojob's own search, `/jobs?what=<keywords>&where=<place>`
(`&page=2` and on for the next pages), which its robots.txt allows. A Profile lists
them in its search note:

    queries:
      meteojob:
        - what: menuisier agenceur
          where: Toulouse

The job links are the result cards' `/jobs/<id>` links, and each job page's
`JobPosting` becomes a Sighting. Switch and limits: `sources.meteojob` in
3-settings/sources.md (`enabled`, `max_offers`, `max_pages`). Everything else, and the
errors, as every job-board Source: see jobpipe.boards.
"""

from __future__ import annotations

import re
import sys
import urllib.parse

from bs4 import BeautifulSoup

from jobpipe.boards import Board, board_parser, fetch_board
from jobpipe.profiles import Profile
from jobpipe.tool import Tool

SITE = "https://www.meteojob.com"
_JOB_LINK = re.compile(r"^/jobs/\d+$")
# What a search page with no result says.
_NO_RESULTS = re.compile(r"aucune\s+offre\s+ne\s+correspond", re.IGNORECASE)


class Meteojob(Board):
    source = "meteojob"
    label = "Meteojob"

    def listings(self, profile: Profile) -> list[str]:
        return [f"{SITE}/jobs?" + urllib.parse.urlencode({"what": query.what,
                                                          "where": query.where})
                for query in profile.queries.meteojob]

    def page_url(self, listing: str, page: int) -> str:
        return listing if page == 1 else f"{listing}&page={page}"

    def job_links(self, page: str) -> list[str] | None:
        soup = BeautifulSoup(page, "html.parser")
        links = [urllib.parse.urljoin(SITE, str(link["href"]))
                 for link in soup.select("app-offer-list-item a[href]")
                 if _JOB_LINK.match(str(link["href"]))]
        if links:
            return list(dict.fromkeys(links))
        return [] if _NO_RESULTS.search(soup.get_text(" ")) else None

TOOL = Tool(name="fetch_meteojob", stage="sourcing",
            parser=board_parser("fetch_meteojob", __doc__),
            handler=lambda args: fetch_board(Meteojob(), args))


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
