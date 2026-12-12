---
jev:
  enabled: true
  model: jev-1.14.0
same_job_min_probability: 0.8
---

# Jev

What every Profile shares about Jev. One Jev call judges a Posting for all the
Profiles that found it, so these are set once, here, and never in a Profile's
`scoring.md` (a scoring note that still sets one is refused).

- `jev.enabled`: `false` skips scoring, so every Posting waits in Triage
  (no score is recorded, and no other score is used instead). It also switches
  off Jev's checks of Drafts, the same-job question below and the probe of a
  Profile's own questions.
- `jev.model`: the Jev model version every call uses, pinned (such as
  `jev-1.14.0`, never `jev-latest`) so scoring cannot change overnight.
  Change it on purpose, after checking the new version on your Labels.
- `same_job_min_probability`: not a Gate. When two Postings read alike but not
  enough to be sure, Jev is asked whether they are the same job. They are merged
  when Jev's probability that they are reaches this, and kept apart when its
  probability that they are not reaches it; in between they stay apart and are
  shown to you. Must be above 0.5 and at most 1.
