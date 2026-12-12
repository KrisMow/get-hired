# Bases

The notes for these Bases live here, because Obsidian deletes comments inside a `.base` file whenever it opens one.

## Postings (`job-postings.base`)

The Triage views list the most promising Postings first (highest priority, then newest).

- **Triage:** the full table. Set one Label on each Posting: `apply`, `maybe` or `no`. The Triage sweep acts on the Label the next time it runs. *Fit*, *Where* and *Summary* come first. The fit per requirement (*Must-haves met*, *Must-haves missed*, *Nice-to-haves met*) and the Jev details (Gates, score answers, confidence) are further right.
  - Each Posting is shown once, under one Profile (*Profile*): the best-scoring one. *Fit* is that Profile's score, *Other Profiles* the others' (`hybrid 0.62 · btp 0.41`; `–` = no score). To triage it under another Profile, type that Profile's folder name in *Profile* before setting the Label: the next sweep shows that Profile's score, and the Label counts for that Profile only (*Label Profile*). A Posting no Profile has scored yet has an empty *Profile*; its Label then counts for no Profile unless you fill *Profile* in. A *Profile* that names no folder in `2-profiles` is left as it is until you fix it.
- **Profile triage:** one Profile's Triage, embedded in each Profile's `2-profiles/<profile>/triage.md` (the sweep writes that note when it is missing). It shows the Postings under that Profile, and the unscored ones that Profile found. Opened here, it is empty.
- **Triage cards:** the same Postings as cards, for reading quickly: title, fit, company, place, contract, pay and the start of the job text.
- **Triage board:** one column per Label. Postings with no Label yet are in their own column. Dragging a card to `apply`, `maybe` or `no` sets its Label.
- **Shortlisted:** Postings that have an Application, either scored high or triaged `apply`. *Label source* says which (empty = scored high).
- **Archived:** grouped by archive reason, best score first within each group, with the fit per requirement next to the score. Check the top of `low_score`, `too_senior` and `lead_role` now and then: a good job there means the scoring note needs tuning.
- **Pipeline:** every Posting on one board, by status.

## Applications (`job-applications.base`)

Each Application links to its Posting (ADR 0001). The views show the Posting's title, company and fit, so you don't have to read note ids.

- **Board:** one column per `status`, from `drafting` to `closed`. Dragging a card sets its `status`, so dropping it on `approved` has the same effect as typing `approved`.
- **To approve / To approve cards:** oldest first. *QA* shows `⚠ QA flagged` when the current Draft still failed QA after 2 rewrites (E507), or when Jev was unsure whether it passes some checks (listed in the Draft's `qa_unsure`): read that one carefully. If the Draft needs changes, edit its text in the Application note first. Then set `status` to `approved`, and `process_approvals` builds its Send pack. Send the pack by hand, then set `status` to `sent`.
  - To reject the Draft instead, set `rejection_reason`: `bad_draft` (the job is fine, the Draft is not: it is rewritten on the next run, no Label) or `bad_fit` (the job is wrong: the Application is closed and the Posting labelled `no`).
  - A `warning` means another open Application has the same Employer (SIREN) and a similar title: check that no Cabinet has already put you forward before approving.
- **Approved:** waiting for you to send the Send pack. *Message to send* opens its `message.md`; *CV to attach* is the CV version it links (the highest `cv--<lang>--v<n>--<date>.pdf` in the Posting's language in the Profile's `cv/` folder, `2-profiles/menuisier/cv/`, when the pack was built). When that language had no CV, the Application's `cv_fallback` says which language was used instead.
- **Sent / Followed up:** *Days since sent* counts calendar days, oldest first. After 5 working days without a reply, one Follow-up is drafted and comes back to **To approve**; approve and send it like the first Draft. Once sent, the Application is `followed_up`. There is never a second Follow-up.
- **Replied:** `track_applications` moves an Application here when a reply arrives. Once you are talking with them, set `status` to `in_discussion`.
- **In discussion:** cards for the conversations in progress, most recently changed first.
- **Closed:** grouped by outcome. Set `status` to `closed` and `outcome` to `offer`, `rejected`, `no_reply` or `withdrawn`. The next run purges the recruiter's contact data from the Application.
- **Posting:** this view is embedded in every Posting note (`![[1-bases/job-applications.base#Posting]]`) and shows the Application that links to that note. Opened here, it is empty.
