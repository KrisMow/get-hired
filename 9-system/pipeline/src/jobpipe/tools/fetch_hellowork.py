"""HelloWork fetcher: new offers on HelloWork's job-name pages become Postings.

HelloWork's search page is off-limits to robots (robots.txt), so a query reads the
landing page HelloWork keeps for each job name in a town,
`/fr-fr/emploi/metier_<metier>-ville_<ville>.html` (`?p=2` and on for the next
pages). A Profile lists them in its search note:

    queries:
      hellowork:
        - metiers: [menuisier, ebeniste]
          ville: toulouse-31000

Only HelloWork's own job names have a page: one it doesn't have (404) is listed in
`queries_not_found`. The job links come from each page's JSON-LD `ItemList`, and each
job page's `JobPosting` becomes a Sighting. A page with no offer today has no
`ItemList` but says so (an offer count of 0, "Pas de résultat"): it is an empty
listing, not a layout change. Switch and limits: `sources.hellowork` in
3-settings/sources.md (`enabled`, `max_offers`, `max_pages`). Everything else, and the
errors, as every job-board Source: see jobpipe.boards.
"""

from __future__ import annotations

import re
import sys
import urllib.parse

from bs4 import BeautifulSoup

from jobpipe.boards import Board, board_parser, fetch_board
from jobpipe.fulltext import json_ld_nodes
from jobpipe.profiles import Profile
from jobpipe.tool import Tool

SITE = "https://www.hellowork.com"
LANDING = SITE + "/fr-fr/emploi/metier_{metier}-ville_{ville}.html"
# How a landing page with no offer today says so: its analytics data's offer count,
# or the notice it shows.
NO_OFFER = re.compile(r'"Compteur-Offre"\s*:\s*"?0"?[,}]|Pas de r(?:é|&#xE9;)sultat pour')


class HelloWork(Board):
    source = "hellowork"
    label = "HelloWork"

    def listings(self, profile: Profile) -> list[str]:
        return [LANDING.format(metier=metier, ville=query.ville)
                for query in profile.queries.hellowork for metier in query.metiers]

    def page_url(self, listing: str, page: int) -> str:
        return listing if page == 1 else f"{listing}?p={page}"

    def job_links(self, page: str) -> list[str] | None:
        lists = [node for node in json_ld_nodes(BeautifulSoup(page, "html.parser"))
                 if node.get("@type") == "ItemList"]
        if not lists:
            return [] if NO_OFFER.search(page) else None
        items = lists[0].get("itemListElement")
        return [urllib.parse.urljoin(SITE, str(item["url"]))
                for item in items if isinstance(item, dict) and item.get("url")
                ] if isinstance(items, list) else []


TOOL = Tool(name="fetch_hellowork", stage="sourcing",
            parser=board_parser("fetch_hellowork", __doc__),
            handler=lambda args: fetch_board(HelloWork(), args))


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
