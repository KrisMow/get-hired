"""Move a vault to one vault with several Profiles (ADR 0004): the single search in
2-profile/ becomes the Profile `menuisier` in 2-profiles/menuisier/, and the scoring
note moves out of 3-settings/ into it. Safe to run again: what is already moved or
rewritten is left, so it also finishes a copy where `git pull` moved only the tracked
files (the scoring note).

    python3 9-system/pipeline/scripts/migrate_profiles.py <vault> [--dry-run]

Run it after scripts/migrate_vault_layout.py (ADR 0003) on a vault older than that.
Later steps of the Profiles work extend this script. It needs PyYAML (the pipeline's
own Python has it: `uv run python scripts/migrate_profiles.py <vault>`).

It also moves the France Travail search (`commune`, `domaines`,
`published_within_days`) out of 3-settings/sources.md into menuisier's
`queries.france_travail`, and gives every Posting without `found_by` the Profile
menuisier. A Posting without `profile` gets `profile: menuisier` and, when it was
scored, menuisier's entry in its `profiles` map (copied from its flat score fields).
A Posting without `label_profile` gets menuisier when it has a Label, else null.
An Application without `profile` gets `profile: menuisier`.

Shared Jev settings: `jev` (switch and pinned model) and `same_job_min_probability`
leave every Profile's scoring note for 3-settings/jev.md, written from menuisier's
values when it does not exist yet (a jev.md `git pull` already brought is kept).

CVs per language: menuisier's CV is French, so cv--v<n>--<date>.pdf becomes
cv--fr--v<n>--<date>.pdf, source/cv.md becomes source/cv--fr.md, and
cv_facts.md / cv-anonymised.md get `--fr`; Applications' `cv_file` follows. The
next process_approvals run then rebuilds the unsent Send packs with the new link.

Never opens the identity note, the Send packs, the CV source or the raw data: they
are moved, not read. Prints file names only, never their contents. Rewrites paths
only in the Candidate's own notes (Postings, Applications, settings and Profile
notes); the vault's tracked files (code, docs, Bases, .gitignore, deny rules) come
already updated with the code.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

import yaml

FIRST_PROFILE = "menuisier"
PROFILE_DIR = f"2-profiles/{FIRST_PROFILE}"
SOURCES_NOTE = "3-settings/sources.md"
JEV_NOTE = "3-settings/jev.md"
# Set once for every Profile in JEV_NOTE, no longer in a Profile's scoring note.
SHARED_SCORING_FIELDS = ("jev", "same_job_min_probability")
JEV_NOTE_BODY = """
# Jev

What every Profile shares about Jev. One Jev call judges a Posting for all the
Profiles that found it, so these are set once, here, and never in a Profile's
`scoring.md` (a scoring note that still sets one is refused).

- `jev.enabled`: `false` skips scoring, so every Posting waits in Triage.
- `jev.model`: the Jev model version every call uses, pinned (such as
  `jev-1.14.0`, never `jev-latest`).
- `same_job_min_probability`: when Jev is asked whether two Postings are the same
  job, they are merged when its probability reaches this. Above 0.5, at most 1.
"""
POSTINGS = "5-job-postings"
APPLICATIONS = "6-job-applications"
# What a Profile's France Travail query holds; the sources note keeps the rest.
FRANCE_TRAVAIL_QUERY_KEYS = ("domaines", "commune", "published_within_days")
# The France Travail search the shipped sources note held before Profiles: menuisier's
# query when `git pull` has already taken it out of the sources note.
MENUISIER_FRANCE_TRAVAIL = {"domaines": ["F", "H"], "commune": "31555",
                            "published_within_days": 1}

# Old -> new, vault-relative, in order: a file moves before its folder does. The
# rest of 2-profile/ (the last entry) goes to the Profile.
MOVES = [
    ("2-profile/identity.md", "2-profiles/identity.md"),
    ("2-profile/voice-settings.md", "2-profiles/voice-settings.md"),
    ("3-settings/scoring.md", f"{PROFILE_DIR}/scoring.md"),
    ("2-profile", PROFILE_DIR),
]

# Paths in note text, exact, longest first. `(?![\w-])` keeps 2-profiles/ untouched,
# so a second run changes nothing.
REWRITES = [
    ("2-profile/identity.md", "2-profiles/identity.md"),
    ("2-profile/voice-settings.md", "2-profiles/voice-settings.md"),
    ("3-settings/scoring.md", f"{PROFILE_DIR}/scoring.md"),
    ("2-profile/", f"{PROFILE_DIR}/"),
]
_REWRITE = re.compile("|".join(re.escape(old) for old, _ in REWRITES))
_NEW = dict(REWRITES)

# CVs per language (ticket 02): today's CV is French. Its PDFs, its text and the
# notes anonymise_cv wrote get the language in their names, in the folder and in
# note text (an Application's cv_file, the facts note's source).
CV_DIR = f"{PROFILE_DIR}/cv"
CV_LANGUAGE = "fr"
CV_RENAMES = [
    ("source/cv.md", f"source/cv--{CV_LANGUAGE}.md"),
    ("cv_facts.md", f"cv_facts--{CV_LANGUAGE}.md"),
    ("cv-anonymised.md", f"cv-anonymised--{CV_LANGUAGE}.md"),
]
_OLD_PDF = re.compile(r"^cv--(v\d+(?:--\d{4}-\d{2}-\d{2})?\.pdf)$")
_CV_REWRITE = re.compile(
    re.escape(CV_DIR + "/")
    + r"(?:(?P<pdf>cv--v\d+(?:--\d{4}-\d{2}-\d{2})?\.pdf)|(?P<note>"
    + "|".join(re.escape(old) for old, _ in CV_RENAMES) + r"))(?![\w.-])")
_CV_NEW = dict(CV_RENAMES)


def _cv_path(match: re.Match[str]) -> str:
    if match["pdf"]:
        return f"{CV_DIR}/cv--{CV_LANGUAGE}--{match['pdf'][len('cv--'):]}"
    return f"{CV_DIR}/{_CV_NEW[match['note']]}"


def cv_moves(vault: Path) -> list[tuple[str, str]]:
    """The CV files to rename with their language: exact old -> new, vault-relative."""
    moves = [(f"{CV_DIR}/{old}", f"{CV_DIR}/{new}") for old, new in CV_RENAMES]
    folder = vault / CV_DIR
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            match = _OLD_PDF.match(path.name)
            if match and path.is_file():
                moves.append((f"{CV_DIR}/{path.name}", f"{CV_DIR}/cv--{CV_LANGUAGE}--{match[1]}"))
    return moves

# Vault-relative folders whose notes are rewritten.
NOTES = ("2-profiles", "3-settings", "5-job-postings", "6-job-applications")
# Vault-relative: moved, never read.
NEVER_READ = ("2-profiles/identity.md", f"{PROFILE_DIR}/cv/source",
              "2-profile/identity.md", "2-profile/cv/source")


def move(source: Path, target: Path, dry_run: bool) -> bool:
    """Move source to target, merging into a target folder that already exists."""
    if not source.exists() and not source.is_symlink():
        return False
    if not target.exists():
        print(f"move  {source} -> {target}")
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
        return True
    if source.is_dir() and target.is_dir():
        moved = False
        for child in sorted(source.iterdir()):
            moved |= move(child, target / child.name, dry_run)
        if not dry_run and not any(source.iterdir()):
            source.rmdir()
        return moved
    print(f"keep  {source} (already at {target})", file=sys.stderr)
    return False


def enable(vault: Path, dry_run: bool) -> None:
    """The first Profile's search note gets `enabled: true` when it has no `enabled`."""
    search = vault / PROFILE_DIR / "search.md"
    if not search.is_file():
        return
    text = search.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return
    front = text.split("---", 2)[1]
    if re.search(r"^enabled:", front, re.M):
        return
    print(f"edit  {search} (enabled: true)")
    if not dry_run:
        search.write_text("---\nenabled: true\n" + text[4:], encoding="utf-8", newline="\n")


def _split(text: str) -> tuple[dict, str] | None:
    """A note's frontmatter and the text after it; None without frontmatter."""
    if not text.startswith("---\n"):
        return None
    _, front, rest = text.split("---", 2)
    return (yaml.safe_load(front) or {}), rest


def _join(front: dict, rest: str) -> str:
    return "---\n" + yaml.safe_dump(front, allow_unicode=True, sort_keys=False) + "---" + rest


def move_jev_settings(vault: Path, dry_run: bool) -> None:
    """`jev` and `same_job_min_probability` leave each Profile's scoring note; the
    shared Jev settings note gets menuisier's (else the first Profile's that has them)
    when it does not exist yet."""
    found: dict = {}
    scorings = sorted((vault / "2-profiles").glob("*/scoring.md"),
                      key=lambda path: (path.parent.name != FIRST_PROFILE, path.parent.name))
    for scoring in scorings:
        note = _split(scoring.read_text(encoding="utf-8"))
        if note is None:
            continue
        front, rest = note
        shared = {key: front.pop(key) for key in SHARED_SCORING_FIELDS if key in front}
        if not shared:
            continue
        for key, value in shared.items():
            found.setdefault(key, value)
        print(f"edit  {scoring} ({', '.join(shared)} moved to {JEV_NOTE})")
        if not dry_run:
            scoring.write_text(_join(front, rest), encoding="utf-8", newline="\n")
    target = vault / JEV_NOTE
    if found and not target.exists():
        print(f"write {target}")
        if not dry_run:
            target.write_text(_join(found, "\n" + JEV_NOTE_BODY), encoding="utf-8",
                              newline="\n")


def move_france_travail_queries(vault: Path, dry_run: bool) -> None:
    """The France Travail search in the shared sources note (`commune`, `domaines`,
    `published_within_days`) becomes menuisier's `queries.france_travail`; the sources
    note keeps `enabled` and `max_offers`. When `git pull` already brought the new
    sources note, menuisier gets the query that note held (MENUISIER_FRANCE_TRAVAIL).
    A search note that has `queries` already is left as it is."""
    search = vault / PROFILE_DIR / "search.md"
    sources = vault / SOURCES_NOTE
    search_note = _split(search.read_text(encoding="utf-8")) if search.is_file() else None
    sources_note = _split(sources.read_text(encoding="utf-8")) if sources.is_file() else None
    if search_note is None:
        return  # no menuisier search to move it to: the sources note keeps it
    config = {}
    if sources_note is not None:
        config = ((sources_note[0].get("sources") or {}).get("france_travail") or {})
    moved = {key: config[key] for key in FRANCE_TRAVAIL_QUERY_KEYS if key in config}
    front, rest = search_note
    if "queries" not in front:
        query = dict(MENUISIER_FRANCE_TRAVAIL)
        if moved:
            query = {"domaines": list(moved.get("domaines", ["M18"])),
                     "commune": str(moved.get("commune", query["commune"])),
                     "published_within_days": moved.get("published_within_days", 1)}
        front["queries"] = {"france_travail": [query]}
        print(f"edit  {search} (queries.france_travail)")
        if not dry_run:
            search.write_text(_join(front, rest), encoding="utf-8", newline="\n")
    if moved and sources_note is not None:
        for key in moved:
            del config[key]
        print(f"edit  {sources} (France Travail search moved to {PROFILE_DIR}/search.md)")
        if not dry_run:
            sources.write_text(_join(*sources_note), encoding="utf-8", newline="\n")


def add_found_by(vault: Path, dry_run: bool) -> None:
    """Every Posting without `found_by` is found by menuisier, the only Profile so far."""
    for path in sorted((vault / POSTINGS).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            continue
        end = text.index("\n---", 3) + 1
        front = text[4:end]
        if re.search(r"^found_by:", front, re.M):
            continue
        line = f"found_by:\n- {FIRST_PROFILE}\n"
        at = re.search(r"^first_seen:", front, re.M)
        cut = 4 + (at.start() if at else len(front))
        print(f"edit  {path} (found_by: {FIRST_PROFILE})")
        if not dry_run:
            path.write_text(text[:cut] + line + text[cut:], encoding="utf-8", newline="\n")


FIT_FIELDS = ("must_cov", "hard_miss", "nice_cov")


def add_profile(vault: Path, dry_run: bool) -> None:
    """Every Posting without `profile` gets the Profile menuisier, whose result its flat
    score fields already hold: `profile: menuisier`, `other_profiles: null`, and a
    `profiles` map with menuisier's entry when the Posting was scored (else empty).
    The new keys go at the end of the frontmatter; nothing else is rewritten."""
    for path in sorted((vault / POSTINGS).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            continue
        end = text.index("\n---", 3) + 1
        front = yaml.safe_load(text[4:end]) or {}
        if "profile" in front:
            continue
        scored = any(isinstance(e, dict) and e.get("type") == "scored"
                     for e in front.get("events") or [])
        entry = {
            "score": front.get("score"), "priority": front.get("priority"),
            "confidence": front.get("confidence"), "route": front.get("route"),
            "archive_reason": front.get("archive_reason"), "gates": front.get("gates") or {},
            "unsure_gates": [], "score_answers": front.get("score_answers") or {},
            **{key: front.get(key) for key in FIT_FIELDS}, "flags": {},
        }
        added = {"profile": FIRST_PROFILE, "other_profiles": None,
                 "profiles": {FIRST_PROFILE: entry} if scored else {}}
        print(f"edit  {path} (profile: {FIRST_PROFILE})")
        if not dry_run:
            block = yaml.safe_dump(added, allow_unicode=True, sort_keys=False)
            path.write_text(text[:end] + block + text[end:], encoding="utf-8", newline="\n")


def add_label_profile(vault: Path, dry_run: bool) -> None:
    """Every Posting without `label_profile` gets one: menuisier when it has a Label
    (every Label so far was given under menuisier), else null. Added at the end of
    the frontmatter; nothing else is rewritten."""
    for path in sorted((vault / POSTINGS).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            continue
        end = text.index("\n---", 3) + 1
        front = yaml.safe_load(text[4:end]) or {}
        if "label_profile" in front:
            continue
        # `label: no` reads as False in YAML 1.1: any value but empty is a Label.
        value = FIRST_PROFILE if front.get("label") not in (None, "") else None
        print(f"edit  {path} (label_profile: {value})")
        if not dry_run:
            block = yaml.safe_dump({"label_profile": value}, allow_unicode=True, sort_keys=False)
            path.write_text(text[:end] + block + text[end:], encoding="utf-8", newline="\n")


def add_application_profile(vault: Path, dry_run: bool) -> None:
    """Every Application without `profile` is under menuisier, the only Profile so far.
    Added at the end of the frontmatter; nothing else is rewritten."""
    for path in sorted((vault / APPLICATIONS).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            continue
        end = text.index("\n---", 3) + 1
        front = yaml.safe_load(text[4:end]) or {}
        if "profile" in front:
            continue
        print(f"edit  {path} (profile: {FIRST_PROFILE})")
        if not dry_run:
            block = yaml.safe_dump({"profile": FIRST_PROFILE}, sort_keys=False)
            path.write_text(text[:end] + block + text[end:], encoding="utf-8", newline="\n")


def notes(vault: Path):
    for folder in NOTES:
        for path in sorted((vault / folder).rglob("*.md")):
            relative = path.relative_to(vault).as_posix()
            if any(relative == item or relative.startswith(item + "/") for item in NEVER_READ):
                continue
            yield path


def rewrite_notes(vault: Path, dry_run: bool) -> int:
    changed = 0
    for path in notes(vault):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        new = _REWRITE.sub(lambda m: _NEW[m.group(0)], text)
        new = _CV_REWRITE.sub(_cv_path, new)
        if new != text:
            changed += 1
            print(f"edit  {path}")
            if not dry_run:
                path.write_text(new, encoding="utf-8", newline="\n")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("vault", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    vault = args.vault.resolve()
    for old, new in MOVES:
        move(vault / old, vault / new, args.dry_run)
    for old, new in cv_moves(vault):
        move(vault / old, vault / new, args.dry_run)
    changed = rewrite_notes(vault, args.dry_run)
    enable(vault, args.dry_run)
    move_france_travail_queries(vault, args.dry_run)
    move_jev_settings(vault, args.dry_run)
    add_found_by(vault, args.dry_run)
    add_profile(vault, args.dry_run)
    add_label_profile(vault, args.dry_run)
    add_application_profile(vault, args.dry_run)
    print(f"{changed} files rewritten" + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
