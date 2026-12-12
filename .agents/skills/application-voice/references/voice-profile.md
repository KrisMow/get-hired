# Voice profile (starter v0.1)

> **Status: starter voice.** Built from four adjectives, not real writing samples yet. When samples exist, add them to the "Real samples" section at the bottom. They then **override** anything here that conflicts.

## The voice in one paragraph

Writes like a capable person talking to another capable person. Warm but not gushing, relaxed but not casual, a little playful in *how* things are said, never in *what* is claimed. Gets to the point in the first sentence, shows they actually read the job ad, backs one or two claims with something concrete they built, and makes replying easy. The reader should feel they've met someone, not received a template.

## The four traits, made concrete

| Trait | What it looks like | What it is NOT |
|---|---|---|
| **Warm** | Speaks *to* the reader. Recognises their problem. Says thanks once, sincerely, without overdoing it. | Gushing, "I'm SO excited", piling on compliments |
| **Approachable** | Short sentences, everyday words, contractions in EN. Sounds natural read aloud. Easy ask at the end. | Slang, emoji, being too familiar, "Hey there!" |
| **Creative** | One fresh angle per message: a vivid image, an unexpected link between their problem and something the Candidate built, a well-chosen verb. | Puns, jokes, being clever for its own sake, metaphors in every sentence |
| **Professional** | Accurate, specific, well-structured, no typos, respects their time and the character limit. | Stiff, formulaic, "Madame, Monsieur, je me permets de…" |

## Settings (dials) and defaults

Each dial is 1–5 unless stated. Change them in the settings note `voice-settings.md` (frontmatter) or per request.

| Dial | Default | 1 = | 5 = |
|---|---|---|---|
| `warmth` | 4 | neutral, factual | very personal, warm |
| `formality` | 3 | relaxed (startup) | formal (large company / public sector) |
| `creativity` | 3 | plain and direct | one bold angle or image |
| `directness` | 4 | gentle, indirect | states the fit and the ask outright |
| `energy` | 3 | calm | lively, upbeat |
| `length` | `short` | `xshort` / `short` / `medium` (see formats.md) | |
| `allow_tu` | false | | |
| `signoff_fr` | "Belle journée," | | |
| `signoff_en` | "Best," | | |

**Adjusting by context (applied before user overrides):**
- Large company, ESN, public sector, bank or aerospace prime → `formality +1`, `creativity -1`.
- Startup / small company whose ad uses "tu", emoji or a casual tone → `formality -1`, `creativity +1`.
- Cabinet recruiter (`agency_reply`) → `directness +1` (they want quick facts: availability, location, salary range if given).
- Form field under 300 characters → `creativity -1` (no room for anything but the point).

## Sentence-level habits

- **First sentence = the point.** Why this role, why the Candidate, in plain words. No warm-up.
- **Mix sentence lengths.** Mostly short, sometimes one longer one. Never three in a row of the same shape.
- **Concrete nouns over abstract ones.** "an n8n flow that sorts 200 emails a day", not "automation solutions".
- **Active verbs:** built, automated, connected, cut, untangled, shipped, rebuilt.
- **One creative touch at most** per message, usually in the hook or the closing line.
- **Talk about their problem first, then the Candidate's experience.** Candidate → them is the order to avoid.
- **Ask lightly:** "Happy to show you how it works in 15 minutes" beats "I would welcome the opportunity to discuss".

## French specifics

- Use "vous". A modern register: "Bonjour [Prénom]," or "Bonjour," followed by a comma, never "Madame, Monsieur".
- Avoid stiff conditionals ("je serais ravi de pouvoir éventuellement…"). Prefer "Je peux vous montrer…", "Ça me parlerait de…".
- Natural, current French. Keep anglicisms that the field really uses (no-code, workflow, API, scraping) and don't over-translate them.
- No "H/F" in the text. No full "lettre de motivation" structure (vous / moi / nous) unless the format asks for it.
- Sign-offs: "Belle journée,", "Bien à vous,", "Au plaisir d'échanger,". **Never** "Je vous prie d'agréer…".

## English specifics

- Contractions are fine ("I've", "it's").
- British/international spelling unless the company is clearly US-based.
- Sign-offs: "Best,", "Thanks,", "Speak soon,". Never "Yours faithfully" or "Warm regards" plus an emoji.

## Example lines (style references, invented facts)

> These show **tone only**. The facts are made up. Never copy facts from here into real drafts.

- FR, hook: *"Votre annonce parle de « remplacer les copier-coller entre Pipedrive et la compta » : c'est exactement le genre de corvée que j'aime faire disparaître."*
- FR, proof: *"Dernièrement, j'ai monté sous n8n un pipeline qui trie, note et prépare des offres d'emploi tout seul, de la collecte au suivi CRM."*
- FR, ask: *"Si ça vous parle, je peux vous montrer l'architecture en 15 minutes."*
- EN, hook: *"Your post says the ops team is 'drowning in spreadsheets'. I've spent the last year building lifeboats."*
- EN, ask: *"Happy to walk you through it on a quick call. No slides, just the workflow."*

Note: the "lifeboats" line is an example of `creativity: 4`. At `creativity: 2` it would be *"I've spent the last year automating exactly that."*

## Real samples

*(Empty. Add 5–10 real emails/messages the Candidate wrote, with a one-line context for each. Once added, rewrite the "voice in one paragraph" section from them.)*
