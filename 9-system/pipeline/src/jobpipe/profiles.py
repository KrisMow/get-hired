"""Profiles (ADR 0004): the job-search directions of the one Candidate, each a folder
2-profiles/<slug>/ with its own search and scoring notes, and optionally its own Jev
questions (jobpipe.profile_questions).

Every Profile is loaded and checked, paused ones included, so a broken Profile stops
the tool (E003, its `data` naming the Profile and the field) before anything is
fetched or scored. `enabled: false` in a search note pauses its Profile.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from jobpipe import layout
from jobpipe.errors import ToolError
from jobpipe.profile_questions import ProfileQuestion, load_questions
from jobpipe.settings import Queries, Scoring, Search, load_queries, load_scoring, load_search

@dataclass(frozen=True)
class Profile:
    slug: str
    search: Search
    scoring: Scoring
    queries: Queries
    questions: tuple[ProfileQuestion, ...] = ()  # its own Jev questions (jev-questions.md)

    @property
    def enabled(self) -> bool:
        """False when its search note pauses it."""
        return self.search.enabled


def load_profiles(vault: Path) -> list[Profile]:
    """Every Profile in the vault, checked, in slug order."""
    slugs = layout.profile_folders(vault)
    if not slugs:
        raise ToolError(
            "E003", f"There is no Profile in {layout.PROFILES}/.", param=layout.PROFILES,
            hint=f"Ask the Candidate to set up a Profile folder in {layout.PROFILES}/ "
                 f"(see {layout.PROFILE_TEMPLATE}); do not create it yourself.",
        )
    return [load_profile(vault, slug) for slug in slugs]


def enabled_profiles(vault: Path) -> list[Profile]:
    """The Profiles not paused, after checking every Profile."""
    return [profile for profile in load_profiles(vault) if profile.enabled]


def load_profile(vault: Path, slug: str) -> Profile:
    """One Profile folder, checked by the same rules as every Profile (E003)."""
    if not layout.is_profile_slug(slug):
        folder = f"{layout.PROFILES}/{slug}"
        raise ToolError(
            "E003", f"Profile {slug}: the folder {folder} is not named by a Profile slug.",
            param=folder, data={"profile": slug, "field": "slug"},
            hint="Ask the Candidate to rename the folder: lowercase, one word or "
                 "hyphenated (such as `menuisier` or `ia-btp`); do not rename it yourself.",
        )
    return Profile(slug=slug, search=load_search(vault, slug),
                   scoring=load_scoring(vault, slug), queries=load_queries(vault, slug),
                   questions=tuple(load_questions(vault, slug)))
