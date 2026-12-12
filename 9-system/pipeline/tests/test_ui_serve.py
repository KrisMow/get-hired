"""`jobpipe-ui serve` serves the UI on localhost only, until it is stopped."""

from __future__ import annotations

import json
import signal
import socket
import sys
import time
import urllib.error
import urllib.request

import pytest

CLI = "jobpipe.ui.cli"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "::"])
def test_a_host_other_than_localhost_is_refused(vault, host):
    run = vault.run(CLI, "serve", "--host", host)
    assert run.exit_code == 2
    assert run.body["code"] == "E002"
    assert run.body["param"] == "host"


def test_a_taken_port_is_refused(vault):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        run = vault.run(CLI, "--port", str(taken.getsockname()[1]))
    assert run.exit_code == 2
    assert run.body["param"] == "port"


@pytest.mark.skipif(sys.platform == "win32", reason="stops the server with SIGINT")
def test_serve_answers_the_dashboard_until_stopped(vault):
    port = _free_port()
    server = vault.start(CLI, "serve", "--port", str(port))
    try:
        page = _get(f"http://127.0.0.1:{port}/", server)
        assert "Good applications sent" in page
        assert "menuisier" in page
    finally:
        server.send_signal(signal.SIGINT)
        stdout, stderr = server.communicate(timeout=20)
    assert server.returncode == 0, stdout + stderr
    assert json.loads(stdout)["data"] == {"served": f"http://localhost:{port}/"}


def _get(url: str, server) -> str:
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # no proxy
    deadline = time.monotonic() + 20
    while True:
        try:
            with direct.open(url, timeout=5) as response:
                return response.read().decode("utf-8")
        except (urllib.error.URLError, ConnectionError):
            if server.poll() is not None or time.monotonic() > deadline:
                raise
            time.sleep(0.2)
