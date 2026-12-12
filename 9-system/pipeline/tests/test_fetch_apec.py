"""APEC is a job-board Source read wholly with the headless browser (it refuses any
plain GET). What every board shares is tested through HelloWork in
test_fetch_hellowork; these tests cover APEC's own: its search URLs and paging, the
result links, an empty search, and the job page's JobPosting with the profile
sought and the company after the description. The pages are fictional and built
here."""

from __future__ import annotations

import json
from urllib.parse import quote

from jobpipe.tools.fetch_apec import Apec
from test_fetch_hellowork import by_url, requested, site

FETCH = "jobpipe.tools.fetch_apec"
SITE = "https://www.apec.fr"
SEARCH = f"{SITE}/candidat/recherche-emploi.html/emploi"


def search(what: str, departement: str = "31", page: int = 0) -> str:
    return f"{SEARCH}?motsCles={quote(what)}&lieux={departement}&page={page}"


def job(number: str) -> str:
    return f"{SEARCH}/detail-offre/{number}"


def listing_page(*numbers: str, more: bool = False) -> str:
    """A result page as the browser shows it: one card per offer, each linking its
    detail page with the search's query, and the pager."""
    cards = "".join(
        f'<apec-recherche-card-resultat><a class="rod-offre-list-card" '
        f'href="/candidat/recherche-emploi.html/emploi/detail-offre/{n}?q=x&amp;'
        f'selectedIndex={i}&amp;page=0"><h2>Offre {n}</h2></a></apec-recherche-card-resultat>'
        for i, n in enumerate(numbers))
    following = ('<li class="chevron-r"><a href="/candidat/recherche-emploi.html/emploi?'
                 'q=x&amp;page=1"></a></li>' if more else '<li class="chevron-r"></li>')
    return ("<html><head><title>Offres d'emploi technicien support | Apec</title></head>"
            f'<body><div class="rod-offre-list">{cards}</div>'
            f'<div class="pagination_ui"><div class="pagination-nvid"><ul>'
            f'<li class="active"><a>1</a></li>{following}</ul></div></div></body></html>')


EMPTY_SEARCH = ("<html><head><title>Offres d'emploi tourneur sur bois | Apec</title>"
                "<meta name=\"description\" content=\"Découvrez nos 0 offres d'emploi\">"
                "</head><body><p>Aucune offre ne correspond à votre recherche.</p>"
                "</body></html>")


def job_page(number: str, *, title: str = "TECHNICIEN SUPPORT INFORMATIQUE F/H",
             company: str = "Garonne Industrie", contract: str = "CDI") -> str:
    node = {
        "@context": "https://schema.org", "@type": "JobPosting", "title": title,
        "description": f"Offre {number}. Vous assurez le support de niveau 2 des "
                       "utilisateurs de nos trois sites.",
        "qualifications": "Bac+3 en informatique, 2 ans en support utilisateurs.",
        "industry": "FABRICATION DE MATÉRIEL AÉRONAUTIQUE",
        "employmentType": "FULL_TIME",
        "datePosted": "2026-12-02 21:59:04 +0100",
        "validThrough": "2027-01-01 21:59:04 +0100",
        "hiringOrganization": {"@type": "Organization", "name": company,
                               "description": f"{company}, sous-traitant aéronautique "
                                              "de 300 personnes."},
        "baseSalary": {"@type": "MonetaryAmount", "currency": "EUR", "value": {
            "@type": "QuantitativeValue", "unitText": "YEAR", "minValue": "35000.00",
            "maxValue": "40000.00", "value": "35 - 40 k€ brut annuel"}},
        "skills": "Support utilisateurs, Active Directory",
        "url": job(number),
        "experienceRequirements": {"@type": "OccupationalExperienceRequirements",
                                   "monthsOfExperience": 24},
        "jobLocation": {"@type": "Place", "address": {
            "@type": "PostalAddress", "postalCode": "31395", "addressLocality": "MURET"}},
    }
    return (f"<html><head><title>Offre d`emploi {title} Muret - 31 | Apec</title>"
            f'<script type="application/ld+json">{json.dumps(node)}</script></head><body>'
            '<div class="rod-detail-keypoints-tags"><div class="rod-tooltip-container">'
            f'<span class="rod-tags">{contract}</span></div><div class="rod-tooltip-container">'
            '<span class="rod-tags">Télétravail partiel</span></div></div>'
            '<section class="rod-detail-description"><h2>Descriptif du poste</h2></section>'
            "</body></html>")


def switch_on(vault, **limits) -> None:
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"apec": {"enabled": True, **limits}}})


def queries(vault, profile: str, *listed: dict) -> None:
    vault.set_frontmatter(f"2-profiles/{profile}/search.md",
                          {"queries": {"apec": list(listed)}})


def run_with(vault, pages: dict):
    return vault.run(FETCH, env=site(vault, pages, "apec"))


def text_of(vault, url: str) -> str:
    [pid] = [pid for pid, posting in vault.postings().items() if posting["url"] == url]
    return (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8")


SUPPORT = {"what": "technicien support informatique", "departement": "31"}


def test_each_search_result_becomes_a_posting_with_its_whole_ad(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "hybrid", SUPPORT)
    run = run_with(vault, {
        search("technicien support informatique"): listing_page("101W", "102W"),
        job("101W"): job_page("101W"),
        job("102W"): job_page("102W", title="CHARGÉ DE SUPPORT F/H", contract="CDD"),
    })

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = by_url(vault)
    assert set(postings) == {job("101W"), job("102W")}
    posting = postings[job("101W")]
    assert posting["title"] == "TECHNICIEN SUPPORT INFORMATIQUE F/H"
    assert posting["company_raw"] == "Garonne Industrie"
    assert posting["location_raw"] == "MURET (31395)"
    assert posting["contract"] == "cdi"
    assert (posting["sources"], posting["found_by"]) == (["apec"], ["hybrid"])
    assert posting["text_status"] == "full"
    assert posting["salary_stated"] == "De 35 000 € à 40 000 € par an"
    text = text_of(vault, job("101W"))
    for words in ("support de niveau 2", "Profil recherché",
                  "2 ans en support utilisateurs", "Entreprise",
                  "sous-traitant aéronautique", "Compétences : Support utilisateurs",
                  "Publiée le : 2026-12-02"):
        assert words in text
    assert postings[job("102W")]["contract"] == "cdd"


def test_results_are_paged_while_the_pager_shows_a_next_page(vault):
    switch_on(vault, max_pages=3)
    queries(vault, "hybrid", SUPPORT)
    words = "technicien support informatique"
    run = run_with(vault, {
        search(words): listing_page("101W", more=True),
        search(words, page=1): listing_page("102W"),
        job("101W"): job_page("101W"), job("102W"): job_page("102W"),
    })

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(by_url(vault)) == {job("101W"), job("102W")}
    assert search(words, page=2) not in requested(vault, "apec")


def test_an_empty_search_brings_nothing_and_is_no_layout_change(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"what": "tourneur sur bois", "departement": "31"})

    run = run_with(vault, {search("tourneur sur bois"): EMPTY_SEARCH})

    assert run.exit_code == 0, run.stdout + run.stderr
    assert vault.postings() == {}


def test_a_result_page_without_its_list_is_a_layout_change(vault):
    switch_on(vault)
    queries(vault, "hybrid", SUPPORT)

    run = run_with(vault, {search("technicien support informatique"): "<html>new</html>"})

    assert (run.exit_code, run.body["code"]) == (5, "E105")


def test_a_datadome_check_stops_apec_for_the_run(vault):
    switch_on(vault)
    queries(vault, "hybrid", SUPPORT)
    blocked = '<html><script src="https://ct.captcha-delivery.com/c.js"></script></html>'

    run = run_with(vault, {search("technicien support informatique"): (blocked, 403)})

    assert (run.exit_code, run.body["code"]) == (4, "E102")


def test_apec_reads_every_page_with_the_browser_waiting_for_its_content():
    board = Apec()

    for url in (search("chef de projet"), job("101W")):
        assert board.reads_with(url) == "browser"
    assert "detail-offre" in board.wait_for(search("chef de projet"))
    # The page's script adds the JobPosting after the ad shows.
    assert board.wait_for(job("101W")) == 'script[type="application/ld+json"]'


def test_a_town_code_is_refused_as_apec_finds_nothing_with_it(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"what": "chef de projet", "departement": "31555"})

    run = run_with(vault, {})

    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": "hybrid", "field": "queries.apec[0].departement"}
