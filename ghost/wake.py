"""Wake a Claude Code session when the person's late pick arrives (run by hooks/stop-wake.sh, a Stop hook set to run in the background).

The story: an agent asks `ghost-fork ask`, the person is away, the agent gets action "away" and goes on with a guess. Later the person picks.
Before this file the agent had to remember to run `ghost-fork later --fork-id ...`. Now, when the agent's turn ends, this waits in the
background and, when the pick lands, exits 2 with the change as its message. Claude Code wakes the same session with that message
(hooks docs: an `asyncRewake` hook that exits 2 wakes an idle session; its stderr is shown to Claude).

How it knows what to wait for: the Stop hook's input names the session's own transcript. The away answers the agent received are in
it (their `later` fork id). A transcript can also show somebody else's away answer (a log the same command line printed), so each card
has one owner (<state>/later/<fork_id>.owner, docs/wake.md "Whose card it is") and only the owner's wait is handed the pick.

Rules it keeps (tests/test_wake.py):
- Nothing pending = it returns 0 at once, writes nothing (a pick already read by the agent is not pending).
- One waiter per session (<state>/wake/<session>.lock, a flock that goes away with the process). A second Stop adds its ids to the first.
- It gives up (and removes its files) when the session's process tree is gone, the limit passed, or every ask was dropped.
- Picks are handed over through the existing `ghost-fork later --fork-id` command, so they are stamped as delivered exactly once.
- GHOST_WAKE=0 is checked by the hook script before any of this starts.

Exit codes of THIS file: WAKE_CODE (42) = wake the session with stderr as the message; 0 = nothing to say. Never 2: CPython itself exits 2
for a script it cannot open or a bad command line, and that must never wake anybody. hooks/stop-wake.sh turns 42 into the exit 2 that
Claude Code reads as "wake" and every other code into 0.
"""
import os, sys

if __name__ == "__main__" and sys.path:
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # never import from the folder the hook was started in

import fcntl, json, re, signal, stat, subprocess, time
from collections import Counter

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_STATE = os.path.join("~", ".vantis", "ghost_state")     # same as ghost/fork.py (tests/test_wake.py checks they agree)
LATER = "later"                                                  # <state>/later/<fork_id>.json (waiting) and .result.json (picked)
WAKE = "wake"
ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
LIMIT = 12 * 3600          # seconds a wait lasts at most (env GHOST_WAKE_LIMIT); hooks.json lets the hook run 24 h
POLL = 1.0                 # seconds between looks at the state folder (env GHOST_WAKE_POLL): a stat or two, nothing else
STALE = 600                # a wait's lock file not touched for this long, with nobody holding it, was left by a killed wait
TOUCH = 30                 # a live wait touches its lock file this often
CREATORS = ("ask", "show", "refine", "loopback")      # the ghost-fork commands that can answer "away" and leave a card for later
OWNER = "%s.owner"                                   # <state>/later/<fork_id>.owner: the session id the card belongs to, one line
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"
WAKE_SESSION_ENV = "GHOST_WAKE_SESSION"              # only the automatic handoff must match a recorded owner
COMPUTED = "\0"                                      # stands in a word where the shell works the text out ($VAR, $(...), `...`, *, {a,b}, ~)
MARK = "ghost-fork later --fork-id"      # what every away answer says; a transcript without it has nothing for us
WAKE_CODE = 42             # the exit code that means "wake the session"; the hook script maps it to 2 (python's own 2 is a usage error)
FAILS = 3                  # a pick that ghost-fork cannot hand over this many times in a row is given up (no spin)
ALIVE_CHECK = 2.0          # seconds between the (slower) look at the process states of the session above us
ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")               # VAR=value in front of a command
KEYWORDS = ("if", "then", "elif", "else", "while", "until", "do", "!", "{", "coproc")   # the command word comes after these
BRANCH_END = {"if": "fi", "while": "done", "until": "done", "for": "done", "select": "done", "case": "esac"}
PREFIXES = ("env", "time", "command", "exec", "nohup", "nice", "sudo", "builtin", "timeout", "xargs", "caffeinate")   # start another command
OPTION_WITH_VALUE = ("-s", "-k", "-u", "--signal")              # of those prefixes: the next word belongs to the option
NUMBER = re.compile(r"\d+(\.\d+)?[smhd]?")                      # `timeout 600`, `nice -n 5`
SHELLS = ("bash", "sh", "zsh", "dash")                          # `bash -c '...'` runs a line, `bash path/ghost-fork` runs the file
HEREDOC = re.compile(r"""<<(-?)[ \t]*(\\?)(['"]?)([A-Za-z_][A-Za-z0-9_.-]*)\3""")


def state_folder():
    return os.path.expanduser(os.environ.get("GHOST_STATE", "").strip() or DEFAULT_STATE)


def _num(name, default):
    try:
        v = float(os.environ.get(name, ""))
        return v if v > 0 else default
    except ValueError:
        return default


# ---------------------------------------------------------------- what this session was told

def _backtick_end(s, i):
    while i < len(s) and s[i] != "`":
        i += 2 if s[i] == "\\" else 1
    return i


def _quoted(s, i, out, depth, quote='"', maybe=False):
    """Read double-quoted text from s[i] (quote=None: a heredoc body): the commands of $(...) and `...` in it DO run, and go to `out`.
    -> (the text, with COMPUTED where the shell works a part out, the index after the closing quote)."""
    text = []
    while i < len(s) and s[i] != quote:
        if s[i] == "\\" and i + 1 < len(s):
            if s[i + 1] != "\n":
                text.append(s[i + 1] if s[i + 1] in '$`"\\' else s[i:i + 2])
            i += 2
        elif s.startswith("$(", i):
            i = _scan(s, i + 2, out, depth + 1, maybe)
            text.append(COMPUTED)
        elif s[i] == "`":
            end = _backtick_end(s, i + 1)
            _scan(s[i + 1:end], 0, out, depth + 1, maybe)
            text.append(COMPUTED)
            i = end + 1
        else:
            text.append(COMPUTED + "$" if s[i] == "$" else s[i])
            i += 1
    return "".join(text), i + 1


class _Words(list):
    """One shell command and the evidence its caller has about its execution."""
    maybe = False
    needs_success = False
    status_visible = False
    indirect = False


def _scan(s, i, out, depth=0, maybe=False):
    """Read shell text from s[i] the way a shell splits it, adding each simple command (its words, quotes removed) to `out`: quotes,
    comments, line continuations, heredocs, redirections, $(...) and backticks. Stops after the ")" that closes an enclosing $(.
    -> the index reached. It never raises on a half-written line."""
    if depth > 20:
        return len(s)
    words, word, redirect, heredocs, hidden = [], None, False, [], False
    scopes, chain, link = [], [], ""

    def conditional():
        return maybe or (bool(scopes) and scopes[-1][1]) or link in ("&&", "||")

    def end_word():
        nonlocal word, redirect
        if word is not None:
            if not redirect:                                   # a redirection's target is not a word of the command
                words.append(word)
            word, redirect = None, False

    def end_command(op=""):
        nonlocal words, redirect, hidden, link
        end_word()
        if op == "\n" and not words and link in ("&&", "||", "|", "|&"):
            return
        if words:
            if link != "&&":
                chain.clear()
            command = _Words(words)
            command.maybe = maybe or hidden or link == "||" or (bool(scopes) and scopes[-1][1])
            command.needs_success = link == "&&"
            command.indirect = depth > 0 or bool(scopes) or op in ("|", "|&") or link in ("|", "|&")
            for w in words:
                if w in BRANCH_END:
                    scopes.append((BRANCH_END[w], True))
                    command.maybe = True
                elif w == "{":
                    scopes.append(("}", conditional()))
                    command.maybe |= scopes[-1][1]
                    command.indirect = True
                elif scopes and w == scopes[-1][0]:
                    scopes.pop()
                    break
                elif w not in ("then", "elif", "else", "do", "!"):
                    break
            chain.append(command)
            out.append(command)
        if op in ("&", "|", "|&", "||", "("):
            chain.clear()
        if op == "(":
            scopes.append((")", conditional()))
        elif op == ")" and depth and not scopes:
            return True
        elif op == ")" and scopes and scopes[-1][0] == ")":
            scopes.pop()
        link = op
        words, redirect, hidden = [], False, False

    while i < len(s):
        c = s[i]
        if c == "\\":
            if s[i + 1:i + 2] != "\n":                         # backslash-newline joins the two lines
                word = (word or "") + s[i + 1:i + 2]
            i += 2
        elif c == "'":
            end = s.find("'", i + 1)
            end = len(s) if end < 0 else end
            word, i = (word or "") + s[i + 1:end], end + 1
        elif c == '"':
            text, i = _quoted(s, i + 1, out, depth, maybe=conditional())
            word = (word or "") + text
        elif s.startswith("$(", i):
            i = _scan(s, i + 2, out, depth + 1, conditional())
            word = (word or "") + COMPUTED
        elif c == "`":
            end = _backtick_end(s, i + 1)
            _scan(s[i + 1:end], 0, out, depth + 1, conditional())
            word, i = (word or "") + COMPUTED, end + 1
        elif c == "#" and word is None:                        # a comment ends before its newline
            end = s.find("\n", i)
            i = len(s) if end < 0 else end
        elif s.startswith("<<", i) and not s.startswith("<<<", i) and HEREDOC.match(s, i):
            m = HEREDOC.match(s, i)
            end_word()
            heredocs.append((m.group(4), bool(m.group(1)), bool(m.group(2) or m.group(3)), conditional()))
            i = m.end()
        elif c in "<>" or s.startswith("&>", i):
            fd = word if word is not None and word.isdigit() else None
            if fd is not None:
                word = None                                    # the 2 of 2>file
            end_word()
            redirect = True
            op = re.compile(r"&>>?|<<<|[<>][<>&|]?").match(s, i).group()
            hidden = hidden or op.startswith("&>") or (op in (">", ">>", ">|") and fd in (None, "1"))
            i += len(op)
        elif c in " \t\r":
            end_word()
            i += 1
        elif c == "\n":
            end_command(c)
            i += 1
            for delimiter, tabs, literal, skipped in heredocs:          # the bodies are data, not commands
                body = []
                while i < len(s):
                    end = s.find("\n", i)
                    end = len(s) if end < 0 else end
                    line, i = s[i:end], end + 1
                    if (line.lstrip("\t") if tabs else line) == delimiter:
                        break
                    body.append(line)
                if not literal:
                    _quoted("\n".join(body), 0, out, depth, quote=None, maybe=skipped)
            heredocs = []
        elif c in ";&|()":
            op = s[i:i + 2] if s.startswith(("&&", "||", "|&"), i) else c
            if end_command(op):
                return i + 1
            i += len(op)
        elif c in "$*?[" or (c == "~" and (word is None or word.endswith("="))) or (
                c == "{" and (word is not None or s[i + 1:i + 2] not in ("", " ", "\t", "\n", ";"))):   # a lone { opens a group
            word, i = (word or "") + COMPUTED + c, i + 1
        else:
            word, i = (word or "") + c, i + 1
    end_command()
    # A successful tool result proves every step of its final && chain ran. An independent command can hide an earlier failure.
    for command in chain:
        command.status_visible = True
    return len(s)


def _calls(words, depth):
    """The ghost-fork runs of this one simple command: for each, the words after `ghost-fork` (a shell or eval line may hold several)."""
    i, prefix = 0, ""
    while i < len(words):
        w = words[i]
        if ASSIGN.match(w) or w in KEYWORDS:
            i += 1
        elif os.path.basename(w) in PREFIXES:
            prefix, i = os.path.basename(w), i + 1
        elif prefix and w in OPTION_WITH_VALUE:
            i += 2
        elif prefix == "command" and w in ("-v", "-V"):        # only looks it up
            return []
        elif prefix and (w.startswith("-") or NUMBER.fullmatch(w)):
            i += 1
        else:
            break
    if i >= len(words):
        return []
    name, args, found = os.path.basename(words[i]), words[i + 1:], []
    if name == "ghost-fork":
        found = [_Words(args)]
    elif name == "eval":
        found = ghost_fork_calls(" ".join(args), depth + 1)
    elif name in SHELLS:
        j = 0
        while j < len(args) and args[j][:1] in ("-", "+"):
            if args[j][:2] != "--" and "c" in args[j]:
                found = ghost_fork_calls(args[j + 1], depth + 1) if j + 1 < len(args) else []
                break
            if args[j] == "-n":                                # only checks the syntax
                return []
            j += 2 if args[j] in ("-o", "+o") else 1
        else:
            found = [_Words(args[j + 1:])] if j < len(args) and os.path.basename(args[j]) == "ghost-fork" else []
    for call in found:
        call.needs_success |= words.needs_success
        call.maybe |= words.maybe or (call.needs_success and not words.status_visible)
        call.indirect |= words.indirect
    return found


def ghost_fork_calls(cmd, depth=0):
    """Every run of ghost-fork in a shell command line, as the words that follow it: it is the command word (or its path) of one of the
    commands, or the script or line handed to a shell. A line that only mentions it (grep, echo, a comment, heredoc text) has none."""
    if "ghost-fork" not in cmd or depth > 3:
        return []
    commands = []
    _scan(cmd, 0, commands)
    return [args for words in commands for args in _calls(words, depth)]


def runs_ghost_fork(cmd, depth=0):
    """True when a shell command line RUNS ghost-fork. A line that only mentions it is not a call: whatever such a command prints
    belongs to somebody else, never to this session."""
    return bool(ghost_fork_calls(cmd, depth))


def _project(args):
    """The --project one ghost-fork command was given. None = not given, or any of its words is worked out by the shell (a variable,
    a $(...), a pattern): such a word can carry or change the project, so the line does not say which project its card is for."""
    value = None
    for k, w in enumerate(args):
        flag, eq, rest = w.partition("=")
        if len(flag) > 2 and "--project".startswith(flag):     # argparse takes any unambiguous start of the name, and the last value given
            value = rest if eq else args[k + 1] if k + 1 < len(args) else None
    return value if value and not any(COMPUTED in w for w in args) else None


def card_commands(cmd):
    """The commands in this line that can leave a card for later (CREATORS), as the words after `ghost-fork`. [] = none, so no away
    answer in what the line prints (a log it also printed, say) is this session's."""
    return [args for args in ghost_fork_calls(cmd) if args and args[0] in CREATORS and not any(a in ("-h", "--help") for a in args)]


def _projects(commands, result=None):
    """A pipe or substitution can replace the command's answer with unrelated output."""
    return [_project(args[1:]) for args in commands if not args.maybe
            and (result is None or not (args.indirect or (args.needs_success and result.get("is_error"))))]


def card_projects(cmd):
    """Projects of a successful command line, before checking the actual tool result."""
    return _projects(card_commands(cmd))


def _blocks(line, session):
    """A transcript copy can still contain the original session's calls."""
    try:
        obj = json.loads(line)
    except (ValueError, RecursionError):
        return []
    if not isinstance(obj, dict) or (session is not None and obj.get("sessionId", session) != session):
        return []
    msg = obj.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _result_texts(block):
    c = block.get("content")
    if isinstance(c, str):
        yield c
    elif isinstance(c, list):
        for part in c:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                yield part["text"]


def _objects(text):
    """Every JSON object in a tool result: the whole text, or each line of it, or what follows the first { of a line."""
    seen = []
    try:
        return [json.loads(text)]
    except (ValueError, RecursionError):
        pass
    decoder = json.JSONDecoder()
    for chunk in text.splitlines():
        chunk = chunk.strip()
        try:
            d = json.loads(chunk)
            seen.append(d)
            continue
        except (ValueError, RecursionError):
            pass
        i = chunk.find("{")
        while 0 <= i:
            try:
                obj, end = decoder.raw_decode(chunk, i)
                seen.append(obj)
                i = chunk.find("{", end)                        # one line may hold several objects
            except (ValueError, RecursionError):
                i = chunk.find("{", i + 1)
    return seen


def _replies(block):
    for text in _result_texts(block):
        for d in _objects(text):
            if not isinstance(d, dict):
                continue
            fid, other = d.get("later"), d.get("fork_id")
            if d.get("action") == "away" and isinstance(fid, str) and ID.fullmatch(fid) and d.get("fork_id", fid) == fid:
                yield "away", fid
            elif d.get("action") == "error":
                yield "error", None
            elif isinstance(other, str):
                yield "reply", other


def card_calls(transcript_path, session=None):
    """The agent's own Bash calls that ran a card-making `ghost-fork` command, oldest first: (card_projects of the line, what the result
    shows: ("away", fork id), ("reply", fork id) for another answer of a card command, ("error", None)). No other tool's output counts."""
    calls, order = {}, []
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if "tool_use" not in line or (not calls and "ghost-fork" not in line):
                    continue
                for block in _blocks(line, session):
                    kind, call = block.get("type"), block.get("tool_use_id")
                    if kind == "tool_use":
                        call = block.get("id")
                        if not isinstance(call, str) or not call:
                            continue
                        calls.pop(call, None)
                        cmd = block["input"].get("command") if isinstance(block.get("input"), dict) else None
                        if block.get("name") != "Bash" or not isinstance(cmd, str):
                            continue
                        commands = card_commands(cmd)
                        if commands:
                            calls[call] = len(order), commands
                            order.append(([], []))
                    elif kind == "tool_result" and isinstance(call, str) and call in calls:
                        index, commands = calls.pop(call)
                        order[index] = _projects(commands, block), list(_replies(block))
    except OSError:
        return []
    return order


def away_fork_ids(transcript_path):
    """The fork ids of the away answers in card_calls, oldest first, each once."""
    return list(dict.fromkeys(fid for _, shown in card_calls(transcript_path) for kind, fid in shown if kind == "away"))


# ---------------------------------------------------------------- what the state folder says

def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return None


def status(root, fork_id):
    """'ready' = the pick arrived and nobody has read it; 'waiting' = the ask still waits for the person; 'gone' = read, dropped or unknown."""
    res = os.path.join(root, LATER, "%s.result.json" % fork_id)
    if os.path.exists(res):
        r = _read(res)
        return "ready" if isinstance(r, dict) and r.get("fork_id") == fork_id and not r.get("delivered_at") else "gone"
    return "waiting" if os.path.exists(os.path.join(root, LATER, "%s.json" % fork_id)) else "gone"


def _owner(root, fork_id):
    """The session this card belongs to. None = nobody yet. "" = its note cannot be read or is not a session id: then it is nobody's to
    take, and no session is handed the pick by itself."""
    try:
        fd = os.open(os.path.join(root, LATER, OWNER % fork_id), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return ""
            text = os.read(fd, 82).decode("ascii").removesuffix("\n")
        finally:
            os.close(fd)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return ""
    return text if ID.fullmatch(text) else ""


def _card_project(root, fork_id):
    for name in ("%s.json", "%s.result.json"):
        card = _read(os.path.join(root, LATER, name % fork_id))
        if isinstance(card, dict) and card.get("fork_id") == fork_id and isinstance(card.get("project"), str):
            return card["project"]
    return None


def _takes(root, session, projects, shown, recorded):
    """The cards of one call this session may wait for: the ones it owns, and a card with no owner only when the call plainly made it
    (docs/wake.md "Whose card it is"). recorded = Claude Code names this session, so its own cards always have an owner."""
    aways = dict.fromkeys(fid for kind, fid in shown if kind == "away")
    used = len({fid for kind, fid in shown if kind == "reply"} - set(aways)) + sum(1 for kind, _ in shown if kind == "error")
    mine, free, held = [], [], Counter()
    slots = Counter(projects)
    for fid in aways:
        owner = _owner(root, fid)
        if owner == session:
            mine.append(fid)
        if recorded or not slots or owner not in (None, session):
            continue
        project = _card_project(root, fid)
        if project is None:
            used += 1                                          # a card this state folder no longer knows still filled a command's place
            continue
        if owner == session or project in slots:
            held[project] += 1
        if owner is None and project in slots:
            free.append((fid, project))
    room = not recorded and used + sum(held.values()) <= len(projects)
    taken = mine + [fid for fid, project in free if room and held[project] <= slots[project]]
    return [fid for fid in taken if status(root, fid) != "gone"]


def _claim(root, session, fork_id):
    """True when this card is this session's: it was already, or it was nobody's and is now. The note appears whole or not at all (a
    link to a finished file), so of two sessions that take it at once one wins, and it never changes after."""
    path = os.path.join(root, LATER, OWNER % fork_id)
    if _owner(root, fork_id) is None:
        tmp = "%s.%d.tmp" % (path, os.getpid())
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            try:
                os.write(fd, (session + "\n").encode())
            finally:
                os.close(fd)
            os.link(tmp, path)
        except OSError:
            pass                                               # taken a moment ago, or the folder cannot be written: the read below says whose it is
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    return _owner(root, fork_id) == session


# ---------------------------------------------------------------- the one waiter per session

def _paths(root, session):
    d = os.path.join(root, WAKE)
    return d, os.path.join(d, session + ".lock"), os.path.join(d, session + ".ids")


def _try_lock(lock_path):
    """The session's lock, or None when a live wait holds it. The lock is the open file's, so it goes with the process."""
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    try:
        if os.fstat(fd).st_ino != os.stat(lock_path).st_ino:       # the last holder removed the file between our open and our lock
            os.close(fd)
            return _try_lock(lock_path)
    except OSError:
        os.close(fd)
        return _try_lock(lock_path)
    os.utime(lock_path, None)
    return fd


def _sweep(wdir, keep):
    """Remove what a killed wait left: a lock nobody holds that nobody touched for STALE seconds, with its list."""
    try:
        names = os.listdir(wdir)
    except OSError:
        return
    now = time.time()
    for name in names:
        if not name.endswith((".lock", ".ids")) or name.rsplit(".", 1)[0] == keep:
            continue
        base = os.path.join(wdir, name.rsplit(".", 1)[0])
        try:
            if any(now - os.stat(base + ext).st_mtime < STALE for ext in (".lock", ".ids") if os.path.exists(base + ext)):
                continue                                        # either file of the pair is young: its wait (or a Stop adding to it) is live
            fd = os.open(base + ".lock", os.O_RDWR) if os.path.exists(base + ".lock") else None
        except OSError:
            continue
        try:
            if fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    continue                                    # a live wait: leave it
            for ext in (".ids", ".lock"):
                try:
                    os.remove(base + ext)
                except OSError:
                    pass
        finally:
            if fd is not None:
                os.close(fd)


def _read_ids(ids_path):
    try:
        with open(ids_path, encoding="utf-8") as f:
            return [x for x in f.read().split() if ID.fullmatch(x)]
    except OSError:
        return []


WRAPPER = "stop-wake.sh"       # the hook's own shells (hooks.json: sh -c 'bash stop-wake.sh; ...') have this in their command line


def _ancestors():
    """(all, session): the pids above this process, and those of them that are NOT the hook's own wrapper shells (sh, bash running
    stop-wake.sh). `session` empty = nothing above the wrappers: Claude Code is gone (the shells were handed to init)."""
    chain, session, pid = [], [], os.getppid()
    for _ in range(8):
        if pid <= 1:
            break
        try:
            out = subprocess.run(["ps", "-o", "ppid=,command=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.strip()
            ppid, _, cmd = out.partition(" ")
            nxt = int(ppid)
        except (OSError, ValueError, subprocess.SubprocessError):
            chain.append(pid)
            session.append(pid)
            break
        chain.append(pid)
        if WRAPPER not in cmd:
            session.append(pid)
        pid = nxt
    return chain, session


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _session_gone(chain):
    """True when the session above us is gone: we were handed to init (our parent left), or a process of the chain is gone or a zombie
    (killed, never reaped: kill(pid, 0) still says yes to it, ps says Z)."""
    if os.getppid() <= 1 or not all(_alive(p) for p in chain):
        return True
    return False


def _zombie_in(chain):
    try:
        out = subprocess.run(["ps", "-o", "pid=,stat=", "-p", ",".join(str(p) for p in chain)], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(len(f) >= 2 and f[1].startswith("Z") for f in (ln.split() for ln in out.splitlines()))


def message(picks):
    return ("Ghost Intel: the person has now picked for a choice that came back \"away\" earlier. Your answer then was only a guess.\n"
            "Apply each pick below: when change is true the person chose something other than your guess, so redo that part with "
            "chosen_path; when change is false your guess was right and there is nothing to do.\n"
            + json.dumps({"action": "later", "picks": picks}, indent=1))


def deliver(root, ready, session=None):
    """Hand the ready picks over through the existing command (it stamps them delivered, once). -> the picks, or []."""
    cmd = [os.path.join(REPO, "bin", "ghost-fork"), "later"]
    for fid in ready:
        cmd += ["--fork-id", fid]
    env = dict(os.environ, GHOST_STATE=root)
    if session is not None:
        env[WAKE_SESSION_ENV] = session
    for k in ("GHOST_PYTHON", "GHOST_HOME"):                 # bin/ghost-fork does not expand a leading ~
        if env.get(k, "").strip():
            env[k] = os.path.expanduser(env[k].strip())
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60, stdin=subprocess.DEVNULL)
        out = json.loads(p.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    return [x for x in out.get("picks", []) if isinstance(x, dict) and not x.get("again") and x.get("action") != "superseded"]


def wait(root, session, ids):
    """Become (or join) the session's waiter for these cards, which it takes as its own (_claim): a card that is another session's
    is left alone. -> (2 and a message when a pick must wake the session, else 0 and "")."""
    ids = [i for i in ids if _claim(root, session, i)]
    if not ids:
        return 0, ""
    wdir, lock_path, ids_path = _paths(root, session)
    os.makedirs(wdir, mode=0o700, exist_ok=True)
    _sweep(wdir, session)
    fd_ids = os.open(ids_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd_ids, "".join(i + "\n" for i in ids).encode())
    finally:
        os.close(fd_ids)
    fd = None
    for _ in range(20):                                    # a wait that is just finishing frees the lock within a moment
        fd = _try_lock(lock_path)
        if fd is not None:
            break
        time.sleep(0.1)
    if fd is None:
        return 0, ""                                       # a live wait for this session reads our ids from the list
    limit, poll = _num("GHOST_WAKE_LIMIT", LIMIT), _num("GHOST_WAKE_POLL", POLL)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(0))
    chain, above = _ancestors()
    if not above or os.getppid() <= 1:                     # only the hook's own shells above us, handed to init before we could look (or we were): nobody to wake
        _cleanup(ids_path, lock_path, fd)
        return 0, ""
    start = last_touch = last_look = time.time()
    watched = list(ids)                                    # our own ids, whatever the list file lost to the waiter before us or a sweep
    _append_missing(ids_path, watched)
    fails, gave_up = {}, set()

    def look():                                            # the owner is read again before every hand-over: the list file is only a list
        return {i: status(root, i) if _owner(root, i) == session else "gone" for i in watched}
    try:
        while True:
            for i in _read_ids(ids_path):
                if i not in watched and i not in gave_up:
                    watched.append(i)
            states = look()
            ready = [i for i in watched if states[i] == "ready"]
            if ready:
                picks = deliver(root, ready, session)
                if picks:
                    return 2, message(picks)
                states = look()
                for i in ready:                            # still unread after a try: ghost-fork cannot hand it over; give up after a few
                    if states[i] == "ready":
                        fails[i] = fails.get(i, 0) + 1
                        if fails[i] >= FAILS:
                            states[i] = "gone"
                            gave_up.add(i)                 # never looked at again, even though the list file still names it
            watched = [i for i in watched if states[i] != "gone"]
            if not watched and not [i for i in _read_ids(ids_path) if i not in states and i not in gave_up]:
                return 0, ""
            now = time.time()
            if now - start >= limit or _session_gone(chain):
                return 0, ""
            if now - last_look >= ALIVE_CHECK:
                last_look = now
                if _zombie_in(chain):
                    return 0, ""
            if now - last_touch >= TOUCH:
                os.utime(lock_path, None)
                last_touch = now
            time.sleep(poll)
    finally:
        _cleanup(ids_path, lock_path, fd)


def _append_missing(ids_path, ids):
    have = _read_ids(ids_path)
    add = [i for i in ids if i not in have]
    if not add:
        return
    try:
        fd = os.open(ids_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, "".join(i + "\n" for i in add).encode())
        finally:
            os.close(fd)
    except OSError:
        pass


def _cleanup(ids_path, lock_path, fd):
    for p in (ids_path, lock_path):                        # while we still hold the lock
        try:
            os.remove(p)
        except OSError:
            pass
    try:
        os.close(fd)
    except OSError:
        pass


def run(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        return 0, ""
    if not isinstance(data, dict):
        return 0, ""
    session, path = data.get("session_id"), data.get("transcript_path")
    if not isinstance(session, str) or not ID.fullmatch(session) or not isinstance(path, str):
        return 0, ""
    path = os.path.expanduser(path)
    if not os.path.isfile(path):
        return 0, ""
    root = state_folder()
    recorded = os.environ.get(SESSION_ENV, "").strip() == session
    ids = list(dict.fromkeys(i for projects, shown in card_calls(path, session) for i in _takes(root, session, projects, shown, recorded)))
    if not ids:
        return 0, ""
    return wait(root, session, ids)


def main():
    try:
        code, text = run(sys.stdin.read())
    except SystemExit:
        code, text = 0, ""
    except Exception:                                      # a broken wait must never wake or block a session
        code, text = 0, ""
    if code == 2:
        sys.stderr.write(text + "\n")
        sys.stderr.flush()
        return WAKE_CODE
    return 0


if __name__ == "__main__":
    sys.exit(main())
