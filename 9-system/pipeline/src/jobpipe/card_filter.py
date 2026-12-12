"""Which France Travail search cards each Profile wants read, judged before any offer is.

A card is the little a search page shows of an offer: title, employer, town,
contract and snippet. Each card is judged for each Profile whose search listed it:

1. **Keyword match, in code.** A title holding every word of one of the Profile's
   `keywords`, or of one of the roles its `target_roles` name, is a yes. Case,
   accents, gender markers ("H/F", "(F/H)", "menuisier(e)", "menuisier·ère") and
   feminine or plural endings do not count. A long `target_roles` entry is split
   into the roles it names (on "/", ",", "(", ")", ":", ";") and loses the words
   that say nothing about the job (CDI, intérim, freelance...). No match is never
   a "no": it means ask Jev.
2. **Jev, for the rest.** One Noul per card per Profile not settled by code:
   "would a person looking for one of the jobs in `profiles.<slug>.target_roles`
   want to read this offer?", the card's text in the question (the TypeSafe advice
   for one question about many items), the asked Profiles' target roles in the
   state. Questions are packed into as few requests as fit Jev's limits. A yes is
   P(yes) >= the keep line (`sources.france_travail.card_keep_line`, 0.3).
3. **Fail open.** A request that fails, or Jev being unavailable, keeps every card
   it would have asked about, for each Profile asked, and is listed in `failed`.

`judge()` returns, per card, the Profiles that said yes, and per Profile how many
cards were listed, kept by keyword, kept by Jev, kept unjudged (failed) and dropped.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

from jobpipe.adapters.jev import JevFailed, NoulAnswer, Reply
from jobpipe.questions import INTERNAL, Question, noul
from jobpipe.settings import Search

# Jev's limits (docs.typesafe.ai/go/models): 64k tokens a request, 32k a question.
# A request is filled to well under them, counting a token as 3 characters of JSON.
REQUEST_TOKENS = 48_000
CHARS_PER_TOKEN = 3

# Asker: (recording name, state, questions) -> Jev's reply.
Asker = Callable[[str, dict[str, Any], list[Question]], Reply]

_STOPWORDS = frozenset(
    "a an and at au aux avec chez d de des du en et for in l la le les of on ou or "
    "par pour sur the to un une with".split())
# Words of a target role that say nothing about the job itself.
_NOT_THE_JOB = frozenset(
    "alternance apprentissage cdd cdi contract contrat freelance full independant "
    "interim mission missions part partiel plein remote salaried salarie stage temps "
    "teletravail time".split())
_GENDER = re.compile(
    r"\(\s*[hf]\s*/\s*[hf]\s*\)|\b[hf]\s*/\s*[hf]\b|\b[hf]\s*-\s*[hf]\b"
    r"|(?<=\w)\((?:e|es|ne|nne|ere|euse|rice|trice)\)"
    r"|(?<=\w)[·.](?:e|es|ne|nne|ere|euse|rice|trice)\b")
_ROLE_SPLIT = re.compile(r"[/,():;]")
_WORD = re.compile(r"[a-z0-9]+")
_ENDINGS = (("ieres", "ier"), ("iere", "ier"), ("euses", "eur"), ("euse", "eur"),
            ("trices", "teur"), ("trice", "teur"), ("ennes", "en"), ("enne", "en"),
            ("ives", "if"), ("ive", "if"))


def _plain(text: str) -> str:
    """Lowercase, without accents."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _stem(word: str) -> str:
    """One form for a word's masculine, feminine, singular and plural."""
    for ending, base in _ENDINGS:
        if word.endswith(ending) and len(word) > len(ending) + 2:
            return word[: -len(ending)] + base
    if len(word) > 3 and word[-1] in "sx":
        word = word[:-1]
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    return word


def _words(text: str) -> set[str]:
    plain = _GENDER.sub(" ", _plain(text).replace("’", "'"))
    return {_stem(word) for word in _WORD.findall(plain) if word not in _STOPWORDS}


def phrases(search: Search) -> list[frozenset[str]]:
    """The word sets a title must hold one of to be a yes for this Profile: each
    keyword, and each role its target roles name."""
    found: list[frozenset[str]] = []
    for keyword in search.keywords:
        words = frozenset(_words(keyword))
        if words:
            found.append(words)
    for entry in search.target_roles:
        for role in _ROLE_SPLIT.split(entry):
            words = frozenset(_words(role) - _NOT_THE_JOB)
            if words:
                found.append(words)
    return list(dict.fromkeys(found))


def title_matches(title: str, wanted: Iterable[frozenset[str]]) -> bool:
    words = _words(title)
    return any(phrase <= words for phrase in wanted)


# --- the question -------------------------------------------------------------

_TRUE = ("The offer's job is one of those roles, or the same trade or kind of work under "
         "another job title, so that person would want to read the full offer.")
_FALSE = ("The offer's job is a different trade or kind of work from every one of those "
          "roles, so that person would skip it, even when its title shares a word with "
          "one of them or the employer is in the same sector.")


def question(qid: str, slug: str, card: Mapping[str, str]) -> Question:
    """Would someone after one of the Profile's target roles want to read this offer?"""
    offer = "\n".join(f"{label}: {card.get(key) or ''}".rstrip() for label, key in (
        ("Title", "title"), ("Employer", "employer"), ("Place", "town"),
        ("Contract", "contract"), ("Summary", "snippet")))
    return noul(
        qid,
        f"Would a person looking for one of the jobs in `profiles.{slug}.target_roles` "
        f"want to read this job offer?\n\n{offer}",
        INTERNAL, true=_TRUE, false=_FALSE,
    )


# --- judging --------------------------------------------------------------------

@dataclass
class Verdicts:
    kept: dict[str, set[str]] = field(default_factory=dict)  # card id -> Profiles saying yes
    report: dict[str, dict[str, int]] = field(default_factory=dict)  # per Profile
    failed: list[dict[str, Any]] = field(default_factory=list)
    cost_eur: float = 0.0

    def keep(self, card_id: str, slug: str, how: str) -> None:
        self.kept.setdefault(card_id, set()).add(slug)
        self.report[slug][how] += 1


def judge(cards: Mapping[str, Mapping[str, str]], wanting: Mapping[str, Iterable[str]],
          searches: Mapping[str, Search], keep_line: float, ask: Asker | None,
          unavailable: str = "Jev is not available") -> Verdicts:
    """Judge each card (by id) for each Profile in `wanting[id]`; `searches` holds each
    Profile's search note. `ask` is None when Jev is off or has no key (`unavailable`
    says why): every card left to Jev is then kept."""
    verdicts = Verdicts(report={slug: {"listed": 0, "kept_by_keyword": 0, "kept_by_jev": 0,
                                       "kept_unjudged": 0, "dropped": 0}
                                for slug in searches})
    wanted = {slug: phrases(search) for slug, search in searches.items()}
    open_: list[tuple[str, str]] = []  # (card id, Profile) left to Jev
    for card_id, slugs in wanting.items():
        for slug in sorted(set(slugs)):
            verdicts.report[slug]["listed"] += 1
            if title_matches(str(cards[card_id].get("title") or ""), wanted[slug]):
                verdicts.keep(card_id, slug, "kept_by_keyword")
            else:
                open_.append((card_id, slug))
    if not open_:
        return verdicts
    if ask is None:
        _keep_unjudged(verdicts, open_, {"request": None, "detail": unavailable})
        return verdicts
    for number, batch in enumerate(_batches(open_, cards, searches), start=1):
        _ask_batch(verdicts, f"cards-{number}", batch, cards, searches, keep_line, ask)
    return verdicts


def _state(slugs: Iterable[str], searches: Mapping[str, Search]) -> dict[str, Any]:
    return {"profiles": {slug: {"target_roles": list(searches[slug].target_roles)}
                         for slug in sorted(set(slugs))}}


def _qid(card_id: str, slug: str) -> str:
    return f"{slug}--{card_id}"


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False)) // CHARS_PER_TOKEN + 1


def _batches(open_: list[tuple[str, str]], cards: Mapping[str, Mapping[str, str]],
             searches: Mapping[str, Search]) -> list[list[tuple[str, str]]]:
    """The (card, Profile) pairs packed into as few requests as fit REQUEST_TOKENS."""
    batches: list[list[tuple[str, str]]] = []
    batch: list[tuple[str, str]] = []
    profiles: set[str] = set()
    used = 0
    for card_id, slug in open_:
        q = question(_qid(card_id, slug), slug, cards[card_id])
        cost = _size({q.id: {"type": q.type, "instructions": q.instructions,
                             "criteria": q.criteria}})
        if batch and used + cost + _size(_state(profiles | {slug}, searches)) > REQUEST_TOKENS:
            batches.append(batch)
            batch, profiles, used = [], set(), 0
        batch.append((card_id, slug))
        profiles.add(slug)
        used += cost
    if batch:
        batches.append(batch)
    return batches


def _ask_batch(verdicts: Verdicts, name: str, batch: list[tuple[str, str]],
               cards: Mapping[str, Mapping[str, str]], searches: Mapping[str, Search],
               keep_line: float, ask: Asker) -> None:
    asked = [question(_qid(card_id, slug), slug, cards[card_id]) for card_id, slug in batch]
    state = _state((slug for _, slug in batch), searches)
    try:
        reply = ask(name, state, asked)
        verdicts.cost_eur += reply.cost_eur
        answers = reply.answers()
    except JevFailed as failed:
        _keep_unjudged(verdicts, batch, {"request": name, "detail": str(failed)})
        return
    for card_id, slug in batch:
        answer = answers[_qid(card_id, slug)]
        if isinstance(answer, NoulAnswer) and answer.p_yes >= keep_line:
            verdicts.keep(card_id, slug, "kept_by_jev")
        else:
            verdicts.report[slug]["dropped"] += 1


def _keep_unjudged(verdicts: Verdicts, pairs: list[tuple[str, str]],
                   failure: dict[str, Any]) -> None:
    for card_id, slug in pairs:
        verdicts.keep(card_id, slug, "kept_unjudged")
    verdicts.failed.append({**failure, "cards": len({card_id for card_id, _ in pairs})})
