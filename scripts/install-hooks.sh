#!/bin/sh
# install-hooks.sh --target <claude config folder> [--dry-run] [--recover-only]
# Installs Ghost Intel hooks into --target with a durable journal, atomic writes, and exact undo.
# Never guesses ~/.claude, never flips global hook switches, and never touches hooks it did not write.
exec "${GHOST_PYTHON:-python3}" -I "$(cd "$(dirname "$0")" && pwd -P)/hooks_install.py" install "$@"
