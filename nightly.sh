#!/bin/bash
# Vantis nightly job: the sleep. Tidies the Ghost memory. No model calls, local only.
# Run by hand:  bash nightly.sh      (--dry-run shows what it would do; to schedule it see launchd/README.md)
# The older Warmer job (survival check, retrain) is in nightly-warmer-old.sh.
set -euo pipefail
echo "== $(date) =="
exec "$(cd "$(dirname "$0")" && pwd -P)/bin/ghost-sleep" run "$@"
