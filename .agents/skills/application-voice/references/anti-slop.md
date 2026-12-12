# Anti-slop guide for application copy

Adapted from `cv-writer/references/anti-patterns.md` and applied to short messages. Run this as a self-check before returning any draft. The pipeline's QA step runs the code-checkable parts again (`banned-phrases.yaml`) plus Jev checks. Fixing things here saves a rewrite loop.

## Self-check (all must pass)

- [ ] **Specific hook:** the first sentence mentions something from *this* posting. Test: would the message still make sense sent to a different company? If yes, rewrite it.
- [ ] **Every claim traces to `cv_facts`.** List them in `claims`. Nothing extra.
- [ ] **No banned phrases** (see `banned-phrases.yaml`), in either language.
- [ ] **No flattery opener** ("Votre entreprise innovante…", "I've long admired…").
- [ ] **Varied rhythm:** no three sentences in a row of similar length or structure, and no two sentences starting with the same word.
- [ ] **At most one em dash (—) per message.** None in form fields under 300 characters.
- [ ] **No triplets used as filler** ("efficace, innovant et collaboratif"). Lists of three are fine only if each item is concrete.
- [ ] **No "not just X, but Y" / "ce n'est pas seulement X, c'est Y" constructions.**
- [ ] **No summary closer** that repeats the message ("In short, I believe my skills…").
- [ ] **One ask, and it's easy to answer.**
- [ ] **Length within the target**, and under `maxlength` with a margin of 10–15%.
- [ ] **Sounds natural read aloud.** If a sentence wouldn't be said in a real conversation, simplify it.

## Common tells and their fixes

| Tell | Example | Fix |
|---|---|---|
| Generic enthusiasm | "Je suis très enthousiaste à l'idée de rejoindre votre équipe dynamique" | Say *what* about this job is interesting: "Votre migration Zapier → n8n m'intéresse parce que…" |
| Abstract value | "apporter une réelle valeur ajoutée" | Name the result: "supprimer les ressaisies entre vos outils" |
| Skill lists without proof | "Je maîtrise Make, n8n, Zapier, Python, SQL et les API REST" | One tool + one thing built with it |
| Hedging | "Je pense pouvoir peut-être contribuer…" | "Je peux…" |
| Over-polish | Perfectly balanced paragraphs, every sentence 15–20 words | Break one sentence up, combine two, keep one short punchy line |
| Mirror stuffing | Copying 5 phrases from the job ad | Mirror **one** of their phrases, in quotes or paraphrased |
| Corporate closers | "Dans l'attente de votre retour, je vous prie d'agréer…" | "Au plaisir d'échanger," |
| Fake personal touch | "En tant que grand fan de votre produit…" | Leave it out unless it's true and in the inputs |

## When a QA failure comes back

Each `qa_feedback` item has a `code` and a `hint` (see [[error-contract-spec]], E5xx). Fix exactly that problem:

- **E503 (too long):** cut the weakest clause first, then shorten words. Never cut the hook or the ask.
- **E504 (banned phrase):** replace it with a concrete statement, not a synonym of the same cliché.
- **E505 (unsupported claim):** delete the claim, or replace it with the nearest real `cv_facts` entry.
- **E506 (too generic):** rewrite the first sentence around a specific posting detail.
