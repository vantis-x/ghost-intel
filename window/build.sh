#!/bin/bash
# Builds the picker window. Swift + AppKit + WebKit only, no packages.
#   bash window/build.sh              writes window/ghost (git ignores it)
#   bash window/build.sh /abs/path    writes there instead (ghost/window.py builds into a cache folder this way)
set -euo pipefail
cd "$(dirname "$0")"
OUT="${1:-$(pwd)/ghost}"
swiftc -swift-version 5 -O -target arm64-apple-macos13 \
  Sources/Core/*.swift Sources/App/*.swift -o "$OUT" \
  -framework AppKit -framework WebKit
echo "built $OUT"
