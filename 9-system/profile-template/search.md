---
target_roles:
  - Automation engineer
keywords:
  - n8n
  - API
enabled: true
location: Toulouse
radius_km: 30
remote: france
max_years_required: 5
queries:
  france_travail:
    - domaines: [M18]
      commune: "31555"
  hellowork:
    - metiers: [technicien-support, consultant-ia]
      ville: toulouse-31000
  meteojob:
    - what: automatisation n8n
      where: Toulouse
  free_work:
    - keywords: n8n
      where: toulouse
    - keywords: agents IA LLM
      where: remote
      contracts: [contractor, permanent]
  wttj:
    - metiers: [product-manager]
      ville: toulouse-31000
  apec:
    - what: chef de projet automatisation
      departement: "31"
---

# Search

Copy this note into a Profile folder, `2-profiles/<profile>/search.md` (such as
`2-profiles/menuisier/search.md`), and fill in your own search. The pipeline reads
target roles, keywords, location and radius from it; `enabled: false` pauses the
Profile, and its queries are then not sent.

`queries` lists what this Profile searches on each Source; a Source switched off in
`3-settings/sources.md` is not searched whatever its queries. A France Travail query
reads the offers in the domains of `domaines` around `commune` (the INSEE code of the
search town, 31555 for Toulouse), within the site's distance option closest to
`radius_km` (Lieu exact, 5, 10, then every 10 km up to 100; the wider one when two
are as close). Profiles sharing a town and distance are sent one search for all
their domains, and its jobs are judged by each. How far back it reads follows the
last complete run (1 to 14 days), not the note.

Domain codes are the site's own "Domaine professionnel" filter values: F (Bâtiment /
Travaux Publics), H (Industrie), M18 (Informatique / Télécommunications), K
(Services à la personne / formation), B (Arts / Artisanat d'art), and so on. Other
ROME sub-codes such as H22 or F16 are silently ignored by the site, which then
returns every offer. For the menuisier Profile, F holds the
poseur/agenceur/charpentier offers and H the workshop (atelier, fabrication) ones:
about 150 offers a day around Toulouse together.

A HelloWork query reads the page HelloWork keeps for each job name of `metiers` in
the town `ville`, both written as in its page addresses: the job name `menuisier`
in Toulouse is `www.hellowork.com/fr-fr/emploi/metier_menuisier-ville_toulouse-31000.html`.
Only HelloWork's own job names have a page; one it has no page for is reported and
skipped. A Meteojob query is its keyword search: `what` (the keywords) around `where`
(a town).

A Free-Work query is its keyword search: `keywords`, and `where` either `toulouse`
(around Toulouse, within `radius_km`) or `remote` (full remote, anywhere). Optional
`contracts` keeps only some contracts, in Free-Work's own words: `permanent` (CDI),
`fixed-term` (CDD), `contractor` (freelance), `internship`, `apprenticeship`.

A Welcome to the Jungle query reads the page WTTJ keeps for each job name of
`metiers` in the town `ville`, as in its page addresses: `product-manager` in
Toulouse is `www.welcometothejungle.com/fr/pages/emploi-product-manager-toulouse-31000`.
Only WTTJ's own job names have a page (customer-success-manager, business-analyst,
product-manager, graphiste, directeur-artistique, ux-designer… around Toulouse);
one it has no page for is reported and skipped. An APEC query is its keyword
search: `what` (the keywords) in the département `departement` (its code, in
quotes: `"31"`). APEC lists cadre jobs only. Both need the headless browser (see
`3-settings/sources.md`).
