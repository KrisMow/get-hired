# Get hired: a job-search autopilot in Obsidian

Get hired runs your job search from an Obsidian vault. Every morning it collects new job ads from job boards and alert emails, then scores each one against your Profiles (one Profile for each kind of job you're looking for). It shortlists the good matches and asks you about the ones it isn't sure of. For each job you say yes to, an AI agent (Claude Code, Codex or Gemini CLI) writes a tailored application. You read it, edit it and approve it, and you send it yourself. Everything is plain notes in the vault, so you can follow it in Obsidian or in a local web dashboard. Your name and contact details never reach the AI.

![The web dashboard](docs/screenshots/dashboard.png)

> 🇫🇷 Version française : [docs/commencez-ici.md](docs/commencez-ici.md) · [Guide d'utilisation](docs/guide-d-utilisation.md)

## Install

One line in a terminal. It downloads the system to `~/get-hired`, installs [uv](https://docs.astral.sh/uv/) and Python if needed, installs the pipeline, and starts the web dashboard at http://localhost:8080. Run it again to update.

**Linux and macOS**

```sh
curl -fsSL https://raw.githubusercontent.com/KrisMow/get-hired/main/install.sh | sh
```

**Windows** (PowerShell)

```powershell
irm https://raw.githubusercontent.com/KrisMow/get-hired/main/install.ps1 | iex
```

**Windows with WSL**: use the Linux and macOS line inside your WSL terminal.

Needs [git](https://git-scm.com/downloads). Install somewhere else with `GET_HIRED_DIR` (`GET_HIRED_DIR=~/jobs curl … | sh`, or `$env:GET_HIRED_DIR="C:\jobs"` before the PowerShell line). `GET_HIRED_NO_UI=1` skips the web dashboard's service. Read the scripts first if you like: [install.sh](install.sh), [install.ps1](install.ps1).

### Or clone it yourself

To keep the system in a folder of your choosing, clone the repository there and run the install script from inside it. `GET_HIRED_DIR` points the script at your clone, so it installs there instead of downloading a second copy.

**Linux and macOS**

```sh
git clone https://github.com/KrisMow/get-hired.git ~/Documents/get-hired
cd ~/Documents/get-hired
GET_HIRED_DIR="$PWD" sh install.sh
```

**Windows** (PowerShell)

```powershell
git clone https://github.com/KrisMow/get-hired.git C:\Users\me\Documents\get-hired
cd C:\Users\me\Documents\get-hired
$env:GET_HIRED_DIR = $PWD.Path
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

To update later, run `git pull` in that folder, then the same install line again.

## After installing

1. **Open the vault** in [Obsidian](https://obsidian.md): *Open folder as vault* → the folder you installed to (`~/get-hired` by default).
2. **Add your keys** to `.env` in the vault (a Gmail address and app password, and a [TypeSafe](https://typesafe.ai/) key for Jev).
3. **Install one AI agent program** and log in: [Claude Code](https://claude.com/claude-code), [Codex](https://developers.openai.com/codex) or [Gemini CLI](https://geminicli.com).
4. **Add your Profiles**: in the web dashboard, *Profiles* › **+ New Profile** with your CV, then start your AI in the vault folder and ask *"Set up my profiles with the profile-setup skill"*.
5. **Start the morning run**: `9-system/pipeline/.venv/bin/jobpipe-schedule install` (Windows: `9-system\pipeline\.venv\Scripts\jobpipe-schedule.exe install`).

![Profiles screen](docs/screenshots/profiles.png)

The full first-time setup, the daily routine and every setting are in the [user guide](docs/how-to-use-the-system.md). Start with [docs/start-here.md](docs/start-here.md).

## Your daily routine

| | Where | What you do |
|---|---|---|
| 1 | **Triage** | Say `apply`, `maybe` or `no` to the jobs it wasn't sure about. |
| 2 | **To approve** | Read each application it wrote, edit it, approve or reject it. |
| 3 | **Approved** | Send each one yourself, then mark it `sent`. |

Do it in the Obsidian Bases (`1-bases`) or with buttons in the web dashboard at http://localhost:8080.

**Manual Triage**: label the jobs the scorer wasn't sure about.

![Manual Triage screen](docs/screenshots/triage.png)

**Approvals**: read each Draft, then approve it, edit it in Obsidian or reject it.

![Approvals screen](docs/screenshots/approvals.png)

**Applications**: follow every application from Draft to reply.

![Applications screen](docs/screenshots/applications.png)

## Privacy

Your real name, email, phone and address live in one note, `2-profiles/identity.md`, read only by the system's code. Your CVs are anonymised in code before any AI sees them, and your details are put back only in the Send pack, just before you send it. Each AI program is kept away from your private files by its own rule file in the vault.
