#!/bin/sh
# uninstall.sh --target <claude config folder>   removes an install made by the older plug/install.sh (--target is required: it never guesses)
exec "${GHOST_PYTHON:-python3}" -I "$(cd "$(dirname "$0")" && pwd -P)/remove_plug.py" uninstall "$@"
