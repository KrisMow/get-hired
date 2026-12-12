---
questions: []
---

# This Profile's own Jev questions

Optional. Copy this note to `2-profiles/<profile>/jev-questions.md` and list your questions under `questions:` in the properties. Jev asks them only when this Profile scores a job. A new question is a `flag`: its answer shows in the **Flags** column of Triage and never puts a job aside or shortlists it.

One question looks like this:

```yaml
questions:
  - id: workshop_only
    type: noul
    instructions: Is the job in `posting.title` and `posting.text` done in a workshop, without travel to clients' sites?
    criteria:
      true: The work happens in the employer's own workshop; the ad mentions no fitting or installation on clients' sites.
      false: The ad sends the person hired to clients' sites, such as fitting, installation or building-site work, even part of the time.
    use: flag
    version: 1
```

- `id`: lowercase words joined by `_`, different for each question.
- `type`: `noul` (yes or no), `choice` (one of named options) or `score` (levels).
- `instructions`: one thing a person could check in the ad, naming what Jev reads in backticks (`posting.title`, `posting.text`, `posting.poster`, `posting.location`, `posting.contract`).
- `criteria`: for `noul`, what `true` and `false` look like; for `choice`, each option with a description; for `score`, 2 to 10 levels, worst first.
- `use`: `flag` to start with. Once the question has been probed (below), a yes/no question can become a Gate with `use: {gate: false}` (a job Jev says "no" about is put aside; `gate: true` puts aside the "yes" ones), and a `score` question a weighted part of the score with `use: {weight: 0.3}`.
- `version`: start at 1 and raise it each time you change the wording, so old answers can be told apart.

The system refuses a question with no criteria, one that asks Jev for a number ("how many years", "more than 5 years": ask whether the ad states it instead), or one that asks two things at once.

**Probing before promoting.** Once you have labelled at least 15 jobs under this Profile in Triage, run `9-system/pipeline/.venv/bin/jobpipe-probe-questions --profile <profile>`. It asks Jev your questions about those jobs and writes a report per question and version in `probe-reports/`: how each answer lines up with your Labels and, for a `choice`, whether Jev picks the same option when the options are listed in another order. Read it before promoting a question to a Gate or a weight. The system refuses a Gate or weight question without a report for its current `version`, and one reworded since its report: raise `version` and probe it again.
