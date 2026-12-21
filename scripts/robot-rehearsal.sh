#!/bin/bash
# Robot rehearsal of the Loom build: Claude Code, headless, in a throwaway HOME, with Ghost Intel installed the way a new user does it,
# and the picker window replaced by scripts/robot-picker.py. Nobody clicks, nothing opens on screen, your real ~/.claude and ~/.vantis
# are never touched.
#   bash scripts/robot-rehearsal.sh fresh              build #1 on a fresh install (no history)
#   bash scripts/robot-rehearsal.sh second WORKDIR     seed from build #1's repo by hand, then build #2 in the same sandbox
# The sandbox needs its OWN login, because the real one lives in your Keychain and is not shared. Give it one without writing it
# anywhere: export ANTHROPIC_API_KEY=... (or CLAUDE_CODE_OAUTH_TOKEN=... from `claude setup-token`) before running. Without one it
# stops at the first step and says so, instead of faking a result.
# Env: ROBOT_PICK (card per fork, default 0), ROBOT_DELAY (seconds a "human" takes, default 0), ROBOT_SOURCE (default vantis-x/ghost-intel;
# a local folder works too), ROBOT_WORK (sandbox folder, default a new temp one), ROBOT_MAX_SECONDS (default 2400), ROBOT_CLAUDE (the claude program).
export GHOST_FEEDBACK=0 GHOST_FEEDBACK_TEST=1
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
MODE="${1:-fresh}"
SOURCE="${ROBOT_SOURCE:-vantis-x/ghost-intel}"
CLAUDE="${ROBOT_CLAUDE:-claude}"
MAX="${ROBOT_MAX_SECONDS:-2400}"
if [ "$MODE" = second ]; then WORK="${2:?usage: robot-rehearsal.sh second WORKDIR}"; else WORK="${ROBOT_WORK:-$(mktemp -d "${TMPDIR:-/tmp}/ghost-robot.XXXXXX")}"; fi
mkdir -p "$WORK/home/.claude" "$WORK/logs"
WORK="$(cd "$WORK" && pwd -P)"
RUN="$MODE"
LOG="$WORK/logs/$RUN"; mkdir -p "$LOG"

# The prompt from handoffs/ghost-intel-loom-plan.md, word for word.
PROMPT="Build me a personal money and tax tracker from scratch in this folder. It's for a made-up freelancer, Alex Rivera,
so generate a sample CSV of about three months of transactions: rent, groceries, subscriptions, client payments, a
couple of big purchases. No bank connection, everything local. It should show where the money went this month, income
versus spending over time, recurring subscriptions, and how much to set aside for taxes from client income. Single
page web app, runs locally. Use Ghost Intel for every choice about how it looks or reads."

# Everything the real session could pick up from the real machine is removed or replaced.
sandbox() {
  env -u CLAUDECODE -u CLAUDE_CONFIG_DIR -u ORCA_CLAUDE_CONFIG_DIR -u CLAUDE_CODE_PLUGIN_DIRS -u CLAUDE_CODE_SESSION_ID \
  -u CLAUDE_CODE_ENTRYPOINT -u CLAUDE_CODE_EXECPATH -u CLAUDE_CODE_CHILD_SESSION -u CLAUDE_CODE_MESSAGING_SOCKET -u CLAUDE_CODE_MESSAGING_TOKEN \
  HOME="$WORK/home" CLAUDE_CONFIG_DIR="$WORK/home/.claude" TMPDIR="$WORK/tmp" \
  GHOST_STATE="$WORK/home/.vantis/ghost_state" GHOST_PROJECT=alex-money-tracker GHOST_SHOW_CMD="python3 $HERE/robot-picker.py show" \
  GHOST_ROBOT_LOG="$LOG/forks.jsonl" GHOST_ROBOT_T0="${T0:-}" GHOST_ROBOT_PICK="${ROBOT_PICK:-0}" GHOST_ROBOT_DELAY="${ROBOT_DELAY:-0}" "$@"; }
mkdir -p "$WORK/tmp"
say() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$WORK/logs/steps.log"; }

say "sandbox: $WORK  (mode $MODE)"
if [ "$MODE" = fresh ]; then
  say "1. install (the way a new user does)"
  sandbox "$CLAUDE" plugin marketplace add "$SOURCE" >"$LOG/install.txt" 2>&1 || { say "FAIL: marketplace add, see $LOG/install.txt"; exit 1; }
  sandbox "$CLAUDE" plugin install ghost-intel@ghost-intel >>"$LOG/install.txt" 2>&1 || { say "FAIL: plugin install, see $LOG/install.txt"; exit 1; }
fi
PLUGIN="$(ls -d "$WORK"/home/.claude/plugins/cache/ghost-intel/ghost-intel/*/ 2>/dev/null | tail -1)"
[ -n "$PLUGIN" ] || { say "FAIL: plugin folder not found in the sandbox"; exit 1; }
say "   plugin at ${PLUGIN%/}"

say "2. login check (headless, one tiny call)"
if ! sandbox "$CLAUDE" -p "reply with the single word ok" >"$LOG/login.txt" 2>&1 || grep -qi "not logged in" "$LOG/login.txt"; then
  say "FAIL: the sandbox is not logged in: $(head -c 200 "$LOG/login.txt"). Export ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN and run again. Nothing was faked."
  exit 3
fi

PROJ="$WORK/alex-money-tracker-$RUN"; mkdir -p "$PROJ"
if [ "$MODE" = second ]; then
  FIRST="$WORK/alex-money-tracker-fresh"
  say "3. seed by hand from build #1's repo ($FIRST)"
  [ -d "$FIRST/.git" ] || { ( cd "$FIRST" && git init -q && git add -A && git -c user.name=robot -c user.email=robot@example.invalid commit -qm "build 1" ); }
  sandbox "$PLUGIN/bin/ghost-fork" seed --project alex-money-tracker --repo "$FIRST" >"$LOG/seed.txt" 2>&1; say "   seed exit $? (see $LOG/seed.txt)"
fi

say "4. headless build in $PROJ (limit ${MAX}s)"
# T0 is the moment the build starts, so "seconds since start" in the fork log means what it says.
T0="$(python3 -c 'import time;print(time.time())')"; export T0
START=$SECONDS
# robot-timeout.py gives claude its own process group and kills the whole group at the limit: no orphan, no wait past ROBOT_MAX_SECONDS.
sandbox python3 "$HERE/robot-timeout.py" "$MAX" "$LOG/transcript.jsonl" "$LOG/stderr.txt" "$PROJ" \
  "$CLAUDE" -p "$PROMPT" --permission-mode bypassPermissions --output-format stream-json --verbose
CODE=$?
[ "$CODE" = 124 ] && say "   TIMED OUT after ${MAX}s: claude and everything it started were killed"
say "   claude exited $CODE after $((SECONDS - START))s"
sandbox python3 "$HERE/robot-report.py" "$LOG" "$PROJ" "$PLUGIN" | tee "$LOG/report.txt"
exit "$CODE"
