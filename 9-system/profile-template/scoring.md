---
gate_thresholds:
  fail: 0.7
  pass: 0.7
weights:
  must_cov: 0.8
thresholds:
  shortlist: 0.7
  archive: 0.35
esn_penalty: 0.15
poster_type_min_probability: 0.7
salary:
  enabled: true
  target_net_monthly: 2000
  weight: 0.2
---

# Scoring

Copy this note into a Profile folder, `2-profiles/<profile>/scoring.md`, and set
`salary.target_net_monthly` to the net pay per month you aim for in this direction.
The other values are sensible defaults to tune later against your Labels.

How Jev's answers route each Posting. Tune these against your Labels; no code
change is needed.
The Jev switch, its pinned model and the same-job line are shared by every
Profile: they are in `3-settings/jev.md`.

- `gate_thresholds`: a Gate (a hard rule such as Training funnel or vivier)
  fails when Jev's probability that it fails reaches `fail` (the Posting is
  archived with the Gate as its reason), and passes when the probability that it
  passes reaches `pass`. Anything in between is unsure and sends the Posting to
  Triage for you to decide. Each must be above 0.5 and at most 1: raise `fail` to
  archive less on a guess, lower `pass` to see fewer unsure Gates in Triage.
  The too-senior Gate's number of years is `max_years_required` in
  this Profile's `search.md`. Jev only says whether an ad states years of
  experience; the pipeline reads the number from the ad and compares it. An ad
  that states no years never fails it, and one Jev says states years the
  pipeline cannot read goes to Triage. An ad whose years the pipeline reads
  above your limit is archived only when Jev is also sure it states years;
  otherwise it goes to Triage. A lead, architect or manager job is
  archived by its own Gate, `lead_role`.
- `weights`: how much each term counts in the score. The score is the weighted
  mean of `must_cov` (the share of the ad's must-haves your CV facts meet) and
  the `salary` term below. `must_cov` is the only term `weights` can name: a
  note that weighs anything else, such as a question the pipeline no longer
  asks, is refused. A term a Posting lacks is left out of the mean. A Posting
  without `must_cov` (its ad has no requirement lines or no must-have, or no CV
  facts are on file yet) gets no score at all, because pay alone says nothing
  about the job: once it passes its Gates it waits in Triage for you.
- Three or more clear must-haves missed (`hard_miss`): the Posting is never
  shortlisted on its own, however high its score; it waits in Triage.
- `thresholds.shortlist`: a priority at or above this shortlists the Posting
  and creates its Application.
- `thresholds.archive`: a score below this archives the Posting (`low_score`).
- `esn_penalty`: taken off an ESN Posting's priority, never off its score, so an
  ESN Posting is never archived for being an ESN.
- `poster_type_min_probability`: when a Posting's Poster type is unknown, Jev
  picks one from the five described in the glossary and says whether any of
  them fits. Its pick is kept only when Jev gives it at least this probability
  and is at least this sure that one fits; otherwise the Poster type stays
  `unknown`. A Posting about to be shortlisted still takes the company
  register's Poster type when the register knows the company.
- `salary`: the salary criterion, worked out from each Posting's estimated net
  per month (no Jev question). `enabled: false` switches it off.
  `target_net_monthly` is the net per month you aim for, in euros: a Posting
  paying it or more gets full marks, one paying 80 % of it or less gets none,
  and in between it rises in a straight line (the middle of a pay range counts).
  `weight` is how much it counts next to the `weights` above. A Posting that
  states no pay is scored without it, so it is never marked down for that.
