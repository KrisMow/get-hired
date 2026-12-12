"""Run a jobpipe module with one more supported Harness: `unguarded`, whose program is
`unguarded-agent` and which cannot enforce the privacy rules. It reads Claude Code's
stream, so the fake agent can play it.

Usage: python -m with_unguarded_harness <module> [arguments]
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

from jobpipe import harness
from jobpipe.harness.claude import ClaudeCode


class Unguarded(ClaudeCode):
    name = "unguarded"
    program = "unguarded-agent"
    title = "Unguarded Agent"
    enforces_privacy = False

    def command(self, kind: str) -> list[str]:
        return [self.program, "--headless"]

    def privacy_rules(self) -> dict[Path, str]:
        return {}


harness.HARNESSES["unguarded"] = Unguarded()

if __name__ == "__main__":
    module = sys.argv[1]
    sys.argv = [module, *sys.argv[2:]]
    runpy.run_module(module, run_name="__main__", alter_sys=True)
