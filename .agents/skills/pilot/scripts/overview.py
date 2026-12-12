"""Print one JSON overview of the pipeline's state. Reads only; writes nothing.

Run from the vault root with the pipeline's Python:

    9-system/pipeline/.venv/bin/python .agents/skills/pilot/scripts/overview.py [--triage N] [--profile SLUG]

It reads the Posting and Application notes' frontmatter, the run marker, the kill
switch, the run settings and the latest run summary. It never opens a private file
(identity note, CVs, uploads, Send packs, .env).
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

from jobpipe import layout
from jobpipe.notes import NoteFormatError, read_note


def _notes(folder: Path) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for path in sorted(folder.glob("*.md")):
        try:
            front, _ = read_note(path)
        except NoteFormatError:
            front = {"status": "unreadable"}
        out.append((path.stem, front))
    return out


def _pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int):
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _summary(last: Any, file: Path | None) -> dict[str, Any] | None:
    """The latest run summary, its escalations counted by code (the file has each one)."""
    if not isinstance(last, dict):
        return None
    summary = last.get("summary") or {}
    return {
        "file": str(file),
        "run_id": last.get("run_id"),
        "dry_run": last.get("dry_run"),
        "counts": summary.get("counts"),
        "cost_eur": summary.get("cost_eur"),
        "escalations_by_code": dict(Counter(e.get("code") for e in summary.get("escalations") or [])),
        "notes": summary.get("notes"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--triage", type=int, default=10, help="how many Triage Postings to list, best first")
    parser.add_argument("--profile", help="only Postings and Applications under this Profile")
    args = parser.parse_args()
    vault = Path.cwd()

    postings = _notes(vault / layout.POSTINGS)
    applications = _notes(vault / layout.APPLICATIONS)
    if args.profile:
        postings = [(i, f) for i, f in postings if f.get("profile") == args.profile]
        applications = [(i, f) for i, f in applications if f.get("profile") == args.profile]

    triage = [(i, f) for i, f in postings if f.get("status") == "to_triage"]
    # As the Triage views: highest priority, then newest.
    triage.sort(key=lambda item: (item[1].get("priority") or 0, str(item[1].get("first_seen") or "")), reverse=True)
    labelled = Counter(str(f.get("label")) for _, f in triage if f.get("label"))

    marker = _json(vault / layout.DATA / "markers" / "run.json") or {}
    running = "ended" not in marker and _pid_alive(marker.get("pid"))
    summaries = sorted((vault / layout.LOGS / "runs").glob("*.json"))
    last = _json(summaries[-1]) if summaries else None

    run_front: dict[str, Any] = {}
    run_note = vault / layout.SETTINGS / "run.md"
    if run_note.exists():
        run_front, _ = read_note(run_note)

    profiles = {}
    for search in sorted((vault / layout.PROFILES).glob("*/search.md")):
        front, _ = read_note(search)
        profiles[search.parent.name] = {"enabled": front.get("enabled")}
    requests = sorted(p.stem for p in (vault / layout.PROFILE_REQUESTS).glob("*.json"))

    print(json.dumps({
        "run": {
            "running": running,
            "marker": marker,
            "kill_switch": (vault / layout.DATA / "kill-switch").exists(),
            "dry_run": run_front.get("dry_run"),
            "agent": run_front.get("agent"),
            "last_summary": _summary(last, summaries[-1].relative_to(vault) if summaries else None),
        },
        "profiles": profiles,
        "profiles_waiting_for_setup": requests,
        "postings": dict(Counter(str(f.get("status")) for _, f in postings)),
        "archive_reasons": dict(Counter(str(f.get("archive_reason")) for _, f in postings if f.get("status") == "archived")),
        "triage": {
            "waiting": len(triage),
            "labelled_not_swept": dict(labelled),
            "best_first": [
                {k: f.get(k) for k in ("title", "company_raw", "profile", "score", "must_cov", "hard_miss", "label")} | {"id": i}
                for i, f in triage[: args.triage]
            ],
        },
        "applications": dict(Counter(str(f.get("status")) for _, f in applications)),
        "to_approve": [
            {"id": i, "profile": f.get("profile"), "warning": f.get("warning"), "rejection_reason": f.get("rejection_reason")}
            for i, f in applications if f.get("status") == "to_approve"
        ],
        "approved_not_sent": [i for i, f in applications if f.get("status") == "approved"],
    }, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
