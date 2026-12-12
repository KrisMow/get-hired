---
title: Cheatsheet - web dashboard, uninstall, purge
tags:
  - guide
aliases:
  - Cheatsheet
---

# Cheatsheet: web dashboard, uninstall, purge

> [!info] Version française : [[aide-memoire|Aide-mémoire]]

Run every command from the vault folder. On Windows, use `9-system\pipeline\.venv\Scripts\` instead of `9-system/pipeline/.venv/bin/`. Below, `bin/` is short for `9-system/pipeline/.venv/bin/`.

Every `jobpipe-*` command prints a short result. `"ok": true` means it worked; otherwise read its `hint`.

---

## Web dashboard (http://localhost:8080)

### The easy way (any OS)

| What | Command |
|---|---|
| Install the service and start it now (it then starts at every log-on and restarts if it dies) | `bin/jobpipe-ui install` |
| Same, on another port | `bin/jobpipe-ui install --port 8090` |
| See what install would write and run, changing nothing | `bin/jobpipe-ui show` |
| **Stop it and uninstall the service** | `bin/jobpipe-ui remove` |
| Run it by hand in this terminal, without the service (Ctrl-C stops it) | `bin/jobpipe-ui` (or `bin/jobpipe-ui serve --port 8090`) |

Stopping or removing the service stops the dashboard only. A run or a fetch it started keeps going: stop those with the kill switch (below).

### Stop / start / restart without uninstalling

The service is the OS's own, so its own tools work too.

| | Linux (systemd) | macOS (launchd) | Windows (Task Scheduler) |
|---|---|---|---|
| Service name / file | `jobpipe-ui` · `~/.config/systemd/user/jobpipe-ui.service` | `local.jobpipe.ui` · `~/Library/LaunchAgents/local.jobpipe.ui.plist` | `jobpipe-ui` · `%LOCALAPPDATA%\jobpipe\jobpipe-ui.xml` |
| Stop | `systemctl --user stop jobpipe-ui` | `launchctl unload ~/Library/LaunchAgents/local.jobpipe.ui.plist` | `schtasks /End /TN jobpipe-ui` |
| Start | `systemctl --user start jobpipe-ui` | `launchctl load -w ~/Library/LaunchAgents/local.jobpipe.ui.plist` | `schtasks /Run /TN jobpipe-ui` |
| Restart | `systemctl --user restart jobpipe-ui` | unload, then load | End, then Run |
| Is it running? | `systemctl --user status jobpipe-ui` | `launchctl list \| grep jobpipe` | `schtasks /Query /TN jobpipe-ui` |
| Its messages | `journalctl --user -u jobpipe-ui -e` | `9-system/logs/ui-service.log` | Task Scheduler › Task Scheduler Library › `jobpipe-ui` › History |

A stopped service starts again at your next log-on (it is still installed). To keep it off across reboots without uninstalling it (Linux):

```sh
systemctl --user disable --now jobpipe-ui    # stop it and keep it off
systemctl --user enable --now jobpipe-ui     # turn it back on
```

Or uninstall it with `bin/jobpipe-ui remove` (`bin/jobpipe-ui install` brings it back).

### "Port 8080 is taken"

Something else (often a second dashboard started by hand) holds the port. Find it with `ss -ltnp | grep 8080` (Linux), `lsof -i :8080` (macOS) or `netstat -ano | findstr :8080` (Windows), stop it, or install on another port with `--port`.

---

## Stop everything that is running

| What | Command |
|---|---|
| **Kill switch**: stop the run and every fetch at once, and refuse new runs | `bin/jobpipe-run --kill` |
| Release the kill switch | `bin/jobpipe-run --release` |
| Remove the morning schedule (no more automatic runs) | `bin/jobpipe-schedule remove` |
| Put it back | `bin/jobpipe-schedule install` |

---

## Uninstall

1. Stop what is running: `bin/jobpipe-run --kill`
2. Remove the morning schedule: `bin/jobpipe-schedule remove`
3. Remove the dashboard's service: `bin/jobpipe-ui remove`
4. In Obsidian: open the vault switcher (bottom-left, the vault name) › *Manage vaults* › `…` next to this vault › *Remove from list*. This forgets the vault; it deletes nothing.
5. **Keep what you want first** (see the next section): your Profiles, your Applications, your Send packs, your `.env` keys.
6. Delete the vault folder (by default `~/get-hired`). The pipeline's programs live inside it (`9-system/pipeline/.venv`), so nothing else is left behind.

Steps 2 and 3 must come before step 6: the service files live outside the vault, and only the commands in the vault know how to remove them. If the folder is already gone, delete them by hand:

| | Files to delete | Then |
|---|---|---|
| Linux | `~/.config/systemd/user/jobpipe-ui.service`, `~/.config/systemd/user/jobpipe-daily.service`, `~/.config/systemd/user/jobpipe-daily.timer` | `systemctl --user disable --now jobpipe-ui jobpipe-daily.timer; systemctl --user daemon-reload` (run the disable before deleting the files) |
| macOS | `~/Library/LaunchAgents/local.jobpipe.ui.plist`, `~/Library/LaunchAgents/local.jobpipe.daily.plist` | `launchctl unload` each one before deleting it |
| Windows | `%LOCALAPPDATA%\jobpipe\` | `schtasks /Delete /F /TN jobpipe-ui` and `schtasks /Delete /F /TN jobpipe-daily` |

The installer also put **uv** on your computer (`~/.local/bin/uv`) if it was missing. Other programs may use it; remove it only if you know they don't (`uv self uninstall`, or delete `~/.local/bin/uv` and `~/.local/bin/uvx`).

---

## Purge the vault by hand

Do this to start the search over, or to clear personal data. **Always stop everything first**: `bin/jobpipe-run --kill`, and stop the dashboard. Release the kill switch when you are done.

Close Obsidian too, or delete from a terminal: deleting from Obsidian's file list moves files to `.trash/`, which keeps them.

### What lives where

| Folder | What it holds | Personal? |
|---|---|---|
| `2-profiles/` | Your Profiles: identity note, CVs, searches, scoring, answers to questions | **Yes**: the most private folder |
| `3-settings/` | Run, sources and Jev settings | No; keep it to keep your settings |
| `4-outbox/` | Send packs: your real name and details, ready to send | **Yes** |
| `5-job-postings/` | One note per job found | Recruiter names and emails |
| `6-job-applications/` | One note per application: drafts, status, follow-ups | Yes |
| `9-system/data/state.sqlite` | The memory of what was already seen, applied to and sent | Job URLs |
| `9-system/data/raw/` | Alert emails and pages as they were fetched | Recruiter names and emails |
| `9-system/data/markers/`, `locks/`, `ui/`, `agent/` | Run state, locks, the dashboard's job records | No |
| `9-system/digests/` | Each day's digest | Some |
| `9-system/logs/` | Run summaries and traces | Some |
| `.env` | Your keys and passwords | **Secret** |

Never delete `1-bases/`, `9-system/pipeline/`, `9-system/prompts/`, `9-system/profile-template/` or `docs/`: they are the system itself.

### The one rule: Postings and `state.sqlite` go together

`state.sqlite` remembers every job URL already turned into a Posting, every application made and every Draft sent, so nothing is ever made or sent twice.

- Delete the Posting notes but keep `state.sqlite`, and **those jobs never come back**: the run thinks it has them.
- Delete `state.sqlite` but keep the notes, and **the same jobs are made again as duplicates**, and an approved Draft could be prepared again.

So delete `5-job-postings/`, `6-job-applications/`, `4-outbox/` and `9-system/data/state.sqlite` together, or not at all.

### Recipes

Linux and macOS, from the vault folder. Each one keeps the folders themselves (and their `.gitkeep`).

**Start the job search over, keep Profiles and settings**

```sh
bin/jobpipe-run --kill
find 5-job-postings 6-job-applications -mindepth 1 ! -name .gitkeep -delete
find 4-outbox -mindepth 1 -delete
find 9-system/data -mindepth 1 -delete
bin/jobpipe-run --release
```

`9-system/data` holds nothing else worth keeping: the next run makes it again. The kill switch is a file in it (`9-system/data/kill-switch`), so deleting the folder already turns the switch off; `--release` is there in case you skipped that line.

**Clear logs and digests only** (safe at any time, changes nothing the run relies on)

```sh
find 9-system/logs 9-system/digests -mindepth 1 -delete
```

**Remove one Profile** (use the command, not the file manager: it also clears the Profile's uploads and setup request, and refuses while one of its Applications is being drafted or waits for approval)

```sh
bin/jobpipe-profiles remove <name>
```

**Full reset to a fresh install** (everything personal: Profiles, jobs, packs, logs, keys)

```sh
bin/jobpipe-run --kill
bin/jobpipe-schedule remove
find 2-profiles 4-outbox 9-system/data 9-system/logs 9-system/digests -mindepth 1 -delete
find 5-job-postings 6-job-applications -mindepth 1 ! -name .gitkeep -delete
rm -f .env && cp .env.example .env
rm -rf .trash
```

Then set up again from [[how-to-use-the-system#First-time setup|First-time setup]]. `3-settings/` keeps your choices; to put it back as shipped, `git checkout -- 3-settings` (if the vault is a git clone).

**Windows (PowerShell)**: the same, with `Remove-Item`. For example, to start the job search over:

```powershell
9-system\pipeline\.venv\Scripts\jobpipe-run --kill
Get-ChildItem 5-job-postings, 6-job-applications -Force | Where-Object Name -ne .gitkeep | Remove-Item -Recurse -Force
Get-ChildItem 4-outbox, 9-system\data -Force | Remove-Item -Recurse -Force
9-system\pipeline\.venv\Scripts\jobpipe-run --release
```

### Check it worked

Open http://localhost:8080 (after starting the dashboard again): the Dashboard shows zero Postings and Applications. In Obsidian, the Bases are empty. The next run (`bin/jobpipe-run --dry-run` to try it safely) fetches from scratch.
