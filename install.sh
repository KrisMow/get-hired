#!/usr/bin/env sh
# Install the get-hired job pipeline on Linux or macOS:
#   curl -fsSL https://raw.githubusercontent.com/KrisMow/get-hired/main/install.sh | sh
#
# It clones the repository into $GET_HIRED_DIR (default ~/get-hired), or updates it
# when it is there already; installs uv when missing (uv then fetches a Python it can
# use); installs the pipeline's programs (uv sync --locked); copies .env.example to
# .env when there is no .env yet; and installs the web dashboard as a service
# (http://localhost:8080). Nothing else on the computer is changed. Run it again to
# update. Options, as environment variables:
#   GET_HIRED_DIR=~/somewhere   where to install
#   GET_HIRED_BRANCH=main       which branch
#   GET_HIRED_NO_UI=1           do not install the web dashboard's service
#   GET_HIRED_REPO=<git url>    clone another copy (a fork)
set -eu

REPO="${GET_HIRED_REPO:-https://github.com/KrisMow/get-hired.git}"
DIR="${GET_HIRED_DIR:-$HOME/get-hired}"
BRANCH="${GET_HIRED_BRANCH:-main}"
VAULT="$DIR"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || fail "git is needed. Install it (macOS: xcode-select --install; Debian/Ubuntu: sudo apt install git), then run this again."

if [ -d "$DIR/.git" ]; then
  say "Updating $DIR"
  git -C "$DIR" pull --ff-only
else
  [ -e "$DIR" ] && fail "$DIR exists and is not this system's folder. Set GET_HIRED_DIR to another folder."
  say "Downloading the system into $DIR"
  git clone --depth 1 --branch "$BRANCH" "$REPO" "$DIR"
fi

if ! command -v uv >/dev/null 2>&1; then
  say "Installing uv (Python's package manager)"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
  export PATH
  command -v uv >/dev/null 2>&1 || fail "uv was installed but is not on PATH. Open a new terminal and run this again."
fi

say "Installing the pipeline's programs"
(cd "$VAULT/9-system/pipeline" && uv sync --locked)

if [ ! -f "$VAULT/.env" ] && [ -f "$VAULT/.env.example" ]; then
  cp "$VAULT/.env.example" "$VAULT/.env"
  say "Made $VAULT/.env: fill in its keys"
fi

if [ "${GET_HIRED_NO_UI:-}" != "1" ]; then
  say "Installing the web dashboard (http://localhost:8080)"
  (cd "$VAULT" && 9-system/pipeline/.venv/bin/jobpipe-ui install) \
    || say "The web dashboard was not installed; start it by hand with 9-system/pipeline/.venv/bin/jobpipe-ui"
fi

cat <<DONE

Installed. Next:
  1. In Obsidian: Open folder as vault -> $VAULT
  2. Read docs/start-here.md (in French: docs/commencez-ici.md)
  3. Fill in the keys in $VAULT/.env
  4. Set up your Profiles: the web dashboard's Profiles screen (http://localhost:8080),
     then ask your AI (claude, codex or gemini, started in the vault folder):
     "Set up my profiles with the profile-setup skill"
The rest of the first-time setup is in docs/how-to-use-the-system.md.
DONE
