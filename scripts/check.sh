#!/bin/bash
# Every check this repo has. One PASS or FAIL line per step, always in the order below; stops at the first failing step with a
# non-zero exit and shows the last 40 lines of its output.
#   bash scripts/check.sh            (from any folder)
# No network, no model call, no window: the Python tests use fakes and temp folders, the Swift tests are logic only.
# One exception (lane 21e, the proof gate): when a learning file changed since proof/bar.json was set, the proof replays the author's
# real builds through real model calls (cached by input, so unchanged prompts cost nothing) and fails if the memory covers or predicts
# him worse than the bar minus the measured noise. Learning files unchanged = no model call. See scripts/ghost-proof.
# Keep separate checks out of the Python pool's core budget.
export GHOST_FEEDBACK=0 GHOST_FEEDBACK_TEST=1
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"

# One full check at a time on this machine. Several checks at once (lanes in separate worktrees) share the same cores: four of
# them took 529 s each instead of 150 and timing tests failed falsely (2026-12-13). So each check waits for its turn here, then
# runs at full speed. GHOST_CHECK_LOCK=0 turns the wait off. No lock tool or no writable lock file = run as before.
if [ -z "${GHOST_CHECK_LOCKED:-}" ] && [ "${GHOST_CHECK_LOCK:-1}" != "0" ]; then
  LOCKFILE="/tmp/ghost-intel-check-$(id -u).lock"
  if (: >>"$LOCKFILE") 2>/dev/null; then
    export GHOST_CHECK_LOCKED=1
    if command -v lockf >/dev/null 2>&1; then
      exec lockf -k "$LOCKFILE" bash "$ROOT/scripts/check.sh" "$@"
    elif command -v flock >/dev/null 2>&1; then
      exec flock "$LOCKFILE" bash "$ROOT/scripts/check.sh" "$@"
    fi
    unset GHOST_CHECK_LOCKED
  fi
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/ghost-check.XXXXXX")"
LOG="$WORK/step.log"
trap 'rm -rf "$WORK"' EXIT

# Every test build invokes swiftc by name, including the ones in child processes.
if command -v swiftc >/dev/null 2>&1; then
  printf '#!/bin/bash\nexec %q -j 2 "$@"\n' "$(command -v swiftc)" > "$WORK/swiftc"
  chmod 700 "$WORK/swiftc"
  export PATH="$WORK:$PATH"
fi

report() { # report "name" exit-code seconds logfile
  if [ "$2" = 0 ]; then
    printf 'PASS  %s (%ds)\n' "$1" "$3"
  else
    printf 'FAIL  %s (exit %d, %ds). Last lines of its output:\n' "$1" "$2" "$3"
    tail -n 40 "$4" | sed 's/^/      /'
    exit "$2"
  fi
}

step() { # step "name" command...   runs now, in the foreground
  local name="$1" start=$SECONDS code=0
  shift
  if [ "${1:-}" = --live ]; then
    shift
    "$@" 2>&1 | tee "$LOG" || code=$?
  else
    "$@" >"$LOG" 2>&1 || code=$?
  fi
  report "$name" "$code" $((SECONDS - start)) "$LOG"
}

# `claude plugin validate . --strict` must pass, with two known exceptions. It warns that claude.ai (the web app) refuses
# a plugin with files in bin/. Claude Code loads bin/ and puts it on the Bash tool's PATH, which is how the skill runs
# ghost-fork, so that one warning is allowed (coordinator decision 2026-12-10, commit 3c37705: Ghost Intel is a Claude Code
# plugin, not a claude.ai one). It also warns that the
# plugin does not load the root CLAUDE.md: that guide is for people and agents working on this repo. Any other warning or error fails.
validate() {
  local out code=0
  out="$(claude plugin validate . --strict --json)" || code=$?
  printf '%s\n' "$out"
  [ "$code" = 0 ] && return 0
  printf '%s' "$out" | python3 -I -c '
import json, sys
d = json.load(sys.stdin)
problems = []
def walk(x):
    if isinstance(x, dict):
        for key in ("errors", "warnings"):
            for p in x.get(key) or []:
                problems.append((key, p))
        for k, v in x.items():
            if k not in ("errors", "warnings", "directory", "advice"):
                walk(v)
    elif isinstance(x, list):
        for v in x:
            walk(v)
walk(d)
known = (("bin", "bin/ folder"), ("root", "CLAUDE.md at the plugin root is not loaded as project context"))
other = [p for key, p in problems if key != "warnings" or not any(p.get("path") == at and says in p.get("message", "") for at, says in known)]
findings = (d.get("directory") or {}).get("findings") or []      # e.g. ICON_MISSING lives here, not under warnings
print("problems: %d, allowed warnings: %d, other: %d, directory findings: %d" % (len(problems), len(problems) - len(other), len(other), len(findings)))
sys.exit(1 if other or findings or not problems else 0)'
}

SLOWEST="$WORK/slowest.txt"
step "lint and types    python3 -I scripts/static_check.py" python3 -I scripts/static_check.py
step "window build      bash window/build.sh" bash window/build.sh
GHOST_TEST_WINDOW_BIN="$ROOT/window/ghost" step "python tests      python3 scripts/run_tests.py (every test discovered in tests/, in parallel)" \
  --live python3 scripts/run_tests.py --slowest-to "$SLOWEST"
step "proof gate        bash scripts/ghost-proof gate (memory must cover and predict the author; re-runs only when learning files changed)" \
  bash scripts/ghost-proof gate
step "window logic      bash window/test.sh" bash window/test.sh
step "plugin hooks      bash tests/hooks_test.sh" bash tests/hooks_test.sh
step "bench selftest    python3 bench/selftest.py" python3 bench/selftest.py
if command -v claude >/dev/null 2>&1; then
  step "plugin manifest   claude plugin validate . --strict (exit 0, or exit 1 on the two accepted warnings only)" validate
else
  echo "SKIP  plugin manifest (claude is not on PATH, so claude plugin validate cannot run)"
fi
echo "10 slowest Python test files (seconds):"
cat "$SLOWEST"
echo "ALL CHECKS PASSED"
