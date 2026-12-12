"""Welcome to the Jungle fetcher: new offers on WTTJ's job-name pages become Postings.

WTTJ's robots.txt disallows every address with a query string (`/*?`), so its
search and the next pages of a list are off-limits. A query reads the landing page
WTTJ keeps for some job names in a town, `/fr/pages/emploi-<metier>-<ville>`, page 1
only (about 20 jobs). A Profile lists them in its search note:

    queries:
      wttj:
        - metiers: [customer-success-manager, product-manager]
          ville: toulouse-31000

Only WTTJ's own job names have a page (they are listed in its sitemap
`sitemaps/seo-jobs.0.xml.gz`); a page it does not have answers 200 with "Erreur
404" and is listed in `queries_not_found`. A landing page can list jobs in other
towns too. The landing pages are read by plain HTTP; the job pages,
`/fr/companies/<company>/jobs/<slug>`, refuse a plain GET (CloudFront) and are read
with the headless browser (jobpipe.adapters.browser). Each job
page's `JobPosting` becomes a Sighting, with the profile sought (`qualifications`)
after the description; the contract comes from the page title (`og:title`, "… -
CDI à Toulouse"). Switch and limits: `sources.wttj` in 3-settings/sources.md
(`enabled`, `max_offers`; `max_pages` has no effect). Everything else, and the
errors, as every job-board Source: see jobpipe.boards.
"""

from __future__ import annotations

import sys
import urllib.parse
from typing import Any, Literal

from bs4 import BeautifulSoup

from jobpipe.boards import Board, board_parser, fetch_board
from jobpipe.fulltext import html_to_text
from jobpipe.profiles import Profile
from jobpipe.tool import Tool

SITE = "https://www.welcometothejungle.com"
LANDING = SITE + "/fr/pages/emploi-{metier}-{ville}"
_JOB_LINKS = '[data-testid="jobs-results-list"] a[href^="/fr/companies/"][href*="/jobs/"]'


class WTTJ(Board):
    source = "wttj"
    label = "Welcome to the Jungle"

    def listings(self, profile: Profile) -> list[str]:
        return [LANDING.format(metier=metier, ville=query.ville)
                for query in profile.queries.wttj for metier in query.metiers]

    def page_url(self, listing: str, page: int) -> str:
        return listing  # page 1 only: last_page

    def last_page(self, page: str) -> bool:
        return True

    def not_found(self, page: str) -> bool:
        titles = BeautifulSoup(page, "html.parser").find_all("title")
        return any("Erreur 404" in title.get_text() for title in titles)

    def job_links(self, page: str) -> list[str] | None:
        soup = BeautifulSoup(page, "html.parser")
        if soup.select_one('[data-testid="jobs-results-list"]') is None:
            return None
        links = (urllib.parse.urljoin(SITE, str(link["href"]).split("?")[0])
                 for link in soup.select(_JOB_LINKS))
        return list(dict.fromkeys(links))

    def reads_with(self, url: str) -> Literal["http", "browser"]:
        return "browser" if "/jobs/" in url else "http"

    def wait_for(self, url: str) -> str | None:
        return 'script[type="application/ld+json"]'

    def contract_text(self, soup: BeautifulSoup) -> str:
        # "<job> - <company> - CDI à Toulouse": only the last part, so a word in the
        # job's or the company's name is never taken for the contract. The page's
        # <title> can come after the logo's SVG titles, so og:title is read first.
        meta = soup.find("meta", attrs={"property": "og:title"})
        title = str(meta.get("content") or "") if meta else ""
        if not title and soup.title:
            title = soup.title.get_text(" ")
        return title.rsplit(" - ", 1)[-1]

    def more_text(self, node: dict[str, Any]) -> list[str]:
        profile = node.get("qualifications")
        if isinstance(profile, str) and profile.strip():
            return [f"Profil recherché :\n{html_to_text(profile)}"]
        return []


TOOL = Tool(name="fetch_wttj", stage="sourcing",
            parser=board_parser("fetch_wttj", __doc__),
            handler=lambda args: fetch_board(WTTJ(), args))


def main() -> None:
    sys.exit(TOOL.main())


if __name__ == "__main__":
    main()
