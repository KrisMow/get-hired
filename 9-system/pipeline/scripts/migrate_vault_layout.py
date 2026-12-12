"""Move a vault to the numbered folder layout of ADR 0003, and rewrite the paths
in its text files. Safe to run again: what is already moved or rewritten is left.

    python3 9-system/pipeline/scripts/migrate_vault_layout.py <vault> [--also PATH ...] [--dry-run]

<vault>   folders are moved (merged into the new folder if it already exists, as
          after a `git pull` that moved only the tracked files) and its notes,
          code and settings rewritten.
--also    extra files or folders whose text is rewritten, without moving anything.

Never opens the identity note, the Send packs, the CV source or the raw data:
they are moved, not read. Prints file names only, never their contents.
After moving the pipeline, its .venv points at the old folder: on Linux and
macOS the text launchers are rewritten here; on Windows run `uv sync` again.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import sys
from pathlib import Path

# Old -> new, vault-relative, in order: a file moves before its folder does.
MOVES = [
    ("data/outputs", "4-outbox"),
    ("docs/how-to-use-the-system.md", "how-to-use-the-system.md"),
    ("bases/applications.base", "bases/job-applications.base"),
    ("bases/postings.base", "bases/job-postings.base"),
    ("bases", "1-bases"),
    ("profile-template", "9-system/profile-template"),
    ("profile", "2-profile"),
    ("config", "3-settings"),
    ("postings", "5-job-postings"),
    ("applications", "6-job-applications"),
    ("pipeline", "9-system/pipeline"),
    ("data", "9-system/data"),
    ("logs", "9-system/logs"),
    ("prompts", "9-system/prompts"),
    ("digests", "9-system/digests"),
    ("docs", "9-system/docs"),
]

# Path prefixes in text. Longest first, so data/outputs wins over data/.
PREFIXES = {
    "docs/how-to-use-the-system": "how-to-use-the-system",
    "profile-template": "9-system/profile-template",
    "data/outputs": "4-outbox",
    "applications/": "6-job-applications/",
    "postings/": "5-job-postings/",
    "pipeline/": "9-system/pipeline/",
    "profile/": "2-profile/",
    "digests/": "9-system/digests/",
    "prompts/": "9-system/prompts/",
    "config/": "3-settings/",
    "bases/": "1-bases/",
    "data/": "9-system/data/",
    "logs/": "9-system/logs/",
}
# A prefix counts only at the start of a path: after a space, quote, bracket,
# `**/`, `./`, or the vault's own folder name in a repo path.
_START = (r"(?:^|(?<=[\s`'\"(\[|=:,<>])|(?<=\*\*/)|(?<=\./)"
          r"|(?<=get-hired-obsidian-vault/)|(?<=sample-vault/))")
_PREFIX = re.compile(_START + "(" + "|".join(map(re.escape, PREFIXES)) + ")", re.M)
_BASE_FILE = re.compile(r"(?<![\w-])(applications|postings)\.base\b")
_IN_FOLDER = re.compile(r'inFolder\("(applications|postings)"\)')
FOLDERS = {"applications": "6-job-applications", "postings": "5-job-postings"}
# Code only: path segments joined with pathlib's `/`.
_SEGMENT_OUTBOX = re.compile(r'(/\s*)"data"\s*/\s*"outputs"')
SEGMENTS = {"postings": "5-job-postings", "applications": "6-job-applications",
            "profile": "2-profile", "config": "3-settings", "bases": "1-bases",
            "data": "9-system/data", "logs": "9-system/logs",
            "prompts": "9-system/prompts", "pipeline": "9-system/pipeline",
            "digests": "9-system/digests"}
_SEGMENT = re.compile(r'(/\s*)"(' + "|".join(SEGMENTS) + r')"')

TEXT_SUFFIXES = {".md", ".base", ".py", ".json", ".toml", ".yaml", ".yml", ".css", ".txt"}
SKIP_DIRS = {".git", ".venv", "__pycache__", ".mypy_cache", ".pytest_cache", "plugins",
             "recordings", "node_modules", "themes"}
# Vault-relative: moved, never read.
NEVER_READ = ("4-outbox", "9-system/data", "9-system/logs", "2-profile/identity.md",
              "2-profile/cv/source",
              # the same, before the move (a dry run)
              "data", "logs", "profile/identity.md", "profile/cv/source")
CV_DIR = "2-profile/cv"


def rewrite(text: str, python: bool) -> str:
    text = _PREFIX.sub(lambda m: PREFIXES[m.group(1)], text)
    text = _BASE_FILE.sub(lambda m: f"job-{m.group(1)}.base", text)
    text = _IN_FOLDER.sub(lambda m: f'inFolder("{FOLDERS[m.group(1)]}")', text)
    if python:
        text = _SEGMENT_OUTBOX.sub(r'\1"4-outbox"', text)
        text = _SEGMENT.sub(lambda m: f'{m.group(1)}"{SEGMENTS[m.group(2)]}"', text)
    return text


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


def version_cv(vault: Path, dry_run: bool) -> None:
    """2-profile/cv/cv.pdf becomes cv--v1--<its date>.pdf, unless versions exist."""
    folder = vault / CV_DIR
    plain = folder / "cv.pdf"
    if not plain.is_file() or any(folder.glob("cv--v*.pdf")):
        return
    date = dt.date.fromtimestamp(plain.stat().st_mtime).isoformat()
    move(plain, folder / f"cv--v1--{date}.pdf", dry_run)


def fix_venv(vault: Path, old_pipeline: Path, dry_run: bool) -> None:
    venv = vault / "9-system/pipeline/.venv"
    if not venv.is_dir():
        return
    old, new = str(old_pipeline), str(vault / "9-system/pipeline")
    files = [*venv.glob("bin/*"), *venv.glob("lib/*/site-packages/*.pth"),
             *venv.glob("lib/*/site-packages/*.dist-info/direct_url.json"),
             *venv.glob("lib/*/site-packages/*.dist-info/RECORD")]
    for path in files:
        if path.is_symlink() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if old in text:
            print(f"venv  {path.relative_to(vault)}")
            if not dry_run:
                path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def text_files(root: Path, vault: Path | None):
    if root.is_file():
        yield root
        return
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if vault is not None:
            relative = path.relative_to(vault).as_posix()
            if any(relative == item or relative.startswith(item + "/") for item in NEVER_READ):
                continue
        if path.is_file() and (path.suffix in TEXT_SUFFIXES or path.name == ".gitignore"):
            if path.name != Path(__file__).name:  # by name: this file moves too
                yield path


def rewrite_files(root: Path, vault: Path | None, dry_run: bool) -> int:
    changed = 0
    for path in text_files(root, vault):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        new = rewrite(text, python=path.suffix == ".py")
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
    parser.add_argument("--also", type=Path, action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    vault = args.vault.resolve()
    old_pipeline = vault / "pipeline"
    for old, new in MOVES:
        move(vault / old, vault / new, args.dry_run)
    version_cv(vault, args.dry_run)
    fix_venv(vault, old_pipeline, args.dry_run)
    changed = rewrite_files(vault, vault, args.dry_run)
    for extra in args.also:
        changed += rewrite_files(extra.resolve(), None, args.dry_run)
    print(f"{changed} files rewritten" + (" (dry run)" if args.dry_run else ""))


if __name__ == "__main__":
    main()
