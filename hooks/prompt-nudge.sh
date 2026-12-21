#!/bin/bash
# UserPromptSubmit hook: "a new request started". Writes the time into this session's marker file, which
# fork-nudge.sh compares with the last `ghost-fork ask`, and adds one row {time, session, project} to prompt-times.jsonl in the
# state folder (only when that folder already exists) so ghost-score knows when each request began and which sessions ran with
# Ghost Intel. The message itself is never read, judged or stored.
# Prints nothing, never blocks a prompt, always exits 0. Off: GHOST_TRIGGER=off or GHOST_NUDGE=0.
[ "${GHOST_NUDGE:-1}" = "0" ] && exit 0
[ "${GHOST_TRIGGER:-}" = "off" ] && exit 0
# The Ghost Intel folder: GHOST_HOME when it is set (a from-source clone), else the folder above this script (the plugin).
home="${GHOST_HOME:-}"
[ -n "$home" ] || case "$0" in */*) home="${0%/*}/.." ;; *) home=.. ;; esac
[ -x "$home/bin/ghost-fork" ] || exit 0
[ -t 0 ] && exit 0
export LC_ALL=C

# one pass over the input, never held in a variable: grep keeps only the "session_id" and "cwd" fields. A quote inside the message
# is escaped (\"), so the message cannot stand in for either field; the first of each wins.
fields="$(grep -oE '"(session_id|cwd)"[[:space:]]*:[[:space:]]*"(\\.|[^"\\])*"' 2>/dev/null | head -n 8)"
session="$(printf '%s\n' "$fields" | grep -m 1 '^"session_id"')"
session="${session%\"}"
session="${session##*\"}"
session="${session//[!A-Za-z0-9_-]/}"
[ -n "$session" ] || exit 0

base="${TMPDIR:-/tmp}"
folder="${base%/}/ghost-intel-request"
mkdir -p -m 700 "$folder" 2>/dev/null
[ -d "$folder" ] && [ -O "$folder" ] && [ ! -L "$folder" ] && [ ! -L "$folder/$session" ] || exit 0
now="$(date +%s)"
{ printf '%s\n' "$now" >"$folder/$session"; } 2>/dev/null

# the time row for ghost-score. Project: GHOST_PROJECT, else the base name of "cwd" (taken like session-start.sh does).
st="${GHOST_STATE:-}"
[ -n "$st" ] || st="$HOME/.vantis/ghost_state"
case "$st" in "~"/*) st="$HOME/${st#"~/"}" ;; esac
if [ -d "$st" ] && [ ! -L "$st/prompt-times.jsonl" ]; then
  name="${GHOST_PROJECT:-}"
  if [ -z "$name" ]; then
    dir="$(printf '%s\n' "$fields" | grep -m 1 '^"cwd"')"
    dir="${dir#*:}"
    dir="${dir#*\"}"
    dir="${dir%\"}"
    dir="${dir//\\\//\/}"
    dir="${dir%/}"
    name="${dir##*/}"
    name="${name//\\\"/\"}"
    name="${name//\\\\/\\}"
  fi
  name="$(printf '%s' "$name" | tr -d '\000-\037')"
  name="${name//\\/\\\\}"
  name="${name//\"/\\\"}"
  # kept small: past 1 MB (about 12,000 rows) the file becomes prompt-times.1.jsonl, replacing the older one, so at most 2 MB in all.
  # The size check, the move and the append run under a short lock (a folder made with mkdir, which only one hook can do at a time),
  # so two hooks can never both move the file and let the second wipe the first's rotated copy. A lock older than a minute is a dead
  # hook's: it is cleared. If the lock is not won within about 1 s the row is still added, only the rotation is skipped.
  umask 077                              # lane 36: what this hook makes in the state folder is the user's alone (600)
  lock="$st/.prompt-times.lock"
  have=0
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    if mkdir "$lock" 2>/dev/null; then have=1; break; fi
    [ -n "$(find "$lock" -maxdepth 0 -mmin +1 2>/dev/null)" ] && rmdir "$lock" 2>/dev/null
    sleep 0.05
  done
  if [ "$have" = 1 ] && [ -n "$(find "$st/prompt-times.jsonl" -size +1024k 2>/dev/null)" ] && [ ! -L "$st/prompt-times.1.jsonl" ]; then
    mv -f "$st/prompt-times.jsonl" "$st/prompt-times.1.jsonl" 2>/dev/null
  fi
  [ -L "$st/prompt-times.jsonl" ] || { printf '{"ts": %s, "session": "%s", "project": "%s"}\n' "$now" "$session" "$name" >>"$st/prompt-times.jsonl"; } 2>/dev/null   # lane 36: never through a link
  [ "$have" = 1 ] && rmdir "$lock" 2>/dev/null
fi
exit 0
