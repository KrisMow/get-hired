"""Meteojob is a job-board Source read from its keyword search. What every board
shares (paging, limits, errors) is tested through HelloWork in test_fetch_hellowork;
these tests cover what is Meteojob's own: its search URLs and result cards."""

from __future__ import annotations

from urllib.parse import urlencode

from test_fetch_hellowork import by_url, job_page, requested, site

FETCH = "jobpipe.tools.fetch_meteojob"
SITE = "https://www.meteojob.com"


def search(what: str, where: str = "Toulouse", page: int = 1) -> str:
    url = f"{SITE}/jobs?" + urlencode({"what": what, "where": where})
    return url if page == 1 else f"{url}&page={page}"


def job(number: int) -> str:
    return f"{SITE}/jobs/{number}"


def results_page(*numbers: int) -> str:
    cards = "".join(
        f'<app-offer-list-item><article><h2><a href="/jobs/{n}">Offre {n}</a></h2>'
        f"</article></app-offer-list-item>" for n in numbers)
    # A link outside the result cards (a suggestion, an ad) is not a result.
    return (f"<html><body><h1>{len(numbers)} emplois correspondent à vos critères</h1>"
            f'{cards}<aside><a href="/jobs/999">Suggestion</a></aside></body></html>')


EMPTY = "<html><body><p>Désolé, aucune offre ne correspond à votre recherche.</p></body></html>"


def switch_on(vault, **limits) -> None:
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"meteojob": {"enabled": True, **limits}}})


def queries(vault, profile: str, *listed: dict) -> None:
    vault.set_frontmatter(f"2-profiles/{profile}/search.md",
                          {"queries": {"meteojob": list(listed)}})


def test_the_search_results_become_postings_found_by_the_profiles_asking(vault):
    switch_on(vault, max_pages=2)
    queries(vault, "menuisier", {"what": "menuisier agenceur", "where": "Toulouse"})
    queries(vault, "hybrid", {"what": "technicien support", "where": "Toulouse"})
    env = site(vault, {
        search("menuisier agenceur"): results_page(11, 12),
        search("menuisier agenceur", page=2): results_page(13),
        search("technicien support"): results_page(21),
        search("technicien support", page=2): EMPTY,
        job(11): job_page(11), job(12): job_page(12), job(13): job_page(13),
        job(21): job_page(21, title="Technicien support N2 H/F", contract="CDD"),
    }, "meteojob")

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = by_url(vault)
    assert set(postings) == {job(11), job(12), job(13), job(21)}
    assert postings[job(11)]["found_by"] == ["menuisier"]
    assert postings[job(21)]["found_by"] == ["hybrid"]
    assert postings[job(21)]["contract"] == "cdd"
    assert postings[job(21)]["sources"] == ["meteojob"]
    assert job(999) not in requested(vault, "meteojob")
    [line] = vault.trace_lines()
    assert line["tool"] == "fetch_meteojob"


def test_a_search_with_no_result_is_not_a_layout_change(vault):
    switch_on(vault)
    queries(vault, "menuisier", {"what": "ébéniste marqueteur", "where": "Toulouse"})

    run = vault.run(FETCH, env=site(vault, {search("ébéniste marqueteur"): EMPTY}, "meteojob"))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert vault.postings() == {}


def test_a_search_page_without_result_cards_is_a_layout_change(vault):
    switch_on(vault)
    queries(vault, "menuisier", {"what": "menuisier", "where": "Toulouse"})

    run = vault.run(FETCH, env=site(vault, {search("menuisier"): "<html>new look</html>"}, "meteojob"))

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E105"


def test_a_query_without_keywords_names_the_profile_and_the_field(vault):
    switch_on(vault)
    queries(vault, "menuisier", {"what": " ", "where": "Toulouse"})

    run = vault.run(FETCH, env=site(vault, {}, "meteojob"))

    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": "menuisier", "field": "queries.meteojob[0].what"}
