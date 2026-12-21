#!/bin/bash
# scripts/setup.sh           set up a source clone: make .venv, install requirements.txt, build the picker window.
# scripts/setup.sh --check   only report what is missing. Changes nothing.
# The plugin install does not need this: its first `ghost-fork ask` builds the window itself.
# It never edits a shell profile, never touches a Claude config folder and never schedules anything:
# the two lines it prints at the end are for you to run yourself.
set -euo pipefail

usage() { echo "usage: scripts/setup.sh [--check]"; }
CHECK=0
case "$#:${1:-}" in
  0:) ;;
  1:--check) CHECK=1 ;;
  1:-h | 1:--help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
VENV_PY="$ROOT/.venv/bin/python"
export PYTHONDONTWRITEBYTECODE=1
MISSING=0
BLOCKED=0   # something is missing that this script cannot work around

ok()      { printf 'ok       %s\n' "$1"; }
warn()    { printf 'warning  %s\n' "$1"; }
missing() { printf 'MISSING  %s\n' "$1"; MISSING=$((MISSING + 1)); }
blocker() { missing "$1"; BLOCKED=1; }

# ---- the Mac
if [ "$(uname -s)" != "Darwin" ]; then
  blocker "macOS: this is $(uname -s), and Ghost Intel runs on Mac only"
else
  VER="$(sw_vers -productVersion 2>/dev/null || echo 0)"
  if [ "${VER%%.*}" -ge 13 ] 2>/dev/null; then ok "macOS $VER"; else blocker "macOS 13 or newer: this is $VER"; fi
  if [ "$(uname -m)" = "arm64" ]; then ok "Apple silicon (arm64)"
  else blocker "Apple silicon (arm64): this shell reports $(uname -m)"; fi
fi

# ---- Xcode command line tools. Checked first: without them /usr/bin/python3 and swiftc open a system dialog.
TOOLS=0
if xcode-select -p >/dev/null 2>&1; then
  TOOLS=1
  ok "Xcode command line tools"
else
  blocker "Xcode command line tools. Install them with:  xcode-select --install  then run this again"
fi

# ---- Python and the Swift compiler
PY="$(command -v python3 || true)"
if [ "$PY" = "/usr/bin/python3" ] && [ "$TOOLS" = 0 ]; then PY=""; fi
if [ -n "$PY" ] && "$PY" -I -c 'import sys, venv; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
  ok "python3 3.9 or newer ($PY)"
else
  blocker "python3 3.9 or newer (it comes with the Xcode command line tools)"
fi
if [ "$TOOLS" = 1 ]; then
  if xcrun --find swiftc >/dev/null 2>&1; then ok "swiftc (builds the window)"
  else blocker "swiftc. Reinstall the Xcode command line tools"; fi
fi

# ---- what the brain uses when it runs. Not needed to build, so they never stop the install.
if command -v claude >/dev/null 2>&1; then
  ok "claude (Claude Code) is on your PATH. Make sure you are logged in"
else
  missing "claude (Claude Code), installed and logged in. The brain makes its model calls through it"
fi
SHELL_FOUND=""
if [ -n "${GHOST_SHELL:-}" ]; then
  [ -e "$GHOST_SHELL" ] && SHELL_FOUND="$GHOST_SHELL"
else
  for f in "$HOME"/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell; do
    [ -e "$f" ] && SHELL_FOUND="$f"
  done
fi
if [ -n "$SHELL_FOUND" ]; then
  ok "headless shell (draws pictures of your options)"
else
  warn "no headless shell: the brain cannot see your options, so it learns much less. Get it with:  npx playwright install --only-shell chromium"
fi

window_path() { (cd "$ROOT" && "$PY" -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); from ghost import window; print(window.find() or "")' "$ROOT"); }
if [ "$CHECK" = 1 ]; then
  if [ -x "$VENV_PY" ]; then ok ".venv"; else missing ".venv (run scripts/setup.sh)"; fi
  if [ "$BLOCKED" = 0 ] && WIN="$(window_path)" && [ -x "$WIN" ]; then ok "the window ($WIN)"
  else missing "the window (run scripts/setup.sh, or let the first ghost-fork ask build it)"; fi
  echo
  if [ "$MISSING" = 0 ]; then echo "Nothing is missing."; exit 0; fi
  echo "$MISSING missing. Nothing was changed."
  exit 1
fi

if [ "$BLOCKED" = 1 ]; then
  echo
  echo "Not installed: fix the MISSING lines above, then run this again. Nothing was changed."
  exit 1
fi

# ---- install
echo
if [ -x "$VENV_PY" ]; then
  echo "Keeping the .venv that is already there."
else
  echo "Making .venv ..."
  "$PY" -I -m venv "$ROOT/.venv"
fi
echo "Installing requirements.txt ..."
"$VENV_PY" -I -m pip install --quiet --disable-pip-version-check -r "$ROOT/requirements.txt"
echo "Building the window (about 10 seconds the first time) ..."
(cd "$ROOT" && "$PY" -I -B -c 'import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); runpy.run_module("ghost.window", run_name="__main__")' "$ROOT")

q() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }   # one shell word, whatever the folder is called
echo
echo "Set up. To use this clone in Claude Code, run these two lines yourself. Nothing below has been run."
echo
echo "claude plugin marketplace add $(q "$ROOT")"
echo "claude plugin install ghost-intel@ghost-intel"
