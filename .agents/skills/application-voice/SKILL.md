---
name: application-voice
description: Write job-application copy in the Candidate's voice. Covers short cover emails to hiring managers, replies to a Cabinet (a recruitment firm), answers for web-form fields with character limits, LinkedIn connection notes and follow-ups, in French or English. The starter voice is warm, approachable, creative and professional, and can be tuned through a settings note. It uses only facts from the job posting and the CV, respects maxlength, avoids AI-writing tells, and returns structured JSON for the pipeline's QA checks. Use when drafting any message or form answer for a job application, cover letter, motivation text ("lettre de motivation", "pourquoi nous ?"), recruiter reply, or application follow-up. Not for writing or rewriting the CV itself (use cv-writer).
---

# Application Voice

Write short application copy that sounds like one specific person: warm, approachable, a bit creative, and clearly professional. The reader is a busy hiring manager, founder or recruiter in France, often at a small company or startup in Toulouse. They should finish reading and think *"this person is real, gets what we do, and I want to talk to them"*.

## Inputs

Collect these before writing. In the pipeline, `draft_brief --posting-id <id>` returns them all (format and Channel already chosen by the MVP rules, posting facts, `cv_facts`, `placeholders`, and `qa_feedback` after a failed check). Hand your output JSON to `write_draft --posting-id <id> --input <file>`, which refuses personal details (E510) and claims without an existing CV fact id (E505), runs the code QA check against `banned-phrases.yaml`, then (when Jev is on) the Jev checks for unbacked claims, no Posting detail, copy sendable to any company and generic flattery, and returns the failures to fix. At most 2 rewrites: the third failure goes to Approval flagged (E507). A Draft Jev is unsure about (no clear failure) is not rewritten: it goes to Approval flagged.

| Input | Required | Notes |
|---|---|---|
| `format` | yes | `direct_email`, `agency_reply` (a Cabinet only; an ESN or Interim gets `direct_email` or `form_field`), `form_field`, `linkedin_note`, `follow_up` (see `references/formats.md`) |
| `posting` | yes | The job's checked details: company, role, stack/tools, what the role does, location, anything specific |
| `cv_facts` | yes | The **only** facts about the Candidate you may use. Taken from the one-page CV, never invented. |
| `language` | yes | `fr` (default for French postings) or `en` |
| `maxlength` | for `form_field` | Hard character limit, counted in code points |
| `field_label` | for `form_field` | e.g. "Pourquoi nous rejoindre ?" |
| `qa_feedback` | on rewrites | A list of failures from the QA step (codes + hints) that must all be fixed |
| `settings` | optional | Overrides from the settings note (below) |

**Settings note:** if the vault note `2-profiles/voice-settings.md` exists, read its frontmatter and apply it. It overrides the defaults in `references/voice-profile.md`. Values passed in the request override the note.

## Workflow

1. **Read** `references/voice-profile.md` (voice + default settings) and the section of `references/formats.md` for this format.
2. **Find the hook.** Pick 1–2 specific details from the posting that only this company has (a tool, a project, a problem, a sentence in the job ad). If nothing specific exists, say so in `notes` and use the role's core problem instead. Never fall back to flattery.
3. **Match facts.** Pick the 1–3 `cv_facts` that best answer that hook. Every claim about the Candidate must trace to one `cv_facts` entry. If no fact fits, write less rather than invent.
4. **Draft** using the format's structure, the voice rules and the target length.
5. **Self-check** against `references/anti-slop.md` and `banned-phrases.yaml`. Fix anything that fails before returning.
6. **Count characters** for `form_field` and `linkedin_note`. Aim for the `target_fill_ratio` in `banned-phrases.yaml` (85–90% of `maxlength`). Never go over it.
7. **Return** the output JSON below.

On a rewrite (`qa_feedback` present): fix **every** listed failure, change as little as possible otherwise, and don't add new claims.

## Output

Return one JSON object (for the pipeline), then a readable preview if a human is reading:

```json
{
  "ok": true,
  "format": "form_field",
  "language": "fr",
  "subject": null,
  "text": "…",
  "char_count": 431,
  "maxlength": 500,
  "hook": "Their ad mentions migrating Zapier flows to n8n",
  "claims": [
    {"claim": "built an n8n job-search pipeline", "cv_fact_id": "cvf-1a2b3c4d"}
  ],
  "settings_used": {"warmth": 4, "formality": 3, "creativity": 3, "length": "short"},
  "notes": "No named contact; wrote to the team in general."
}
```

If you can't produce good copy (no `cv_facts`, the posting text is missing, `maxlength` < 80 for a question that needs explaining), return an error body following [[error-contract-spec]] instead, e.g. `code: "E501"`, `next_step: "fix_request"` or `"escalate"`, with a clear `hint`.

## Hard rules

- **Placeholders, never personal details.** Sign and refer to the Candidate only with placeholders (`{{FIRST_NAME}}`, `{{FULL_NAME}}`, `{{EMAIL}}`, `{{PHONE}}`…); the Send pack fills them in. Any other `{…}` or `[…]` is leftover template text and fails QA (E502).
- **Every claim cites a CV fact id.** Each entry in `claims` has the `id` of the `cv_facts` entry it comes from.
- **No invented facts.** No skills, numbers, employers, dates or enthusiasm for things not in the inputs.
- **No fake familiarity.** Don't claim to "follow" the company or "love" its product unless `cv_facts` or the user says so.
- **"Vous" in French**, unless the posting itself clearly uses "tu" (some startups do) and `settings.allow_tu` is true.
- **One message, one ask.** End with a single, easy next step.
- **Plain text.** No markdown, bullet symbols or emoji in form fields or emails unless the format allows them.

## Reference files

- `references/voice-profile.md`: the starter voice, settings (dials) and their defaults, FR/EN notes. **Read every time.**
- `references/formats.md`: structure, length and an example for each format.
- `references/anti-slop.md`: AI-writing tells and how to fix them (adapted from cv-writer's anti-patterns).
- `banned-phrases.yaml`: machine-readable list of banned phrases and patterns. The pipeline's code QA check loads **the same file**, so keep this as the only copy.
