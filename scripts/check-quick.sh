#!/bin/bash
export GHOST_FEEDBACK=0 GHOST_FEEDBACK_TEST=1
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"

if [ -z "${GHOST_CHECK_LOCKED:-}" ] && [ "${GHOST_CHECK_LOCK:-1}" != "0" ]; then
  LOCKFILE="/tmp/ghost-intel-check-$(id -u).lock"
  if (: >>"$LOCKFILE") 2>/dev/null; then
    export GHOST_CHECK_LOCKED=1
    if command -v lockf >/dev/null 2>&1; then
      exec lockf -k "$LOCKFILE" bash "$ROOT/scripts/check-quick.sh" "$@"
    elif command -v flock >/dev/null 2>&1; then
      exec flock "$LOCKFILE" bash "$ROOT/scripts/check-quick.sh" "$@"
    fi
    unset GHOST_CHECK_LOCKED
  fi
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/ghost-check.XXXXXX")"
LOG="$WORK/step.log"
trap 'rm -rf "$WORK"' EXIT

step() {
  local name="$1" start=$SECONDS code=0
  shift
  "$@" >"$LOG" 2>&1 || code=$?
  if [ "$code" != 0 ]; then
    printf 'FAIL  %s (exit %d, %ds). Last lines of its output:\n' "$name" "$code" "$((SECONDS - start))"
    tail -n 40 "$LOG" | sed 's/^/      /'
    exit "$code"
  fi
  printf 'PASS  %s (%ds)\n' "$name" "$((SECONDS - start))"
}

step "test selection    python3 scripts/run_tests.py --quick-list" python3 -I scripts/run_tests.py --quick-list "$WORK/only"
extra="$(cat "$LOG")"
if [ ! -s "$WORK/only" ]; then
  bash scripts/check.sh "$@"
  exit
fi

if command -v swiftc >/dev/null 2>&1; then
  printf '#!/bin/bash\nexec %q -j 2 "$@"\n' "$(command -v swiftc)" > "$WORK/swiftc"
  chmod 700 "$WORK/swiftc"
  export PATH="$WORK:$PATH"
fi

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
findings = (d.get("directory") or {}).get("findings") or []
print("problems: %d, allowed warnings: %d, other: %d, directory findings: %d" % (len(problems), len(problems) - len(other), len(other), len(findings)))
sys.exit(1 if other or findings or not problems else 0)'
}

step "lint and types    python3 -I scripts/static_check.py" python3 -I scripts/static_check.py
step "window build      bash window/build.sh" bash window/build.sh
GHOST_TEST_WINDOW_BIN="$ROOT/window/ghost" step "python tests      python3 scripts/run_tests.py --only" \
  python3 -I scripts/run_tests.py --only "$WORK/only"
cat "$LOG"
if [[ "$extra" = *proof* ]]; then
  step "proof gate        bash scripts/ghost-proof gate" bash scripts/ghost-proof gate
fi
step "window logic      bash window/test.sh" bash window/test.sh
if [[ "$extra" = *hooks* ]]; then
  step "plugin hooks      bash tests/hooks_test.sh" bash tests/hooks_test.sh
fi
step "bench selftest    python3 bench/selftest.py" python3 bench/selftest.py
if command -v claude >/dev/null 2>&1; then
  step "plugin manifest   claude plugin validate . --strict (exit 0, or exit 1 on the two accepted warnings only)" validate
else
  echo "SKIP  plugin manifest (claude is not on PATH, so claude plugin validate cannot run)"
fi
echo "ALL CHECKS PASSED"
