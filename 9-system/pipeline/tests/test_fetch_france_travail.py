"""France Travail is a source read from its public job search: the fetcher run as a
subprocess against recorded search result pages (as card records) and offer JSON."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from jobpipe.adapters.france_travail import DISTANCES_KM, search_page

import jev_bodies

FETCH = "jobpipe.tools.fetch_france_travail"
RECORDED = Path(__file__).resolve().parent / "recordings" / "france_travail"
FT_DETAIL = "https://candidat.francetravail.fr/offres/recherche/detail/"
TODAY = "2026-11-29"  # the date of conftest's NOW


QUERY = {"domaines": ["M18"], "commune": "31555"}
# The fixture's Profiles: menuisier and hybrid both list QUERY; creative is paused.
LISTING_QUERY = ("hybrid", "menuisier")


def _queries(vault, profile: str, *queries: dict) -> None:
    """The Profile's France Travail queries, as the Candidate writes them in its search note."""
    vault.set_frontmatter(f"2-profiles/{profile}/search.md",
                          {"queries": {"france_travail": list(queries)}})


def _switch_on(vault, max_offers: int | None = None, **query) -> None:
    """France Travail on; `query` changes the query both Profiles list."""
    switch: dict = {"enabled": True}
    if max_offers is not None:
        switch["max_offers"] = max_offers
    vault.set_frontmatter("3-settings/sources.md", {"sources": {"france_travail": switch}})
    if query:
        for profile in LISTING_QUERY:
            _queries(vault, profile, {**QUERY, **query})


def _searches(vault, day: str = TODAY) -> list[dict[str, list[str]]]:
    """The query of every search page requested on `day`."""
    return [parse_qs(urlsplit(raw["url"]).query) for raw in _raw(vault, day)
            if "/offres/recherche?" in raw["url"]]


def _page(domaines: str = "m18", start: int = 0, commune: str = "31555") -> str:
    """The recording name of a search page (the fixture's Profiles search within 30 km)."""
    return f"search-{domaines}-{commune}-30-{start}"


def _site(vault) -> dict[str, str]:
    """Record France Travail's site (today's search page and each offer's JSON); returns
    the env that uses the recordings, with no wait between requests."""
    recordings = vault.scratch / f"recordings-{len(list(vault.scratch.iterdir()))}"
    folder = recordings / "france_travail"
    folder.mkdir(parents=True)
    for recorded in RECORDED.glob("*.json"):
        shutil.copy(recorded, folder / recorded.name)
    return {"JOBPIPE_RECORDINGS_DIR": str(recordings), "JOBPIPE_HOST_DELAY": "0"}


def _folder(env: dict[str, str]) -> Path:
    return Path(env["JOBPIPE_RECORDINGS_DIR"]) / "france_travail"


def _record(env: dict[str, str], name: str, status: int, body: object) -> None:
    (_folder(env) / f"{name}.json").write_text(
        json.dumps({"status": status, "body": body}, ensure_ascii=False), encoding="utf-8")


def _recorded(name: str) -> dict:
    return json.loads((RECORDED / f"{name}.json").read_text(encoding="utf-8"))


def _search_page(ids: list[str], count: int | None = None) -> dict:
    """A search page's card records, one card per id, and its heading count (the
    number of ids unless given)."""
    return {"count": len(ids) if count is None else count,
            "cards": [{"id": i, "title": f"Offre {i}", "employer": "Société Test",
                       "town": "31 - Toulouse", "contract": "CDI - Temps plein",
                       "snippet": "Résumé du poste"} for i in ids]}


def _by_url(postings: dict[str, dict]) -> dict[str, dict]:
    return {posting["url"]: posting for posting in postings.values()}


def _raw(vault, day: str = TODAY) -> list[dict]:
    folder = vault.root / "9-system/data" / "raw" / day / "france_travail"
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.json"))]


def test_with_the_source_off_a_run_makes_no_france_travail_request_and_succeeds(vault):
    # An empty recordings folder: any France Travail request would find no recording and crash.
    empty = vault.scratch / "no-recordings"
    empty.mkdir()

    run = vault.run(FETCH, env={"JOBPIPE_RECORDINGS_DIR": str(empty)})

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["ok"] is True
    assert run.body["data"]["enabled"] is False
    assert vault.postings() == {}
    [line] = vault.trace_lines()
    assert line["tool"] == "fetch_france_travail"
    assert line["stage"] == "sourcing"


def test_with_the_source_on_todays_offers_become_postings_in_triage(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = _by_url(vault.postings())
    assert set(postings) == {FT_DETAIL + "198KXQW", FT_DETAIL + "198PQRS",
                             FT_DETAIL + "198TUVW", FT_DETAIL + "9301234"}
    first = postings[FT_DETAIL + "198KXQW"]
    assert first["title"] == "Intégrateur no-code / automatisation (H/F)"
    assert first["company_raw"] == "GARONNE LOGISTIQUE"
    assert first["location_raw"] == "31 - Toulouse"
    assert first["contract"] == "cdi"
    assert first["remote"] == "hybrid"
    assert first["language"] == "fr"
    assert first["sources"] == ["france_travail"]
    assert first["status"] == "to_triage"
    assert "automatiser ses flux avec Make et n8n" in first["text"]
    assert postings[FT_DETAIL + "198PQRS"]["contract"] == "cdd"
    assert postings[FT_DETAIL + "198PQRS"]["remote"] == "none"
    assert postings[FT_DETAIL + "198TUVW"]["contract"] == "alternance"
    data = run.body["data"]
    assert data["enabled"] is True
    assert data["sources"]["france_travail"]["sightings"] == 4


def test_the_posting_text_adds_the_facts_scoring_needs(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    text = _by_url(vault.postings())[FT_DETAIL + "198PQRS"]["text"]
    assert "Contrat : CDD - 12 Mois" in text
    assert "Salaire : Annuel de 36000.0 Euros à 40000.0 Euros" in text
    assert "Expérience : 3 An(s) (exigée)" in text
    assert "Horaires : 35H/semaine, Travail en journée" in text


def test_the_offer_description_is_the_full_text_so_the_page_is_never_fetched_over_it(vault):
    """The detail page loads the description with JavaScript: fetching it would
    replace the offer's description with the page shell."""
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    first = _by_url(vault.postings())[FT_DETAIL + "198KXQW"]
    assert first["text_status"] == "full"
    full_text = vault.run("jobpipe.tools.fetch_full_text", env=_site(vault))
    assert full_text.exit_code == 0, full_text.stdout + full_text.stderr
    assert "automatiser ses flux avec Make et n8n" in \
        _by_url(vault.postings())[FT_DETAIL + "198KXQW"]["text"]


def test_a_partner_offer_keeps_the_france_travail_page_as_its_url(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    partner = _by_url(vault.postings())[FT_DETAIL + "9301234"]
    assert partner["company_raw"] == "Midi Santé Numérique"
    assert partner["contract"] == "cdi"


def test_an_offer_with_no_employer_name_becomes_a_posting_with_an_unknown_poster(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    anonymous = _by_url(vault.postings())[FT_DETAIL + "198TUVW"]
    assert anonymous["company_raw"] == ""
    assert anonymous["poster_type"] == "unknown"
    assert anonymous["status"] == "to_triage"


def test_the_sites_no_employer_placeholder_is_not_taken_as_a_company_name(vault):
    _switch_on(vault)
    env = _site(vault)
    offer = _recorded("offre-198TUVW")["body"]
    offer["etablissement"]["libelleEnseigne"] = "Enseigne non disponible"
    _record(env, "offre-198TUVW", 200, offer)

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    anonymous = _by_url(vault.postings())[FT_DETAIL + "198TUVW"]
    assert anonymous["company_raw"] == ""
    assert anonymous["poster_type"] == "unknown"


def test_an_offer_whose_json_has_disappeared_is_skipped_and_the_run_succeeds(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    [gone] = run.body["data"]["skipped"]
    assert gone["id"] == "198GONE"
    assert "404" in gone["detail"]


def test_the_search_uses_the_settings_and_never_a_keyword(vault):
    _switch_on(vault, commune="31555", domaines=["M18"])

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    [search] = [raw for raw in _raw(vault) if "/offres/recherche?" in raw["url"]]
    query = parse_qs(urlsplit(search["url"]).query)
    assert query["lieux"] == ["31555"]
    assert query["rayon"] == ["30"]  # the search note's radius_km
    assert query["domaine"] == ["M18"]
    assert query["tri"] == ["1"]  # newest first
    assert query["range"] == ["0-99"]  # 100 a page
    for raw in _raw(vault):
        assert "motsCles" not in raw["url"]


def _rayon_for(vault, radius_km: int) -> str:
    vault.set_frontmatter("2-profiles/menuisier/search.md", {"radius_km": radius_km})
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"enabled": False})
    _switch_on(vault)
    env = _site(vault)
    for rayon in set(DISTANCES_KM) - {30}:  # the page, whatever distance is asked
        shutil.copy(_folder(env) / f"{_page()}.json",
                    _folder(env) / f"search-m18-31555-{rayon}-0.json")
    run = vault.run(FETCH, env=env)
    assert run.exit_code == 0, run.stdout + run.stderr
    [search] = [raw for raw in _raw(vault) if "/offres/recherche?" in raw["url"]]
    [rayon] = parse_qs(urlsplit(search["url"]).query)["rayon"]
    return rayon


# The site's distance list: Lieu exact (0), 5, 10, then every 10 km up to 100.
def test_a_radius_between_two_site_distances_searches_the_nearest_one(vault):
    assert _rayon_for(vault, 27) == "30"


def test_a_radius_nearer_the_lower_site_distance_searches_that_one(vault):
    assert _rayon_for(vault, 13) == "10"


def test_a_radius_halfway_between_two_site_distances_searches_the_wider_one(vault):
    # Wider, so no job inside the radius is left out.
    assert _rayon_for(vault, 15) == "20"


def test_a_radius_beyond_the_widest_site_distance_searches_the_widest(vault):
    assert _rayon_for(vault, 150) == "100"


def test_every_page_and_offer_json_is_saved_in_todays_raw_folder(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    urls = {raw["url"] for raw in _raw(vault)}
    offers = {u.rsplit("/", 1)[1] for u in urls if "/api-descriptifoffre/offre/" in u}
    assert offers == {"198KXQW", "198PQRS", "198TUVW", "9301234", "198GONE"}
    assert len(urls) == 6


def test_a_search_pages_raw_copy_holds_its_card_records_and_no_html(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    [page] = [raw for raw in _raw(vault) if "/offres/recherche?" in raw["url"]]
    assert page["status"] == 200
    assert page["body"]["count"] == 5
    assert page["body"]["cards"][0] == {
        "id": "198KXQW", "title": "Intégrateur no-code / automatisation (H/F)",
        "employer": "GARONNE LOGISTIQUE", "town": "31 - Toulouse",
        "contract": "CDI - Temps plein", "snippet": "Résumé du poste"}
    assert "<" not in json.dumps(page)


def test_a_search_page_becomes_card_records_without_the_seen_marker_or_anonymous_employer():
    page = search_page((RECORDED / "search-page.html").read_text(encoding="utf-8"))

    assert page["count"] == 5
    cards = {card["id"]: card for card in page["cards"]}
    assert list(cards) == ["198KXQW", "198PQRS", "198TUVW", "9301234", "198GONE"]
    assert cards["198PQRS"]["title"] == "Développeur intégration API (H/F)"
    assert cards["198PQRS"]["employer"] == "Aéro Connect"
    assert cards["198PQRS"]["town"] == "31 - Blagnac"
    assert cards["198TUVW"]["employer"] == ""
    assert all("déjà vu" not in card["title"] for card in cards.values())


def _many_offers(env: dict[str, str], count: int, distinct: int | None = None) -> list[str]:
    """`count` offers on search pages of 100, the last page ending at `count`, each
    offer with its JSON. With `distinct`, the pages repeat the first `distinct` offers
    (so a long search needs few offer recordings)."""
    ids = [f"199A{n:03d}" for n in range(distinct or count)]
    for start in range(0, count, 100):
        page = [ids[n % len(ids)] for n in range(start, min(start + 100, count))]
        _record(env, _page(start=start), 200, _search_page(page, count))
    offer = _recorded("offre-198KXQW")["body"]
    for offer_id in ids:
        _record(env, f"offre-{offer_id}", 200, {**offer, "intituleOffre": f"Offre {offer_id}"})
    return ids


def test_a_search_is_read_in_pages_of_100_to_its_count_and_never_past_it(vault):
    # A range running well past the last offer gets HTTP 500 from the site.
    _switch_on(vault, max_offers=1000)
    env = _site(vault)
    _many_offers(env, 678, distinct=100)  # no recording past 600: a request would crash

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    ranges = sorted((search["range"][0] for search in _searches(vault)),
                    key=lambda pages: int(pages.split("-")[0]))
    assert ranges == ["0-99", "100-199", "200-299", "300-399", "400-499", "500-599",
                      "600-677"]


def test_a_search_page_without_a_count_pages_on_until_a_page_comes_short(vault):
    _switch_on(vault)
    env = _site(vault)
    ids = _many_offers(env, 150)
    for start in (0, 100):
        recorded = json.loads((_folder(env) / f"{_page(start=start)}.json").read_text())
        _record(env, _page(start=start), 200, {**recorded["body"], "count": None})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(_by_url(vault.postings())) == {FT_DETAIL + i for i in ids}
    assert sorted(search["range"][0] for search in _searches(vault)) == ["0-99", "100-199"]


def test_max_offers_caps_the_offers_read_but_every_page_is_read(vault):
    _switch_on(vault, max_offers=100)
    env = _site(vault)
    ids = _many_offers(env, 150)

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert sorted(search["range"][0] for search in _searches(vault)) == ["0-99", "100-149"]
    assert set(_by_url(vault.postings())) == {FT_DETAIL + i for i in ids[:100]}
    assert "max_offers (100) reached" in run.body["data"]["search_incomplete"]


def test_a_later_search_page_the_site_fails_on_keeps_the_offers_of_the_pages_before(vault):
    _switch_on(vault)
    env = _site(vault)
    ids = _many_offers(env, 150)
    _record(env, _page(start=100), 500, "<html>Service indisponible</html>")

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert set(_by_url(vault.postings())) == {FT_DETAIL + i for i in ids[:100]}
    assert "HTTP 500" in run.body["data"]["search_incomplete"]


def _next_day(hours: int = 24) -> str:
    return f"2026-11-{29 + hours // 24}T{7 + hours % 24:02d}:00:00+00:00"


def test_the_first_run_asks_for_14_days_and_a_run_the_day_after_for_3(vault):
    _switch_on(vault)
    env = _site(vault)

    first = vault.run(FETCH, env=env)
    again = vault.run(FETCH, env={**env, "JOBPIPE_NOW": _next_day()})

    assert first.exit_code == 0, first.stdout + first.stderr
    assert [search["emission"] for search in _searches(vault)] == [["14"]]
    assert [search["emission"] for search in _searches(vault, "2026-11-30")] == [["3"]]
    assert first.body["data"]["window"]["days"] == 14
    assert "1 day since" in again.body["data"]["window"]["why"]


def test_a_run_that_did_not_read_every_page_leaves_the_window_where_it_was(vault):
    _switch_on(vault)
    env = _site(vault)
    _many_offers(env, 150)
    _record(env, _page(start=100), 500, "<html>Service indisponible</html>")

    first = vault.run(FETCH, env=env)
    again = vault.run(FETCH, env={**env, "JOBPIPE_NOW": _next_day()})

    assert "search_incomplete" in first.body["data"]
    assert again.body["data"]["window"]["days"] == 14


def test_offers_known_from_an_earlier_run_get_no_second_request_or_posting(vault):
    _switch_on(vault)
    env = _site(vault)
    first = vault.run(FETCH, env=env)
    for offer in _folder(env).glob("offre-*.json"):
        if offer.name != "offre-198GONE.json":  # skipped offers are asked again
            offer.unlink()  # a second request for a known offer would crash

    again = vault.run(FETCH, env=env)

    assert again.exit_code == 0, again.stdout + again.stderr
    assert len(vault.postings()) == len(first.body["data"]["postings"]["created"]) == 4
    assert again.body["data"]["postings"] == {"created": [], "updated": []}


ERROR_FIELDS = {
    "type", "title", "status", "detail", "instance",
    "code", "stage", "next_step", "hint", "retry_after",
    "attempt", "max_attempts", "run_id", "posting_id", "cost_eur",
}


def test_a_rate_limit_stops_all_requests_and_keeps_the_offers_read_before(vault):
    _switch_on(vault)
    env = _site(vault)
    _record(env, "offre-198PQRS", 429, {"error": "HTTP 429 Too Many Requests"})
    for later in ("198TUVW", "9301234", "198GONE"):
        (_folder(env) / f"offre-{later}.json").unlink()  # asking after the 429 would crash

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 3, run.stdout + run.stderr
    assert ERROR_FIELDS <= run.body.keys()
    assert (run.body["code"], run.body["next_step"]) == ("E103", "wait")
    assert set(_by_url(vault.postings())) == {FT_DETAIL + "198KXQW"}
    assert len(run.body["data"]["postings"]["created"]) == 1


def test_a_refusal_gives_up_with_e102(vault):
    _switch_on(vault)
    env = _site(vault)
    _record(env, _page(), 403, "<html>Accès refusé</html>")

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 4, run.stdout + run.stderr
    assert (run.body["code"], run.body["next_step"]) == ("E102", "give_up")
    assert vault.postings() == {}
    [line] = vault.trace_lines()
    assert line["code"] == "E102" and line["exit"] == 4


def test_an_unreachable_site_says_wait(vault):
    _switch_on(vault)
    env = _site(vault)
    _record(env, _page(), 0, "unreachable: timed out")

    run = vault.run(FETCH, env=env)

    assert (run.exit_code, run.body["code"], run.body["next_step"]) == (3, "E101", "wait")
    assert run.body["retry_after"] > 0


def test_a_search_page_without_its_result_cards_is_a_layout_change(vault):
    _switch_on(vault)
    env = _site(vault)
    _record(env, _page(), 200, _search_page([], count=5))

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E105"
    assert "search page" in run.body["detail"]


def test_a_search_page_that_says_zero_offers_is_not_a_layout_change(vault):
    _switch_on(vault)
    env = _site(vault)
    _record(env, _page(), 200, _search_page([], count=0))

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert run.body["data"]["sources"]["france_travail"]["sightings"] == 0


def test_an_offer_json_without_title_or_description_is_skipped_as_a_layout_change(vault):
    _switch_on(vault)
    env = _site(vault)
    _record(env, "offre-198PQRS", 200, {"numeroOffre": "Offre n° 198PQRS"})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    skipped = {item["id"]: item["detail"] for item in run.body["data"]["skipped"]}
    assert "layout" in skipped["198PQRS"]
    assert FT_DETAIL + "198PQRS" not in _by_url(vault.postings())


def test_a_query_without_a_commune_stops_the_run_naming_the_profile_and_field(vault):
    _switch_on(vault)
    _queries(vault, "menuisier", QUERY, {**QUERY, "commune": None})

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 5, run.stdout + run.stderr
    assert run.body["code"] == "E003"
    assert run.body["param"] == "2-profiles/menuisier/search.md"
    assert run.body["data"] == {"profile": "menuisier",
                                "field": "queries.france_travail[1].commune"}
    assert _raw(vault) == []


def test_the_offer_salary_becomes_the_postings_monthly_net(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = _by_url(vault.postings())[FT_DETAIL + "198PQRS"]
    assert posting["salary_stated"] == "Annuel de 36000.0 Euros à 40000.0 Euros"
    assert (posting["salary_net_min"], posting["salary_net_max"]) == (2340, 2600)
    assert posting["salary"] == "≈ 2 340–2 600 € net/mois"
    assert posting["salary_basis"].startswith("36 000–40 000 €/an brut")


def test_an_interim_offer_is_an_interim_contract_paid_with_its_bonuses(vault):
    _switch_on(vault)
    env = _site(vault)
    offer = _recorded("offre-198PQRS")["body"]
    _record(env, "offre-198PQRS", 200, {
        **offer, "syntheseContrat": "Intérim - 6 Mois",
        "salaire": "Horaire de 12.31 Euros à 13.33 Euros",
    })

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = _by_url(vault.postings())[FT_DETAIL + "198PQRS"]
    assert posting["contract"] == "interim"
    assert posting["salary"] == "≈ 1 760–1 910 € net/mois (IFM+ICCP inclus)"


def test_an_offer_with_no_salary_leaves_the_salary_fields_empty(vault):
    _switch_on(vault)
    env = _site(vault)
    offer = _recorded("offre-198PQRS")["body"]
    _record(env, "offre-198PQRS", 200, {**offer, "salaire": None})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    posting = _by_url(vault.postings())[FT_DETAIL + "198PQRS"]
    for field in ("salary", "salary_net_min", "salary_net_max", "salary_stated",
                  "salary_basis"):
        assert posting[field] is None


def test_the_posting_text_adds_the_offers_other_facts(vault):
    _switch_on(vault)
    env = _site(vault)
    offer = _recorded("offre-198PQRS")["body"]
    _record(env, "offre-198PQRS", 200, {
        **offer,
        "syntheseSecteurActivite": "Ingénierie, études techniques",
        "deplacement": "Ponctuels Départemental",
        "listeFormation": [{"libelleFormation": "Bac+2 ou équivalents",
                            "estUneFormationIndispensable": True}],
        "listeSavoirEtre": ["Faire preuve d'autonomie", "Travailler en équipe"],
        "listeLangue": [{"libelleLangue": "Anglais (Courant)",
                         "estUneLangueIndispensable": False}],
        "listePermis": [{"libellePermis": "B - Véhicule léger",
                         "estUnPermisIndispensable": True}],
        "listeAvantages": ["Complémentaire santé", "Titres restaurant / Prime de panier"],
    })

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    text = _by_url(vault.postings())[FT_DETAIL + "198PQRS"]["text"]
    assert "Métier : Développeur / Développeuse informatique" in text
    assert "Secteur : Ingénierie, études techniques" in text
    assert "Formation : Bac+2 ou équivalents (indispensable)" in text
    assert "Déplacements : Ponctuels Départemental" in text
    assert "Savoir-être : Faire preuve d'autonomie, Travailler en équipe" in text
    assert "Langues : Anglais (Courant)" in text
    assert "Permis : B - Véhicule léger (indispensable)" in text
    assert "Avantages : Complémentaire santé, Titres restaurant / Prime de panier" in text


def test_a_query_two_profiles_list_is_sent_once_and_its_postings_are_found_by_both(vault):
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert [search["domaine"] for search in _searches(vault)] == [["M18"]]
    postings = _by_url(vault.postings())
    assert len(postings) == 4
    for posting in postings.values():
        assert posting["found_by"] == ["hybrid", "menuisier"]


def test_a_paused_profiles_queries_are_not_sent(vault):
    # creative is paused and lists domain B; there is no recording for it, so a
    # request would crash the run.
    _switch_on(vault)

    run = vault.run(FETCH, env=_site(vault))

    assert run.exit_code == 0, run.stdout + run.stderr
    assert [search["domaine"] for search in _searches(vault)] == [["M18"]]
    assert all("creative" not in query["profiles"] for query in run.body["data"]["queries"])


def test_profiles_sharing_a_town_and_distance_send_one_search_with_all_their_domains(vault):
    _switch_on(vault)
    _queries(vault, "hybrid", {**QUERY, "domaines": ["M18", "K"]})
    _queries(vault, "menuisier", {**QUERY, "domaines": ["H"]}, {**QUERY, "domaines": ["F"]})
    env = _site(vault)
    (_folder(env) / f"{_page()}.json").rename(_folder(env) / f"{_page('f-h-k-m18')}.json")

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    [search] = _searches(vault)
    assert search["domaine"] == ["F,H,K,M18"]
    [query] = run.body["data"]["queries"]
    assert query["profiles"] == ["hybrid", "menuisier"]
    for posting in vault.postings().values():
        assert posting["found_by"] == ["hybrid", "menuisier"]


def test_each_postings_found_by_names_only_the_profiles_whose_searches_listed_it(vault):
    _switch_on(vault)
    _queries(vault, "hybrid", {**QUERY, "commune": "31069"})
    env = _site(vault)
    _record(env, _page(commune="31069"), 200, _search_page(["198KXQW", "199K001"]))
    _record(env, "offre-199K001", 200,
            {**_recorded("offre-198KXQW")["body"], "intituleOffre": "Chef de projet IA"})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert sorted(search["lieux"][0] for search in _searches(vault)) == ["31069", "31555"]
    postings = _by_url(vault.postings())
    assert postings[FT_DETAIL + "198KXQW"]["found_by"] == ["hybrid", "menuisier"]
    assert postings[FT_DETAIL + "198PQRS"]["found_by"] == ["menuisier"]
    assert postings[FT_DETAIL + "199K001"]["found_by"] == ["hybrid"]


def test_an_offer_known_from_an_earlier_run_gains_the_profile_that_finds_it_now(vault):
    _switch_on(vault)
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"enabled": False})
    env = _site(vault)
    assert vault.run(FETCH, env=env).exit_code == 0
    assert _by_url(vault.postings())[FT_DETAIL + "198KXQW"]["found_by"] == ["menuisier"]
    for offer in _folder(env).glob("offre-*.json"):
        if offer.name != "offre-198GONE.json":
            offer.unlink()  # a second request for a known offer would crash
    vault.set_frontmatter("2-profiles/hybrid/search.md", {"enabled": True})

    again = vault.run(FETCH, env=env)

    assert again.exit_code == 0, again.stdout + again.stderr
    posting = _by_url(vault.postings())[FT_DETAIL + "198KXQW"]
    assert posting["found_by"] == ["hybrid", "menuisier"]
    assert posting["events"][-1]["type"] == "found_by"
    assert len(again.body["data"]["postings"]["updated"]) == 4


def _two_profiles_one_busy_search(vault, max_offers: int) -> tuple[dict[str, str], list[str]]:
    """hybrid's search (M18 around Toulouse) has 43 offers, menuisier's own search (K
    around Blagnac) has 2; returns the env and the M18 offer ids, newest first."""
    _switch_on(vault, max_offers=max_offers)
    _queries(vault, "menuisier", {"domaines": ["K"], "commune": "31069"})
    env = _site(vault)
    ids = _many_offers(env, 43)
    _record(env, _page("k", commune="31069"), 200, _search_page(["199K001", "199K002"]))
    for offer_id in ("199K001", "199K002"):
        _record(env, f"offre-{offer_id}", 200,
                {**_recorded("offre-198KXQW")["body"], "intituleOffre": f"Menuisier {offer_id}"})
    return env, ids


def test_max_offers_is_shared_so_every_profiles_search_is_sent(vault):
    env, ids = _two_profiles_one_busy_search(vault, max_offers=20)

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert ["K"] in [search["domaine"] for search in _searches(vault)]
    postings = _by_url(vault.postings())
    assert len(postings) == 20
    assert postings[FT_DETAIL + "199K001"]["found_by"] == ["menuisier"]
    assert postings[FT_DETAIL + "199K002"]["found_by"] == ["menuisier"]
    # the busy search fills the rest, newest first
    assert {url for url, posting in postings.items() if posting["found_by"] == ["hybrid"]} == {
        FT_DETAIL + i for i in ids[:18]}


def test_offers_left_out_by_max_offers_are_reported_as_an_incomplete_search(vault):
    env, _ = _two_profiles_one_busy_search(vault, max_offers=20)

    run = vault.run(FETCH, env=env)

    incomplete = run.body["data"]["search_incomplete"]
    assert "max_offers" in incomplete and "hybrid" in incomplete
    assert "menuisier" not in incomplete  # both of menuisier's offers were read


def test_a_run_under_max_offers_is_not_reported_incomplete(vault):
    env, _ = _two_profiles_one_busy_search(vault, max_offers=100)

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    assert len(vault.postings()) == 45
    assert "search_incomplete" not in run.body["data"]


# --- the card filter: each card judged for each Profile before any offer is read ---

JEV_ENV = {"JEV_API_KEY": "test-jev-key-123", "JEV_API_URL": "https://jev.test/ask"}
JOINERY, KITCHEN = "199C001", "199C002"  # titles no fixture keyword matches


def _cards_jev_will_judge(vault, jev_status: int, p_yes: dict[tuple[str, str], float]
                          ) -> dict[str, str]:
    """A search page of two cards no keyword settles, and Jev's recorded answer
    (P(yes) per (Profile, card)) to the one request that asks about them."""
    _switch_on(vault)
    vault.write_env(JEV_ENV)
    env = _site(vault)
    page = _search_page([JOINERY, KITCHEN])
    page["cards"][0]["title"] = "Menuisier agenceur (H/F)"
    page["cards"][1]["title"] = "Cuisinier (H/F)"
    _record(env, _page(), 200, page)
    offer = _recorded("offre-198KXQW")["body"]
    _record(env, f"offre-{JOINERY}", 200, {**offer, "intituleOffre": "Menuisier agenceur"})
    jev = Path(env["JOBPIPE_RECORDINGS_DIR"]) / "jev"
    jev.mkdir()
    body = jev_bodies.body({f"{slug}--{card}": jev_bodies.noul(p)
                            for (slug, card), p in p_yes.items()})
    (jev / "france-travail-cards-1.json").write_text(
        json.dumps({"status": jev_status, "body": body if jev_status == 200 else {}}),
        encoding="utf-8")
    return env


def test_a_card_no_profile_wants_is_not_read_and_found_by_is_who_said_yes(vault):
    # No recording of the kitchen offer: reading it would crash the run.
    env = _cards_jev_will_judge(vault, 200, {
        ("hybrid", JOINERY): 0.8, ("menuisier", JOINERY): 0.1,
        ("hybrid", KITCHEN): 0.05, ("menuisier", KITCHEN): 0.02})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    [posting] = vault.postings().values()
    assert posting["url"] == FT_DETAIL + JOINERY
    assert posting["found_by"] == ["hybrid"]  # though menuisier's search listed it too
    data = run.body["data"]
    assert data["card_filter"]["hybrid"] == {"listed": 2, "kept_by_keyword": 0,
                                             "kept_by_jev": 1, "kept_unjudged": 0,
                                             "dropped": 1}
    assert data["card_filter"]["menuisier"]["dropped"] == 2
    assert "card_filter_failed" not in data
    assert run.body["cost_eur"] > 0


def test_a_failed_jev_call_keeps_its_cards_and_the_run_reads_them(vault):
    env = _cards_jev_will_judge(vault, 500, {})
    offer = _recorded("offre-198KXQW")["body"]
    _record(env, f"offre-{KITCHEN}", 200, {**offer, "intituleOffre": "Cuisinier"})

    run = vault.run(FETCH, env=env)

    assert run.exit_code == 0, run.stdout + run.stderr
    postings = _by_url(vault.postings())
    assert set(postings) == {FT_DETAIL + JOINERY, FT_DETAIL + KITCHEN}
    assert all(p["found_by"] == ["hybrid", "menuisier"] for p in postings.values())
    [failed] = run.body["data"]["card_filter_failed"]
    assert failed["request"] == "cards-1" and "HTTP 500" in failed["detail"]



def test_days_asked_round_up_to_the_sites_window_and_a_narrower_one_moves_nothing(vault):
    _switch_on(vault)
    env = _site(vault)

    asked = vault.run(FETCH, "--days", "5", env=env)
    again = vault.run(FETCH, env={**env, "JOBPIPE_NOW": _next_day()})

    assert asked.exit_code == 0, asked.stdout + asked.stderr
    assert asked.body["data"]["window"]["days"] == 7
    assert [search["emission"] for search in _searches(vault)] == [["7"]]
    # 7 days is narrower than the 14 of a first run: it is no complete read.
    assert again.body["data"]["window"]["days"] == 14
