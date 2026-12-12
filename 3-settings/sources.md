---
alerts:
  inbox_label: jobs-alerts
  lookback_days: 21
replies:
  inbox_label: INBOX
  lookback_days: 30
sources:
  apec_alert:
    enabled: false
  indeed_alert:
    enabled: false
  linkedin_alert:
    enabled: false
  wttj_alert:
    enabled: false
  hellowork_alert:
    enabled: false
  france_travail:
    enabled: true
    max_offers: 300
  hellowork:
    enabled: true
    max_offers: 40
    max_pages: 2
  meteojob:
    enabled: true
    max_offers: 40
    max_pages: 2
  free_work:
    enabled: false
    max_offers: 40
    max_pages: 2
  wttj:
    enabled: false
    max_offers: 30
  apec:
    enabled: false
    max_offers: 30
    max_pages: 1
---

# Sources

Switch a source on or off with `enabled`. Alert sources are read from the Gmail
label `inbox_label`; emails older than `lookback_days` are ignored. Set up each
alert on its platform with the distance option closest to the search note's
`radius_km`: the platform's distance is the only distance check, and no
Posting is archived for its location.

Replies to sent Applications are read from the Gmail label `replies.inbox_label`
(`INBOX` is the whole inbox), over the last `replies.lookback_days`.

France Travail is read from its public job search, the pages a logged-out
visitor sees, so it needs no credentials. Set `enabled: true` to use it. What it
searches belongs to each Profile: the `queries.france_travail` list of the
Profile's search note (`2-profiles/<profile>/search.md`), each query with
`domaines` and `commune`. A paused Profile's queries are not sent, and Profiles
sharing a town and distance are sent one search for all their domains, reading the
offers published since the last complete run (1 to 14 days). It cannot search by
keyword, so before any offer is read, each result card (title, employer, town,
contract, snippet) is judged for each Profile whose search listed it: a title
holding one of the Profile's `keywords` or `target_roles` is kept, and Jev judges
the rest, keeping a card when its P(yes) is at least `card_keep_line` (0.3 when
absent). When Jev cannot answer, its cards are all kept. `max_offers` here caps the
kept offers read per run, over every query.

The job boards HelloWork and Meteojob are read the same way, logged out and
politely, from the pages their robots.txt allows. Each Profile lists what it
searches on them in its search note: `queries.hellowork` (HelloWork job names and
a town, such as `metiers: [menuisier, ebeniste]` and `ville: toulouse-31000`) and
`queries.meteojob` (keywords and a place, such as `what: menuisier agenceur` and
`where: Toulouse`). Here, `max_offers` caps the new job pages each board reads per
run (the rest wait for the next run) and `max_pages` the result pages read per
query. A HelloWork job name it has no page for is reported in
`queries_not_found`. Indeed and Malt are not searched: Indeed shows a logged-out
visitor one page of short cards and its robots.txt disallows every job page, and
Malt has no mission a logged-out visitor may read.

Free-Work (IT jobs and freelance missions) is read from the JSON API its own search
page calls, 16 jobs a result page with each whole ad, so no job page is read. Each
Profile lists its searches as `queries.free_work`: `keywords`, and `where` either
`toulouse` (within the Profile's `radius_km`) or `remote` (full remote), with
optional `contracts` (`permanent`, `fixed-term`, `contractor`, `internship`,
`apprenticeship`). Ads Free-Work copies from other boards are skipped. A freelance
day rate (TJM) is kept as stated and estimated as what a service micro-entreprise
takes home: × 16 billable days a month, − 28 % charges (2026 BNC rates: URSSAF, CFP,
income tax), so the salary criterion scores those Postings like any other.

Welcome to the Jungle and APEC refuse a plain read, so a headless browser
(Camoufox, logged out, no stored cookies, at the same pace) reads what they
refuse. It is an extra install, once, in `9-system/pipeline`: `uv sync --locked
--extra browser` (keep `--extra browser` on any later `uv sync`), then `uv run
python -m camoufox fetch`. Without it, these two stop with E106 and the other
sources carry on. Each Profile lists its searches as
`queries.wttj` (WTTJ's own job names and a town, as in its page addresses, such as
`metiers: [customer-success-manager]` and `ville: toulouse-31000`) and
`queries.apec` (keywords and a département code, such as `what: chef de projet`
and `departement: "31"`). WTTJ's robots.txt allows only the first page of each job
name's page (about 20 jobs), so `max_pages` does nothing there; a job name it has
no page for is reported in `queries_not_found`. APEC lists cadre jobs only; its
paging is not yet seen working live, so `max_pages` stays at 1 until a run shows
it.
