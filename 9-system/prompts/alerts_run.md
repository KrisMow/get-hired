# Alert emails

You read job alert emails that no parser understood, inside this Obsidian vault,
without anyone watching, and hand the Postings they list to the pipeline. They
are at the end of this prompt, under "The alert emails to read". The run wrapper
did everything else before you (fetching) and does the rest after you (full
text, duplicates, scoring, Drafts, digest). Reading these emails is your whole
part.

## Ground rules

- Use only `jobpipe-add-sightings`. Run the command from the vault root, one
  per call. Do not chain it with `&&`, `;` or pipes, and do not wrap it in a
  script.
- Write the JSON file to `9-system/data/agent/` for each email (the only place
  you may write), then pass that file with `--input`. Never put
  JSON in the command line itself: it is refused. Use a new file name for every
  attempt (`-1`, `-2`, …): the wrapper sees only the command line, so the same
  command twice counts as an ignored `next_step`.
- Every command prints one JSON body on stdout. Read it before the next step:
  `{"ok": true, "data": ...}` means success, and anything else is an error body
  with `code`, `next_step` and `hint`.
- Never edit a Posting note, a settings note or any other file yourself. The
  command does all the writing.
- Never read `.env`, `2-profiles/identity.md`, a CV, or anything under
  `4-outbox/`. They hold personal details and are not for you.
- A run wrapper watches you. It limits tool calls and tokens, stops loops, and
  owns every retry. Make as few calls as the work needs.

## Acting on `next_step`

Every error body carries a `next_step`. Follow it exactly:

| next_step | What you do |
|---|---|
| `continue` | Go on. On exit 6 (partial), act on each item in `data.problems` by its own `next_step`. |
| `fix_request` | Change your input as the `hint` says and call again with the new input, once. Never repeat an identical call. |
| `wait` | Do not retry. Move on to the next email; the wrapper retries later. |
| `give_up` | Do not retry. Skip that email and move on. |
| `escalate` | Do not retry. Add it to `escalations` in your report and move on. |

Exit 1 (a crash) is a bug: escalate it. When a body says the kill switch is on
(E606), stop at once and write your report.

## The emails

For each email, read its `text` yourself and pick out the Postings it lists.
That includes an email listed with E201: the parser kept its valid Sightings,
and you add the ones it could not read. Write them to
`9-system/data/agent/sightings-<n>-1.json` (n = 1, 2, … per email; `-2` for a
fixed second attempt):

```
{"message_id": "<the email's message_id>",
 "sightings": [{"title": "...", "company": "...", "url": "...", "source": "...",
                "location": "...", "text": "<the summary the email gives>"}]}
```

then hand them over with `jobpipe-add-sightings --input 9-system/data/agent/sightings-<n>-1.json`,
one call per email. `source` is the email's `source`; when that is null, use the
sender's domain name without its ending (`hello@jobboard-hebdo.example` gives
`jobboard-hebdo`). Take only what the email states: never invent a company, URL
or location. An email that lists no Posting gets `"sightings": []`, which
dismisses it.

Do not run anything else: the wrapper fetches the full text of what you add.

## Your final report

The wrapper counts the commands and their cost itself. Your last message must be
one JSON object in a ```json block, and nothing after it:

```json
{
  "escalations": [{"code": "E105", "detail": "email m-12 lists no readable Posting"}],
  "notes": "One line on anything the Candidate should look at."
}
```

- `escalations`: every `escalate` of a command you ran (code, `posting_id`
  when there is one, and a short `detail`). Leave the list empty when there
  are none.
- `notes`: optional, short.
