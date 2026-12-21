#!/bin/bash
# PreToolUse hook on Write, Edit and Bash. It never looks at what the person wrote, only at what the agent is about
# to do. A guide, not a gate: by default it only ever adds one reminder line for the model, and always exits 0.
# 1. a new request (the marker prompt-nudge.sh writes) where no `ghost-fork ask` has run since, and the agent is about to
#    Write a new UI file, add more than 15 lines to one with Edit, or write into one from the shell: one reminder.
# 2. otherwise: nobody ran `ghost-fork ask` in the last 10 minutes: the same reminder, at most once per 10 minutes.
# Either way at most ONE reminder per request: once this request was reminded, the session stays quiet until the next message.
# GHOST_STRICT=1 (opt in, the old behaviour): case 1 DENIES that one call instead, once per request (the marker is removed first).
# GHOST_TRIGGER=firm|soft|off. soft = case 2 only, Write and Edit only. off, or GHOST_NUDGE=0, = silent.
# "Asked" = the stamp file `ghost-fork ask` touches (ghost/fork.py). Any error or doubt = allow.
[ "${GHOST_NUDGE:-1}" = "0" ] && exit 0
mode="${GHOST_TRIGGER:-firm}"
[ "$mode" = "off" ] && exit 0
# The Ghost Intel folder: GHOST_HOME when it is set (a from-source clone), else the folder above this script (the plugin).
home="${GHOST_HOME:-}"
[ -n "$home" ] || case "$0" in */*) home="${0%/*}/.." ;; *) home=.. ;; esac
[ -x "$home/bin/ghost-fork" ] || exit 0   # no command to point at
[ -t 0 ] && exit 0
export LC_ALL=C
input="$(cat 2>/dev/null)"

# Reads the hook JSON properly. Line 1: "deny" or "ok". Line 2, for Bash: the UI file the command redirects or tees
# into. Unsure = "ok" or nothing = allow.
IFS= read -r -d '' code <<'PY'
import json, os, re, stat, sys

data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
tool, args, cwd = data.get("tool_name"), data.get("tool_input") or {}, data.get("cwd") or ""
UI = re.compile(r"\.(html?|css|scss|tsx|jsx|vue|svelte|swift)$", re.I)


OPERATORS = ("<<<", "<<-", "&>>", "<<", ">>", ">|", "&>", ">&", "<&", "<>", "&&", "||", ";;", "|&", "(", ")", ";", "&", "|", "<", ">")
REDIRECTS = (">", ">>", ">|", "&>", "&>>")
PLAIN = re.compile(r"[^ \t\r\n\\'\"();<>|&]*")


def tokens(command):
    """[(is_operator, text)]. Knows quotes, comments and heredoc bodies, so a quoted > or a # inside a word is only text.
    An unclosed quote, or a command run inside double quotes, raises, and the call is allowed."""
    out, word, heredocs, i, n = [], None, [], 0, len(command)

    def end():
        nonlocal word
        if word is not None:
            if out and out[-1] in ((True, "<<"), (True, "<<-")):
                heredocs.append((word, out[-1][1] == "<<-"))
            out.append((False, word))
            word = None
            if len(out) > 3000:              # reading more would take too long: unsure, so allow
                raise ValueError("very long command")

    while i < n:
        c = command[i]
        if command.startswith("\\\n", i):
            i += 2
        elif c == "\\":
            word, i = (word or "") + command[i + 1:i + 2], i + 2
        elif c in "'\"":
            escapes = c == '"' or word is not None and word.endswith("$")
            body = r"([^%s\\]*(?:\\.[^%s\\]*)*)%s" % (c, c, c) if escapes else r"([^%s]*)%s" % (c, c)
            quoted = re.compile(body, re.S).match(command, i + 1)
            if not quoted:
                raise ValueError("unclosed quote")
            # "$(...)" and "`...`" hold quotes of their own, so where this string really ends is not certain
            if c == '"' and re.search(r"\$\(|`", re.sub(r"\\.", "", quoted.group(1), flags=re.S)):
                raise ValueError("command inside quotes")
            text = re.sub(r"\\(.)", r"\1", quoted.group(1), flags=re.S) if escapes else quoted.group(1)
            word, i = (word or "") + text, quoted.end()
        elif c == "#" and word is None:
            while i < n and command[i] != "\n":
                i += 1
        elif c in " \t\r":
            end()
            i += 1
        elif c == "\n":
            end()
            out.append((True, ";"))
            i += 1
            while heredocs and i < n:                   # the bodies are file content, not commands
                word_, dash = heredocs.pop(0)
                last = re.compile("^%s%s$" % ("\t*" if dash else "", re.escape(word_)), re.M).search(command, i)
                i = last.end() + 1 if last else n
        else:
            op = next((o for o in OPERATORS if command.startswith(o, i)), None)
            if op:
                end()
                out.append((True, op))
                i += len(op)
            else:
                run = PLAIN.match(command, i + 1)       # the rest of this stretch of ordinary characters, in one go
                word, i = (word or "") + c + run.group(), run.end()
    end()
    return out


def targets(command):
    if "ghost-fork" in command:          # option files for a fork are being made
        return []
    words = tokens(command)
    found, base, first, tee, redirected = [], cwd, True, False, False
    # A cd is trusted only in a straight line of commands: no ( ), ||, braces or if/loop, joined to the write by && (or the
    # folder already exists). Anything else = the folder after it is unknown, and relative names are let through.
    straight = not any(w in ("(", ")", "||") if op else w in ("if", "while", "until", "for", "case", "{", "function")
                       for op, w in words)
    moved = None     # after a cd: True once the write can only run if that cd worked
    for i, (operator, word) in enumerate(words):
        after = words[i + 1][1] if i + 1 < len(words) and not words[i + 1][0] else ""
        name = None
        if operator:
            if moved is not None and word in (";", "&") and not (base and os.path.isdir(base) and word == ";"):
                base = ""
            if word[0] in "<>" or word.startswith("&>"):
                redirected = True
                if word in REDIRECTS:
                    name = after
            else:
                first, tee = True, False
        elif redirected:                 # the file a redirect points at is not an argument
            redirected = False
        elif first:
            if word in ("pushd", "popd"):      # a folder stack is not followed
                base = ""
            elif word == "cd":
                before = words[i - 1][1] if i else ";"
                then = words[i + 2][1] if i + 2 < len(words) else ";"
                literal = after and not re.search(r"[$`*?{]", after) and after != "-" and base
                sure = straight and before in (";", "&&") and then in (";", "&&")
                base = os.path.join(base, os.path.expanduser(after)) if literal and sure else ""
                if before == "&&" and then == ";":      # the cd itself may not have run
                    base = ""
                moved = True
            tee = word == "tee"
            first = word in ("sudo", "nice", "env", "if", "then", "else", "do", "{", "!") or re.match(r"\w+=", word) is not None
        elif tee and not word.startswith("-"):
            name = word
        if not name or re.search(r"[$`*?{}()\n]", name) or not UI.search(name):
            continue
        name = os.path.expanduser(name)
        if os.path.isabs(name) or base:
            found.append(os.path.normpath(os.path.join(base, name)))
    return sorted(found, key=lambda p: p.lower().endswith(".swift"))     # a .swift file may not be UI: look at others first


def no_ask_since(stamp, mark):
    """True only when it is sure: our marker is there and the stamp is missing or older. Anything odd raises or is False."""
    def ours(info):
        return stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
    marked = os.lstat(mark)              # no marker = error = allow
    try:
        asked = os.lstat(stamp)
    except FileNotFoundError:
        return ours(marked)
    return ours(marked) and ours(asked) and asked.st_mtime_ns < marked.st_mtime_ns


def too_big(path):
    if tool == "Edit":
        return args["new_string"].count("\n") - args["old_string"].count("\n") > 15
    if tool == "Write":
        return not os.path.exists(os.path.join(cwd, path))
    return tool == "Bash"        # any shell write into a UI file: how much it adds cannot be told


if tool == "Bash":
    found = targets(args.get("command") or "")
    path = found[0] if found else ""
else:
    path = args.get("file_path") or ""
deny = bool(path) and no_ask_since(sys.argv[1], sys.argv[2]) and too_big(path)
sys.stdout.write("%s\n%s" % ("deny" if deny else "ok", path if tool == "Bash" else ""))
PY
py() { printf '%s' "$input" | "${GHOST_PYTHON:-python3}" -I -S -c "$code" "$@" 2>/dev/null; }

tool="$(printf '%s' "$input" | grep -oE '"tool_name"[[:space:]]*:[[:space:]]*"[A-Za-z_]*"' 2>/dev/null | head -n 1)"
tool="${tool%\"}"
tool="${tool##*\"}"

session="$(printf '%s' "$input" | grep -oE '"session_id"[[:space:]]*:[[:space:]]*"[A-Za-z0-9_.-]*"' 2>/dev/null | head -n 1)"
session="${session%\"}"
session="${session##*\"}"
session="${session//[!A-Za-z0-9_-]/}"
[ -n "$session" ] || exit 0

base="${TMPDIR:-/tmp}"
base="${base%/}"
asked="$base/ghost-intel-last-ask"
requests="$base/ghost-intel-request"
firm=""   # set when this request has a marker (and the trigger is not soft): a new UI write gets the reminder, or, with GHOST_STRICT=1, a deny
[ "$mode" != "soft" ] && [ -f "$requests/$session" ] && [ -d "$requests" ] && [ -O "$requests" ] && [ ! -L "$requests" ] && firm=1
verdict=""

if [ "$tool" = "Bash" ]; then
  # most commands stop here, before Python starts
  [ "$mode" != "soft" ] || exit 0
  printf '%s' "$input" | grep -qiE '\.(html?|css|scss|tsx|jsx|vue|svelte|swift)' 2>/dev/null || exit 0
  printf '%s' "$input" | grep -qE '>|tee ' 2>/dev/null || exit 0
  out="$(py "$asked" "$requests/$session")"
  verdict="${out%%$'\n'*}"
  path="${out#*$'\n'}"
  [ "$path" != "$out" ] || path=""
  [ -n "$firm" ] || verdict=""
else
# The file being written. A quote inside file content is escaped (\"), so it cannot match.
path="$(printf '%s' "$input" | grep -oE '"file_path"[[:space:]]*:[[:space:]]*"(\\.|[^"\\])*"' 2>/dev/null | head -n 1)"
path="${path#*:}"
path="${path#*\"}"
path="${path%\"}"
path="${path//\\\//\/}"
fi
[ -n "$path" ] || exit 0

options='^(/private)?/tmp/ghost-fork-[^/]*/[^/]+$'   # the option files themselves, where the skill puts them
[[ $path =~ $options ]] && exit 0
shopt -s nocasematch
case "$path" in
  *.html | *.htm | *.css | *.scss | *.tsx | *.jsx | *.vue | *.svelte) ;;
  *.swift)
    shopt -u nocasematch   # "View" must be capital V: Review.swift and Preview.swift are not views
    printf '%s' "$input" | grep -q 'import SwiftUI' 2>/dev/null ||
      grep -q 'import SwiftUI' "$path" 2>/dev/null ||
      case "$path" in *View.[Ss]wift) true ;; *) false ;; esac ||
      exit 0
    ;;
  *) exit 0 ;;
esac
shopt -u nocasematch

now="$(date +%s 2>/dev/null)" || exit 0
strict=""
[ "${GHOST_STRICT:-}" = "1" ] && strict=1
REMIND='{"hookSpecificOutput":{"hookEventName":"PreToolUse","additionalContext":"Ghost Intel: if the person asked for this directly, just build it (asked for options or variations: make them, then ghost-fork show). If it settles how something looks, reads or feels and they did not say, show options with ghost-fork ask instead of guessing (see the ghost-intel skill)."}}'

# this request's start time (the marker prompt-nudge.sh writes) and when this session was last reminded, for which request
req=""
if [ -n "$firm" ]; then
  read -r req 2>/dev/null <"$requests/$session"
  case "$req" in '' | *[!0-9]*) req="" ;; esac
fi
state="$base/ghost-intel-nudge"
mark="$state/$session"
mkdir -p -m 700 "$state" 2>/dev/null
statok=""
[ -d "$state" ] && [ -O "$state" ] && [ ! -L "$state" ] && statok=1
last="" lastreq=""
[ -n "$statok" ] && [ -f "$mark" ] && read -r last lastreq 2>/dev/null <"$mark"
case "$last" in '' | *[!0-9]*) last=0 ;; esac
# already reminded during this request: quiet until the next message (strict mode may still deny below)
[ -z "$strict" ] && [ -n "$req" ] && [ "$lastreq" = "$req" ] && exit 0

if [ -n "$firm" ] && [ "$tool" != "Bash" ]; then
  verdict="$(py "$asked" "$requests/$session")"
  verdict="${verdict%%$'\n'*}"
fi
if [ -n "$firm" ] && [ -n "$strict" ] && [ "$verdict" = "deny" ]; then
  # GHOST_STRICT=1 only. Marker first. It cannot be removed (or a parallel call just did) = allow, so nothing can loop.
  rm "$requests/$session" 2>/dev/null || exit 0
  # the retry that is now allowed does not also need the reminder
  [ -n "$statok" ] && { printf '%s\n' "$now" >"$mark"; } 2>/dev/null
  printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"This creates new visible UI and no Ghost Intel choice has run for this request. Run ghost-fork plan and the forks it lists, starting with the overall look (see the ghost-intel skill). If it truly is not an intent choice, or a line marked firm on the intent page already decides it, say why in one line and write again."}}'
  exit 0
fi
# No mark folder, or no mark written = stay silent, so a broken temp folder cannot make it repeat on every write.
[ -n "$statok" ] || exit 0
if [ "$verdict" != "deny" ]; then
  if [ -f "$asked" ] && [ -O "$asked" ] && [ ! -L "$asked" ]; then
    at="$(stat -c %Y "$asked" 2>/dev/null || stat -f %m "$asked" 2>/dev/null)"   # GNU, else macOS
    case "$at" in '' | *[!0-9]*) at=0 ;; esac
    [ $((now - at)) -lt 600 ] && exit 0
  fi
  [ $((now - last)) -lt 600 ] && exit 0
fi
{ printf '%s %s\n' "$now" "$req" >"$mark"; } 2>/dev/null || exit 0
printf '%s\n' "$REMIND"
exit 0
