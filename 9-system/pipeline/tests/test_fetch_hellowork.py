"""HelloWork is a job-board Source: the fetcher run as a subprocess against recorded
landing pages (a JSON-LD ItemList of job links) and job pages (a JSON-LD JobPosting).
The pages are fictional and built here; a page left unrecorded crashes the fetcher
when it is requested, which is how a test sees it was not."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from conftest import NOW
from jobpipe.boards import Board, fetch_board, recording_name
from jobpipe.errors import ToolError

FETCH = "jobpipe.tools.fetch_hellowork"
SITE = "https://www.hellowork.com"
TODAY = "2026-11-29"  # the date of conftest's NOW


def landing(metier: str, ville: str = "toulouse-31000", page: int = 1) -> str:
    url = f"{SITE}/fr-fr/emploi/metier_{metier}-ville_{ville}.html"
    return url if page == 1 else f"{url}?p={page}"


def job(number: int) -> str:
    return f"{SITE}/fr-fr/emplois/{number}.html"


def listing_page(*numbers: int) -> str:
    items = [{"@type": "ListItem", "url": job(n), "position": i + 1}
             for i, n in enumerate(numbers)]
    graph = {"@context": "https://schema.org", "@type": "ItemList",
             "itemListElement": items, "numberOfItems": len(items)}
    return _page("Emploi Menuisier Toulouse", graph)


def job_page(number: int, *, title: str = "Menuisier agenceur H/F",
             company: str = "Atelier Garonne", contract: str = "CDI",
             salary: dict | None = None, months: int | None = 24,
             description: str | None = None) -> str:
    node = {
        "@context": "https://schema.org", "@type": "JobPosting", "title": title,
        "description": description or (
            f"<p>Offre {number}. Nous recherchons un menuisier agenceur pour notre "
            "atelier de Toulouse. Fabrication et pose de mobilier sur mesure.</p>"),
        "url": job(number),
        "datePosted": "2026-11-28T09:00:00Z",
        "employmentType": ["FULL_TIME"],
        "hiringOrganization": {"@type": "Organization", "name": company},
        "jobLocation": {"@type": "Place", "address": {
            "@type": "PostalAddress", "addressLocality": "Toulouse", "postalCode": "31000"}},
        "skills": ["Menuiserie", "Lecture de plans"],
        "industry": "Artisanat",
    }
    if salary:
        node["baseSalary"] = {"@type": "MonetaryAmount", "currency": "EUR",
                              "value": {"@type": "QuantitativeValue", **salary}}
    if months:
        node["experienceRequirements"] = {"@type": "OccupationalExperienceRequirements",
                                          "monthsOfExperience": months}
    return _page(f"Offre d'emploi {contract} {title} Toulouse - {company} | Hellowork", node)


def _page(title: str, node: dict) -> str:
    return (f"<html><head><title>{title}</title>"
            f'<script type="application/ld&#x2B;json">{json.dumps(node)}</script>'
            "</head><body><main>Page</main></body></html>")


def site(vault, pages: dict[str, str | tuple[str, int]],
         source: str = "hellowork") -> dict[str, str]:
    """Record a board's pages {url: html, or (html, status)}; returns the env using them."""
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    folder = recordings / source
    folder.mkdir(parents=True)
    for url, page in pages.items():
        html, status = (page, 200) if isinstance(page, str) else page
        (folder / f"{recording_name(url)}.json").write_text(
            json.dumps({"status": status, "body": html}, ensure_ascii=False), encoding="utf-8")
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings), "JOBPIPE_HOST_DELAY": "0"}


def switch_on(vault, **limits) -> None:
    vault.set_frontmatter("3-settings/sources.md",
                          {"sources": {"hellowork": {"enabled": True, **limits}}})


def queries(vault, profile: str, *listed: dict) -> None:
    vault.set_frontmatter(f"2-profiles/{profile}/search.md",
                          {"queries": {"hellowork": list(listed)}})


def by_url(vault) -> dict[str, dict]:
    return {posting["url"]: posting for posting in vault.postings().values()}


def requested(vault, source: str = "hellowork") -> list[str]:
    """Every URL the board was sent today."""
    folder = vault.root / "9-system/data/raw" / TODAY / source
    return sorted(json.loads(path.read_text(encoding="utf-8"))["url"]
                  for path in folder.glob("*.json"))


def test_with_the_source_off_no_request_is_sent_and_the_fetch_succeeds(vault):
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})

    run = vault.run(FETCH, env=site(vault, {}))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["data"] == {"enabled": False}
    assert vault.postings() == {}
    [line] = vault.trace_lines()
    assert (line["tool"], line["stage"]) == ("fetch_hellowork", "sourcing")


def test_each_new_job_page_becomes_a_posting_with_its_whole_ad(vault):
    switch_on(vault)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    env = site(vault, {
        landing("menuisier"): listing_page(101, 102),
        landing("menuisier", page=2): listing_page(),
        job(101): job_page(101, salary={"minValue": 30000, "maxValue": 34000,
                                        "unitText": "YEAR"}),
        job(102): job_page(102, title="Menuisier poseur H/F", company="Temporis Interim",
                           contract="Intérim", salary={"minValue": 12.51, "unitText": "HOUR"}),
    })

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = by_url(vault)
    assert set(postings) == {job(101), job(102)}
    first = postings[job(101)]
    assert first["title"] == "Menuisier agenceur H/F"
    assert first["company_raw"] == "Atelier Garonne"
    assert first["location_raw"] == "Toulouse (31000)"
    assert first["contract"] == "cdi"
    assert first["sources"] == ["hellowork"]
    assert first["found_by"] == ["menuisier"]
    assert first["text_status"] == "full"
    assert first["salary_stated"] == "De 30 000 € à 34 000 € par an"
    assert first["salary_net_min"] == 1950
    text = (vault.root / "5-job-postings" / f"{_pid(vault, job(101))}.md").read_text("utf-8")
    assert "Fabrication et pose de mobilier sur mesure." in text
    assert "Expérience : 2 ans minimum" in text
    assert "Compétences : Menuiserie, Lecture de plans" in text
    second = postings[job(102)]
    assert second["contract"] == "interim"
    assert second["salary_stated"] == "12,51 € par heure"
    assert run.body["data"]["sources"]["hellowork"]["sightings"] == 2


def test_a_landing_page_two_profiles_ask_for_is_read_once_and_found_by_both(vault):
    switch_on(vault, max_pages=1)
    for profile in ("menuisier", "hybrid", "creative"):  # creative is paused
        queries(vault, profile, {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    queries(vault, "hybrid", {"metiers": ["menuisier", "ebeniste"], "ville": "toulouse-31000"})
    env = site(vault, {
        landing("menuisier"): listing_page(101),
        landing("ebeniste"): listing_page(201),
        job(101): job_page(101),
        job(201): job_page(201, title="Ébéniste H/F"),
    })

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert requested(vault) == sorted([landing("menuisier"), landing("ebeniste"),
                                       job(101), job(201)])
    postings = by_url(vault)
    assert postings[job(101)]["found_by"] == ["hybrid", "menuisier"]
    assert postings[job(201)]["found_by"] == ["hybrid"]
    assert {q["url"]: q["profiles"] for q in run.body["data"]["queries"]} == {
        landing("menuisier"): ["hybrid", "menuisier"], landing("ebeniste"): ["hybrid"]}


def test_a_job_already_a_posting_is_not_read_again_and_gains_the_profiles_finding_it(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    first = vault.run(FETCH, env=site(vault, {landing("menuisier"): listing_page(101),
                                              job(101): job_page(101)}))
    assert first.exit_code == 0, first.stdout + first.stderr
    queries(vault, "hybrid", {"metiers": ["menuisier"], "ville": "toulouse-31000"})

    # job(101) has no recording now: reading it again would crash the fetcher.
    run = vault.run(FETCH, env=site(vault, {landing("menuisier"): listing_page(101)}))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert by_url(vault)[job(101)]["found_by"] == ["hybrid", "menuisier"]


def test_paging_stops_at_max_pages_or_a_page_with_nothing_new(vault):
    switch_on(vault, max_pages=3)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"},
            {"metiers": ["ebeniste"], "ville": "toulouse-31000"})
    pages = {
        landing("menuisier"): listing_page(101),
        landing("menuisier", page=2): listing_page(102),
        landing("menuisier", page=3): listing_page(103),
        # ebeniste's second page shows only what its first did: no third page is read.
        landing("ebeniste"): listing_page(201),
        landing("ebeniste", page=2): listing_page(201),
    }
    env = site(vault, {**pages, **{job(n): job_page(n) for n in (101, 102, 103, 201)}})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(by_url(vault)) == {job(101), job(102), job(103), job(201)}
    assert landing("menuisier", page=4) not in requested(vault)


def test_max_offers_reads_new_jobs_in_turn_from_each_landing_page(vault):
    switch_on(vault, max_offers=2, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    queries(vault, "hybrid", {"metiers": ["ebeniste"], "ville": "toulouse-31000"})
    env = site(vault, {
        landing("menuisier"): listing_page(101, 102, 103),
        landing("ebeniste"): listing_page(201, 202),
        job(101): job_page(101), job(201): job_page(201),
    })

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(by_url(vault)) == {job(101), job(201)}
    assert run.body["data"]["offers_left_for_later"] == 3


def test_a_job_name_hellowork_has_no_page_for_is_listed_and_the_rest_carry_on(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["agenceur", "menuisier"], "ville": "toulouse-31000"})
    env = site(vault, {
        landing("agenceur"): ("<html>Erreur 404</html>", 404),
        landing("menuisier"): listing_page(101),
        job(101): job_page(101),
    })

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["data"]["queries_not_found"] == [landing("agenceur")]
    assert set(by_url(vault)) == {job(101)}


def test_a_gone_job_page_is_skipped(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    env = site(vault, {landing("menuisier"): listing_page(101, 102),
                       job(101): ("gone", 410), job(102): job_page(102)})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["data"]["skipped"] == [
        {"url": job(101), "detail": "job no longer on HelloWork (HTTP 410)"}]
    assert set(by_url(vault)) == {job(102)}


def test_a_refusal_stops_hellowork_for_the_run_and_keeps_what_was_read(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    env = site(vault, {landing("menuisier"): listing_page(101, 102, 103),
                       job(101): job_page(101), job(102): ("Request blocked", 403)})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 4, run.stdout + run.stderr
    assert (run.body["code"], run.body["next_step"]) == ("E102", "give_up")
    assert set(by_url(vault)) == {job(101)}


def test_a_rate_limit_says_wait(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})

    run = vault.run(FETCH, env=site(vault, {landing("menuisier"): ("slow down", 429)}))

    assert (run.exit_code, run.body["code"], run.body["next_step"]) == (3, "E103", "wait")


def empty_listing_page(name: str = "Directeur artistique") -> str:
    """A landing page with no offer today, as HelloWork shows it: no ItemList, an
    offer count of 0 in its analytics data and a "Pas de résultat" notice."""
    return (f"<html><head><title>Emploi {name} Toulouse (31000) | Hellowork</title></head>"
            f"<body><div data-values='{{\"Compteur-Offre\":\"0\"}}'></div>"
            f"<main>Pas de résultat pour Emploi {name} Toulouse</main></body></html>")


def test_a_landing_page_with_no_offer_today_is_empty_and_the_rest_carry_on(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier",
            {"metiers": ["directeur-artistique", "menuisier"], "ville": "toulouse-31000"})
    env = site(vault, {
        landing("directeur-artistique"): empty_listing_page(),
        landing("menuisier"): listing_page(101),
        job(101): job_page(101),
    })

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(by_url(vault)) == {job(101)}


def test_a_landing_page_without_its_job_list_is_a_layout_change(vault):
    switch_on(vault)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})

    run = vault.run(FETCH, env=site(vault, {landing("menuisier"): "<html>new look</html>"}))

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E105"


def test_job_pages_without_a_job_posting_are_a_layout_change(vault):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    env = site(vault, {landing("menuisier"): listing_page(101, 102),
                       job(101): "<html>new look</html>", job(102): "<html>new look</html>"})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E105"


def test_a_bad_query_names_the_profile_and_the_field(vault):
    switch_on(vault)
    queries(vault, "menuisier", {"metiers": ["Menuisier Agenceur"], "ville": "toulouse-31000"})

    run = vault.run(FETCH, env=site(vault, {}))

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert run.body["data"] == {"profile": "menuisier", "field": "queries.hellowork[0].metiers"}


def test_bad_limits_in_the_sources_note_are_refused(vault):
    switch_on(vault, max_offers=0)

    run = vault.run(FETCH, env=site(vault, {}))

    assert run.body["code"] == "E003"
    assert "sources.hellowork.max_offers" in run.body["detail"]


class ListedBoard(Board):
    """A board whose listing pages carry the jobs themselves (a JSON list), as an API
    does: its Sightings come from the listing and its job pages are never read."""
    source = "hellowork"  # borrows HelloWork's switch and limits
    label = "Listed"
    listing = f"{SITE}/api/jobs"

    def listings(self, profile):
        return [self.listing] if profile.slug == "menuisier" else []

    def page_url(self, listing, page):
        return f"{listing}?page={page}"

    def job_links(self, page):
        jobs = json.loads(page).get("jobs")
        return None if jobs is None else [item["url"] for item in jobs]

    def listed_sightings(self, page):
        return {item["url"]: {**item, "source": self.source, "text": f"Offre {item['title']}"}
                for item in json.loads(page)["jobs"]}

    def last_page(self, page):
        return not json.loads(page).get("next")


def listed(*numbers: int, more: bool = False) -> str:
    return json.dumps({"next": more, "jobs": [
        {"url": job(n), "title": f"Menuisier {n}", "company": "Atelier Garonne",
         "location": "Toulouse", "contract": "cdi", "salary": "De 30 000 € à 34 000 € par an"}
        for n in numbers]})


def fetch_listed(vault, monkeypatch, env: dict[str, str]):
    for name, value in {**env, "VAULT_PATH": str(vault.root), "JOBPIPE_NOW": NOW}.items():
        monkeypatch.setenv(name, value)
    return fetch_board(ListedBoard(), argparse.Namespace())


def test_a_board_listing_its_sightings_never_reads_a_job_page(vault, monkeypatch):
    switch_on(vault, max_pages=3, max_offers=3)
    # No job page is recorded: reading one would crash the fetch. The second page says
    # it is the last, so no third page is asked for.
    env = site(vault, {f"{ListedBoard.listing}?page=1": listed(101, 102, more=True),
                       f"{ListedBoard.listing}?page=2": listed(103, 104)})

    result = fetch_listed(vault, monkeypatch, env)

    postings = by_url(vault)
    assert set(postings) == {job(101), job(102), job(103)}
    assert postings[job(101)]["title"] == "Menuisier 101"
    assert postings[job(101)]["found_by"] == ["menuisier"]
    assert postings[job(101)]["salary_net_min"] == 1950
    assert postings[job(101)]["text_status"] == "full"
    assert result.data["offers_left_for_later"] == 1
    assert requested(vault) == [f"{ListedBoard.listing}?page=1",
                                f"{ListedBoard.listing}?page=2"]


def test_a_listed_job_already_a_posting_is_not_recorded_again(vault, monkeypatch):
    switch_on(vault, max_pages=1)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    first = vault.run(FETCH, env=site(vault, {landing("menuisier"): listing_page(101),
                                              job(101): job_page(101)}))
    assert first.exit_code == 0, first.stdout + first.stderr

    result = fetch_listed(vault, monkeypatch,
                          site(vault, {f"{ListedBoard.listing}?page=1": listed(101)}))

    assert result.data["postings"]["created"] == []
    assert by_url(vault)[job(101)]["title"] == "Menuisier agenceur H/F"


def test_a_listing_without_its_job_list_is_still_a_layout_change(vault, monkeypatch):
    switch_on(vault)

    with pytest.raises(ToolError) as stopped:
        fetch_listed(vault, monkeypatch, site(vault, {f"{ListedBoard.listing}?page=1": "{}"}))

    assert str(stopped.value).startswith("E105:")


def _pid(vault, url: str) -> str:
    [pid] = [pid for pid, posting in vault.postings().items() if posting["url"] == url]
    return pid


def test_with_days_asked_a_job_published_before_the_window_is_skipped(vault):
    switch_on(vault)
    queries(vault, "menuisier", {"metiers": ["menuisier"], "ville": "toulouse-31000"})
    env = site(vault, {
        landing("menuisier"): listing_page(101, 102),
        landing("menuisier", page=2): listing_page(),
        job(101): job_page(101),  # published 2026-11-28, the day before
        job(102): job_page(102).replace("2026-11-28T09:00:00Z", "2026-11-10T09:00:00Z"),
    })

    run = vault.run(FETCH, env={**env, "JOBPIPE_FETCH_DAYS": "7"})

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(by_url(vault)) == {job(101)}
    assert run.body["data"]["skipped"] == [
        {"url": job(102), "detail": "published 2026-11-10, before the 7-day window"}]
