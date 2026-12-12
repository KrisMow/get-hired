# Formats

Lengths are targets. A hard `maxlength` always wins. Examples use **invented facts** to show structure and tone. Never reuse their facts.

| `length` | direct_email | agency_reply | follow_up |
|---|---|---|---|
| `xshort` | 60–80 words | 40–60 words | 25–40 words |
| `short` (default) | 90–130 words | 60–90 words | 40–60 words |
| `medium` | 140–200 words | 90–120 words | 60–80 words |

---

## direct_email: to a hiring manager / founder / tech lead

**Structure**
1. **Subject:** specific, no clickbait. `[Role] — [hook in 3–5 words]`, e.g. "Intégrateur n8n — vos flux Pipedrive → compta".
2. **Line 1: the hook.** Their specific need, in their words, and why it caught the Candidate's attention.
3. **Lines 2–3: the proof.** 1–2 concrete things the Candidate built that match, from `cv_facts`.
4. **Line 4: the fit.** One sentence linking the proof to their situation (Toulouse/remote, tools, team size).
5. **The ask.** One easy next step. Mention the CV is attached.
6. **Sign-off + name.**

**Example (FR, short, invented facts)**
> **Objet :** Intégrateur no-code — vos relances clients sous Make
>
> Bonjour Claire,
>
> Votre offre mentionne des relances clients encore faites à la main dans HubSpot : c'est précisément le type de tâche que j'aime automatiser.
>
> L'an dernier, j'ai construit sous Make un système de relances qui a remplacé environ 6 h de travail manuel par semaine pour une équipe de quatre. Plus récemment, j'ai conçu un pipeline n8n complet (scraping, scoring IA, suivi CRM).
>
> Basé à Toulouse, je peux venir sur site comme travailler à distance.
>
> Mon CV est en pièce jointe. Si ça vous parle, je peux vous montrer un de ces workflows en 15 minutes.
>
> Belle journée,
> {{FIRST_NAME}}

---

## agency_reply: to a Cabinet (a recruitment firm hiring for an Employer)

Only a Cabinet gets this format: an ESN or Interim employs the Candidate itself, so it gets a `direct_email` or `form_field`. Cabinet recruiters skim for fit and availability. Be direct, factual and friendly.

**Structure**
1. Reference the exact role + where you saw it.
2. 2–3 short lines of fit: matching tools/experience from `cv_facts`.
3. Practical details: location (Toulouse, on-site or remote), availability, contract type wanted. Salary range only if the settings note provides one.
4. Ask: a call, or the name of the client if it's allowed at this stage.

**Example (FR, short, invented facts)**
> Bonjour Julien,
>
> J'ai vu votre annonce « Technicien support applicatif » sur APEC et le poste correspond bien à mon profil : support N2 sur des outils métiers, scripts d'automatisation et intégrations API au quotidien.
>
> Je suis basé à Toulouse, disponible rapidement, et ouvert au CDI sur site ou hybride.
>
> Mon CV est en pièce jointe. Avez-vous un créneau cette semaine pour en parler ?
>
> Bien à vous,
> {{FIRST_NAME}}

---

## form_field: text pasted into a web form with a character limit

Common labels: "Message au recruteur", "Pourquoi nous ?", "Lettre de motivation (facultatif)", "Tell us about yourself".

**Rules**
- Answer **the field's actual question**. "Pourquoi nous ?" is about them; "Parlez-nous de vous" is about the Candidate.
- No greeting or sign-off unless the field is clearly a full letter.
- Aim for **85–90% of `maxlength`** (`target_fill_ratio` in `banned-phrases.yaml`), counted in characters, including spaces and line breaks.
- Under 300 characters: one hook sentence + one proof sentence. Nothing else.
- Plain text only. Line breaks only if `maxlength` ≥ 600.

**Example (FR, "Pourquoi nous ?", maxlength 400, invented facts)**
> Parce que vous cherchez quelqu'un pour connecter vos outils internes plutôt que d'en empiler de nouveaux, et c'est là que je suis le plus utile. J'ai construit sous n8n et Make des workflows qui ont supprimé des heures de saisie manuelle, et je suis curieux de voir ce que ça donnerait sur votre logistique, à Toulouse.

*(≈330 characters, about 83% of 400. Fine; up to ~360 would be better.)*

---

## linkedin_note: connection request note

**Rules:** at most 300 characters (LinkedIn's limit). Aim for 200–260. One hook, one line of who the Candidate is, one soft ask. No CV and no link in the first message.

**Example (FR, invented facts)**
> Bonjour Marc, j'ai vu que vous recrutiez un profil automatisation chez Acme. Je construis des workflows n8n/Make à Toulouse et votre projet d'outils internes m'intrigue. Ravi d'échanger si le sujet est encore ouvert !

---

## follow_up: polite reminder, same thread, after about 5 working days

**Rules:** reply on the same thread. Add **one new thing** (a small extra proof, a relevant link, availability), don't just say "just checking in". No guilt, no pressure. Only one follow-up per application.

**Example (FR, invented facts)**
> Bonjour Claire,
>
> Je me permets de revenir vers vous au sujet du poste d'intégrateur no-code. Entre-temps, j'ai enregistré une démo de 2 minutes du pipeline dont je vous parlais, je peux vous l'envoyer.
>
> Toujours très motivé si le poste est ouvert.
>
> Belle journée,
> {{FIRST_NAME}}

*Note: "Je me permets de revenir vers vous" is the one accepted use of "je me permets"; see banned-phrases.yaml exceptions.*
