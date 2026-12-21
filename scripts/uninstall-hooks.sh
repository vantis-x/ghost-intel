#!/bin/sh
# uninstall-hooks.sh --target <claude config folder>
# Removes Ghost Intel hooks installed by scripts/install-hooks.sh.
# Restores exact original bytes of settings.json when unchanged since install, or removes only our entries when edited.
exec "${GHOST_PYTHON:-python3}" -I "$(cd "$(dirname "$0")" && pwd -P)/hooks_install.py" uninstall "$@"
