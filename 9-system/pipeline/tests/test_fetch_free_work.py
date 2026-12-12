"""Free-Work is a job-board Source read from the JSON API its own search page calls.
What every board shares is tested through HelloWork in test_fetch_hellowork; these
tests cover Free-Work's own: its API URLs, its items mapped to Sightings, paging
through `hydra:next`, and job pages that are never read. The API pages are
fictional and built here."""

from __future__ import annotations

import json
from urllib.parse import urlencode

from test_fetch_hellowork import by_url, requested, site

FETCH = "jobpipe.tools.fetch_free_work"
SITE = "https://www.free-work.com"
API = f"{SITE}/api/job_postings"
TOULOUSE = "fr~occitanie~haute-garonne~toulouse"


def search(keywords: str, where: str = "toulouse", page: int = 1, radius: int = 30,
           contracts: str | None = None) -> str:
    params = {"page": page, "itemsPerPage": 16, "order": "date", "searchKeywords": keywords}
    if where == "toulouse":
        params |= {"locationKeys": TOULOUSE, "locationRadius": radius}
    else:
        params["remoteMode"] = "full"
    if contracts:
        params["contracts"] = contracts
    return f"{API}?{urlencode(params)}"


def job_url(slug: str, job: str = "developpeur") -> str:
    return f"{SITE}/fr/tech-it/job-mission/{job}/{slug}"


def item(number: int, **fields) -> dict:
    """One fictional API job posting."""
    return {
        "@type": "JobPosting", "id": number, "slug": f"offre-{number}",
        "title": f"Développeur automatisation n8n {number}",
        "description": "<p>Vous concevez des <strong>workflows n8n</strong> pour nos clients.</p>",
        "candidateProfile": "<p>3 ans d'expérience en intégration d'API.</p>",
        "companyDescription": "<p>ESN toulousaine de 40 personnes.</p>",
        "company": {"name": "Garonne Digital", "slug": "garonne-digital"},
        "job": {"nameForUserSlug": "developpeur"},
        "location": {"locality": "Toulouse", "label": "Toulouse, Occitanie",
                     "key": TOULOUSE},
        "contracts": ["permanent"], "remoteMode": "partial", "experienceLevel": "intermediate",
        "minAnnualSalary": 38000, "maxAnnualSalary": 45000,
        "minDailySalary": None, "maxDailySalary": None,
        "durationValue": None, "durationPeriod": None, "startsAt": None,
        "skills": [{"name": "n8n"}, {"name": "API REST"}],
        "publishedAt": "2026-11-28T09:00:00+01:00",
        "external": False, "externalSource": None, "applicationUrl": None,
        **fields,
    }


def api_page(*items: dict, next_page: str | None = None) -> str:
    view = {"@id": "/api/job_postings?page=1", "@type": "hydra:PartialCollectionView"}
    if next_page:
        view["hydra:next"] = next_page
    return json.dumps({"@context": "/api/contexts/JobPosting", "@type": "hydra:Collection",
                       "hydra:totalItems": len(items), "hydra:member": list(items),
                       "hydra:view": view}, ensure_ascii=False)


def switch_on(vault, **limits) -> None:
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"free_work": {"enabled": True, **limits}}})


def queries(vault, profile: str, *listed: dict) -> None:
    vault.set_frontmatter(f"2-profiles/{profile}/search.md",
                          {"queries": {"free_work": list(listed)}})


def run_with(vault, pages: dict):
    return vault.run(FETCH, env=site(vault, pages, "free_work"))


def text_of(vault, url: str) -> str:
    [pid] = [pid for pid, posting in vault.postings().items() if posting["url"] == url]
    return (vault.root / "5-job-postings" / f"{pid}.md").read_text(encoding="utf-8")


def test_each_api_item_becomes_a_posting_without_reading_its_job_page(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "hybrid", {"keywords": "n8n", "where": "toulouse"})
    freelance = item(2, title="Consultant Make Integromat", contracts=["contractor"],
                     remoteMode="full", minAnnualSalary=None, maxAnnualSalary=None,
                     minDailySalary=400, maxDailySalary=550, durationValue=6,
                     durationPeriod="month", startsAt="2027-01-04T00:00:00+01:00",
                     experienceLevel="senior", job={"nameForUserSlug": "consultant"})
    # Job pages are not recorded: reading one would crash the fetcher.
    run = run_with(vault, {search("n8n"): api_page(item(1), freelance)})

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = by_url(vault)
    assert set(postings) == {job_url("offre-1"), job_url("offre-2", "consultant")}
    first = postings[job_url("offre-1")]
    assert first["title"] == "Développeur automatisation n8n 1"
    assert first["company_raw"] == "Garonne Digital"
    assert first["location_raw"] == "Toulouse, Occitanie"
    assert (first["contract"], first["remote"]) == ("cdi", "hybrid")
    assert first["sources"] == ["free_work"]
    assert first["found_by"] == ["hybrid"]
    assert first["text_status"] == "full"
    assert first["salary_stated"] == "De 38 000 € à 45 000 € par an"
    text = text_of(vault, job_url("offre-1"))
    for words in ("workflows n8n", "3 ans d'expérience en intégration d'API.",
                  "ESN toulousaine", "Compétences : n8n, API REST", "Niveau : intermediate",
                  "Publiée le : 2026-11-28"):
        assert words in text
    second = postings[job_url("offre-2", "consultant")]
    assert (second["contract"], second["remote"]) == ("freelance", "full")
    assert second["salary_stated"] == "De 400 € à 550 € par jour"
    assert (second["salary_net_min"], second["salary_net_max"]) == (4610, 6340)
    text = text_of(vault, job_url("offre-2", "consultant"))
    for words in ("TJM : 400–550 €", "Durée : 6 mois", "Démarrage : 2027-01-04"):
        assert words in text
    assert requested(vault, "free_work") == [search("n8n")]


def test_several_contracts_are_listed_and_the_contract_is_inferred(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "hybrid", {"keywords": "n8n", "where": "toulouse"})
    both = item(3, contracts=["permanent", "contractor"], remoteMode=None,
                minDailySalary=450, maxDailySalary=450)

    run = run_with(vault, {search("n8n"): api_page(both)})

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = by_url(vault)[job_url("offre-3")]
    assert posting["contract"] == "cdi"
    assert posting["salary_stated"] == "De 38 000 € à 45 000 € par an"
    text = text_of(vault, job_url("offre-3"))
    assert "Contrats : CDI, Freelance" in text
    assert "TJM : 450 €" in text


def test_copies_of_other_boards_ads_are_skipped(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "hybrid", {"keywords": "n8n", "where": "remote"})
    copy = item(4, external=True, externalSource="hellowork",
                applicationUrl="https://www.hellowork.com/fr-fr/emplois/4.html")

    run = run_with(vault, {search("n8n", "remote"): api_page(item(5), copy)})

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(by_url(vault)) == {job_url("offre-5")}


def test_paging_follows_hydra_next_and_stops_on_the_last_page(vault):
    switch_on(vault, max_pages=3)
    queries(vault, "hybrid", {"keywords": "agents IA LLM", "where": "toulouse",
                              "contracts": ["contractor", "permanent"]})
    first = search("agents IA LLM", contracts="contractor,permanent")
    second = search("agents IA LLM", page=2, contracts="contractor,permanent")

    run = run_with(vault, {first: api_page(item(6), next_page="/api/job_postings?page=2"),
                           second: api_page(item(7))})

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(by_url(vault)) == {job_url("offre-6"), job_url("offre-7")}
    assert requested(vault, "free_work") == sorted([first, second])


def test_the_search_radius_is_the_profiles(vault):
    switch_on(vault, max_pages=1)
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"radius_km": 50})
    queries(vault, "hybrid", {"keywords": "n8n", "where": "toulouse"})

    run = run_with(vault, {search("n8n", radius=50): api_page()})

    assert run.exit_code == 0, run.stdout + run.stderr
    assert vault.postings() == {}


def test_an_answer_without_its_job_list_is_a_layout_change(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"keywords": "n8n", "where": "toulouse"})

    run = run_with(vault, {search("n8n"): json.dumps({"hydra:totalItems": 3})})

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E105"


def test_a_refusal_or_a_rate_limit_stops_free_work(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"keywords": "n8n", "where": "toulouse"})

    refused = run_with(vault, {search("n8n"): ("Forbidden", 403)})
    limited = run_with(vault, {search("n8n"): ("slow down", 429)})

    assert (refused.exit_code, refused.body["code"]) == (4, "E102")
    assert (limited.exit_code, limited.body["code"], limited.body["next_step"]) == (
        3, "E103", "wait")


def test_a_bad_query_names_the_profile_and_the_field(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"keywords": "n8n", "where": "paris"})

    run = run_with(vault, {})

    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": "hybrid", "field": "queries.free_work[0].where"}


def test_an_unknown_contract_is_refused(vault):
    switch_on(vault)
    queries(vault, "hybrid", {"keywords": "n8n", "where": "remote", "contracts": ["cdi"]})

    run = run_with(vault, {})

    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": "hybrid",
                                "field": "queries.free_work[0].contracts"}
