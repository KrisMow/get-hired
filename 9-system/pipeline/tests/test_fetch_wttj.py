"""Welcome to the Jungle (WTTJ) is a job-board Source: its job-name × town landing
pages are read by plain HTTP, its job pages (refused to a plain GET) with the
headless browser. What every board shares is tested through HelloWork in
test_fetch_hellowork; these tests cover WTTJ's own: its landing pages (page 1 only,
robots.txt disallows any query string), a missing page that answers 200, job links,
and the job page's JobPosting. The pages are fictional and built here."""

from __future__ import annotations

import json

from jobpipe.tools.fetch_wttj import WTTJ
from test_fetch_hellowork import by_url, requested, site

FETCH = "jobpipe.tools.fetch_wttj"
SITE = "https://www.welcometothejungle.com"


def landing(metier: str, ville: str = "toulouse-31000") -> str:
    return f"{SITE}/fr/pages/emploi-{metier}-{ville}"


def job(company: str, slug: str) -> str:
    return f"{SITE}/fr/companies/{company}/jobs/{slug}"


def listing_page(*jobs: tuple[str, str]) -> str:
    """A landing page: each job card links its page twice (picture and title), with a
    tracking query; the companies list below links elsewhere."""
    cards = "".join(
        f'<li data-testid="jobs-results-list-list-item-wrapper">'
        f'<a href="/fr/companies/{co}/jobs/{slug}?q=abc&amp;o=1"><img alt="{co}"></a>'
        f'<a href="/fr/companies/{co}/jobs/{slug}"><h2>Poste {slug}</h2></a></li>'
        for co, slug in jobs)
    return ("<html><head><title>Customer Success Manager Toulouse (31000) - offres "
            "d'emploi</title></head><body>"
            f'<ul data-testid="jobs-results-list">{cards}</ul>'
            '<ul data-testid="companies-results-list"><li><a href="/fr/companies/'
            'garonne-saas">Garonne SaaS</a></li></ul></body></html>')


MISSING_PAGE = ("<html><head><title data-react-helmet=\"true\">Erreur 404</title></head>"
                "<body><h1>Erreur 404</h1><p>Cette page n'existe pas.</p></body></html>")


def job_page(slug: str, *, title: str = "Customer Success Manager",
             company: str = "Garonne SaaS", contract: str = "CDI",
             qualifications: str | None = "3 ans en relation client B2B. Anglais courant.",
             salary: dict | None = None) -> str:
    node = {
        "@context": "https://schema.org", "@type": "JobPosting", "title": title,
        "description": (f"<p><strong>{company}</strong> édite un logiciel de planning.</p>"
                        f"<h2>Descriptif du poste</h2><p>Offre {slug} : vous suivez un "
                        "portefeuille de 60 clients PME et menez leurs renouvellements.</p>"),
        "datePosted": "2026-11-27T07:51:17Z",
        "employmentType": "FULL_TIME",
        "hiringOrganization": {"@type": "Organization", "name": company},
        "identifier": {"@type": "PropertyValue", "name": company, "value": f"id-{slug}"},
        "jobLocation": [{"@type": "Place", "address": {
            "@type": "PostalAddress", "addressCountry": "FR", "addressLocality": "Toulouse",
            "addressRegion": "Haute-Garonne", "postalCode": "31000"}}],
        "experienceRequirements": {"@type": "OccupationalExperienceRequirements",
                                   "monthsOfExperience": 36},
    }
    if qualifications:
        node["qualifications"] = qualifications
    if salary:
        node["baseSalary"] = {"@type": "MonetaryAmount", "currency": "EUR",
                              "value": {"@type": "QuantitativeValue", **salary}}
    # The logo's SVG title comes first; the page's own title is rendered last.
    page_title = f"{title} - {company} - {contract} à Toulouse"
    return (f'<html><head><meta property="og:title" content="{page_title}">'
            f'<script type="application/ld+json">{json.dumps(node)}</script></head><body>'
            "<svg><title>Welcome to the jungle logo</title></svg><main>Page</main>"
            f'<title data-react-helmet="true">{page_title}</title></body></html>')


def switch_on(vault, **limits) -> None:
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"wttj": {"enabled": True, **limits}}})


def queries(vault, profile: str, *listed: dict) -> None:
    vault.set_frontmatter(f"2-profiles/{profile}/search.md",
                          {"queries": {"wttj": list(listed)}})


def run_with(vault, pages: dict):
    return vault.run(FETCH, env=site(vault, pages, "wttj"))


def text_of(vault, url: str) -> str:
    [pid] = [pid for pid, posting in vault.postings().items() if posting["url"] == url]
    return (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8")


CSM = {"metiers": ["customer-success-manager"], "ville": "toulouse-31000"}


def test_each_job_on_a_landing_page_becomes_a_posting_with_its_whole_ad(vault):
    switch_on(vault, max_pages=3)
    queries(vault, "hybrid", CSM)
    first, second = job("garonne-saas", "csm_toulouse"), job("canal-rh", "csm-junior_toulouse")
    run = run_with(vault, {
        landing("customer-success-manager"): listing_page(
            ("garonne-saas", "csm_toulouse"), ("canal-rh", "csm-junior_toulouse")),
        first: job_page("csm_toulouse", salary={"minValue": 38000, "maxValue": 42000,
                                                "unitText": "YEAR"}),
        second: job_page("csm-junior_toulouse", title="CSM junior", company="Canal RH",
                         contract="CDD", qualifications=None),
    })

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = by_url(vault)
    assert set(postings) == {first, second}
    posting = postings[first]
    assert posting["title"] == "Customer Success Manager"
    assert posting["company_raw"] == "Garonne SaaS"
    assert posting["location_raw"] == "Toulouse (31000)"
    assert posting["contract"] == "cdi"
    assert (posting["sources"], posting["found_by"]) == (["wttj"], ["hybrid"])
    assert posting["text_status"] == "full"
    assert posting["salary_stated"] == "De 38 000 € à 42 000 € par an"
    text = text_of(vault, first)
    for words in ("portefeuille de 60 clients", "Profil recherché",
                  "3 ans en relation client B2B", "Expérience : 3 ans minimum"):
        assert words in text
    assert postings[second]["contract"] == "cdd"
    # Page 1 only: robots.txt disallows the query string a next page needs.
    assert requested(vault, "wttj") == sorted([landing("customer-success-manager"),
                                               first, second])


def test_a_landing_page_wttj_does_not_have_answers_200_and_is_listed_as_not_found(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"metiers": ["chef-de-projet", "customer-success-manager"],
                               "ville": "toulouse-31000"})
    run = run_with(vault, {
        landing("chef-de-projet"): MISSING_PAGE,
        landing("customer-success-manager"): listing_page(("garonne-saas", "csm_toulouse")),
        job("garonne-saas", "csm_toulouse"): job_page("csm_toulouse"),
    })

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["data"]["queries_not_found"] == [landing("chef-de-projet")]
    assert set(by_url(vault)) == {job("garonne-saas", "csm_toulouse")}


def test_a_landing_page_without_its_job_list_is_a_layout_change(vault):
    switch_on(vault)
    queries(vault, "hybrid", CSM)

    run = run_with(vault, {landing("customer-success-manager"): "<html>new look</html>"})

    assert (run.exit_code, run.body["code"]) == (5, "E105")


def test_a_bot_check_on_a_job_page_stops_wttj_and_keeps_what_was_read(vault):
    switch_on(vault)
    queries(vault, "hybrid", CSM)
    run = run_with(vault, {
        landing("customer-success-manager"): listing_page(("a", "one"), ("b", "two")),
        job("a", "one"): job_page("one"),
        job("b", "two"): ("<title>ERROR: The request could not be satisfied</title>", 403),
    })

    assert (run.exit_code, run.body["code"]) == (4, "E102")
    assert set(by_url(vault)) == {job("a", "one")}


def test_wttj_reads_landing_pages_by_plain_http_and_job_pages_with_the_browser():
    board = WTTJ()
    landing_url = landing("ux-designer")
    job_url = job("garonne-saas", "ux_toulouse")

    assert (board.reads_with(landing_url), board.reads_with(job_url)) == ("http", "browser")
    assert board.wait_for(job_url) is not None
    assert board.page_url(landing_url, 1) == landing_url
    assert board.last_page(listing_page(("a", "one")))


def test_a_bad_query_names_the_profile_and_the_field(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"metiers": ["Customer Success"], "ville": "toulouse-31000"})

    run = run_with(vault, {})

    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": "hybrid", "field": "queries.wttj[0].metiers"}
