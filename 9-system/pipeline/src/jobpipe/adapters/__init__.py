"""Thin adapters for external services.

When JOBPIPE_RECORDINGS_DIR is set, every call is answered from a recorded
response at <recordings dir>/<service>/<request>.json instead of the network, so tests never
touch a real service. A recording is {"status": <int>, "body": <any>}. A request a
service lists in `kept` (one that sends something, such as an email) is also
appended, with its parameters, to <recordings dir>/<service>/<request>.calls.jsonl,
so a test can see what would have gone out.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Response:
    status: int
    body: Any


def send_json(request: urllib.request.Request, timeout: float, service: str) -> Response:
    """Send one HTTP request to a JSON API and answer like a recording: the status and
    the JSON body (None when empty); an HTTP error's status with {"error"}; 503 with
    {"error"} when the service cannot be reached or answers something other than JSON."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            content = answer.read().decode("utf-8")
            return Response(answer.status, json.loads(content) if content.strip() else None)
    except urllib.error.HTTPError as refused:
        return Response(refused.code, {"error": f"HTTP {refused.code} {refused.reason}"})
    except (OSError, ValueError) as down:
        return Response(503, {"error": f"{service} unreachable: {down}"})


class ExternalService:
    name: str = ""
    kept: frozenset[str] = frozenset()  # requests a recording keeps a copy of

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key

    def call(self, request: str, **params: Any) -> Response:
        recordings_dir = os.environ.get("JOBPIPE_RECORDINGS_DIR")
        if recordings_dir:
            path = Path(recordings_dir) / self.name / f"{request}.json"
            recorded = json.loads(path.read_text(encoding="utf-8"))
            if request in self.kept:
                with path.with_name(f"{request}.calls.jsonl").open(
                    "a", encoding="utf-8", newline="\n"
                ) as calls:
                    calls.write(json.dumps(params, ensure_ascii=False, default=str) + "\n")
            return Response(status=recorded["status"], body=recorded.get("body"))
        return self.live(request, **params)

    def live(self, request: str, **params: Any) -> Response:
        raise NotImplementedError(f"{self.name}: no live adapter yet")
