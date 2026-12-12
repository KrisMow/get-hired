"""Settings the Candidate edits as Markdown notes: the shared 3-settings/sources.md,
3-settings/run.md and 3-settings/jev.md, and each Profile's search and scoring notes in
2-profiles/<slug>/ (ADR 0004; jobpipe.profiles loads and checks every Profile).

What every Profile shares is set once, in 3-settings/: the Jev switch and pinned model
(one bundled Jev call judges a Posting for all its Profiles) and the same-job threshold
merging duplicates uses. A Profile's scoring note that still sets one is refused (E003)."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from jobpipe import layout
from jobpipe.errors import ToolError
from jobpipe.harness import HARNESSES, PRIVACY_CHOICES
from jobpipe.notes import NoteFormatError, read_note
from jobpipe.numbers import is_number

SOURCES_NOTE = f"{layout.SETTINGS}/sources.md"
RUN_NOTE = f"{layout.SETTINGS}/run.md"
JEV_NOTE = layout.JEV_SETTINGS_NOTE
UI_NOTE = f"{layout.SETTINGS}/ui.md"  # the web UI's own settings; optional
GOAL_SENT = 10  # `goal_sent` when the UI note sets none
# Set once for every Profile in JEV_NOTE, never in a Profile's scoring note.
SHARED_SCORING_FIELDS = ("jev", "same_job_min_probability")
_CLOCK_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


@dataclass(frozen=True)
class Sources:
    enabled: frozenset[str]
    inbox_label: str
    lookback_days: int
    # Each source's own mapping under `sources`, e.g. France Travail's `commune`.
    config: dict[str, dict[str, Any]] = field(default_factory=dict)

    def is_enabled(self, source: str) -> bool:
        return source in self.enabled

    def config_of(self, source: str) -> dict[str, Any]:
        return self.config.get(source, {})

    def inbox_since(self, today: date) -> date:
        return today - timedelta(days=self.lookback_days)


@dataclass(frozen=True)
class Search:
    target_roles: list[str]
    keywords: list[str]
    location: str
    radius_km: int
    remote: str | None
    max_years_required: int  # the too-senior Gate, compared in code (jobpipe.years)
    enabled: bool = True  # false pauses the Profile: it sends no query and judges nothing

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class SalaryCriterion:
    """The salary score criterion: full marks at `target_net_monthly` euros net per
    month or more, none at 80 % of it or less, a straight line in between."""
    target_net_monthly: float
    weight: float


@dataclass(frozen=True)
class JevSettings:
    """3-settings/jev.md: what every Profile shares about Jev."""
    enabled: bool
    model: str  # pinned, never an alias that moves (jev-latest)
    # merge_duplicates: a grey-zone pair merges when P(same job) reaches this and stays
    # apart when P(different) does; in between it is escalated.
    same_job_min_probability: float


@dataclass(frozen=True)
class Scoring:
    gate_fail: float  # a Gate fails when P(fail) reaches this
    gate_pass: float  # a Gate passes when P(pass) reaches this; in between it is unsure
    weights: dict[str, float]
    shortlist: float
    archive: float
    esn_penalty: float
    # Jev's Poster type is kept only when its top option, and P(an option fits), reach this.
    poster_type_min_probability: float
    salary: SalaryCriterion | None = None  # None: the criterion is switched off


@dataclass(frozen=True)
class RunSettings:
    dry_run: bool  # a live run with sending off
    schedule_time: str  # "HH:MM", local time, when the schedule starts the run
    # How many source fetches the wrapper runs at once; None: all of them.
    max_parallel_fetches: int | None = None
    agent: str | None = None  # the Harness (jobpipe.harness); None: the only one on PATH
    agent_privacy: str = "enforced"  # "unenforced": run a Harness that cannot deny reads
    # Harness name -> the model it runs: `models:`, else each adapter's default_model.
    models: dict[str, str] = field(default_factory=lambda: _models({}))


def load_run_settings(vault: Path) -> RunSettings:
    front = _frontmatter(vault, RUN_NOTE)
    dry_run = front.get("dry_run")
    schedule = front.get("schedule") or {}
    if not isinstance(dry_run, bool):
        raise _invalid(RUN_NOTE, "needs `dry_run` (true or false)")
    time = schedule.get("time") if isinstance(schedule, dict) else None
    if not isinstance(time, str) or not _CLOCK_TIME.match(time):
        raise _invalid(RUN_NOTE, "needs `schedule.time` as \"HH:MM\" (24-hour, quoted)")
    parallel = front.get("max_parallel_fetches")
    if parallel is not None and (isinstance(parallel, bool) or not isinstance(parallel, int)
                                 or parallel < 1):
        raise _invalid(RUN_NOTE, "has `max_parallel_fetches` set to something other than a "
                                 "whole number of at least 1 (leave it out to run them all "
                                 "at once)")
    agent = front.get("agent")
    if agent is not None and agent not in HARNESSES:
        raise _invalid(RUN_NOTE, f"has `agent` set to {agent!r}; use one of "
                                 f"{', '.join(HARNESSES)}, or leave it out to use the only "
                                 "one on PATH")
    privacy = front.get("agent_privacy", "enforced")
    if privacy not in PRIVACY_CHOICES:
        raise _invalid(RUN_NOTE, "has `agent_privacy` set to something other than "
                                 f"{' or '.join(PRIVACY_CHOICES)} (leave it out to enforce)")
    return RunSettings(dry_run=dry_run, schedule_time=time, max_parallel_fetches=parallel,
                       agent=agent, agent_privacy=privacy, models=_models(front))


def _models(front: dict[str, Any]) -> dict[str, str]:
    """`models:` in the run note, each Harness's default_model where it sets none."""
    models = {name: adapter.default_model for name, adapter in HARNESSES.items()}
    given = front.get("models")
    if given is None:
        return models
    if not isinstance(given, dict):
        raise _invalid(RUN_NOTE, "has `models` set to something other than one line per "
                                 f"agent ({', '.join(HARNESSES)}), each with its model")
    for name, model in given.items():
        if name not in HARNESSES:
            raise _invalid(RUN_NOTE, f"has a model for {name!r} under `models`; use "
                                     f"{', '.join(HARNESSES)}")
        if model is None:
            continue  # left empty: the default
        if not isinstance(model, str) or not model.strip():
            raise _invalid(RUN_NOTE, f"has `models.{name}` set to something other than "
                                     "a model name (leave it out for the default, "
                                     f"{models[name]})")
        models[name] = model.strip()
    return models


@dataclass(frozen=True)
class UiSettings:
    """3-settings/ui.md: what the web UI (jobpipe-ui) shows; the pipeline never reads it."""
    goal_sent: int  # how many good applications the Candidate aims to send


def load_ui_settings(vault: Path) -> UiSettings:
    """The UI settings note, checked; its defaults when the note is missing."""
    if not (vault / UI_NOTE).is_file():
        return UiSettings(goal_sent=GOAL_SENT)
    goal = _frontmatter(vault, UI_NOTE).get("goal_sent", GOAL_SENT)
    if isinstance(goal, bool) or not isinstance(goal, int) or goal < 1:
        raise _invalid(UI_NOTE, "needs `goal_sent` as a whole number of at least 1")
    return UiSettings(goal_sent=goal)


def load_jev_settings(vault: Path) -> JevSettings:
    """The shared Jev settings note, checked (E003 naming the note)."""
    front = _frontmatter(vault, JEV_NOTE)
    jev = front.get("jev")
    if not isinstance(jev, dict) or not isinstance(jev.get("enabled"), bool):
        raise _invalid(JEV_NOTE, "needs `jev.enabled` (true or false)")
    model = jev.get("model")
    if not isinstance(model, str) or not model.strip():
        raise _invalid(JEV_NOTE, "needs `jev.model`, the pinned Jev model id "
                                 "(such as jev-1.14.0)")
    same_job = front.get("same_job_min_probability")
    if not is_number(same_job) or not 0.5 < same_job <= 1:
        raise _invalid(JEV_NOTE, "needs `same_job_min_probability`, a number above 0.5 "
                                 "and at most 1")
    return JevSettings(enabled=jev["enabled"], model=model.strip(),
                       same_job_min_probability=float(same_job))


def load_scoring(vault: Path, profile: str) -> Scoring:
    """The Profile's scoring note, checked; errors name the Profile and the field."""
    note = layout.scoring_note(profile)

    def bad(field: str, problem: str) -> ToolError:
        return _invalid(note, problem, profile=profile, field=field)

    front = _frontmatter(vault, note, profile)
    for shared in SHARED_SCORING_FIELDS:
        if shared in front:
            raise bad(shared, f"sets `{shared}`, which every Profile shares: it belongs in "
                              f"{JEV_NOTE}, not in a Profile's scoring note")
    weights = front.get("weights")
    thresholds = front.get("thresholds")
    if not isinstance(weights, dict) or not weights or not all(
        isinstance(key, str) and is_number(value) and value >= 0
        for key, value in weights.items()
    ) or not sum(weights.values()):
        raise bad("weights", "`weights` must map each score term (such as `must_cov`) to a number")
    if not isinstance(thresholds, dict):
        raise bad("thresholds", "needs a `thresholds` mapping")
    gate_thresholds = front.get("gate_thresholds")
    if not isinstance(gate_thresholds, dict):
        raise bad("gate_thresholds", "needs a `gate_thresholds` mapping with `fail` and `pass`")
    for key in ("fail", "pass"):
        value = gate_thresholds.get(key)
        if not is_number(value) or not 0.5 < value <= 1:
            raise bad(f"gate_thresholds.{key}",
                      f"`gate_thresholds.{key}` must be a number above "
                      "0.5 and at most 1")
    values = {
        "thresholds.shortlist": thresholds.get("shortlist"),
        "thresholds.archive": thresholds.get("archive"),
        "esn_penalty": front.get("esn_penalty", 0),
        "poster_type_min_probability": front.get("poster_type_min_probability"),
    }
    for key, value in values.items():
        if not is_number(value) or not 0 <= value <= 1:
            raise bad(key, f"`{key}` must be a number from 0 to 1")
    return Scoring(
        salary=_salary_criterion(front.get("salary"), bad),
        gate_fail=float(gate_thresholds["fail"]), gate_pass=float(gate_thresholds["pass"]),
        weights={key: float(value) for key, value in weights.items()},
        shortlist=float(values["thresholds.shortlist"]),
        archive=float(values["thresholds.archive"]),
        esn_penalty=float(values["esn_penalty"]),
        poster_type_min_probability=float(values["poster_type_min_probability"]),
    )


def _salary_criterion(
    block: Any, bad: Callable[[str, str], ToolError],
) -> SalaryCriterion | None:
    """The scoring note's optional `salary` block; None when absent or switched off."""
    if block is None:
        return None
    if not isinstance(block, dict) or not isinstance(block.get("enabled"), bool):
        raise bad("salary.enabled", "needs `salary.enabled` (true or false)")
    if not block["enabled"]:
        return None
    target, weight = block.get("target_net_monthly"), block.get("weight")
    if not is_number(target) or target <= 0:
        raise bad("salary.target_net_monthly",
                  "`salary.target_net_monthly` must be an amount in "
                  "euros net per month, e.g. 2200")
    if not is_number(weight) or weight <= 0:
        raise bad("salary.weight",
                  "`salary.weight` must be a number above 0 "
                  "(set `salary.enabled: false` to switch it off)")
    return SalaryCriterion(target_net_monthly=float(target), weight=float(weight))


def load_sources(vault: Path) -> Sources:
    front = _frontmatter(vault, SOURCES_NOTE)
    sources = front.get("sources")
    alerts = front.get("alerts") or {}
    if not isinstance(sources, dict) or not isinstance(alerts, dict):
        raise _invalid(SOURCES_NOTE, "needs a `sources` mapping and an `alerts` mapping")
    enabled = frozenset(
        name for name, config in sources.items()
        if isinstance(config, dict) and config.get("enabled") is True
    )
    label = alerts.get("inbox_label")
    lookback = alerts.get("lookback_days", 14)
    if not isinstance(label, str) or not label:
        raise _invalid(SOURCES_NOTE, "`alerts.inbox_label` must name the Gmail label")
    if not isinstance(lookback, int) or lookback < 1:
        raise _invalid(SOURCES_NOTE, "`alerts.lookback_days` must be a whole number of days")
    config = {name: dict(value) for name, value in sources.items() if isinstance(value, dict)}
    return Sources(enabled=enabled, inbox_label=label, lookback_days=lookback, config=config)


@dataclass(frozen=True)
class Replies:
    """Where replies to sent Applications arrive: a Gmail label and how far back to read."""
    inbox_label: str
    lookback_days: int

    def inbox_since(self, today: date) -> date:
        return today - timedelta(days=self.lookback_days)


def load_replies(vault: Path) -> Replies:
    """`replies` of the sources note; the whole inbox over 30 days when absent."""
    replies = _frontmatter(vault, SOURCES_NOTE).get("replies") or {}
    if not isinstance(replies, dict):
        raise _invalid(SOURCES_NOTE, "`replies` must be a mapping")
    label = replies.get("inbox_label", "INBOX")
    lookback = replies.get("lookback_days", 30)
    if not isinstance(label, str) or not label:
        raise _invalid(SOURCES_NOTE, "`replies.inbox_label` must name the Gmail label")
    if not isinstance(lookback, int) or isinstance(lookback, bool) or lookback < 1:
        raise _invalid(SOURCES_NOTE, "`replies.lookback_days` must be a whole number of days")
    return Replies(inbox_label=label, lookback_days=lookback)


@dataclass(frozen=True)
class FranceTravailQuery:
    """One France Travail query of a Profile's search note."""
    commune: str  # INSEE code of the search town
    domaines: list[str]  # France Travail professional domain codes, e.g. M18


@dataclass(frozen=True)
class HelloworkQuery:
    """One HelloWork query: a landing page per job name around a town."""
    metiers: list[str]  # HelloWork job-name slugs, e.g. menuisier, ebeniste
    ville: str  # HelloWork town slug, e.g. toulouse-31000


@dataclass(frozen=True)
class MeteojobQuery:
    """One Meteojob query: its keyword search around a place."""
    what: str
    where: str


@dataclass(frozen=True)
class FreeWorkQuery:
    """One Free-Work query: its keyword search around Toulouse or in full remote."""
    keywords: str
    where: str  # toulouse (within the Profile's radius_km) or remote
    contracts: list[str] = field(default_factory=list)  # Free-Work's values; none: all


@dataclass(frozen=True)
class WttjQuery:
    """One Welcome to the Jungle query: a landing page per job name around a town."""
    metiers: list[str]  # WTTJ's own job-name slugs, e.g. customer-success-manager
    ville: str  # town slug with its postcode, e.g. toulouse-31000


@dataclass(frozen=True)
class ApecQuery:
    """One APEC query: its keyword search in a département."""
    what: str
    departement: str  # the département's code, e.g. 31


@dataclass(frozen=True)
class Queries:
    """A Profile's queries per Source (`queries:` in its search note)."""
    france_travail: list[FranceTravailQuery] = field(default_factory=list)
    hellowork: list[HelloworkQuery] = field(default_factory=list)
    meteojob: list[MeteojobQuery] = field(default_factory=list)
    free_work: list[FreeWorkQuery] = field(default_factory=list)
    wttj: list[WttjQuery] = field(default_factory=list)
    apec: list[ApecQuery] = field(default_factory=list)


@dataclass(frozen=True)
class BoardLimits:
    """How much one job-board Source reads in a run (`sources.<board>` of the sources
    note)."""
    max_offers: int  # new job pages read per run, over every query
    max_pages: int  # listing pages read per query


# The Sources a Profile can list queries for. Alert inboxes take no query.
QUERY_SOURCES = ("france_travail", "hellowork", "meteojob", "free_work", "wttj", "apec")
FREE_WORK_WHERE = ("toulouse", "remote")
FREE_WORK_CONTRACTS = ("permanent", "fixed-term", "contractor", "internship",
                       "apprenticeship")
BOARD_LIMITS = BoardLimits(max_offers=100, max_pages=3)  # when the sources note sets none
_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_VILLE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*-(\d{5}|2[ab]\d{3})$")
_COMMUNE = re.compile(r"^(\d{5}|2[AB]\d{3})$")
_DOMAINE = re.compile(r"^[A-N]\d{0,4}$")
_DEPARTEMENT = re.compile(r"^(\d{2}|2[AB]|97\d)$")


def france_travail_max_offers(sources: Sources) -> int:
    """`sources.france_travail.max_offers` of the sources note (300 when absent): the
    most offers one run reads over every query."""
    max_offers = sources.config_of("france_travail").get("max_offers", 300)
    if not isinstance(max_offers, int) or isinstance(max_offers, bool) or max_offers < 1:
        raise _invalid(SOURCES_NOTE, "`sources.france_travail.max_offers` must be a whole "
                                     "number above 0")
    return max_offers


def france_travail_card_keep_line(sources: Sources) -> float:
    """`sources.france_travail.card_keep_line` of the sources note (0.3 when absent):
    the P(yes) from which Jev's answer keeps a search card for a Profile."""
    line = sources.config_of("france_travail").get("card_keep_line", 0.3)
    if not is_number(line) or not 0 <= line <= 1:
        raise _invalid(SOURCES_NOTE, "`sources.france_travail.card_keep_line` must be a "
                                     "number from 0 to 1")
    return float(line)


def board_limits(sources: Sources, source: str) -> BoardLimits:
    """`max_offers` and `max_pages` of `sources.<source>` in the sources note, each a
    whole number above 0 (BOARD_LIMITS when absent)."""
    config = sources.config_of(source)
    limits = {}
    for name in ("max_offers", "max_pages"):
        value = config.get(name, getattr(BOARD_LIMITS, name))
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise _invalid(SOURCES_NOTE, f"`sources.{source}.{name}` must be a whole "
                                         "number above 0")
        limits[name] = value
    return BoardLimits(**limits)


def load_queries(vault: Path, profile: str) -> Queries:
    """`queries` of the Profile's search note, checked; none when absent."""
    note = layout.search_note(profile)

    def bad(field: str, problem: str) -> ToolError:
        return _invalid(note, problem, profile=profile, field=field)

    queries = _frontmatter(vault, note, profile).get("queries") or {}
    if not isinstance(queries, dict):
        raise bad("queries", "`queries` must map each Source (such as france_travail) to "
                             "its list of queries")
    for source in queries:
        if source not in QUERY_SOURCES:
            raise bad(f"queries.{source}",
                      f"lists queries under `queries.{source}`, but `{source}` is not a "
                      f"Source the pipeline can query (known: {', '.join(QUERY_SOURCES)})")
    def listed(source: str, fields: str) -> list[dict[str, Any]]:
        items = queries.get(source) or []
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise bad(f"queries.{source}", f"`queries.{source}` must be a list of queries, "
                                           f"each with {fields}")
        return items

    return Queries(
        france_travail=[
            _france_travail_query(item, f"queries.france_travail[{index}]", bad)
            for index, item in enumerate(listed(
                "france_travail", "`domaines` and `commune`"))
        ],
        hellowork=[
            _hellowork_query(item, f"queries.hellowork[{index}]", bad)
            for index, item in enumerate(listed("hellowork", "`metiers` and `ville`"))
        ],
        meteojob=[
            _meteojob_query(item, f"queries.meteojob[{index}]", bad)
            for index, item in enumerate(listed("meteojob", "`what` and `where`"))
        ],
        free_work=[
            _free_work_query(item, f"queries.free_work[{index}]", bad)
            for index, item in enumerate(listed("free_work", "`keywords` and `where`"))
        ],
        wttj=[
            _wttj_query(item, f"queries.wttj[{index}]", bad)
            for index, item in enumerate(listed("wttj", "`metiers` and `ville`"))
        ],
        apec=[
            _apec_query(item, f"queries.apec[{index}]", bad)
            for index, item in enumerate(listed("apec", "`what` and `departement`"))
        ],
    )


def _wttj_query(
    item: dict[str, Any], at: str, bad: Callable[[str, str], ToolError],
) -> WttjQuery:
    metiers = item.get("metiers")
    ville = item.get("ville")
    if not _strings(metiers) or not metiers or not all(_SLUG.match(m) for m in metiers):
        raise bad(f"{at}.metiers", f"`{at}.metiers` must list WTTJ job names as they appear "
                                   "in its page addresses, e.g. [customer-success-manager]")
    if not isinstance(ville, str) or not _VILLE.match(ville):
        raise bad(f"{at}.ville", f"needs `{at}.ville`, the town with its postcode as in "
                                 "WTTJ's page addresses, e.g. toulouse-31000")
    return WttjQuery(metiers=list(metiers), ville=ville)


def _apec_query(
    item: dict[str, Any], at: str, bad: Callable[[str, str], ToolError],
) -> ApecQuery:
    what = item.get("what")
    departement = str(item.get("departement") or "")
    if not isinstance(what, str) or not what.strip():
        raise bad(f"{at}.what", f"needs `{at}.what`, such as \"chef de projet\"")
    if not _DEPARTEMENT.match(departement):
        raise bad(f"{at}.departement", f"needs `{at}.departement`, the département's code, "
                                       "such as 31 (a town's code finds nothing on APEC)")
    return ApecQuery(what=what.strip(), departement=departement)


def _hellowork_query(
    item: dict[str, Any], at: str, bad: Callable[[str, str], ToolError],
) -> HelloworkQuery:
    metiers = item.get("metiers")
    ville = item.get("ville")
    if not _strings(metiers) or not metiers or not all(_SLUG.match(m) for m in metiers):
        raise bad(f"{at}.metiers", f"`{at}.metiers` must list HelloWork job names as they "
                                   "appear in its page addresses, e.g. [menuisier, ebeniste]")
    if not isinstance(ville, str) or not _VILLE.match(ville):
        raise bad(f"{at}.ville", f"needs `{at}.ville`, the HelloWork town with its postcode "
                                 "as in its page addresses, e.g. toulouse-31000")
    return HelloworkQuery(metiers=list(metiers), ville=ville)


def _meteojob_query(
    item: dict[str, Any], at: str, bad: Callable[[str, str], ToolError],
) -> MeteojobQuery:
    found = {}
    for name, example in (("what", "menuisier agenceur"), ("where", "Toulouse")):
        value = item.get(name)
        if not isinstance(value, str) or not value.strip():
            raise bad(f"{at}.{name}", f"needs `{at}.{name}`, such as \"{example}\"")
        found[name] = value.strip()
    return MeteojobQuery(**found)


def _free_work_query(
    item: dict[str, Any], at: str, bad: Callable[[str, str], ToolError],
) -> FreeWorkQuery:
    keywords = item.get("keywords")
    where = item.get("where")
    contracts = item.get("contracts") or []
    if not isinstance(keywords, str) or not keywords.strip():
        raise bad(f"{at}.keywords", f"needs `{at}.keywords`, such as \"n8n\"")
    if where not in FREE_WORK_WHERE:
        raise bad(f"{at}.where", f"`{at}.where` must be toulouse (within the Profile's "
                                 "radius_km) or remote (full remote)")
    if not _strings(contracts) or not all(c in FREE_WORK_CONTRACTS for c in contracts):
        raise bad(f"{at}.contracts", f"`{at}.contracts` must list Free-Work contract "
                                     f"values: {', '.join(FREE_WORK_CONTRACTS)}")
    return FreeWorkQuery(keywords=keywords.strip(), where=where, contracts=list(contracts))


def _france_travail_query(
    item: dict[str, Any], at: str, bad: Callable[[str, str], ToolError],
) -> FranceTravailQuery:
    commune = str(item.get("commune") or "")
    domaines = item.get("domaines")
    if not _COMMUNE.match(commune):
        raise bad(f"{at}.commune", f"needs `{at}.commune`, the INSEE code of the search "
                                   "town (31555 for Toulouse)")
    if not _strings(domaines) or not domaines or not all(_DOMAINE.match(d) for d in domaines):
        raise bad(f"{at}.domaines", f"`{at}.domaines` must list France Travail domain "
                                    "codes, e.g. [M18]")
    # A query's own `published_within_days` is ignored: the window follows the last run.
    return FranceTravailQuery(commune=commune, domaines=list(domaines))


def load_search(vault: Path, profile: str) -> Search:
    """The Profile's search note, checked; errors name the Profile and the field."""
    note = layout.search_note(profile)

    def bad(field: str, problem: str) -> ToolError:
        return _invalid(note, problem, profile=profile, field=field)

    front = _frontmatter(vault, note, profile)
    roles = front.get("target_roles")
    keywords = front.get("keywords") or []
    location = front.get("location")
    radius = front.get("radius_km")
    if not _strings(roles) or not roles:
        raise bad("target_roles", "`target_roles` must be a non-empty list of roles")
    if not _strings(keywords):
        raise bad("keywords", "`keywords` must be a list of words")
    if not isinstance(location, str):
        raise bad("location", "`location` (text) is required")
    if not isinstance(radius, int) or isinstance(radius, bool):
        raise bad("radius_km", "`radius_km` (a whole number of km) is required")
    years = front.get("max_years_required")
    if not isinstance(years, int) or isinstance(years, bool) or years < 0:
        raise bad("max_years_required",
                  "`max_years_required` must be a whole number of years "
                  "(the too-senior Gate)")
    enabled = front.get("enabled")
    if not isinstance(enabled, bool):
        raise bad("enabled", "needs `enabled` (true, or false to pause the Profile)")
    return Search(
        target_roles=list(roles), keywords=list(keywords), location=location,
        radius_km=radius, remote=front.get("remote"), max_years_required=years,
        enabled=enabled,
    )


def _frontmatter(vault: Path, note: str, profile: str | None = None) -> dict[str, Any]:
    path = vault / note
    field = Path(note).name if profile else None
    if not path.is_file():
        raise _invalid(note, "is missing", profile=profile, field=field)
    try:
        front, _ = read_note(path)
    except NoteFormatError as error:
        raise _invalid(note, str(error), profile=profile, field=field) from error
    return front


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _invalid(note: str, problem: str, *, profile: str | None = None,
             field: str | None = None) -> ToolError:
    """E003. For a Profile's note, the detail and `data` name the Profile and the field."""
    owner = f"Profile {profile}: settings note" if profile else "Settings note"
    return ToolError(
        "E003", f"{owner} {note} {problem}.", param=note,
        hint=f"Ask the Candidate to fix {note}; do not edit it yourself.",
        data={"profile": profile, "field": field} if profile else None,
    )
