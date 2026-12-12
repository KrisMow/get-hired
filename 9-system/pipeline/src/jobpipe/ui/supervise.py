"""The supervisor of one job the UI's runner started (python -m jobpipe.ui.supervise).

  python -m jobpipe.ui.supervise <vault> <job key> <log file> -- <command> <args>…

The runner starts it detached (its own session on Linux and macOS, its own process
group on Windows), so it outlives the web server. It holds the job's marker
(jobpipe.markers, its record under 9-system/data/ui/) while the command runs, sends
the command's output to the log file, and records how it ended: exit code, end time,
and whether it was stopped. A second supervisor of a job already running starts
nothing. The runner stops a job by signalling the whole process group: the command
gets the signal too, and this supervisor only notes it was stopped.
"""

from __future__ import annotations

import signal
import subprocess
import sys
import time
from pathlib import Path
from types import FrameType

from jobpipe import layout, markers
from jobpipe.ui.commands import command_env

UI_DATA = f"{layout.DATA}/ui"
ALREADY_RUNNING = 3


def marker_name(key: str) -> str:
    return f"job-{key}"


def supervise(vault: Path, key: str, log: Path, argv: list[str]) -> int:
    log.parent.mkdir(parents=True, exist_ok=True)
    values = {"job": key, "command": Path(argv[0]).name, "log": _relative(vault, log),
              "exit_code": None, "stopped": False}
    with log.open("a", encoding="utf-8", newline="\n") as out, \
            markers.hold(vault, marker_name(key), values, folder=UI_DATA) as held:
        if held is None:
            out.write(f"[ui] {key} is already running; nothing started.\n")
            return ALREADY_RUNNING
        stopped: list[int] = []

        def note_stop(signum: int, _frame: FrameType | None) -> None:
            stopped.append(signum)

        for name in ("SIGTERM", "SIGINT", "SIGBREAK"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), note_stop)
        started = time.monotonic()
        out.write(f"[ui] started {Path(argv[0]).name} {' '.join(argv[1:])}".rstrip() + "\n")
        out.flush()
        try:
            child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out,
                                     stderr=subprocess.STDOUT, cwd=vault,
                                     env=command_env(vault))
        except OSError as error:
            out.write(f"[ui] could not start it: {error}\n")
            held.update(ended=markers.now_iso(), exit_code=127)
            return 127
        held.update(child_pid=child.pid)
        exit_code = child.wait()
        seconds = time.monotonic() - started
        how = "stopped" if stopped else f"ended with exit code {exit_code}"
        out.write(f"[ui] {how} after {seconds:.0f}s\n")
        held.update(ended=markers.now_iso(), exit_code=exit_code, stopped=bool(stopped))
        return exit_code


def _relative(vault: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(vault.resolve()).as_posix()
    except ValueError:
        return str(path)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 5 or args[3] != "--":
        sys.stderr.write(__doc__ or "")
        return 2
    return supervise(Path(args[0]), args[1], Path(args[2]), args[4:])


if __name__ == "__main__":
    sys.exit(main())
