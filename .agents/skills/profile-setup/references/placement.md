# Placement: research note → Profile payload

Read before placing: `9-system/profile-template/search.md` (every Source's query shape), `9-system/profile-template/scoring.md`, `9-system/profile-template/jev-questions.md` and `3-settings/sources.md` (the Sources the system has). The payload's shape is in `9-system/pipeline/.venv/bin/jobpipe-write-profile --help`.

Every piece of the research note (and of the Candidate's own notes) lands in exactly one place: a payload field the pipeline uses, or `notes`. Done when every section, table and list is in a field or in `notes`.

| In the research | Payload field |
|---|---|
| Roles, ranked | `search.target_roles`: the roles worth applying to, best first, in each CV language. Roles kept only as a bridge or a long shot go to `notes` |
| Search terms | `search.keywords`: the distinct short terms and tools. Boolean strings and search-engine tricks go to `notes` |
| Town, distance, remote (step 3) | `search.location` (the town), `search.radius_km`, `search.remote`: `france` when remote-from-France jobs count, else `null` |
| Years limit (step 3) | `search.max_years_required`; 5 when the Candidate gave none (say so in the report) |
| Pay aim and the top role's pay range | `scoring`: the template's properties, with `salary.target_net_monthly` (net per month, euros) = the Candidate's own figure when they gave one, else the low end of the top role's range. For a French gross yearly figure: / 12 × 0.78 (× 0.75 for a cadre job), rounded to 50 €. Outside France, ask the Candidate for their net monthly target. Write the sum in `notes` |
| Jev question ideas | `questions`: rewritten as flag questions (below) |
| The background | `cv.<lang>`: one `{section, text}` per fact relevant to this direction, in that CV's language (translate for the other language). Keep the placeholders. Add the honest gaps as facts under a `Gaps` / `Lacunes` section: Jev reads them so it does not over-credit the Candidate. Work facts only: no age, no health, no family |
| Platforms that have a Source | `queries.<source>`: one entry per Source the research ranks, shaped as the search template shows it. A Source switched off in `3-settings/sources.md` can still have queries; tell the Candidate it is off |
| Platforms with no Source | `wanted_sources`: one short name per job site (`Jobgether`, `Indeed`, `Malt`), so counts across Profiles line up. Networks, groups, advisors and events are not sites: `notes` |
| Everything else: demand, pay research, hunches, effort split, gaps and levers, CV advice, sources and confidence | `notes`: Markdown, tables kept as tables |

## Query details the template does not spell out

- **France Travail** `domaines` are the site's "Domaine professionnel" codes the template lists; a ROME code (such as M1810) gives its domaine (M18) only when the template lists it. ROME codes themselves go to `notes`. `commune` is the town's INSEE code, in quotes.
- **HelloWork** and **Welcome to the Jungle** `metiers` are the sites' own job names, as in their page addresses. Check each by opening the page the template shows for it (a HelloWork name with no page, a WTTJ page saying "Erreur 404"); leave out a name with no page and say so in `notes`. `ville` is the town with its postcode (`lyon-69001`).
- **Meteojob**, **APEC**, **Free-Work**: one query per search the research gives, with the fields the template shows. APEC lists cadre jobs only. Free-Work's `where` takes only the values the template names.

## Rewriting a Jev question idea

The rules are in `9-system/profile-template/jev-questions.md`; the tool refuses a question that breaks them and names the `problem`. The moves an idea usually needs:

- Name what Jev reads in backticks: `posting.text` (the ad), `posting.title`, `posting.poster`, `posting.location`, `posting.contract`. A bare `posting` becomes `posting.text`.
- Ask about the Posting only. An idea about the Candidate's CV is already covered by the per-requirement fit questions: put it in `notes`.
- Skip what the pipeline already asks every Posting: the `ask.noul`, `ask.choice` and `ask.score` questions in `9-system/pipeline/src/jobpipe/scoring.py` (lead role, years stated, training funnel, talent pool, poster type).
- One observable thing per question, no number asked or compared: "Does `posting.text` state a required number of years?" rather than "more than 3 years".
- `id` in `lowercase_snake`, unique in the Profile; merge ideas that ask the same thing (one `choice` holding the union of options).
- Leave `use` and `version` out: every new question is a `flag`, version 1. Rules about combining the answers go to `notes`.
