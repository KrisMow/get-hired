"""The web UI command.

  jobpipe-ui [serve] [--port 8080] [--host 127.0.0.1]
      serve the UI on http://localhost:<port>/ until stopped (Ctrl-C)
  jobpipe-ui install [--port 8080]
      install the user service that serves the UI from log-on and restarts it if it dies
  jobpipe-ui remove
      stop the user service and remove it
  jobpipe-ui show [--port 8080]
      what install would write and run; changes nothing

The service is a systemd user unit, a launchd agent or a Task Scheduler task:
see `jobpipe.ui.service`.

It binds to 127.0.0.1 only: --host accepts 127.0.0.1 or localhost and refuses anything
else (E002), so the UI is never reachable from another computer. E002 too when the
port is taken. When the server stops, the body says where it was served.
"""

from __future__ import annotations

import argparse
import socket
import sys

from jobpipe.errors import ToolError
from jobpipe.tool import Success, Tool, argument_parser
from jobpipe.ui.app import DEFAULT_PORT, create_app
from jobpipe.ui.guards import LOCAL_NAMES
from jobpipe.ui.service import service
from jobpipe.vault import vault_root

BIND = "127.0.0.1"
COMMANDS = ("serve", "install", "remove", "show")


def _parser() -> argparse.ArgumentParser:
    parser = argument_parser("jobpipe-ui", "The web UI beside Obsidian.")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="serve the UI on localhost")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--host", default=BIND,
                       help="127.0.0.1 or localhost; nothing else is allowed")
    for action, about in (("install", "install the user service and start it now"),
                          ("remove", "stop the user service and remove it"),
                          ("show", "what install would write and run; changes nothing")):
        command = commands.add_parser(action, help=about)
        command.add_argument("--port", type=int, default=DEFAULT_PORT)
    return parser


def ui(args: argparse.Namespace) -> Success:
    if args.command == "serve":
        return serve(args.host, args.port)
    return service(args.command, args.port)


def serve(host: str, port: int) -> Success:
    if host not in LOCAL_NAMES:
        raise ToolError("E002", f"--host {host} is refused: the UI only listens on this "
                                "computer.", param="host",
                        hint="Leave --host out (or use 127.0.0.1 or localhost).")
    if not 0 < port < 65536:
        raise ToolError("E002", f"--port {port} is not a port.", param="port",
                        hint="Use a port from 1024 to 65535, such as 8080.")
    _check_port_free(port)
    import uvicorn  # the server, only when serving

    url = f"http://localhost:{port}/"
    print(f"Serving the UI on {url} (Ctrl-C stops it)", file=sys.stderr)
    # No access log: it would go to stdout, which holds only the JSON body.
    uvicorn.run(create_app(vault_root(), port), host=BIND, port=port,
                access_log=False, log_level="warning")
    return Success({"served": url}, checks=["served_on_localhost"])


def _check_port_free(port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if sys.platform != "win32":  # as uvicorn binds; on Windows it would allow a clash
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((BIND, port))
        except OSError as error:
            raise ToolError("E002", f"Port {port} is taken ({error.strerror}).",
                            param="port",
                            hint="Stop what uses it, or pick another with --port.") from error


TOOL = Tool("ui", "agent", _parser(), ui)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in COMMANDS and argv[0] not in ("-h", "--help"):
        argv = ["serve", *argv]  # serve is the default command
    return TOOL.main(argv)


if __name__ == "__main__":
    sys.exit(main())
