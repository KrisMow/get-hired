# Get-hired vault

A job-search pipeline kept as an Obsidian vault. The person looking for work is the Candidate; `docs/how-to-use-the-system.md` is their guide (in French: `docs/guide-d-utilisation.md`).

## Skills

Each skill is a folder in `.agents/skills/`, the only copy. Harness folders such as `.claude/skills/` hold relative symlinks to it: add a skill there, never in a harness folder. Read a skill's `SKILL.md` before doing the task it covers:

- `pilot`: operating the pipeline: what waits for the Candidate, running it or one step, recording their Labels and Application decisions, changing a setting, finding why a run failed.
- `profile-setup`: setting up the system, or adding or changing a Profile (a job-search direction) from a CV, a career document, research notes, or an interview.
- `cv-writer`: writing, tailoring or translating a CV.
- `application-voice`: writing application text: cover emails, web-form answers, recruiter replies, LinkedIn notes, follow-ups.
- `obsidian-markdown`: writing notes in Obsidian syntax (wikilinks, embeds, callouts, properties).
- `obsidian-cli`: working with the vault through the Obsidian CLI.

## Privacy

The identity note, CV sources, CV PDFs, Send packs and `.env` stay closed to agents (deny rules in `.claude/settings.json` for Claude Code, a permissions profile in `.codex/config.toml` for Codex, `.geminiignore` and the run policies in `.gemini/run-policies/` for Gemini CLI). The Candidate's own files reach you only after code has anonymised them.
