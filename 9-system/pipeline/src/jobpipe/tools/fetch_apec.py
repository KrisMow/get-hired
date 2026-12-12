"""APEC fetcher: new offers on APEC's job search become Postings.

APEC lists cadre jobs only. It refuses any plain GET (DataDome), robots.txt
included, so every page is read with the headless browser
(jobpipe.adapters.browser); its robots.txt disallows nothing.
A query is APEC's own search, `/candidat/recherche-emploi.html/emploi?motsCles=
<keywords>&lieux=<département>&page=<n>` (n from 0, 20 offers a page). A Profile
lists them in its search note:

    queries:
      apec:
        - what: technicien support informatique
          departement: "31"

`departement` is the département's code: a town's code makes APEC drop the place
and search all of France. The results show once the page's script has run, so the
browser waits for them (an empty search shows none, and says so). A result page
links each offer's detail page, `…/emploi/detail-offre/<number>`. The page's script
adds its `JobPosting` last, so the browser waits for it. It becomes a Sighting,
with the profile sought (`qualifications`) and the company
(`hiringOrganization.description`) after the description, as the job part alone is
short. The contract is the first tag under the offer's title (CDI, CDD…). A search
is followed page by page while its pager shows a next page, up to `max_pages`:
that paging was not seen working live yet, so keep `max_pages` low (1 in the
sources note) until a run shows it.

Switch and limits: `sources.apec` in 3-settings/sources.md (`enabled`, `max_offers`,
`max_pages`). Everything else, and the errors, as every job-board Source: see
jobpipe.boards.
"""

from __future__ import annotations

import re
import sys
import urllib.parse
from typing import Any, Literal

from bs4 import BeautifulSoup

from jobpipe.boards import Board, board_parser, fetch_board
from jobpipe.fulltext import html_to_text
from jobpipe.profiles import Profile
from jobpipe.tool import Tool

SITE = "https://www.apec.fr"
SEARCH = SITE + "/candidat/recherche-emploi.html/emploi"
_RESULTS = ".rod-offre-list"
_RESULT_LINKS = '.rod-offre-list a[href*="/detail-offre/"]'
# What a search with no result says.
_NO_RESULTS = re.compile(r"aucune\s+offre|\bnos\s+0\s+offres?\b|^\s*0\s+offres?\b",
                         re.IGNORECASE | re.MULTILINE)


class Apec(Board):
    source = "apec"
    label = "APEC"

    def listings(self, profile: Profile) -> list[str]:
        return [f"{SEARCH}?motsCles={urllib.parse.quote(query.what)}"
                f"&lieux={query.departement}&page=0"
                for query in profile.queries.apec]

    def page_url(self, listing: str, page: int) -> str:
        return listing.replace("&page=0", f"&page={page - 1}")

    def job_links(self, page: str) -> list[str] | None:
        soup = BeautifulSoup(page, "html.parser")
        if soup.select_one(_RESULTS) is None:
            text = soup.get_text(" ") + " ".join(
                str(meta.get("content") or "") for meta in soup.find_all("meta"))
            return [] if _NO_RESULTS.search(text) else None
        links = (urllib.parse.urljoin(SITE, str(link["href"]).split("?")[0])
                 for link in soup.select(_RESULT_LINKS))
        return list(dict.fromkeys(links))

    def last_page(self, page: str) -> bool:
        soup = BeautifulSoup(page, "html.parser")
        return soup.select_one(".pagination-nvid li.chevron-r a[href]") is None

    def reads_with(self, url: str) -> Literal["http", "browser"]:
        return "browser"

    def wait_for(self, url: str) -> str | None:
        if "/detail-offre/" in url:
            # The page's script adds the JobPosting last, after the ad shows.
            return 'script[type="application/ld+json"]'
        return _RESULT_LINKS

    def contract_text(self, soup: BeautifulSoup) -> str:
        tag = soup.select_one(".rod-detail-keypoints-tags .rod-tags")
        return tag.get_text(" ", strip=True) if tag else ""

    def more_text(self, node: dict[str, Any]) -> list[str]:
        company = node.get("hiringOrganization")
        parts = (("Profil recherché", node.get("qualifications")),
                 ("Entreprise", company.get("description")
                  if isinstance(company, dict) else None))
        return [f"{name} :\n{html_to_text(text)}" for name, text in parts
                if isinstance(text, str) and text.strip()]


TOOL = Tool(name="fetch_apec", stage="sourcing",
            parser=board_parser("fetch_apec", __doc__),
            handler=lambda args: fetch_board(Apec(), args))


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
