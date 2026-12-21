#!/bin/bash
# shellcheck disable=SC2317,SC2329  # file-wide: the small helpers are called by name through ok(), no() and quiet()
# bash tests/hooks_test.sh  -  the plugin layout and its four hooks. Everything happens in a throwaway folder.
# No Claude, no window, no model call.
export GHOST_FEEDBACK=0 GHOST_FEEDBACK_TEST=1
PLUG="$(cd "$(dirname "$0")/.." && pwd -P)"   # the plugin root (this repo)
ROOT="$(mktemp -d "${TMPDIR:-/tmp}/ghost_state_plugtest.XXXXXX")" || exit 1
trap 'rm -rf "$ROOT"' EXIT
export HOME="$ROOT/home" TMPDIR="$ROOT/tmp"   # nothing here can reach a real config folder
mkdir -p "$HOME" "$TMPDIR"
unset GHOST_HOME GHOST_PROJECT GHOST_NUDGE GHOST_TRIGGER GHOST_STRICT GHOST_PYTHON CLAUDE_PROJECT_DIR CLAUDE_CONFIG_DIR CLAUDE_PLUGIN_ROOT
export GHOST_AUTOSEED=0   # the background history seed is tested on its own (tests/test_autoseed.py), never left running here
PASS=0 FAIL=0
ok() { # ok "what" command...
  local what="$1"
  shift
  if "$@" >/dev/null 2>&1; then PASS=$((PASS + 1)); echo "ok   $what"; else FAIL=$((FAIL + 1)); echo "FAIL $what"; fi
}
no() { ! "$@"; }
same() { cmp -s "$1" "$2"; }
eq() { [ "$1" = "$2" ]; }
has() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }
snapshot() { (cd "$1" && find . | sort && find . -type f -exec shasum {} + | sort); }
count() { grep -o "$2" "$1" | wc -l | tr -d ' '; }

# ---- the older settings.json install (scripts/old-plug): kept so an install made before the plugin can be removed
OLD="$PLUG/scripts/old-plug"   # ships only the remover (uninstall.sh)
# an install exactly as the old plug/install.sh made it: a test fixture, not a shipped way to install
oldinstall() { python3 -I "$PLUG/tests/fixtures/old_plug_install.py" install "$@"; }
ok "the shipped old-plug folder has no installer" eq "$(ls "$OLD" | tr '\n' ' ')" "remove_plug.py uninstall.sh "
ok "the shipped remover refuses to install" no python3 -I "$OLD/remove_plug.py" install --target "$ROOT/never"
ok "and wrote nothing" test ! -e "$ROOT/never"
T="$ROOT/claude config"   # a space in the path on purpose
mkdir -p "$T/skills/other"
echo theirs >"$T/skills/other/SKILL.md"
printf '{\n    "model": "x",  "note": "caf\xc3\xa9",\n    "hooks": {\n      "PreToolUse": [ {"matcher": "Bash", "hooks": [{"type":"command","command":"their-guard.sh"}]} ],\n      "Stop": [ {"hooks": [{"type":"command","command":"their-stop.sh"}]} ]\n    }\n}' >"$T/settings.json"
chmod 640 "$T/settings.json"
cp "$T/settings.json" "$ROOT/original.json"
BEFORE="$(snapshot "$T")"

ok "no --target is refused" no oldinstall
ok "empty --target is refused" no oldinstall --target ""
ok "uninstall needs --target" no bash "$OLD/uninstall.sh"
ok "nothing was written to HOME" eq "$(ls -A "$HOME")" ""

# shellcheck disable=SC2034  # read inside the quoted eval below
DRY="$(oldinstall --target "$T" --dry-run)"
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "dry run shows all hooks" eval 'has "$DRY" session-start.sh && has "$DRY" fork-nudge.sh && has "$DRY" prompt-nudge.sh'
ok "dry run writes nothing" eq "$(snapshot "$T")" "$BEFORE"

ok "install" oldinstall --target "$T"
ok "skill copied" same "$PLUG/skills/ghost-intel/SKILL.md" "$T/skills/ghost-intel/SKILL.md"
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "their hooks survive" eval 'grep -q their-guard.sh "$T/settings.json" && grep -q their-stop.sh "$T/settings.json"'
ok "backup is the old file" same "$ROOT/original.json" "$T/settings.json.ghost-intel.bak"
ok "file mode kept" eq "$(stat -f %Lp "$T/settings.json" 2>/dev/null || stat -c %a "$T/settings.json")" 640
cp "$T/settings.json" "$ROOT/once.json"
ok "install again" oldinstall --target "$T"
ok "twice = no change" same "$ROOT/once.json" "$T/settings.json"
ok "one session-start entry" eq "$(count "$T/settings.json" session-start.sh)" 1
ok "one nudge entry" eq "$(count "$T/settings.json" fork-nudge.sh)" 1
ok "one prompt entry" eq "$(count "$T/settings.json" prompt-nudge.sh)" 1
ok "the nudge matches Bash too" grep -q '"Write|Edit|Bash"' "$T/settings.json"
ok "backup still the old file" same "$ROOT/original.json" "$T/settings.json.ghost-intel.bak"

# shellcheck disable=SC2034  # read inside the quoted eval lines below
CMD="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["hooks"]["SessionStart"][0]["hooks"][0]["command"])' "$T/settings.json")"
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "installed command runs from a path with spaces" eval 'echo "{}" | sh -c "$CMD"'

ok "uninstall" bash "$OLD/uninstall.sh" --target "$T"
ok "settings.json restored byte for byte" same "$ROOT/original.json" "$T/settings.json"
ok "folder exactly as before" eq "$(snapshot "$T")" "$BEFORE"
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "removed script never blocks" eval 'echo "{}" | sh -c "$CMD"'

# install, change settings, install again, uninstall = the very first file back
change() { python3 -I -c 'import json,sys
p=sys.argv[1]; s=json.load(open(p)); s["added_later"]=True
s.setdefault("hooks",{}).setdefault("SessionStart",[]).append({"hooks":[{"type":"command","command":"their-later.sh"}]})
json.dump(s,open(p,"w"))' "$1"; }
oldinstall --target "$T" >/dev/null
change "$T/settings.json"
cp "$T/settings.json" "$ROOT/changed.json"
AGAIN="$(oldinstall --target "$T")"
ok "a second install keeps the first backup" same "$ROOT/original.json" "$T/settings.json.ghost-intel.bak"
ok "and says so" has "$AGAIN" "Kept the existing backup"
GONE="$(bash "$OLD/uninstall.sh" --target "$T")"
ok "install, change, install, uninstall = the very first file" same "$ROOT/original.json" "$T/settings.json"
ok "backup removed after the exact restore" test ! -e "$T/settings.json.ghost-intel.bak"
ok "the changed settings are saved aside" same "$ROOT/changed.json" "$T/settings.json.ghost-intel.before-uninstall"
ok "and uninstall says where" has "$GONE" "settings.json.ghost-intel.before-uninstall"
rm "$T/settings.json.ghost-intel.before-uninstall"

# the same when the second install itself has to write (one of our hooks was taken out in between)
oldinstall --target "$T" >/dev/null
python3 -I -c 'import json,sys
p=sys.argv[1]; s=json.load(open(p)); del s["hooks"]["SessionStart"]; s["added_later"]=True; json.dump(s,open(p,"w"))' "$T/settings.json"
oldinstall --target "$T" >/dev/null
ok "a rewriting reinstall keeps the first backup" same "$ROOT/original.json" "$T/settings.json.ghost-intel.bak"
bash "$OLD/uninstall.sh" --target "$T" >/dev/null
ok "and the first file comes back" same "$ROOT/original.json" "$T/settings.json"
ok "with the later change saved aside" grep -q added_later "$T/settings.json.ghost-intel.before-uninstall"
rm "$T/settings.json.ghost-intel.before-uninstall"

# no settings.json at first: a later install must not invent a backup that holds our hooks
N0="$ROOT/nosettings"
oldinstall --target "$N0" >/dev/null
change "$N0/settings.json"
oldinstall --target "$N0" >/dev/null
ok "no first file, no backup" test ! -e "$N0/settings.json.ghost-intel.bak"
bash "$OLD/uninstall.sh" --target "$N0" >/dev/null
ok "their later edits stay" grep -q their-later.sh "$N0/settings.json"
ok "ours are gone" no grep -qE 'session-start.sh|fork-nudge.sh|prompt-nudge.sh' "$N0/settings.json"

# an older leftover backup is kept and restored, and what was there before this install is not lost
L="$ROOT/leftover"
mkdir -p "$L"
echo '{"model":"older"}' >"$L/settings.json.ghost-intel.bak"
echo '{"model":"newer"}' >"$L/settings.json"
cp "$L/settings.json.ghost-intel.bak" "$ROOT/older.json"
oldinstall --target "$L" >/dev/null
ok "an existing backup is not overwritten" same "$ROOT/older.json" "$L/settings.json.ghost-intel.bak"
bash "$OLD/uninstall.sh" --target "$L" >/dev/null
ok "it is what comes back" same "$ROOT/older.json" "$L/settings.json"
ok "and the newer settings are saved aside" grep -q newer "$L/settings.json.ghost-intel.before-uninstall"

# a backup that still runs the plug is not an original
O="$ROOT/oldbak"
mkdir -p "$O"
echo '{"model":"x"}' >"$O/settings.json"
oldinstall --target "$O" >/dev/null
cp "$O/settings.json" "$O/settings.json.ghost-intel.bak"
bash "$OLD/uninstall.sh" --target "$O" >/dev/null
ok "a backup holding our hooks is not restored" no grep -qE 'session-start.sh|fork-nudge.sh|prompt-nudge.sh' "$O/settings.json"
ok "and it is kept" test -f "$O/settings.json.ghost-intel.bak"

E="$ROOT/empty"
oldinstall --target "$E" >/dev/null
bash "$OLD/uninstall.sh" --target "$E" >/dev/null
ok "a folder that did not exist is gone again" test ! -e "$E"

B="$ROOT/broken"
mkdir -p "$B"
echo '{ not json' >"$B/settings.json"
BEFORE="$(snapshot "$B")"
ok "broken settings.json is refused" no oldinstall --target "$B"
ok "and left alone" eq "$(snapshot "$B")" "$BEFORE"

S="$ROOT/ownskill"
mkdir -p "$S/skills/ghost-intel"
echo mine >"$S/skills/ghost-intel/SKILL.md"
ok "someone's own ghost-intel skill is not overwritten" no oldinstall --target "$S"

# other spellings of the same folder, and a moved folder, with settings.json edited after install
edit() { python3 -I -c 'import json,sys
p=sys.argv[1]; s=json.load(open(p)); s["added_later"]=True; json.dump(s,open(p,"w"))' "$1"; }
gone_both() { [ ! -e "$1" ] && [ ! -e "$2" ]; }
ours() { grep -cE 'session-start.sh|fork-nudge.sh|prompt-nudge.sh' "$1"; }
V="$ROOT/Proj"
mkdir -p "$V"
echo '{"model":"x"}' >"$V/settings.json"
ln -s "$V" "$ROOT/link"
oldinstall --target "$V" >/dev/null
edit "$V/settings.json"
oldinstall --target "$ROOT/link" >/dev/null
ok "reinstall through a symlink adds no duplicates" eq "$(count "$V/settings.json" session-start.sh) $(count "$V/settings.json" fork-nudge.sh)" "1 1"
ok "uninstall through a symlink" bash "$OLD/uninstall.sh" --target "$ROOT/link"
ok "leaves no hook behind" eq "$(ours "$V/settings.json")" 0
if [ -e "$ROOT/PROJ" ]; then # a disk that ignores letter case
  oldinstall --target "$V" >/dev/null
  edit "$V/settings.json"
  oldinstall --target "$ROOT/PROJ" >/dev/null
  ok "other letter case adds no duplicates" eq "$(count "$V/settings.json" session-start.sh)" 1
  bash "$OLD/uninstall.sh" --target "$ROOT/PROJ" >/dev/null
  ok "other letter case leaves no hook behind" eq "$(ours "$V/settings.json")" 0
fi
oldinstall --target "$V" >/dev/null
edit "$V/settings.json"
mv "$V" "$ROOT/moved"
oldinstall --target "$ROOT/moved" >/dev/null
ok "reinstall after a move: one entry each" eq "$(count "$ROOT/moved/settings.json" session-start.sh) $(count "$ROOT/moved/settings.json" fork-nudge.sh)" "1 1"
ok "and it points at the new folder" no grep -q "$V/ghost-intel-plug" "$ROOT/moved/settings.json"
mv "$ROOT/moved" "$ROOT/moved2"
ok "uninstall after a move" bash "$OLD/uninstall.sh" --target "$ROOT/moved2"
ok "leaves no hook behind after a move" eq "$(ours "$ROOT/moved2/settings.json")" 0
ok "and no plug folders" gone_both "$ROOT/moved2/ghost-intel-plug" "$ROOT/moved2/skills"

H="$ROOT/handedit"
oldinstall --target "$H" >/dev/null
sed 's/fork-nudge.sh || exit 0/fork-nudge.sh || true/' "$H/settings.json" >"$ROOT/h.json" && cp "$ROOT/h.json" "$H/settings.json"
BEFORE="$(snapshot "$H")"
ok "a hook the person rewrote: uninstall refuses" no bash "$OLD/uninstall.sh" --target "$H"
ok "and changes nothing" eq "$(snapshot "$H")" "$BEFORE"

# files the person edited are theirs
K="$ROOT/kept"
oldinstall --target "$K" >/dev/null
echo "my skill line" >>"$K/skills/ghost-intel/SKILL.md"
echo "# my script line" >>"$K/ghost-intel-plug/hooks/fork-nudge.sh"
AGAIN="$(oldinstall --target "$K")"
ok "reinstall keeps an edited skill" grep -q "my skill line" "$K/skills/ghost-intel/SKILL.md"
ok "reinstall keeps an edited hook script" grep -q "my script line" "$K/ghost-intel-plug/hooks/fork-nudge.sh"
ok "and says so" has "$AGAIN" "Kept "
GONE="$(bash "$OLD/uninstall.sh" --target "$K")"
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "uninstall keeps the edited files" eval 'grep -q "my skill line" "$K/skills/ghost-intel/SKILL.md" && grep -q "my script line" "$K/ghost-intel-plug/hooks/fork-nudge.sh"'
ok "and says so" has "$GONE" "Kept "
ok "a later install refuses to overwrite them" no oldinstall --target "$K"
rm "$K/skills/ghost-intel/SKILL.md"
ok "also when only the script is left" no oldinstall --target "$K"
ok "script still theirs" grep -q "my script line" "$K/ghost-intel-plug/hooks/fork-nudge.sh"

# reinstall after a hand edit of our hook command
R="$ROOT/rewrite"
oldinstall --target "$R" >/dev/null
sed 's/"command": "bash \(.*fork-nudge\)/"command": "GHOST_NUDGE=0 bash \1/' "$R/settings.json" >"$ROOT/r.json" && cp "$ROOT/r.json" "$R/settings.json"
ok "(the hand edit took)" grep -q "GHOST_NUDGE=0 bash" "$R/settings.json"
AGAIN="$(oldinstall --target "$R")"
ok "reinstall after a hand edit adds no second nudge" eq "$(count "$R/settings.json" fork-nudge.sh)" 1
ok "keeps the edit" same "$ROOT/r.json" "$R/settings.json"
ok "and says so" has "$AGAIN" "Kept your edited PreToolUse hook"

# files that were there before the first install are not ours
P="$ROOT/precopied"
mkdir -p "$P/skills/ghost-intel" "$P/ghost-intel-plug/hooks"
cp "$PLUG/skills/ghost-intel/SKILL.md" "$P/skills/ghost-intel/"
cp "$PLUG/hooks/session-start.sh" "$P/ghost-intel-plug/hooks/"
echo '{}' >"$P/settings.json"
echo "older backup" >"$P/settings.json.ghost-intel.bak"
oldinstall --target "$P" >/dev/null
oldinstall --target "$P" >/dev/null
bash "$OLD/uninstall.sh" --target "$P" >/dev/null
ok "a skill copied in by hand survives uninstall" same "$PLUG/skills/ghost-intel/SKILL.md" "$P/skills/ghost-intel/SKILL.md"
ok "a script copied in by hand survives uninstall" same "$PLUG/hooks/session-start.sh" "$P/ghost-intel-plug/hooks/session-start.sh"
ok "the script install did add is gone" test ! -e "$P/ghost-intel-plug/hooks/fork-nudge.sh"
ok "a backup that was already there is not deleted" test -f "$P/settings.json.ghost-intel.bak"

U="$ROOT/dryun"
oldinstall --target "$U" >/dev/null
BEFORE="$(snapshot "$U")"
ok "uninstall has no --dry-run: refused" no bash "$OLD/uninstall.sh" --target "$U" --dry-run
ok "and nothing changed" eq "$(snapshot "$U")" "$BEFORE"


# ---- the plugin layout: what Claude Code reads when the plugin is installed
J() { python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2], {"d": d}))' "$@"; }
ok "plugin.json name" eq "$(J "$PLUG/.claude-plugin/plugin.json" 'd["name"]')" ghost-intel
ok "plugin.json version" eq "$(J "$PLUG/.claude-plugin/plugin.json" 'd["version"]')" 0.1.0
ok "plugin.json names its license, repository and author" eq "$(J "$PLUG/.claude-plugin/plugin.json" 'all(d.get(k) for k in ("license","repository","author","description"))')" True
ok "the marketplace is called ghost-intel" eq "$(J "$PLUG/.claude-plugin/marketplace.json" 'd["name"]')" ghost-intel
ok "it lists one plugin, this folder" eq "$(J "$PLUG/.claude-plugin/marketplace.json" '[(p["name"], p["source"]) for p in d["plugins"]]')" "[('ghost-intel', './')]"
ok "marketplace and plugin versions agree" eq "$(J "$PLUG/.claude-plugin/marketplace.json" 'd["plugins"][0]["version"]')" "$(J "$PLUG/.claude-plugin/plugin.json" 'd["version"]')"
ok "pyproject version agrees" grep -qx 'version = "0.1.0"' "$PLUG/pyproject.toml"
ok "nothing but the manifests and the icon in .claude-plugin" eq "$(ls "$PLUG/.claude-plugin" | tr '\n' ' ')" "icon.png marketplace.json plugin.json "
ok "the skill is where plugins keep skills" grep -qx 'name: ghost-intel' "$PLUG/skills/ghost-intel/SKILL.md"
ok "the skill calls ghost-fork by name (bin/ is on PATH)" grep -q '^ghost-fork ask --project' "$PLUG/skills/ghost-intel/SKILL.md"
ok "the skill no longer needs GHOST_HOME" no grep -q GHOST_HOME "$PLUG/skills/ghost-intel/SKILL.md"
for c in ghost-fork ghost-page ghost-sleep; do
  ok "bin/$c is there and runnable" test -x "$PLUG/bin/$c"
done
ok "hooks.json has exactly the four events" eq "$(J "$PLUG/hooks/hooks.json" 'sorted(d["hooks"])')" "['PreToolUse', 'SessionStart', 'Stop', 'UserPromptSubmit']"
for pair in SessionStart:session-start:10 UserPromptSubmit:prompt-nudge:5 PreToolUse:fork-nudge:5; do
  IFS=: read -r ev script secs <<<"$pair"
  # shellcheck disable=SC2016  # the literal ${CLAUDE_PLUGIN_ROOT} is what Claude Code expands
  want='bash "${CLAUDE_PLUGIN_ROOT}/hooks/'"$script"'.sh" || exit 0'
  ok "$ev runs hooks/$script.sh from the plugin root" eq "$(J "$PLUG/hooks/hooks.json" "[h['command'] for g in d['hooks']['$ev'] for h in g['hooks']]")" "['$want']"
  ok "$ev timeout is $secs s" eq "$(J "$PLUG/hooks/hooks.json" "[h['timeout'] for g in d['hooks']['$ev'] for h in g['hooks']]")" "[$secs]"
  ok "hooks/$script.sh is there" test -f "$PLUG/hooks/$script.sh"
done
ok "the nudge matches Write, Edit and Bash" eq "$(J "$PLUG/hooks/hooks.json" 'd["hooks"]["PreToolUse"][0]["matcher"]')" "Write|Edit|Bash"

# ---- the Stop hook that wakes the agent when a late pick arrives (lane 15; the long cases are in tests/test_wake.py)
WK="$ROOT/wake"
mkdir -p "$WK"
ok "Stop runs in the background and wakes on exit 2 (async, asyncRewake)" eq "$(J "$PLUG/hooks/hooks.json" "[(h['async'], h['asyncRewake'], h['type']) for g in d['hooks']['Stop'] for h in g['hooks']]")" "[(True, True, 'command')]"
ok "Stop has a long timeout (asyncRewake still enforces it)" eq "$(J "$PLUG/hooks/hooks.json" "[h['timeout'] >= 43200 for g in d['hooks']['Stop'] for h in g['hooks']]")" "[True]"
ok "hooks/stop-wake.sh is there and runnable" test -x "$PLUG/hooks/stop-wake.sh"
ok "Stop command does not swallow exit 2 (no || exit 0)" no grep -q 'stop-wake.sh" || exit 0' "$PLUG/hooks/hooks.json"
wakecmd() { J "$PLUG/hooks/hooks.json" "d['hooks']['Stop'][0]['hooks'][0]['command']"; }
# shellcheck disable=SC2016  # single quotes on purpose: sh -c expands the variables later
ok "Stop command with the plugin folder gone: exit 0" env CLAUDE_PLUGIN_ROOT="$ROOT/gone" sh -c "$(wakecmd)" </dev/null
# a real transcript: the agent's Bash call to ghost-fork, then its tool result (the away answer), as Claude Code writes them
printf '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t1","name":"Bash","input":{"command":"ghost-fork ask --project p a.html b.html"}}]}}\n{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t1","content":"{\\"action\\": \\"away\\", \\"later\\": \\"f1-aaaaaa\\", \\"why\\": \\"ghost-fork later --fork-id f1-aaaaaa\\"}"}]}}\n' >"$WK/t.jsonl"
printf '{"session_id":"w1","transcript_path":"%s"}' "$WK/t.jsonl" >"$WK/in.json"
printf '{"session_id":"w1","transcript_path":"%s"}' "$ROOT/no-such.jsonl" >"$WK/in-gone.json"
mkdir -p "$WK/state/later"
printf '{"fork_id":"f1-aaaaaa","project":"p","question":"q","change":true,"chosen_path":"/w/a.html"}' >"$WK/state/later/f1-aaaaaa.result.json"
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variables later
ok "no pending pick (a real transcript, state folder empty): Stop exits 0 at once, silent" eval 'out="$(GHOST_STATE="$WK/empty" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in.json" 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ -z "$out" ]'
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variables later
ok "a transcript that is missing: Stop exits 0, silent" eval 'out="$(GHOST_STATE="$WK/empty" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in-gone.json" 2>&1)"; rc=$?; [ "$rc" -eq 0 ] && [ -z "$out" ]'
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variables later
ok "GHOST_WAKE=0: Stop exits 0 and leaves the pick alone" eval 'GHOST_WAKE=0 GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in.json" && ! grep -q delivered_at "$WK/state/later/f1-aaaaaa.result.json"'
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variables later
ok "a pick that already arrived: the Stop command exits 2 and the message names the change" eval 'GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in.json" 2>"$WK/err.txt"; [ $? -eq 2 ] && grep -q "/w/a.html" "$WK/err.txt"'
ok "...and the pick was stamped delivered" grep -q delivered_at "$WK/state/later/f1-aaaaaa.result.json"
ok "...and nothing is left in the wake folder" eq "$(ls "$WK/state/wake" 2>/dev/null | wc -l | tr -d ' ')" 0
# python's own exit 2 (a bad command line, an unreadable script) must never wake the session
printf '#!/bin/sh\nexit 2\n' >"$WK/py2"
chmod +x "$WK/py2"
printf '{"fork_id":"f1-aaaaaa","project":"p","question":"q","change":true,"chosen_path":"/w/a.html"}' >"$WK/state/later/f1-aaaaaa.result.json"
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variables later
ok "a python that exits 2 by itself: Stop exits 0, not 2" eval 'GHOST_PYTHON="$WK/py2" GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in.json" >/dev/null 2>&1; [ $? -eq 0 ]'
# a pick that was already read (delivered) is not pending: exit 0, nothing left behind
ok "(the pick is unread again)" test -f "$WK/state/later/f1-aaaaaa.result.json"
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variables later
ok "a pick already read: Stop exits 0 and says nothing" eval 'GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in.json" >/dev/null 2>&1; GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in.json" >"$WK/out2.txt" 2>"$WK/err2.txt"; [ $? -eq 0 ] && [ ! -s "$WK/out2.txt" ] && [ ! -s "$WK/err2.txt" ]'

# lane 15c: what the second outside review found. Each runs the REAL Stop command from hooks.json (sh -c 'bash ...; ...').
unpend() { printf '{"fork_id":"f1-aaaaaa","project":"p","question":"q","change":true,"chosen_path":"/w/a.html"}' >"$WK/state/later/f1-aaaaaa.result.json"; }
alive_tree() { # alive_tree PID: is PID, or anything below it, still running?
  python3 -I -c 'import subprocess,sys
rows=[r.split() for r in subprocess.run(["ps","-A","-o","pid=,ppid=,stat="],capture_output=True,text=True).stdout.splitlines()]
kids={};stat={}
for f in rows:
    if len(f)>=3: kids.setdefault(f[1],[]).append(f[0]); stat[f[0]]=f[2]
todo=[sys.argv[1]]
while todo:
    p=todo.pop()
    if p in stat and not stat[p].startswith("Z"): sys.exit(0)
    todo+=kids.get(p,[])
sys.exit(1)' "$1"
}
gone_within() { # gone_within SECONDS PID
  n=$(( $1 * 10 )); while [ "$n" -gt 0 ]; do alive_tree "$2" || return 0; sleep 0.1; n=$((n-1)); done; return 1
}
mkdir -p "$WK/state/later"
printf '{"fork_id":"f9-waiting","project":"p","question":"q"}' >"$WK/state/later/f9-waiting.json"
WAKECMD="$(wakecmd)"
printf '{"session_id":"w1","transcript_path":"%s"}' "$WK/t9.jsonl" >"$WK/in9.json"
printf '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t9","name":"Bash","input":{"command":"ghost-fork ask --project p a.html b.html"}}]}}\n{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t9","content":"{\\"action\\": \\"away\\", \\"later\\": \\"f9-waiting\\", \\"why\\": \\"ghost-fork later --fork-id f9-waiting\\"}"}]}}\n' >"$WK/t9.jsonl"
rm -f "$WK/g3b.pid"
env GHOST_WAKE_POLL=0.05 GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" CMD="$WAKECMD" sh -c 'sh -c "$CMD" <"'"$WK/in9.json"'" >/dev/null 2>&1 & echo $! >"'"$WK/g3b.pid"'"'
sleep 0.3
G3B="$(cat "$WK/g3b.pid" 2>/dev/null)"
ok "the real Stop command started by a parent that already left: the wait ends by itself" gone_within 8 "$G3B"
ok "...and leaves nothing in the wake folder" eq "$(ls "$WK/state/wake" 2>/dev/null | wc -l | tr -d ' ')" 0
[ -n "$G3B" ] && kill -9 "$G3B" 2>/dev/null
rm -f "$WK/state/later/f9-waiting.json"

# a GHOST_PYTHON that starts with ~ is expanded for the wait and for the ghost-fork it starts
mkdir -p "$WK/home"
printf '#!/bin/sh\nexec python3 "$@"\n' >"$WK/home/my-py"
chmod +x "$WK/home/my-py"
unpend
ok "GHOST_PYTHON=~/my-py: the pick wakes (Stop exits 2)" eval 'HOME="$WK/home" GHOST_PYTHON="~/my-py" GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/in.json" >/dev/null 2>"$WK/err3.txt"; [ $? -eq 2 ] && grep -q "/w/a.html" "$WK/err3.txt"'

# ghost-fork run through a quoted path with spaces is still an away answer
printf '{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"tq","name":"Bash","input":{"command":"\\"/opt/plugin cache/ghost-intel/bin/ghost-fork\\" ask --project p a.html b.html"}}]}}\n{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"tq","content":"{\\"info\\": 1} {\\"action\\": \\"away\\", \\"later\\": \\"f1-aaaaaa\\", \\"why\\": \\"ghost-fork later --fork-id f1-aaaaaa\\"}"}]}}\n' >"$WK/tq.jsonl"
printf '{"session_id":"w1","transcript_path":"%s"}' "$WK/tq.jsonl" >"$WK/inq.json"
unpend
ok "a quoted ghost-fork path with spaces, and an away answer after another object on its line: Stop exits 2" eval 'GHOST_STATE="$WK/state" CLAUDE_PLUGIN_ROOT="$PLUG" sh -c "$(wakecmd)" <"$WK/inq.json" >/dev/null 2>"$WK/errq.txt"; [ $? -eq 2 ] && grep -q "/w/a.html" "$WK/errq.txt"'

# every hooks.json command, run the way Claude Code runs it, from a plugin copy whose path has a space
INST="$ROOT/plugin cache/ghost-intel/0.1.0"
mkdir -p "$INST"
cp -R "$PLUG/hooks" "$INST/hooks"
mkdir -p "$INST/bin"
printf '#!/bin/sh\necho "PAGE $*"\n' >"$INST/bin/ghost-page"
printf '#!/bin/sh\nexit 0\n' >"$INST/bin/ghost-fork"
chmod +x "$INST/bin/"*
hookcmd() { J "$PLUG/hooks/hooks.json" "d['hooks']['$1'][0]['hooks'][0]['command']"; }
for ev in SessionStart UserPromptSubmit PreToolUse; do
  # shellcheck disable=SC2016  # single quotes on purpose: bash -c expands the variables later
  ok "$ev command runs from a path with spaces, exit 0" env CLAUDE_PLUGIN_ROOT="$INST" sh -c "$(hookcmd "$ev")" </dev/null
  ok "$ev command with the plugin folder gone: exit 0" env CLAUDE_PLUGIN_ROOT="$ROOT/gone" sh -c "$(hookcmd "$ev")" </dev/null
done
# shellcheck disable=SC2034  # read inside the quoted eval below
SS="$(printf '{"session_id":"i1","cwd":"/work/my app"}' | CLAUDE_PLUGIN_ROOT="$INST" sh -c "$(hookcmd SessionStart)")"
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variable later
ok "the plugin's session start finds its own bin/ (no GHOST_HOME)" eval 'has "$SS" "PAGE print --project my app" && has "$SS" "Ghost Intel standing rule"'
printf '{"session_id":"i1","prompt":"x"}' | CLAUDE_PLUGIN_ROOT="$INST" sh -c "$(hookcmd UserPromptSubmit)"
ok "the plugin's prompt hook marks the request (no GHOST_HOME)" test -f "$TMPDIR/ghost-intel-request/i1"
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variable later
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variable later
ok "the plugin's nudge reminds on the first new page, never denies (no GHOST_HOME)" eval 'out="$(printf "{\"session_id\":\"i1\",\"cwd\":\"/n\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"/n/new.html\"}}" | CLAUDE_PLUGIN_ROOT="$INST" sh -c "$(hookcmd PreToolUse)")"; has "$out" additionalContext && ! has "$out" permissionDecision'
printf '{"session_id":"i2","prompt":"x"}' | CLAUDE_PLUGIN_ROOT="$INST" sh -c "$(hookcmd UserPromptSubmit)"
# shellcheck disable=SC2016  # single quotes on purpose: eval expands the variable later
ok "with GHOST_STRICT=1 it denies the first new page (no GHOST_HOME)" eval 'printf "{\"session_id\":\"i2\",\"cwd\":\"/n\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"/n/new.html\"}}" | GHOST_STRICT=1 CLAUDE_PLUGIN_ROOT="$INST" sh -c "$(hookcmd PreToolUse)" | grep -q "\"permissionDecision\":\"deny\""'
ok "run from inside hooks/ by a bare name, it still finds bin/" eval '(cd "$INST/hooks" && printf "{\"cwd\":\"/w/p\"}" | bash session-start.sh | grep -q "PAGE print --project p")'
OTHER="$ROOT/from source"
mkdir -p "$OTHER/bin"
printf '#!/bin/sh\necho "OTHER $*"\n' >"$OTHER/bin/ghost-page"
printf '#!/bin/sh\nexit 0\n' >"$OTHER/bin/ghost-fork"
chmod +x "$OTHER/bin/"*
ok "GHOST_HOME, when set, wins over the plugin's own bin/" eval 'printf "{\"cwd\":\"/w/p\"}" | GHOST_HOME="$OTHER" bash "$INST/hooks/session-start.sh" | grep -q "OTHER print --project p"'
ok "a GHOST_HOME that is wrong stays silent (no fallback)" eq "$(GHOST_HOME="$ROOT/nowhere" bash "$INST/hooks/session-start.sh" </dev/null 2>&1)" ""
chmod -R a-w "$INST"
SNAP="$(snapshot "$INST")"
printf '{"session_id":"ro","prompt":"x"}' | bash "$INST/hooks/prompt-nudge.sh"
printf '{"session_id":"ro","cwd":"/n","tool_name":"Write","tool_input":{"file_path":"/n/a.html"}}' | bash "$INST/hooks/fork-nudge.sh" >/dev/null
printf '{"session_id":"ro","cwd":"/n"}' | bash "$INST/hooks/session-start.sh" >/dev/null
ok "the hooks write nothing inside the plugin folder" eq "$(snapshot "$INST")" "$SNAP"
chmod -R u+w "$INST"
rm -rf "$TMPDIR/ghost-intel-request" "$TMPDIR/ghost-intel-nudge"
LONE="$ROOT/lone/hooks"
mkdir -p "$LONE"
cp "$PLUG"/hooks/*.sh "$LONE/"
ok "skill example uses full option paths" grep -qE -- '--options /tmp/ghost-fork-[^ ]*/a.html /tmp/ghost-fork-' "$PLUG/skills/ghost-intel/SKILL.md"

# ---- hooks, fed the documented stdin JSON
FAKE="$ROOT/vantis"
mkdir -p "$FAKE/bin"
printf '#!/bin/sh\necho "PAGE $*"\n' >"$FAKE/bin/ghost-page"
printf '#!/bin/sh\nexit 0\n' >"$FAKE/bin/ghost-fork"
chmod +x "$FAKE/bin/"*
start() { printf '{"session_id":"s1","transcript_path":"/x.jsonl","cwd":"/work/my app","hook_event_name":"SessionStart","source":"startup"}' | bash "$PLUG/hooks/session-start.sh"; }
pre() { # pre session tool tool_input_json
  printf '{"session_id":"%s","transcript_path":"/x.jsonl","cwd":"/work/app","permission_mode":"default","hook_event_name":"PreToolUse","tool_name":"%s","tool_input":%s,"tool_use_id":"t1"}' "$1" "$2" "$3" | bash "$PLUG/hooks/fork-nudge.sh"
}
wr() { pre "$1" Write "{\"file_path\":\"$2\",\"content\":\"${3:-x}\"}"; }
quiet() { local out; out="$("$@" 2>&1)" && [ -z "$out" ]; }
speaks() { local out; out="$("$@" 2>&1)" && has "$out" additionalContext; }

ok "a hook with no bin/ next to it and no GHOST_HOME: silent, exit 0" quiet bash "$LONE/session-start.sh" </dev/null
ok "nudge with no bin/ next to it and no GHOST_HOME: silent, exit 0" quiet bash -c 'printf "%s" "$1" | bash "$2"' _ '{"session_id":"n0","tool_name":"Write","tool_input":{"file_path":"/work/app/App.tsx"}}' "$LONE/fork-nudge.sh"
export GHOST_HOME="$ROOT/nowhere"
ok "session start, bad GHOST_HOME: silent" quiet start
ok "nudge, bad GHOST_HOME: silent" quiet wr n0 /work/app/App.tsx
export GHOST_HOME="$FAKE"
first() { "$@" | head -n 1; }
rule_only() { local out; out="$("$@" 2>&1)" && case "$out" in "Ghost Intel standing rule: "*) ! has "$out" $'\n' ;; *) false ;; esac; }
ok "session start prints the page, project = folder name" eq "$(first start)" "PAGE print --project my app"
# shellcheck disable=SC2034  # read inside the quoted eval below
BOTH="$(start)"
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "then the standing rule" eval '[ "$(printf "%s\n" "$BOTH" | wc -l | tr -d " ")" = 2 ] && has "$BOTH" "What the person asks for directly wins" && has "$BOTH" "not a required list" && has "$BOTH" "past picks, not a reason to skip" && has "$BOTH" "unsure mean ask" && has "$BOTH" "At most 8 forks for a new page or app, 3 for a change" && has "$BOTH" "refine rounds until This is it" && has "$BOTH" "finish line"'
ok "GHOST_PROJECT wins" eq "$(GHOST_PROJECT=other first start)" "PAGE print --project other"
for off in "GHOST_TRIGGER=off" "GHOST_NUDGE=0"; do
  ok "$off: the page without the rule" eq "$(export "${off?}"; start)" "PAGE print --project my app"
done
ok "soft keeps the rule" eq "$(GHOST_TRIGGER=soft start)" "$BOTH"
printf '#!/bin/sh\nexit 0\n' >"$FAKE/bin/ghost-page"
ok "empty page: the rule alone" rule_only start
ok "empty page and off: silent" eq "$(export GHOST_TRIGGER=off; start 2>&1)" ""
printf '#!/bin/sh\necho half a page\nexit 3\n' >"$FAKE/bin/ghost-page"
ok "failing ghost-page: no half page, the rule alone" rule_only start
rm "$FAKE/bin/ghost-page"
ok "missing ghost-page: the rule alone" rule_only start

ok "silent for .py" quiet wr a /work/app/main.py
# shellcheck disable=SC2034  # read inside the quoted eval below
OUT="$(wr a /work/app/App.tsx)"
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "speaks for .tsx, as valid JSON with no permission decision" eval 'printf "%s" "$OUT" | python3 -I -c "import json,sys; h=json.load(sys.stdin)[\"hookSpecificOutput\"]; assert set(h)=={\"hookEventName\",\"additionalContext\"} and h[\"hookEventName\"]==\"PreToolUse\""'
ok "only once" quiet wr a /work/app/App.tsx
ok "another session still hears it" speaks wr b /work/app/styles.CSS
ok "Edit counts too" speaks pre c Edit '{"file_path":"/work/app/x.vue","old_string":"a","new_string":"b","replace_all":false}'
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "GHOST_NUDGE=0 turns it off" quiet env GHOST_NUDGE=0 bash -c 'echo "{\"session_id\":\"d\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"/a.tsx\"}}" | bash "$1"' _ "$PLUG/hooks/fork-nudge.sh"
ok "the options folder is not nudged" quiet wr e /tmp/ghost-fork-1/a.html
ok "plain swift is not UI" quiet wr f /work/Model.swift "import Foundation"
ok "SwiftUI is" speaks wr f /work/Screen.swift "import SwiftUI"
for n in Review Preview Overview; do
  ok "$n.swift is not UI by name" quiet wr "v$n" "/work/$n.swift" "import Foundation"
done
ok "a *View.swift file is" speaks wr vv /work/HomeView.swift "import Foundation"
ok "a folder named SwiftUI is not enough" quiet wr vf /work/SwiftUIKit/Model.swift "import Foundation"
ok "a file path quoted inside content is ignored" quiet wr g /work/a.py '{\"file_path\":\"/x.tsx\"}'
STAMP="$TMPDIR/ghost-intel-last-ask"
ok "stamp missing: it speaks" speaks wr s1 /work/app/App.tsx
ok "once" quiet wr s1 /work/app/App.tsx
touch "$STAMP"
ok "stamp fresh: silent" quiet wr s2 /work/app/App.tsx
touch -t 200001010000 "$STAMP"
ok "stamp old: it speaks (the silent write did not use up the reminder)" speaks wr s2 /work/app/App.tsx
ok "once" quiet wr s2 /work/app/App.tsx
age() { python3 -I -c 'import os,sys,time; t=time.time()-int(sys.argv[2]); os.utime(sys.argv[1],(t,t))' "$STAMP" "$1"; }
age 540
ok "9 minutes old is still fresh" quiet wr s3 /work/app/App.tsx
age 660
ok "11 minutes old is not" speaks wr s3 /work/app/App.tsx
rm "$STAMP"
ok "a shell command is ignored, even one that says ghost-fork ask" quiet pre s4 Bash '{"command":"ghost-fork ask --project p"}'
ok "and does not count as asking" speaks wr s4 /work/app/App.tsx
ok "a project folder named ghost-fork-demo is nudged" speaks wr p1 /tmp/x/ghost-fork-demo/src/App.tsx
ok "also one under /tmp, below its top level" speaks wr p2 /tmp/ghost-fork-demo/src/App.tsx
ok "options under /private/tmp are not" quiet wr p3 /private/tmp/ghost-fork-x/b.html
echo 100 >"$TMPDIR/ghost-intel-nudge/a"
ok "10 minutes after a reminder it speaks again" speaks wr a /work/app/App.tsx
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "junk on stdin: exit 0" eval 'echo "not json" | bash "$PLUG/hooks/fork-nudge.sh"'
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "empty stdin: exit 0" eval 'bash "$PLUG/hooks/fork-nudge.sh" </dev/null && bash "$PLUG/hooks/session-start.sh" </dev/null'
# shellcheck disable=SC2016  # single quotes on purpose: eval or bash -c expands the variable later
ok "unusable TMPDIR: silent, exit 0" quiet env TMPDIR=/dev/null/x bash -c 'echo "{\"session_id\":\"j\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"/a.tsx\"}}" | bash "$1"' _ "$PLUG/hooks/fork-nudge.sh"

# ---- an earlier install (two hooks, narrow matcher) is brought up to date, and still uninstalls to the first file
W="$ROOT/upgrade"
mkdir -p "$W" "$ROOT/oldplug"
mkdir -p "$ROOT/oldplug/tests"
cp -R "$PLUG/scripts" "$PLUG/skills" "$PLUG/hooks" "$ROOT/oldplug/"   # the parts of the repo the old installer reads
cp -R "$PLUG/tests/fixtures" "$ROOT/oldplug/tests/"
python3 -I -c 'import sys
p=sys.argv[1]; s=open(p).read()
for a,b in (("\"PreToolUse\": {\"matcher\": MATCHER", "\"PreToolUse\": {\"matcher\": \"Write|Edit\""),
            ("for event, group in wanted.items():", "wanted.pop(\"UserPromptSubmit\")\n    for event, group in wanted.items():")):
    assert s.count(a)==1, a
    s=s.replace(a,b)
open(p,"w").write(s)' "$ROOT/oldplug/tests/fixtures/old_plug_install.py"
echo '{"model":"x"}' >"$W/settings.json"
cp "$W/settings.json" "$ROOT/w.json"
python3 -I "$ROOT/oldplug/tests/fixtures/old_plug_install.py" install --target "$W" >/dev/null
ok "(the old install has the narrow matcher)" grep -q '"Write|Edit"' "$W/settings.json"
oldinstall --target "$W" >/dev/null
ok "reinstall widens the matcher" grep -q '"Write|Edit|Bash"' "$W/settings.json"
ok "and adds the prompt hook once" eq "$(count "$W/settings.json" prompt-nudge.sh) $(count "$W/settings.json" fork-nudge.sh)" "1 1"
bash "$OLD/uninstall.sh" --target "$W" >/dev/null
ok "uninstall after an update = the first file" same "$ROOT/w.json" "$W/settings.json"

pregroups() { python3 -I -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))["hooks"]["PreToolUse"]))' "$1"; }
old_install() { # old_install folder [python that changes our PreToolUse group g]
  mkdir -p "$1"
  echo '{"model":"x"}' >"$1/settings.json"
  python3 -I "$ROOT/oldplug/tests/fixtures/old_plug_install.py" install --target "$1" >/dev/null
  [ -z "${2:-}" ] || python3 -I -c 'import json,sys
p=sys.argv[1]; s=json.load(open(p)); g=s["hooks"]["PreToolUse"][0]; exec(sys.argv[2]); json.dump(s,open(p,"w"))' "$1/settings.json" "$2"
}
M="would change the PreToolUse matcher to Write|Edit|Bash"
old_install "$ROOT/plain"
BEFORE="$(snapshot "$ROOT/plain")"
ok "dry run announces the wider matcher" has "$(oldinstall --target "$ROOT/plain" --dry-run)" "$M"
ok "and writes nothing" eq "$(snapshot "$ROOT/plain")" "$BEFORE"
n=0
for how in 'g["matcher"]="Write"' 'g["hooks"].append({"type":"command","command":"their-guard.sh"})'; do
  n=$((n + 1))
  D="$ROOT/theirs$n"
  old_install "$D" "$how"
  # shellcheck disable=SC2034  # read inside ok below
  GROUPS_BEFORE="$(pregroups "$D/settings.json")"
  ok "dry run leaves the matcher alone: $how" no has "$(oldinstall --target "$D" --dry-run)" "$M"
  ok "reinstall runs: $how" oldinstall --target "$D"
  ok "PreToolUse left exactly as it was: $how" eq "$(pregroups "$D/settings.json")" "$GROUPS_BEFORE"
done

# ---- the trigger, default: a guide, never a gate. One reminder per request, never a deny.
APP="$ROOT/app"
mkdir -p "$APP"
echo old >"$APP/index.html"
REQ="$TMPDIR/ghost-intel-request"
rm -f "$STAMP"
gsay() { bash "$PLUG/hooks/prompt-nudge.sh" <<<"{\"session_id\":\"$1\",\"cwd\":\"$APP\",\"prompt\":\"give me 10 variations\"}"; }
gcall() { bash "$PLUG/hooks/fork-nudge.sh" <<<"{\"session_id\":\"$1\",\"cwd\":\"$APP\",\"tool_name\":\"$2\",\"tool_input\":$3}"; }
reminds() { local out; out="$("$@" 2>&1)" && printf '%s' "$out" | python3 -I -c 'import json,sys
h=json.load(sys.stdin)["hookSpecificOutput"]
assert set(h)=={"hookEventName","additionalContext"} and "ghost-fork show" in h["additionalContext"] and "\n" not in h["additionalContext"]'; }
gsay d1
ok "default: a new page with no choice is reminded" reminds gcall d1 Write "{\"file_path\":\"$APP/settings.html\",\"content\":\"x\"}"
ok "default: the same write again is quiet" quiet gcall d1 Write "{\"file_path\":\"$APP/settings.html\",\"content\":\"x\"}"
ok "default: a shell write in the same request is quiet" quiet gcall d1 Bash '{"command":"echo x > x.html"}'
ok "default: another page in the same request is quiet" quiet gcall d1 Write "{\"file_path\":\"$APP/other.html\",\"content\":\"x\"}"
echo 1 >"$REQ/d1"
ok "default: the next message reminds again" reminds gcall d1 Write "{\"file_path\":\"$APP/settings.html\",\"content\":\"x\"}"
gsay d2
ok "default: a shell write is reminded, not denied" reminds gcall d2 Bash '{"command":"printf hi | tee x.tsx"}'
for v in "" 0 yes true; do
  gsay "d3$v"
  ok "default, GHOST_STRICT='$v': never denies" eval '! GHOST_STRICT="$v" gcall "d3$v" Write "{\"file_path\":\"$APP/settings.html\",\"content\":\"x\"}" | grep -q permissionDecision'
done

# ---- the trigger, GHOST_STRICT=1: the old gate, kept for people who want it. Every check below runs strict.
export GHOST_STRICT=1
printf '#!/bin/sh\nexit 0\n' >"$FAKE/bin/ghost-page"
chmod +x "$FAKE/bin/ghost-page"
APP="$ROOT/app"
mkdir -p "$APP"
echo old >"$APP/index.html"
REQ="$TMPDIR/ghost-intel-request"
rm -f "$STAMP"
say() { # say session prompt
  local j
  j="$(python3 -I -c 'import json,sys; print(json.dumps({"session_id":sys.argv[1],"transcript_path":"/x.jsonl","cwd":sys.argv[3],"permission_mode":"default","hook_event_name":"UserPromptSubmit","prompt":sys.argv[2]}))' "$1" "$2" "$APP")"
  bash "$PLUG/hooks/prompt-nudge.sh" <<<"$j"   # not a pipe: a hook that is off exits without reading
}
call() { # call session tool key value [key value ...]
  local j
  j="$(python3 -I -c 'import json,sys
a=sys.argv[4:]; print(json.dumps({"session_id":sys.argv[1],"transcript_path":"/x.jsonl","cwd":sys.argv[3],"permission_mode":"default","hook_event_name":"PreToolUse","tool_name":sys.argv[2],"tool_input":dict(zip(a[::2],a[1::2])),"tool_use_id":"t1"}))' "$1" "$2" "$APP" "${@:3}")"
  bash "$PLUG/hooks/fork-nudge.sh" <<<"$j"
}
write() { call "$1" Write file_path "$2" content "<form></form>"; }
shell() { call "$1" Bash command "$2"; }
REASON="This creates new visible UI and no Ghost Intel choice has run for this request. Run ghost-fork plan and the forks it lists, starting with the overall look (see the ghost-intel skill). If it truly is not an intent choice, or a line marked firm on the intent page already decides it, say why in one line and write again."
denies() { local out; out="$("$@" 2>&1)" && printf '%s' "$out" | python3 -I -c 'import json,sys
h=json.load(sys.stdin)["hookSpecificOutput"]
assert h["hookEventName"]=="PreToolUse" and h["permissionDecision"]=="deny" and h["permissionDecisionReason"]==sys.argv[1]' "$REASON"; }
allows() { local out; out="$("$@" 2>&1)" && ! has "$out" permissionDecision; }
marked() { [ -f "$REQ/$1" ] && grep -qxE '[0-9]+' "$REQ/$1"; }

# the words never matter: every message does the same thing
n=0
for p in "add a settings page" $'Please add:\n- a settings page' "is it possible to add a dark mode button?" "fix the typo in README" \
  "why is the build failing" "<task-notification>done</task-notification>" "" '{"session_id":"other"}'; do
  n=$((n + 1))
  ok "prints nothing: ${p%%$'\n'*}" quiet say "p$n" "$p"
  ok "marker written" marked "p$n"
  ok "new settings.html denied" denies write "p$n" "$APP/settings.html"
  ok "the same write again is allowed" allows write "p$n" "$APP/settings.html"
done
ok "a session id quoted in the message is not used" test ! -e "$REQ/other"
ok "the prompt hook never reads the message" no grep -qE 'get\("prompt"\)|"prompt"|python' "$PLUG/hooks/prompt-nudge.sh"

say a1 "add a settings page" >/dev/null
ok "an option file for the fork is allowed" allows write a1 /tmp/ghost-fork-9/a.html
ok "a new notes.py is never denied" allows write a1 "$APP/notes.py"
ok "a new README.md is never denied" allows write a1 "$APP/README.md"
ok "so is a rewrite of a page that exists" allows write a1 "$APP/index.html"
ok "none of those used up the one stop" denies write a1 "$APP/settings.html"
ok "the same write again is allowed" allows write a1 "$APP/settings.html"
ok "and stays quiet" quiet write a1 "$APP/settings.html"
ok "nothing else is stopped for this request" allows write a1 "$APP/other.html"
say a1 "thanks" >/dev/null
ok "a new message arms it again" denies write a1 "$APP/settings.html"
ok "a session with no marker is not denied" allows write a2 "$APP/settings.html"

lines() { local i=0; while [ "$i" -lt "$1" ]; do i=$((i + 1)); printf 'line\n'; done; }
SHORT="old"$'\n'"$(lines 3)" LONG="old"$'\n'"$(lines 40)"
edit_ui() { call "$1" Edit file_path "$APP/index.html" old_string old new_string "$2"; }
say e1 "x" >/dev/null
ok "an edit adding 3 lines is allowed" allows edit_ui e1 "$SHORT"
ok "literal backslash-n is not a new line" allows edit_ui e1 "$(printf 'a\\n%.0s' 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18)"
ok "an edit adding 40 lines is denied" denies edit_ui e1 "$LONG"
ok "once" allows edit_ui e1 "$LONG"
ok "a long edit of a non-UI file is allowed" allows call e2 Edit file_path "$APP/notes.py" old_string old new_string "$LONG"

touch -t 200001010000 "$STAMP"
say f1 "x" >/dev/null
ok "an ask from before the message does not count" denies write f1 "$APP/settings.html"
say f2 "x" >/dev/null
touch "$STAMP"
ok "an ask after the message: new page allowed" allows write f2 "$APP/settings.html"
ok "big edit allowed" allows edit_ui f2 "$LONG"
ok "shell write allowed" allows shell f2 "echo x > x.html"
say f2 "x" >/dev/null
ok "the next message arms it again" denies write f2 "$APP/settings.html"
rm -f "$STAMP"

say h1 "x" >/dev/null
mkdir "$STAMP"
ok "a stamp that is not a file: allowed" allows write h1 "$APP/settings.html"
rmdir "$STAMP"

b=0
for c in $'cat > x.html <<\'EOF\'\n<p>hi</p>\nEOF' "echo hi >x.html" "echo hi >> x.html" "printf hi | tee x.tsx" \
  "printf hi | tee -a x.tsx >/dev/null" $'cat > "site.css" <<EOF\nbody{}\nEOF' $'mkdir -p ui && cd ui && cat <<EOF > card.jsx\n<b/>\nEOF' \
  $'echo a # old note \\\necho x > x.html' $'ls # list; then && write\necho x > x.html && echo done' 'echo "a > b" > x.html' \
  "cd /nowhere/app && echo x > page.vue" "cd $APP; echo x > page.vue" 'echo "a \"b\" c" > x.html' "echo \$'it\\'s' > x.html" $'# make the page\ncat > settings.html <<EOF\n<p># hi</p>\nEOF' "echo color=#fff; echo x > x.html" \
  $'echo start # note\necho x > x.html' $'cat <<A <<-B\none\nA\n\ttwo\n\tB\necho x > x.html' $'echo a \\\n  > x.html' "if true; then tee x.html; fi" \
  "echo hi > index.html" "echo hi >> index.html" "printf hi | tee -a index.html" $'cat > index.html <<EOF\n<p>one</p>\n<p>two</p>\nEOF' \
  'echo "costs \$(5) and \`x\`" > index.html'; do
  b=$((b + 1))
  say "b$b" "Add a settings page" >/dev/null
  ok "shell write denied: ${c%%$'\n'*}" denies shell "b$b" "$c"
  ok "then allowed" allows shell "b$b" "$c"
done
say c1 "Add a settings page" >/dev/null
for c in "cat x.html" "grep '<a>' x.html > hits.txt" "echo 'run cat > x.html' " 'echo hi > "$OUT/x.html"' \
  'cd "$D" && echo hi > x.html' $'cat > notes.txt <<EOF\n> x.html\nEOF' "mkdir -p /tmp/ghost-fork-2 && cd /tmp/ghost-fork-2 && echo x > a.html" \
  "echo x > /tmp/ghost-fork-2/a.html" '(cd dist && ls) && echo x >> other.html' '(cd dist && ls); echo x > other.html' \
  "cd dist || echo x > other.html" "cd /nowhere; echo x > other.html" "false && cd /tmp; echo x > other.html" \
  "if cd dist; then ls; fi; echo x > other.html" "cd dist | cat; echo x > other.html" "{ cd dist; }; echo x > other.html" \
  "pushd dist && ls && popd && echo x > other.html" "cd dist & echo x > other.html" 'echo ">" x.html' "echo '>>' x.html" 'echo \> x.html' 'echo "|" tee x.html' "ls # > x.html" \
  'grep -c "<div>" x.html' 'echo "say \"> x.html\""' $'cat <<EOF\n# > x.html\nEOF' "git commit -m 'tee x.html'" 'echo "a > x.html"' "echo 'a >> x.html' && ls" 'printf "%s" "<a> x.css"' "ls # note; echo x > x.html" "echo tee x.html" "echo 'unclosed > x.html"; do
  ok "shell allowed: ${c%%$'\n'*}" allows shell c1 "$c"
done
for c in $'git commit -m "$(cat <<\'EOF\'\nfix the "nav > menu.css rule" bug\nEOF\n)"' \
  $'git commit -m "$(cat <<\'EOF\'\n1) fix the "nav > menu.css rule" bug\nEOF\n)"' \
  $'git commit -m "`cat <<EOF\nthe "nav > menu.css" rule\nEOF\n`"' 'echo "$(echo "a > menu.css")"'; do
  ok "quoted command, allowed: ${c//$'\n'/ }" allows shell c1 "$c"
done
ok "and none of those used up the one stop" test -f "$REQ/c1"

say m1 "Add a settings page" >/dev/null
for i in 1 2; do ok "soft never denies (write $i)" allows env GHOST_TRIGGER=soft bash -c 'printf "%s" "$1" | bash "$2"' _ "{\"session_id\":\"m1\",\"cwd\":\"$APP\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"$APP/settings.html\",\"content\":\"x\"}}" "$PLUG/hooks/fork-nudge.sh"; done
export GHOST_TRIGGER=soft
ok "soft: the prompt hook prints nothing" quiet say m2 "add a settings page"
ok "soft never denies a shell write" quiet shell m2 "echo x > x.html"
ok "soft never denies a big edit" allows edit_ui m2 "$LONG"
for off in "GHOST_TRIGGER=off" "GHOST_NUDGE=0"; do
  unset GHOST_TRIGGER
  export "${off?}"
  rm -rf "$REQ"
  ok "$off: prompt silent" quiet say z "Add a settings page"
  ok "$off: no marker" test ! -e "$REQ/z"
  mkdir -m 700 "$REQ" && : >"$REQ/z"
  ok "$off: write silent" quiet write z "$APP/settings.html"
  ok "$off: shell silent" quiet shell z "echo x > x.html"
  unset GHOST_NUDGE
done
unset GHOST_TRIGGER

say g1 "Add a settings page" >/dev/null
ok "broken Python: write allowed" allows env GHOST_PYTHON=/nowhere bash -c 'printf "%s" "$1" | bash "$2"' _ "{\"session_id\":\"g1\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"$APP/s.html\"}}" "$PLUG/hooks/fork-nudge.sh"
ok "cut-off JSON: allowed" allows bash -c 'printf "%s" "$1" | bash "$2"' _ '{"session_id":"g1","tool_name":"Write","tool_input":{"file_path":"/n/s.html",' "$PLUG/hooks/fork-nudge.sh"
for h in session-start prompt-nudge fork-nudge; do
  for junk in "" "not json" "[1,2]" '{"session_id":5,"prompt":7,"tool_name":"Bash","tool_input":"> x.html"}' '{"session_id":"g1","tool_name":"Bash","tool_input":{"command":"echo > x.html'; do
    ok "$h exits 0 on junk: ${junk:0:20}" bash -c 'printf "%s" "$1" | bash "$2"' _ "$junk" "$PLUG/hooks/$h.sh"
  done
done

unset GHOST_STRICT

# speed: best of 5 runs, one 250 ms bar for every check. Timing on a busy machine is noise, so when the
# 1-minute load average is above the core count the check prints a skip instead of FAIL.
busy() { # prints "load X on N cores" and succeeds when the machine is busy
  local load cores
  load="$(sysctl -n vm.loadavg 2>/dev/null | awk '{print $2}')" || load=""
  cores="$(sysctl -n hw.ncpu 2>/dev/null)" || cores=""
  [ -n "$load" ] || load="$(awk '{print $1}' /proc/loadavg 2>/dev/null)" || load=""
  [ -n "$cores" ] || cores="$(nproc 2>/dev/null)" || cores=""
  [ -n "$load" ] && [ -n "$cores" ] || return 1
  awk -v l="$load" -v c="$cores" 'BEGIN { exit !(l > c) }' || return 1
  echo "load $load on $cores cores"
}
speed() { # speed "what" ms   the best of 5 runs must beat 250 ms
  local why
  case "$2" in '' | *[!0-9]*) ok "$1 ran (no time measured)" false; return ;; esac
  if why="$(busy)"; then
    echo "skip $1 under 250 ms (${2} ms; machine busy, $why)"
  else
    ok "$1 under 250 ms (${2} ms)" test "$2" -lt 250
  fi
}
if why="$(busy)"; then
  echo "speed rule: machine busy ($why), speed checks print skip instead of FAIL"
else
  echo "speed rule: best of 5 runs must be under 250 ms (load is at or below the core count)"
fi
ms() { python3 -I -c 'import subprocess,sys,time
data=open(sys.argv[2],"rb").read(); t=[]
for _ in range(5):
    a=time.perf_counter(); subprocess.run(["bash",sys.argv[1]],input=data,capture_output=True,check=True); t.append(time.perf_counter()-a)
print(int(min(t)*1000))' "$PLUG/hooks/fork-nudge.sh" "$1"; }
echo '{"session_id":"k","tool_name":"Write","tool_input":{"file_path":"/work/App.tsx","content":"x"}}' >"$ROOT/small.json"
python3 -I -c 'import json; print(json.dumps({"session_id":"k","tool_name":"Write","tool_input":{"file_path":"/work/App.tsx","content":"<div className=\"a\">hi</div>\n"*18000}}))' >"$ROOT/big.json"
SMALL="$(ms "$ROOT/small.json")" BIG="$(ms "$ROOT/big.json")"
speed "small write" "$SMALL"
speed "500 KB write" "$BIG"
timed() { # timed "what" hook json   (the marker is put back before each of the 5 runs)
  printf '%s' "$3" >"$ROOT/t.json"
  local t
  t="$(python3 -I -c 'import os,subprocess,sys,time
data=open(sys.argv[2],"rb").read(); t=[]
for _ in range(5):
    os.makedirs(sys.argv[3],0o700,exist_ok=True); open(sys.argv[3]+"/k","w").close()
    a=time.perf_counter(); subprocess.run(["bash",sys.argv[1]],input=data,capture_output=True,check=True); t.append(time.perf_counter()-a)
print(int(min(t)*1000))' "$PLUG/hooks/$2.sh" "$ROOT/t.json" "$REQ")"
  speed "$1" "$t"
}
timed "prompt hook" prompt-nudge '{"session_id":"k","prompt":"Add a settings page"}'
timed "prompt hook, 500 KB message" prompt-nudge "$(python3 -I -c 'import json; print(json.dumps({"session_id":"k","prompt":"add a \"page\" "*40000}))')"
timed "session start" session-start '{"session_id":"k","cwd":"/work/app"}'
GHOST_STRICT=1 timed "a denied write (GHOST_STRICT=1)" fork-nudge "{\"session_id\":\"k\",\"cwd\":\"$APP\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"$APP/new.html\"}}"
GHOST_STRICT=1 timed "a denied shell write (GHOST_STRICT=1)" fork-nudge "{\"session_id\":\"k\",\"cwd\":\"$APP\",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"echo x > new.html\"}}"
timed "a reminded write" fork-nudge "{\"session_id\":\"k\",\"cwd\":\"$APP\",\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"$APP/new.html\"}}"
printf '{"type":"user","message":{"role":"user","content":"hello"}}\n%.0s' $(seq 1 4000) >"$ROOT/plain.jsonl"
timed "the stop hook with nothing to wait for (a real transcript, no away answer)" stop-wake "{\"session_id\":\"k\",\"transcript_path\":\"$ROOT/plain.jsonl\"}"
timed "a plain shell command" fork-nudge '{"session_id":"k","tool_name":"Bash","tool_input":{"command":"ls -la"}}'
QUOTED="$(python3 -I -c 'import json; q=chr(34); print(json.dumps({"session_id":"k","cwd":"/n","tool_name":"Bash","tool_input":{"command":"echo "+q+"<p>hi</p> "*50000+q+" > x.html"}}))')"
ok "(the big quoted command was built)" test "${#QUOTED}" -gt 500000
timed "500 KB quoted shell string" fork-nudge "$QUOTED"
HEREDOC="$(python3 -I -c 'import json; n=chr(10); print(json.dumps({"session_id":"k","cwd":"/n","tool_name":"Bash","tool_input":{"command":"cat > x.html <<EOF"+n+("<p>hi</p>"+n)*50000+"EOF"}}))')"
ok "(the big heredoc was built)" test "${#HEREDOC}" -gt 500000
timed "500 KB heredoc" fork-nudge "$HEREDOC"
WORDS="$(python3 -I -c 'import json; print(json.dumps({"session_id":"k","cwd":"/n","tool_name":"Bash","tool_input":{"command":"echo "+"a.css "*80000+"> x.html"}}))')"
timed "a command of 80000 words" fork-nudge "$WORDS"
timed "500 KB write with a marker" fork-nudge "$(cat "$ROOT/big.json")"

if command -v shellcheck >/dev/null 2>&1; then
  ok "shellcheck" shellcheck "$OLD"/*.sh "$PLUG"/hooks/*.sh "$PLUG"/tests/hooks_test.sh   # the same files as before the move, less the gone install.sh
else
  echo "skip shellcheck (not installed)"
fi
echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
