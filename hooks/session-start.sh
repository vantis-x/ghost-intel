#!/bin/bash
# SessionStart hook: put the intent page into the session, then the standing rule (also when the page is empty or
# cannot be read; not when the trigger is off). No Ghost Intel set up = print nothing. Always exits 0.
# The Ghost Intel folder: GHOST_HOME when it is set (a from-source clone), else the folder above this script (the plugin).
home="${GHOST_HOME:-}"
[ -n "$home" ] || case "$0" in */*) home="${0%/*}/.." ;; *) home=.. ;; esac
[ -d "$home/bin" ] || exit 0

rule() {
  [ "${GHOST_NUDGE:-1}" != "0" ] && [ "${GHOST_TRIGGER:-}" != "off" ] && [ -x "$home/bin/ghost-fork" ] || return 0
  local away='If you got an away answer, a late pick will wake you when it lands; do not poll.'
  [ "${GHOST_WAKE:-1}" != "0" ] || away='If you got an away answer, the wake is off: read the late pick with ghost-fork later before you say done.'
  printf '%s %s %s\n' 'Ghost Intel standing rule: in this order. (a) What the person asks for directly wins: "give me 10 variations of the background" = make 10, then ghost-fork show; no plan and no questions first. (b) When you face a choice that is the person'\''s intent (how it looks, reads, feels or is organised, in ANY kind of work: design, ads, copy, motion, code structure, file layout), show options instead of guessing, with ghost-fork ask or ghost-fork show (see the ghost-intel skill). Lines marked unsure mean ask; pages that already exist are past picks, not a reason to skip. (c) ghost-fork plan is a suggested starting set for a brand new page or app, not a required list (At most 8 forks for a new page or app, 3 for a change); its decided list names the intent line (id and why) that already answers a fork: build that part from the line and do not ask it. When you use a line from the intent page, say once in chat (never twice for the same line in one task): "Applied your intent: <line>". (d) Keep the speed rules: Edit and Write tools, cheap variants, first card fast, nothing unasked, one screenshot per change. When ghost-fork acts alone (action is act, no card shown), say in one line what it chose and that it can be undone.' "$away" 'After every note or change you apply: ghost-fork loopback with the result. Other cards when they fit: compare after changing a page, review after building a flow, rename, approve before a risky step, assign a failed check. Before you say a build is done: ghost-fork satisfied (Looks good, ship it), refine rounds until This is it, then end with the ghost-fork finish line.'
}

# The history seed (ghost/autoseed.py) is OFF unless GHOST_AUTOSEED is 1, true, yes or on (any case): with no setting, a session start
# opens nothing outside the state folder and the project. ghost/autoseed.py ON holds the same list.
seed_on() {
  case "$(printf '%s' "${GHOST_AUTOSEED:-}" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:]')" in 1|true|yes|on) return 0 ;; esac
  return 1
}

# On: when this project has no seed record yet, start the background seed and go on at once. Every file handle goes to /dev/null and
# the start itself runs in the background, so the hook returns as fast as before. (GHOST_TRIGGER is about the nudges only, not this.)
autoseed() {
  seed_on && [ -x "$home/bin/ghost-fork" ] && [ -n "$name" ] || return 0
  # nothing to start when this project is recorded AND the one-time move of lane 8 history to the general context has run (one stat each)
  [ -n "$key" ] && [ -e "$st/seeds/$key.json" ] && [ -e "$st/seeds/_migrated-lane10.json" ] && return 0
  ("$home/bin/ghost-fork" autoseed --project "$name" --dir "$dir" </dev/null >/dev/null 2>&1 &)
  return 0
}

# Off, and this project has no seed record: say ONE line, once per project, that the seed exists and how to try it. Said only when its
# mark (<state>/notices/seed-<the project's key>, made private and only if it is not there yet) could be written, so it is never said
# twice, and two projects never share a mark: the key is one per project, however its name is spelled.
seed_notice() {
  seed_on || [ -z "$name" ] || [ -z "$mark" ] || [ ! -x "$home/bin/ghost-fork" ] || [ ! -d "$st" ] || [ -e "$st/seeds/$key.json" ] && return 0
  # never through a link: a notices folder that is a link is refused, and set -C makes the file with O_EXCL, which no link passes
  (umask 077; set -C; { [ -d "$st/notices" ] || mkdir "$st/notices"; } && [ ! -L "$st/notices" ] \
    && : > "$st/notices/$mark") 2>/dev/null || return 0
  local q
  q="$(printf '%s' "$name" | sed "s/'/'\\\\''/g")"
  case "$name" in *[!A-Za-z0-9._-]*) q="'$q'" ;; esac
  printf '%s\n' "Ghost Intel (tell the person once): the history seed is off. When on, it reads this project's UI commits of the last 90 days and its notes files (on its first run also up to 8 other recent projects and your user-level CLAUDE.md) and asks your model which note quotes are about looks. See what it would add, saving nothing: ghost-fork seed --project $q --dry-run in the project folder (it asks the model too; add --no-notes for git only). Turn it on with GHOST_AUTOSEED=1, or run that command once without --dry-run."
}

input=""
[ -t 0 ] || input="$(cat 2>/dev/null)"
st="${GHOST_STATE:-}"
[ -n "$st" ] || st="$HOME/.vantis/ghost_state"
case "$st" in "~"/*) st="$HOME/${st#"~/"}" ;; esac
# One Python start answers what the hook needs about this session (ghost/page.py session): the project's name and folder as the hook's
# JSON says them, its key (ghost/memory.py makes every key: this hook cleans no name), the name of its notice mark, then the page.
session() {
  [ -x "$home/bin/ghost-page" ] && printf '%s' "$input" | "$home/bin/ghost-page" session 2>/dev/null
}

session | {
  name="" dir="" key="" mark="" page=""
  IFS= read -r -d '' name && IFS= read -r -d '' dir && IFS= read -r -d '' key && IFS= read -r -d '' mark && page="$(cat)"
  if [ -z "$key" ]; then
    # no answer (a ghost-page that has no session command, or none): the folder as the JSON spells it and that page; with no key,
    # ghost-fork autoseed looks for the record itself and no notice is said
    dir="$(printf '%s' "$input" | grep -oE '"cwd"[[:space:]]*:[[:space:]]*"(\\.|[^"\\])*"' 2>/dev/null | head -n 1)"
    dir="${dir#*:}"
    dir="${dir#*\"}"
    dir="${dir%\"}"
    dir="${dir//\\\//\/}"
    [ -n "$dir" ] || dir="${CLAUDE_PROJECT_DIR:-$PWD}"
    name="${GHOST_PROJECT:-}"
    [ -n "$name" ] || name="$(basename -- "$dir" 2>/dev/null)"
    mark="" page=""
    if [ -n "$name" ] && [ -x "$home/bin/ghost-page" ]; then
      page="$("$home/bin/ghost-page" print --project "$name" 2>/dev/null </dev/null)" || page=""
    fi
  fi
  autoseed
  [ -n "$page" ] && printf '%s\n' "$page"
  seed_notice
  rule
}
exit 0
