"""Test harness: run pipeline tools as real subprocesses against a temporary
copy of the fixture vault, with recorded responses in place of external services.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from jobpipe.adapters.web import recording_name

PIPELINE_DIR = Path(__file__).resolve().parents[1]
PRODUCT_VAULT = PIPELINE_DIR.parent.parent  # <vault>/9-system/pipeline
# The vault's agent skills. Copied into each test vault instead of kept in the
# fixture, so files that must exist once (banned-phrases.yaml) have no second copy.
SKILLS_DIR = PRODUCT_VAULT / ".agents" / "skills"
RECORDINGS_DIR = Path(__file__).resolve().parent / "recordings"


def _find_fixture_vault() -> Path:
    override = os.environ.get("JOBPIPE_FIXTURE_VAULT")
    if override:
        return Path(override)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "tests" / "fixtures" / "sample-vault"
        if candidate.is_dir():
            return candidate
    raise RuntimeError(
        "Fixture vault not found; set JOBPIPE_FIXTURE_VAULT to its folder."
    )


@dataclass
class ToolRun:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def body(self) -> dict:
        return json.loads(self.stdout)


EMAILS_DIR = RECORDINGS_DIR / "emails"
PAGES_DIR = RECORDINGS_DIR / "pages"

# The clock every tool run sees unless a test passes its own JOBPIPE_NOW.
NOW = "2026-11-29T07:00:00+00:00"

# Fictional identity note. Tests write it at runtime because agent deny rules
# cover every 2-profiles/identity.md, the fixture's included.
IDENTITY = {
    "first_name": "Camille",
    "last_name": "Durand",
    "email": "camille.durand@example.org",
    "phone": "+33 6 12 34 56 78",
}


def recorded_email(name: str) -> dict:
    """A saved alert email: headers from <name>.json, HTML body from <name>.html."""
    email = json.loads((EMAILS_DIR / f"{name}.json").read_text(encoding="utf-8"))
    email["html"] = (EMAILS_DIR / f"{name}.html").read_text(encoding="utf-8")
    return email


@dataclass
class Vault:
    root: Path
    scratch: Path

    def write_identity(self, values: dict[str, str] | None = None) -> None:
        values = IDENTITY if values is None else values
        lines = ["---", *(f'{key}: "{value}"' for key, value in values.items()), "---", ""]
        path = self.root / "2-profiles" / "identity.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")

    def write_cv_facts(self, profile: str, language: str, facts: list[str]) -> None:
        """A Profile's CV text in `language` (fictional, one bullet per fact), and its
        CV facts, written by anonymise_cv as at setup. Tests write it at runtime because
        agent deny rules cover every Profile's cv/source/ folder, the fixture's included.
        The identity note is written first when missing (anonymise_cv needs it)."""
        if not (self.root / "2-profiles" / "identity.md").is_file():
            self.write_identity()
        source = self.root / "2-profiles" / profile / "cv" / "source" / f"cv--{language}.md"
        source.parent.mkdir(parents=True, exist_ok=True)
        bullets = "\n".join(f"- {fact}" for fact in facts)
        source.write_text(f"# Experience\n\n{bullets}\n", encoding="utf-8", newline="\n")
        run = self.run("jobpipe.tools.anonymise_cv", "--profile", profile,
                       "--language", language)
        assert run.exit_code == 0, run.stdout + run.stderr

    def inbox(self, *names: str, status: int = 200) -> dict[str, str]:
        """Record a Gmail inbox holding the named saved emails; returns the env to use it."""
        recordings = self.scratch / f"recordings-{len(list(self.scratch.iterdir()))}"
        (recordings / "gmail").mkdir(parents=True)
        body = [recorded_email(name) for name in names]
        (recordings / "gmail" / "inbox.json").write_text(
            json.dumps({"status": status, "body": body}, ensure_ascii=False),
            encoding="utf-8",
        )
        return {"JOBPIPE_RECORDINGS_DIR": str(recordings)}

    def web(self, pages: dict[str, str | tuple[str, int]]) -> dict[str, str]:
        """Record job pages: {url: saved page name, or (name, HTTP status)}; returns the
        env to use them. A URL left out has no recording, so requesting it crashes."""
        recordings = self.scratch / f"recordings-{len(list(self.scratch.iterdir()))}"
        (recordings / "web").mkdir(parents=True)
        for url, page in pages.items():
            name, status = (page, 200) if isinstance(page, str) else page
            html = (PAGES_DIR / f"{name}.html").read_text(encoding="utf-8")
            (recordings / "web" / f"{recording_name(url)}.json").write_text(
                json.dumps({"status": status, "body": html}, ensure_ascii=False),
                encoding="utf-8",
            )
        return {"JOBPIPE_RECORDINGS_DIR": str(recordings), "JOBPIPE_HOST_DELAY": "0"}

    def set_frontmatter(self, note: str, update: dict) -> None:
        """Change a settings note's frontmatter, as the Candidate would in Obsidian."""
        path = self.root / note
        _, front, body = path.read_text(encoding="utf-8").split("---", 2)
        data = yaml.safe_load(front)
        _deep_update(data, update)
        path.write_text(
            "---\n" + yaml.safe_dump(data, allow_unicode=True, sort_keys=False) + "---" + body,
            encoding="utf-8", newline="\n",
        )

    def write_note(self, note: str, front: dict, body: str = "") -> Path:
        """Write a note (a Posting, an Application…) at a vault-relative path."""
        path = self.root / note
        path.parent.mkdir(parents=True, exist_ok=True)
        dumped = yaml.safe_dump(front, allow_unicode=True, sort_keys=False)
        path.write_text(f"---\n{dumped}---\n{body}", encoding="utf-8", newline="\n")
        return path

    def postings(self) -> dict[str, dict]:
        """Every Posting note's frontmatter, keyed by file name without .md."""
        return {path.stem: self.note(path) for path in sorted((self.root / "5-job-postings").glob("*.md"))}

    @staticmethod
    def note(path: Path) -> dict:
        text = path.read_text(encoding="utf-8")
        assert text.startswith("---\n"), f"{path.name} has no frontmatter"
        return yaml.safe_load(text.split("---", 2)[1])

    def write_env(self, values: dict[str, str]) -> None:
        lines = [f"{key}={value}" for key, value in values.items()]
        (self.root / ".env").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
        )

    def trace_text(self) -> str:
        return "".join(
            path.read_text(encoding="utf-8")
            for path in sorted((self.root / "9-system/logs").glob("trace-*.jsonl"))
        )

    def trace_lines(self) -> list[dict]:
        return [json.loads(line) for line in self.trace_text().splitlines() if line]

    def run(
        self,
        module: str,
        *args: str,
        env: dict[str, str] | None = None,
        vault_path_override: bool = True,
        pythonpath: Path | None = None,
    ) -> ToolRun:
        completed = subprocess.run(
            [sys.executable, "-m", module, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=self._child_env(env, vault_path_override, pythonpath),
            cwd=self.root,
            timeout=60,
        )
        return ToolRun(completed.returncode, completed.stdout, completed.stderr)

    def start(self, module: str, *args: str, env: dict[str, str] | None = None) -> subprocess.Popen[str]:
        """Start a tool without waiting for it (for runs a test stops midway)."""
        return subprocess.Popen(
            [sys.executable, "-m", module, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=self._child_env(env, True, None),
            cwd=self.root,
        )

    def _child_env(
        self, env: dict[str, str] | None, vault_path_override: bool, pythonpath: Path | None
    ) -> dict[str, str]:
        child_env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("JOBPIPE_", "VAULT_PATH"))
        }
        child_env["JOBPIPE_RECORDINGS_DIR"] = str(RECORDINGS_DIR)
        child_env["PYTHONIOENCODING"] = "utf-8"
        child_env["JOBPIPE_NOW"] = NOW
        if vault_path_override:
            child_env["VAULT_PATH"] = str(self.root)
        if pythonpath is not None:
            child_env["PYTHONPATH"] = str(pythonpath)
        child_env.update(env or {})
        return child_env


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    root = tmp_path / "vault"
    shutil.copytree(_find_fixture_vault(), root)
    shutil.copytree(SKILLS_DIR, root / ".agents" / "skills")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return Vault(root, scratch)


# The port the UI test client says it was served on (its Host header).
UI_PORT = 8080


@pytest.fixture
def ui(vault: Vault, monkeypatch: pytest.MonkeyPatch):
    """The web UI over the test vault, as the browser at http://localhost:8080 sees it,
    at conftest's NOW."""
    from fastapi.testclient import TestClient

    from jobpipe.ui.app import create_app

    monkeypatch.setenv("JOBPIPE_NOW", NOW)
    with TestClient(create_app(vault.root, UI_PORT),
                    base_url=f"http://localhost:{UI_PORT}") as client:
        yield client


def _deep_update(target: dict, update: dict) -> None:
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_update(target[key], value)
        else:
            target[key] = value
