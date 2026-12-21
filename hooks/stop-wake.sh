#!/bin/bash
# Stop hook, run in the BACKGROUND (hooks.json: async + asyncRewake). When the agent's turn ends and it was told "away" at a choice,
# wait for the person's late pick and exit 2 with the change as the message: Claude Code then wakes the same session with it.
# Cheap exit: a transcript with no `ghost-fork later --fork-id` line in it = exit 0 after one grep, no Python. Once the transcript has
# an away answer Python starts on every Stop (it checks whether that pick is still unread and exits 0 at once if not). GHOST_WAKE=0
# turns it off; the agent can still run `ghost-fork later`.
# Exit 2 is the wake code, so hooks.json must not wrap this in `|| exit 0`. THIS script is the only place that makes a 2: wake.py
# exits 42 for a wake, and every other code of it (python's own 2 for an unreadable script or a bad command line included) becomes 0.
# See docs/wake.md.
[ "${GHOST_WAKE:-1}" = "0" ] && exit 0
home="${GHOST_HOME:-}"
[ -n "$home" ] || case "$0" in */*) home="${0%/*}/.." ;; *) home=.. ;; esac
case "$home" in "~") home="$HOME" ;; "~/"*) home="$HOME/${home#\~/}" ;; esac
[ -r "$home/ghost/wake.py" ] || exit 0

input=""
[ -t 0 ] || input="$(cat 2>/dev/null)"
t="$(printf '%s' "$input" | grep -oE '"transcript_path"[[:space:]]*:[[:space:]]*"(\\.|[^"\\])*"' 2>/dev/null | head -n 1)"
t="${t#*:}"
t="${t#*\"}"
t="${t%\"}"
[ -n "$t" ] || exit 0
case "$t" in
  *\\*) ;;      # a JSON escape (é, \", \\ ...): Python decodes the path, and runs the same checks itself
  *)
    case "$t" in "~/"*) t="$HOME/${t#\~/}" ;; esac
    [ -f "$t" ] || exit 0
    # an away answer always says how to read its pick; no such line in this session's transcript = nothing to wait for
    grep -qF -- 'ghost-fork later --fork-id' "$t" 2>/dev/null || exit 0
    ;;
esac

py="${GHOST_PYTHON:-}"
case "$py" in "~") py="$HOME" ;; "~/"*) py="$HOME/${py#\~/}" ;; esac
[ -n "${GHOST_PYTHON:-}" ] && export GHOST_PYTHON="$py"      # wake.py hands it on to bin/ghost-fork, which does not expand ~
[ -n "$py" ] || { py="$home/.venv/bin/python"; [ -x "$py" ] || py=python3; }
command -v "$py" >/dev/null 2>&1 || exit 0
"$py" -I "$home/ghost/wake.py" <<<"$input" &
pid=$!
trap 'kill "$pid" 2>/dev/null; exit 0' TERM HUP INT
wait "$pid"
[ $? -eq 42 ] && exit 2
exit 0
