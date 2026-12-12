"""A short fake command for the UI's runner tests.

  fake_job.py <pid file> <seconds> <exit code> [extra arguments…]

Starts a child process that sleeps a minute (its own PID and the child's go to
<pid file>, one per line), prints a few progress lines (one a warning), waits
<seconds>, then prints a JSON body (ok, or E104 when the exit code is not 0) and
exits. Extra arguments (such as the runner's --days) are printed first.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    pid_file, seconds, exit_code = Path(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3])
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pid_file.write_text(f"{os.getpid()}\n{child.pid}\n", encoding="utf-8")
    if sys.argv[4:]:
        print(f"[fake-job 08:00:00] arguments: {' '.join(sys.argv[4:])}", flush=True)
    print("[fake-job 08:00:01] starting", flush=True)
    print("[fake-job 08:00:02] source page 1/2: 20 offers", flush=True)
    print("[fake-job 08:00:03] seniority gate unclear: E104 next_step continue", flush=True)
    time.sleep(seconds)
    child.kill()
    body = ({"ok": True, "data": {}} if exit_code == 0 else
            {"ok": False, "code": "E104", "detail": "nothing found", "hint": "look"})
    print(json.dumps(body), flush=True)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
