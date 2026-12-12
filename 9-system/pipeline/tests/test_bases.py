"""The Bases the Candidate works in: Triage and Archived over Postings, and the
Application view each Posting note embeds (ADR 0001).

Obsidian cannot run in tests, so the views are read with a small evaluator that
understands only the filter forms these Bases use; a filter it does not know
fails the test rather than being skipped.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from conftest import PRODUCT_VAULT
from test_triage_across_profiles import _scored, _switch
from test_triage_sweep import _label, _posting, _sweep

BASES = ("job-postings.base", "job-applications.base")

_IN_FOLDER = re.compile(r'^file\.inFolder\("([^"]+)"\)$')
_EQUALS = re.compile(r'^([\w.]+) == "([^"]*)"$')
_HAS_THIS = "file.hasLink(this.file)"
# A Profile's own Triage view is embedded in its triage note, 2-profiles/<slug>/triage.md.
_UNDER_THIS_PROFILE = 'this.file.folder == "2-profiles/" + profile'
_FOUND_BY_THIS_PROFILE = '!profile && found_by.contains(this.file.folder.replace("2-profiles/", ""))'
_WIKILINK = re.compile(r"\[\[([^\]|#]+)")


def _load(vault, base: str) -> dict:
    return yaml.safe_load((vault.root / "1-bases" / base).read_text(encoding="utf-8"))


def _view(base: dict, name: str) -> dict:
    [view] = [view for view in base["views"] if view["name"] == name]
    return view


def _matches(expression: str, path: Path, vault_root: Path, this: Path | None) -> bool:
    relative = path.relative_to(vault_root)
    if match := _IN_FOLDER.match(expression):
        return relative.parts[0] == match.group(1)
    if match := _EQUALS.match(expression):
        key, value = match.groups()
        if key == "file.ext":
            return path.suffix.lstrip(".") == value
        front = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
        return str(front.get(key)) == value
    if expression == _HAS_THIS:
        assert this is not None, "this.file only has a value when the view is embedded"
        target = str(this.relative_to(vault_root).with_suffix(""))
        return target in _WIKILINK.findall(path.read_text(encoding="utf-8"))
    if expression in (_UNDER_THIS_PROFILE, _FOUND_BY_THIS_PROFILE):
        assert this is not None, "this.file only has a value when the view is embedded"
        folder = this.parent.relative_to(vault_root).as_posix()
        front = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
        if expression == _UNDER_THIS_PROFILE:
            return folder == f"2-profiles/{front.get('profile')}"
        slug = folder.replace("2-profiles/", "")
        return not front.get("profile") and slug in (front.get("found_by") or [])
    raise AssertionError(f"Unsupported filter in the Base: {expression}")


def _passes(filters: object, path: Path, vault_root: Path, this: Path | None) -> bool:
    if filters is None:
        return True
    if isinstance(filters, str):
        return _matches(filters, path, vault_root, this)
    assert isinstance(filters, dict) and len(filters) == 1 and set(filters) <= {"and", "or"}, \
        filters
    combine = all if "and" in filters else any
    return combine(_passes(part, path, vault_root, this)
                   for part in filters.get("and", filters.get("or")))


def _rows(vault, base_name: str, view_name: str, this: Path | None = None) -> list[str]:
    """File names (without .md) the view shows, as Obsidian would list them."""
    base = _load(vault, base_name)
    view = _view(base, view_name)
    return sorted(
        path.stem
        for path in vault.root.rglob("*.md")
        if _passes(base.get("filters"), path, vault.root, this)
        and _passes(view.get("filters"), path, vault.root, this)
    )


def test_the_fixture_vault_ships_the_same_bases_as_the_product_vault(vault):
    # Compared as parsed YAML: Obsidian rewrites a Base's formatting (comments,
    # quotes, blank lines) whenever it opens one, without changing what it shows.
    for base in BASES:
        product = yaml.safe_load((PRODUCT_VAULT / "1-bases" / base).read_text(encoding="utf-8"))
        assert _load(vault, base) == product


def test_triage_view_shows_postings_to_triage_with_summary_and_jev_answers(vault):
    waiting = _posting(vault, url="https://jobboard-hebdo.example/jobs/1")
    applied = _posting(vault, url="https://jobboard-hebdo.example/jobs/2")
    _label(vault, applied, "apply", "menuisier")
    _sweep(vault)

    assert _rows(vault, "job-postings.base", "Triage") == [waiting]
    base = _load(vault, "job-postings.base")
    order = _view(base, "Triage")["order"]
    assert {"formula.posting", "label", "formula.summary", "gates", "score_answers", "score", "confidence",
            "priority", "poster_type"} <= set(order)
    assert "text" in base["formulas"]["summary"]
    assert "title" in base["formulas"]["posting"]


def test_the_triage_view_shows_each_posting_once_with_its_profile_and_the_others_scores(vault):
    menuisier = _scored(vault, url="https://jobboard-hebdo.example/jobs/1")
    hybrid = _scored(vault, url="https://jobboard-hebdo.example/jobs/2")
    _switch(vault, hybrid, "hybrid")
    unscored = _posting(vault, url="https://jobboard-hebdo.example/jobs/3")
    _sweep(vault)

    assert _rows(vault, "job-postings.base", "Triage") == sorted([menuisier, hybrid, unscored])
    base = _load(vault, "job-postings.base")
    for view in ("Triage", "Triage cards", "Profile triage"):
        assert {"profile", "formula.fit", "other_profiles"} <= set(_view(base, view)["order"]), view
    assert "score" in _view(base, "Triage")["order"]
    assert {key: base["properties"][key]["displayName"] for key in ("profile", "other_profiles")} \
        == {"profile": "Profile", "other_profiles": "Other Profiles"}


def test_each_profile_has_its_own_triage_view_in_its_triage_note(vault):
    menuisier = _scored(vault, url="https://jobboard-hebdo.example/jobs/1")
    hybrid = _scored(vault, url="https://jobboard-hebdo.example/jobs/2")
    _switch(vault, hybrid, "hybrid")
    unscored = _posting(vault, url="https://jobboard-hebdo.example/jobs/3")  # hybrid + menuisier
    labelled = _scored(vault, url="https://jobboard-hebdo.example/jobs/4")
    _label(vault, labelled, "no")
    _sweep(vault)

    notes = {slug: vault.root / "2-profiles" / slug / "triage.md"
             for slug in ("creative", "hybrid", "menuisier")}
    for slug, note in notes.items():
        assert "![[1-bases/job-postings.base#Profile triage]]" in note.read_text(encoding="utf-8")
    assert _rows(vault, "job-postings.base", "Profile triage", this=notes["menuisier"]) \
        == sorted([menuisier, unscored])
    assert _rows(vault, "job-postings.base", "Profile triage", this=notes["hybrid"]) \
        == sorted([hybrid, unscored])
    assert _rows(vault, "job-postings.base", "Profile triage", this=notes["creative"]) == []


def test_the_sweep_never_rewrites_a_profiles_triage_note(vault):
    note = vault.root / "2-profiles" / "menuisier" / "triage.md"
    note.write_text("# Mine\n\n![[1-bases/job-postings.base#Profile triage]]\n", encoding="utf-8")
    run = _sweep(vault)
    assert note.read_text(encoding="utf-8") == "# Mine\n\n![[1-bases/job-postings.base#Profile triage]]\n"
    assert run.body["data"]["triage_notes_created"] == [
        "2-profiles/creative/triage.md", "2-profiles/hybrid/triage.md"]


def test_the_product_vault_ships_menuisiers_triage_note_as_the_sweep_writes_it(vault):
    _sweep(vault)
    note = "2-profiles/menuisier/triage.md"
    assert (PRODUCT_VAULT / note).read_text(encoding="utf-8") \
        == (vault.root / note).read_text(encoding="utf-8")


def test_the_triage_and_archived_views_show_the_fit_per_requirement(vault):
    base = _load(vault, "job-postings.base")
    fit = {"must_cov", "hard_miss", "nice_cov"}

    for view in ("Triage", "Archived"):
        assert fit <= set(_view(base, view)["order"]), view
    assert {key: base["properties"][key]["displayName"] for key in fit} == {
        "must_cov": "Must-haves met", "hard_miss": "Must-haves missed",
        "nice_cov": "Nice-to-haves met"}


def test_archived_view_shows_archived_postings_with_their_reason(vault):
    waiting = _posting(vault, url="https://jobboard-hebdo.example/jobs/1")
    rejected = _posting(vault, url="https://jobboard-hebdo.example/jobs/2")
    _label(vault, rejected, "no")
    _sweep(vault)

    assert _rows(vault, "job-postings.base", "Archived") == [rejected]
    assert waiting not in _rows(vault, "job-postings.base", "Archived")
    order = _view(_load(vault, "job-postings.base"), "Archived")["order"]
    assert {"archive_reason", "label", "label_source"} <= set(order)


def test_the_posting_note_shows_its_application_through_the_embedded_view(vault):
    applied = _posting(vault, url="https://jobboard-hebdo.example/jobs/1")
    other = _posting(vault, url="https://jobboard-hebdo.example/jobs/2")
    _label(vault, applied, "apply", "menuisier")
    _label(vault, other, "apply", "menuisier")
    _sweep(vault)

    posting_note = vault.root / "5-job-postings" / f"{applied}.md"
    embeds = re.findall(r"!\[\[([^\]#]+)#([^\]]+)\]\]", posting_note.read_text(encoding="utf-8"))
    assert embeds == [("1-bases/job-applications.base", "Posting")]
    assert _rows(vault, "job-applications.base", "Posting", this=posting_note) == [applied]


APPLICATION_VIEWS = {"To approve": "to_approve", "Approved": "approved", "Sent": "sent",
                     "Followed up": "followed_up", "Replied": "replied",
                     "In discussion": "in_discussion", "Closed": "closed"}


def test_the_applications_base_shows_each_status_in_its_own_view(vault):
    pids = {}
    for number, status in enumerate(APPLICATION_VIEWS.values()):
        pid = _posting(vault, url=f"https://jobboard-hebdo.example/jobs/{number}")
        _label(vault, pid, "apply", "menuisier")
        pids[status] = pid
    _sweep(vault)
    for status, pid in pids.items():
        vault.set_frontmatter(f"6-job-applications/{pid}.md", {"status": status})

    for view, status in APPLICATION_VIEWS.items():
        assert _rows(vault, "job-applications.base", view) == [pids[status]], view
    order = _view(_load(vault, "job-applications.base"), "To approve")["order"]
    assert {"posting", "channel", "current_draft"} <= set(order)
    assert "send_pack" in _view(_load(vault, "job-applications.base"), "Approved")["order"]


def test_the_approval_views_show_the_same_employer_warning_and_take_a_rejection_reason(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")
    _sweep(vault)

    application = vault.note(vault.root / "6-job-applications" / f"{pid}.md")
    assert {"rejection_reason", "warning"} <= set(application)  # editable from the Base
    base = _load(vault, "job-applications.base")
    for view in ("To approve", "Approved"):
        assert {"warning", "rejection_reason"} <= set(_view(base, view)["order"]), view


def test_the_approval_views_flag_a_cv_in_the_other_language(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "menuisier")
    _sweep(vault)

    assert "cv_fallback" in vault.note(vault.root / "6-job-applications" / f"{pid}.md")
    base = _load(vault, "job-applications.base")
    assert base["properties"]["cv_fallback"]["displayName"] == "CV fallback"
    for view in ("To approve", "To approve cards", "Approved"):
        assert "cv_fallback" in _view(base, view)["order"], view


def test_every_applications_view_shows_the_profile_the_application_is_under(vault):
    pid = _posting(vault)
    _label(vault, pid, "apply", "hybrid")
    _sweep(vault)

    assert vault.note(vault.root / "6-job-applications" / f"{pid}.md")["profile"] == "hybrid"
    base = _load(vault, "job-applications.base")
    assert base["properties"]["profile"]["displayName"] == "Profile"
    for view in base["views"]:
        assert "profile" in view["order"], view["name"]
    assert _rows(vault, "job-applications.base", "Board") == [pid]
