# Install the get-hired job pipeline on Windows (PowerShell):
#   irm https://raw.githubusercontent.com/KrisMow/get-hired/main/install.ps1 | iex
#
# It clones the repository into $env:GET_HIRED_DIR (default ~\get-hired), or updates
# it when it is there already; installs uv when missing (uv then fetches a Python it
# can use); installs the pipeline's programs (uv sync --locked); replaces the skill
# links Windows checks out as text files with copies of the skills; copies
# .env.example to .env when there is no .env yet; and installs the web dashboard as
# a service (http://localhost:8080). Run it again to update. Options, as environment
# variables: GET_HIRED_DIR, GET_HIRED_BRANCH (main), GET_HIRED_NO_UI=1, GET_HIRED_REPO
# (clone another copy, a fork).
$ErrorActionPreference = "Stop"

$Repo = if ($env:GET_HIRED_REPO) { $env:GET_HIRED_REPO } else { "https://github.com/KrisMow/get-hired.git" }
$Dir = if ($env:GET_HIRED_DIR) { $env:GET_HIRED_DIR } else { Join-Path $HOME "get-hired" }
$Branch = if ($env:GET_HIRED_BRANCH) { $env:GET_HIRED_BRANCH } else { "main" }
$Vault = $Dir

function Say($Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Fail($Text) { Write-Host "error: $Text" -ForegroundColor Red; throw $Text }

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  Fail "git is needed. Install it (winget install --id Git.Git -e), open a new PowerShell, then run this again."
}

if (Test-Path (Join-Path $Dir ".git")) {
  Say "Updating $Dir"
  git -C $Dir pull --ff-only
} else {
  if (Test-Path $Dir) { Fail "$Dir exists and is not this system's folder. Set GET_HIRED_DIR to another folder." }
  Say "Downloading the system into $Dir"
  git clone --depth 1 --branch $Branch $Repo $Dir
}
if ($LASTEXITCODE -ne 0) { Fail "git did not finish." }

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Say "Installing uv (Python's package manager)"
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  $env:Path = "$HOME\.local\bin;$env:Path"
  if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Fail "uv was installed but is not on PATH. Open a new PowerShell and run this again."
  }
}

Say "Installing the pipeline's programs"
Push-Location (Join-Path $Vault "9-system\pipeline")
try { uv sync --locked; if ($LASTEXITCODE -ne 0) { Fail "uv sync did not finish." } }
finally { Pop-Location }

Say "Copying the skills for Claude Code (Windows checks their links out as text files)"
Push-Location $Vault
try {
  Get-ChildItem .agents\skills -Directory | ForEach-Object {
    $Target = ".claude\skills\$($_.Name)"
    if (Test-Path $Target) { Remove-Item $Target -Recurse -Force }
    Copy-Item $_.FullName $Target -Recurse
  }
} finally { Pop-Location }

$EnvFile = Join-Path $Vault ".env"
$Example = Join-Path $Vault ".env.example"
if (-not (Test-Path $EnvFile) -and (Test-Path $Example)) {
  Copy-Item $Example $EnvFile
  Say "Made $EnvFile : fill in its keys"
}

if ($env:GET_HIRED_NO_UI -ne "1") {
  Say "Installing the web dashboard (http://localhost:8080)"
  Push-Location $Vault
  try { & "9-system\pipeline\.venv\Scripts\jobpipe-ui.exe" install }
  catch { Say "The web dashboard was not installed; start it by hand with 9-system\pipeline\.venv\Scripts\jobpipe-ui.exe" }
  finally { Pop-Location }
}

Write-Host @"

Installed. Next:
  1. In Obsidian: Open folder as vault -> $Vault
  2. Read docs\start-here.md (in French: docs\commencez-ici.md)
  3. Fill in the keys in $EnvFile
  4. Set up your Profiles: the web dashboard's Profiles screen (http://localhost:8080),
     then ask your AI (claude, codex or gemini, started in the vault folder):
     "Set up my profiles with the profile-setup skill"
The rest of the first-time setup is in docs\how-to-use-the-system.md.
"@
