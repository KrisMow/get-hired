"""Agents are denied the secrets, the identity note and the Send pack area, and
Application notes stay out of git."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from jobpipe import layout
from jobpipe.harness import AGENT_COMMANDS, HARNESSES
from jobpipe.vault import vault_root

PROTECTED = [".env", "2-profiles/identity.md", "4-outbox/p-8841/message.md",
             "2-profiles/menuisier/cv/source/cv--fr.md",
             "2-profiles/ia-btp/cv/cv--fr--v1--2026-11-20.pdf"]


def _denied_reads(settings: Path) -> list[str]:
    rules = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["deny"]
    return [rule[len("Read("):-1] for rule in rules if rule.startswith("Read(")]


def _matches(pattern: str, relative: str) -> bool:
    # Claude Code rules use gitignore-style globs; "**/x" matches x at any depth.
    from fnmatch import fnmatch
    candidates = [relative, "/" + relative]
    pattern_variants = [pattern]
    if pattern.startswith("**/"):
        pattern_variants.append(pattern[3:])
    return any(fnmatch(c, p) for c in candidates for p in pattern_variants)


@pytest.mark.parametrize("protected", PROTECTED)
def test_agent_settings_deny_reading_protected_paths(protected):
    denied = _denied_reads(vault_root() / ".claude" / "settings.json")
    assert any(_matches(pattern, protected) for pattern in denied), protected


@pytest.mark.parametrize(
    "path", ["6-job-applications/p-8841.md", "5-job-postings/p-8841.md", ".env",
             "2-profiles/identity.md", "4-outbox/p-8841/message.md", "9-system/logs/trace.jsonl",
             "2-profiles/menuisier/cv/cv--fr--v1--2026-11-20.pdf", "2-profiles/ia-btp/cv/cv_facts--fr.md",
             "2-profiles/menuisier/source.md", "2-profiles/menuisier/notes.md"],
)
def test_vault_gitignore_covers_personal_and_runtime_data(path, tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(vault_root() / ".gitignore", repo / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=repo)
    assert result.returncode == 0, f"{path} is not gitignored"


@pytest.mark.parametrize("path", ["2-profiles/menuisier/scoring.md",
                                  "2-profiles/ia-btp/jev-questions.md", "3-settings/run.md"])
def test_scoring_settings_stay_in_git_so_every_copy_of_the_vault_gets_them(path, tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    repo = tmp_path / "repo"
    repo.mkdir()
    shutil.copy(vault_root() / ".gitignore", repo / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=repo)
    assert result.returncode == 1, f"{path} is gitignored"


def _settings_files() -> list[Path]:
    """The vault's agent settings, and the repo's when the vault is still in the repo."""
    files = [vault_root() / ".claude" / "settings.json"]
    for parent in vault_root().parents:
        if (parent / ".git").exists() and (parent / ".claude" / "settings.json").is_file():
            files.append(parent / ".claude" / "settings.json")
            break
    return files


@pytest.mark.parametrize("settings", _settings_files(), ids=["vault", "repo"][:len(_settings_files())])
def test_agent_deny_rules_are_exactly_the_private_paths_the_tools_refuse(settings):
    """One list, layout.PRIVATE, holds what no agent reads or edits; the tools that take
    a path (write_profile --source) refuse the same paths, so the two cannot drift."""
    rules = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["deny"]
    assert rules == [f"{verb}(**/{pattern})"
                     for pattern in layout.PRIVATE for verb in ("Read", "Edit")]
    # The Claude Code adapter writes its rule file from the same list.
    [written] = HARNESSES["claude"].privacy_rules().values()
    assert rules == json.loads(written)["permissions"]["deny"]


def test_codexs_rule_files_are_the_ones_its_adapter_writes_from_the_private_paths():
    """Codex denies by path in a permissions profile (.codex/config.toml), and runs the
    agent commands outside its sandbox through .codex/rules/jobpipe.rules."""
    adapter = HARNESSES["codex"]
    files = adapter.privacy_rules()
    for path, text in files.items():
        assert (vault_root() / path).read_text(encoding="utf-8") == text, path
    config = tomllib.loads(files[Path(".codex/config.toml")])
    profile = config["permissions"][config["default_permissions"]]
    denied = [pattern for pattern, access in profile["filesystem"][":workspace_roots"].items()
              if access == "deny"]
    assert denied == [f"**/{pattern}" for pattern in layout.PRIVATE]
    # The run's agents get the same denials, on the command line, whatever the vault
    # or the Candidate's own Codex config says.
    command = adapter.command("drafts")
    profile_arg = next(arg for arg in command if arg.startswith("permissions."))
    run_profile = tomllib.loads(profile_arg)["permissions"]["jobpipe-agent"]
    paths = run_profile["filesystem"][":workspace_roots"]
    assert [pattern for pattern, access in paths.items() if access == "deny"] == denied
    assert [pattern for pattern, access in paths.items() if access == "write"] == \
           ["9-system/data/agent"]
    assert run_profile["extends"] == ":read-only"


def test_gemini_clis_rule_files_are_the_ones_its_adapter_writes_from_the_private_paths():
    """Gemini CLI denies by path twice: .geminiignore (read_file refuses what it covers,
    on the resolved path too) and, in a run, each agent's policy file."""
    adapter = HARNESSES["gemini"]
    files = adapter.privacy_rules()
    for path, text in files.items():
        assert (vault_root() / path).read_text(encoding="utf-8") == text, path
    ignored = [line for line in files[Path(".geminiignore")].splitlines()
               if line and not line.startswith("#")]
    assert ignored == [f"**/{pattern}" for pattern in layout.PRIVATE]
    settings = json.loads(files[Path(".gemini/settings.json")])
    assert settings["context"]["fileFiltering"]["respectGeminiIgnore"] is True
    for kind in ("alerts", "drafts"):
        command = adapter.command(kind)
        policy = Path(command[command.index("--policy") + 1])
        rules = tomllib.loads(files[policy])["rule"]
        denied = [rule for rule in rules if rule["decision"] == "deny" and rule["priority"] == 999]
        assert len(denied) == len(layout.PRIVATE) + 1  # and the `.`/`..` segments
        assert all("read_file" in rule["toolName"] for rule in denied)
        [run] = [rule for rule in rules if rule.get("commandPrefix")]
        prefixes = run["commandPrefix"]
        assert ([prefixes] if isinstance(prefixes, str) else prefixes) == \
            [f"jobpipe-{name}" for name in AGENT_COMMANDS[kind]]
        assert max(rule["priority"] for rule in rules if rule["decision"] == "allow") < 999
        assert min(rule["priority"] for rule in rules) == 800
        assert [rule["toolName"] for rule in rules if rule["priority"] == 800] == ["*"]
        # Gemini CLI drops a rule whose pattern has a quantified group (its ReDoS guard,
        # NESTED_QUANTIFIER in 0.73), with only a warning at startup.
        nested = re.compile(r"\([^)]*[*+?{][^\n\r\u2028\u2029]*\)[*+?{]")
        assert not [rule["argsPattern"] for rule in rules
                    if nested.search(rule.get("argsPattern", ""))]


_PRIVATE_CASES = [
    (".env", True), ("9-system/.env", True), ("/home/someone/.env", True),
    ("2-profile/identity.md", True), ("2-profiles/identity.md", True),
    ("2-profiles/menuisier/cv/source/cv--fr.md", True),
    ("2-profiles/menuisier/cv/cv--fr--v1--2026-11-20.pdf", True),
    ("4-outbox/p-8841/message.md", True), ("/copy/of/vault/4-outbox/x.md", True),
    ("2-profiles/menuisier/cv/cv_facts--fr.md", False),
    ("2-profiles/menuisier/search.md", False), ("notes/research.md", False),
    ("2-profiles/menuisier/cv/sub/cv.pdf", False),
]


@pytest.mark.parametrize(("path", "private"), _PRIVATE_CASES)
def test_private_paths_match_as_the_deny_rules_do(path, private):
    assert layout.is_private(path) is private


@pytest.mark.parametrize(("path", "private"), [
    *_PRIVATE_CASES, ("2-Profiles/Identity.md", True), ("C:\\vault\\4-outbox\\x.md", True),
    ("2-profiles/./identity.md", True), ("5-job-postings/../2-profiles/identity.md", True),
    (".env.example", False), ("9-system/data/agent/draft-p-1-1.json", False),
])
def test_gemini_clis_run_policy_refuses_a_path_as_layout_does(path, private):
    """Its patterns run on the policy engine's JSON of the arguments (RE2; these use
    nothing Python's re reads differently)."""
    rules = tomllib.loads(HARNESSES["gemini"].privacy_rules()[Path(".gemini/run-policies/drafts.toml")])
    patterns = [rule["argsPattern"] for rule in rules["rule"] if rule["priority"] == 999]
    args = "{\x00" + json.dumps({"file_path": path}, separators=(",", ":"))[1:-1] + "\x00}"
    assert any(re.search(pattern, args) for pattern in patterns) is private
