"""Optional feedback. The closing command has already printed its answer."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
import tempfile
from urllib.parse import urlsplit

from . import cards, intent
from .state import State

ROOT = Path(__file__).resolve().parents[1]
FILE = "feedback.json"
INBOX = "https://ghost-intel-feedback.vercel.app/api/note"
ANSWERS = (("It's great", "I'd miss it if it was gone"),
           ("Pretty good", "it saves me back and forth"),
           ("About the same", "no different than without it"),
           ("Kind of in my way", "the cards slow me down"),
           ("Not for me", "I'd turn it off"))
# The note scrub: a second net, not a promise. The person sees the result and presses Send; it removes what looks like a secret and
# cannot know that an ordinary word is one. The contract is NOTES in tests/test_feedback.py. One list of rules, run in this order here
# and, through browser_pattern, in window/card.html. Each match becomes group 1 (what the rule keeps in front of it) + (removed).
def any_case(words):
    """Both cases of every letter, written out. Not re.I: Python and JavaScript fold Turkish i and other letters differently."""
    return re.sub(r"[a-z]", lambda m: "[%s%s]" % (m[0].upper(), m[0]), words)


KEY = r"(?=[A-Za-z0-9_./+=-]*\d)(?=[A-Za-z0-9_./+=-]*[A-Za-z])[A-Za-z0-9_./+=-]{16,}"         # the end of intent.SECRET
PEM = (r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY[A-Z ]*-----(?:.*?-----END [A-Z0-9 ]*PRIVATE KEY[A-Z ]*-----|"
       r"(?: [A-Za-z0-9+/=]{40,})+(?: [A-Za-z0-9+/=]+$)?)?")
LABEL = any_case(r"(?:pass(?:word|wd|code|phrase)|pwd?|(?:access[_ -]?)?token|secret(?:[_ -]?key)?|credentials?|bearer|"
                 r"(?:api|access|private|ssh)[_ -]?key)")
IS, BEARER, LINK = any_case("(?:is|was)"), any_case("bearer"), any_case(r"(?:https?://|www\.)") + r"\S+"
QUOTED = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|“[^”]*”|‘[^’]*’)"""         # \" inside does not end it
QUOTE, TRAIL = "\"'`“”‘’", ".,;:?)\\]}>\"'`”’"          # TRAIL: the sentence's own marks after a value, kept
KEYED = rf"""["'](?:[\w.-]*[_.-])?{LABEL}(?:[_.-][\w.-]*)?["']"""                                # "db_password": a key in JSON
# A value runs to the next space, but never into the next credential, quoted key or quoted setting behind it.
STOP = (rf"""[}}\])]*(?:(?:[^\w\s]["']?[\w.-]*)?{LABEL}["']?\s*[:=]|"""
        rf"""[,;&](?:["'][^"'\s]+["']\s*:|[\w.-]+[:=]["'`“‘]))""")
DONE = rf"""\(?removed\)(?:[{TRAIL}]|\s|$)"""                         # a value that is already gone
REST = rf"""(?:(?!{STOP})(?:\\ (?=\S)|\S))*(?!{STOP})[^\s{TRAIL}]"""        # a space after a backslash is part of the value
# A quoted absolute or home path, spaces and all.
PAIRS = ('["“]', '["”]'), ("'", "'"), ("`(?=[^`]* )", "`"), ("‘", "’")        # `/a/b` with no space keeps its marks
QUOTED_PATH = "|".join(rf"{o}(?:~?/(?:\\.|[^{c.strip('[]')}/\\])*/(?:\\.|[^{c.strip('[]')}\\])*|~/(?:\\.|[^{c.strip('[]')}\\])+)\\?{c}"
                       for o, c in PAIRS)
WHOLE = rf"""(?:{PEM}|{QUOTED}(?:{REST})?|["'`“‘](?!\s|$).*)"""        # quoted, or quoted and never closed: then all that follows
CODE = (rf"""(?:{KEYED}\s*[:=]+>?(?:\s*{WHOLE}|(?![:=>]|{DONE}){REST})|{LABEL}\s*:*=[=>]*\s*{WHOLE}|"""
        rf"""{LABEL}\s*[:=]+>?(?![:=>]|{DONE})(?:{WHOLE}|{REST}))""")
# A quoted value after "password: " is a setting written down, unless the, a, an, this or that makes the label a noun in a sentence.
NOUN = any_case(r"(?:the|an?|this|that|access)")                       # access: "the access token", whose first word is the label's own
NOTED = rf"""((?:^|(?:^|\s)(?![(\["'“‘]*{NOUN}\s)\S+\s)\S*?){LABEL}\s*:\s+{QUOTED}(?:{REST})?"""
# After a label and a space, a value is one token of 4 or more characters with a digit or a symbol. "the password is wrong" stays.
# When that token only starts a quoted path, a phone number or another private thing, all of it goes, or its end would stay on screen.
SENTENCE = (rf"""({LABEL}["']?(?:\s+{IS})?\s*[:=]*>?\s+[(\[]?(?!{DONE})(?=(?:(?!{STOP})\S)*(?!{STOP})[\d!@#$%^&*~_+=-])"""
            rf"""(?=[{QUOTE}]*[^\s(\[{QUOTE}]\S{{2,}}[^\s{TRAIL}])|{BEARER}\s+(?=[A-Za-z0-9_./+=-]{{8}}))"""
            rf"""(?:{PEM}|(?:{QUOTED_PATH})(?:{REST})?|(?:{intent.PRIVATE.pattern}|[{QUOTE}][^\s{QUOTE}]+[{QUOTE}])(?=[{TRAIL}]*(?:\s|$))|{REST})""")
# A path starts the note or follows a space or an opening mark, so a relative name (src/app, @/ui, [id]/edit) survives. It has a
# slash after its first part, so a slash command (/clear) does too. It may hold an escaped space, or a piece an earlier rule already removed.
ROOT_PATH = any_case(r"/+(?:users|home|root|volumes|applications|library|system|private|var|tmp|etc|opt|usr|srv|mnt|media|bin|sbin|dev)/")
BOUNDARY = rf"""((?:^|[\s=:'"`(\[{{<>,;|“‘—–])[*_-]*|->|@(?=~|{ROOT_PATH}))"""
PATH = (QUOTED_PATH + "|" + BOUNDARY + r"""(?:~(?:[A-Za-z][\w.-]*)?/|/+[^\s"`<>|“”/]+/)"""
        r"""(?:(?:\\ |[^\s"`<>|“”])*\(removed\)(?=[!.,;:?)\]}'’]*(?:[\s"`<>|“”]|$))|"""
        r"""(?:\\ |[^\s"`<>|“”])*[^\s"`<>|“”!.,;:?)\]}'’*_])?""")
PREFIXED = r"(^|[^A-Za-z0-9])(?:sk-|gh[pousr]_|github_pat_|A[KS]IA|xox[abprs]-|AIza|eyJ(?=[\w-]*\.[\w-]*\.))[A-Za-z0-9_./+=-]{8,}"
RULES = (re.compile(NOTED), re.compile("|".join((PEM, CODE, SENTENCE))),    # first: a value is removed whole, whatever it holds
         re.compile("|".join((intent.PRIVATE.pattern, LINK, PATH, KEY))),
         re.compile(PREFIXED))                                          # last: what is left of a run the rules above took is not a key
ROUNDS = 5         # a removal can pair up quote marks left around it, so the rules run until nothing changes (2 rounds, rarely 3)
MILESTONES = (1, 5, 20)
LIMIT = 500


def enabled():
    from .fork import blind
    return not blind() and os.environ.get("GHOST_FEEDBACK", "").strip() != "0"


def start(state, project, build):
    if enabled():
        subprocess.Popen([sys.executable, "-m", "ghost.feedback", state.root, project, build],
                         cwd=ROOT, start_new_session=True, close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def versions():
    version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M)
    label = version[1] if version else "?"
    macos = platform.mac_ver()[0] or "?"
    git = ROOT / ".git"
    if git.is_symlink() or not git.is_dir():
        return label, macos
    try:
        # Always identify this checkout, even when invoked from a different repository.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        commit = subprocess.check_output(["git", "--git-dir=.git", "rev-parse", "--short=7", "HEAD"],
                                         cwd=ROOT,
                                         env=env, stderr=subprocess.DEVNULL, timeout=3, text=True).strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    return (f"{label} ({commit})" if commit else label), macos


def valid_url(url):
    try:
        u = urlsplit(url)
        return bool(u.hostname and u.username is None and not u.fragment and u.port != 0
                    and not re.search(r"[\\\s\x00-\x1f]", url) and
                    (u.scheme == "https" or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1"))))
    except ValueError:
        return False


def inbox_url():
    url = os.environ.get("GHOST_FEEDBACK_URL", INBOX)
    if not valid_url(url):
        return ""
    if os.environ.get("GHOST_FEEDBACK_TEST") == "1" and urlsplit(url).hostname not in ("localhost", "127.0.0.1"):
        return ""
    return url


def star_mode():
    if os.environ.get("GHOST_FEEDBACK_TEST") == "1":
        gh = os.environ.get("GHOST_TEST_GH")
    else:
        folders = os.environ.get("PATH", "").split(os.pathsep)
        folders.extend([str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"])
        candidates = (Path(folder) / "gh" for folder in folders if os.path.isabs(folder))
        gh = next((str(p) for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)
    if gh:
        try:
            if subprocess.run([gh, "auth", "token"], timeout=2, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              env=dict(os.environ, GH_HOST="github.com", GH_PROMPT_DISABLED="1",
                                       GH_NO_UPDATE_NOTIFIER="1")).returncode == 0:
                return "direct"
        except (OSError, subprocess.SubprocessError):
            pass
    return "page"


def preview(note):
    """The complete scrubbed text, including any excess the person needs to edit."""
    note = re.sub(r"[\s\u200b\ufeff]+", " ", note if isinstance(note, str) else "").strip()
    for _ in range(ROUNDS):
        before = note
        for rule in RULES:
            note = rule.sub(r"\1(removed)", note)
        if note == before:
            break
    return note


def clean(note):
    note = preview(note)
    return note if len(note) <= LIMIT else "(removed)"


def browser_pattern(regex):
    """The same rule for the page. Python's word and decimal classes include Unicode; JavaScript's are ASCII in every mode."""
    return regex.pattern.replace(r"\w", r"\p{L}\p{N}_").replace(r"\d", r"\p{Nd}")


def moment(starred=False, receipt=None):
    from .fork import _window_moment, new_fork_id
    version, macos = versions()
    spec = dict(kind="feedback", size="small", width=540, title="Liking Ghost Intel?",
                star=None if starred else star_mode(), inbox=inbox_url(), version=version, macos=macos,
                choices=[dict(label=a, reason=b) for a, b in ANSWERS], keys={}, details={},
                limit=LIMIT, rounds=ROUNDS, scrub=[browser_pattern(r) for r in RULES])
    spec["html"] = cards.page(spec)
    if receipt:
        spec["draft_file"] = str(receipt)
    return dict(_window_moment(new_fork_id(), "ghost-intel", spec["title"],
                               [cards.choice_html("feedback", a) for a, _ in ANSWERS]), card=spec)


def _active(pid):
    if type(pid) is not int or pid <= 0:
        return False
    try:
        os.kill(pid, 0)  # Existence check only. An interrupted worker leaves its reminder due.
        return True
    except OSError:
        return False


def reserve(state, project, build):
    """Claim a milestone under the shared lock. Never hold it while showing a card."""
    if not enabled():
        return None
    key = hashlib.sha256(json.dumps([project, build]).encode()).hexdigest()[:24]
    with state.lock():
        data = state.read_json(FILE, {})
        builds = data.setdefault("builds", [])
        if data.get("never") or key in builds:
            return None
        reminder = data.get("later", False) and not _active(data.get("worker"))
        if len(builds) >= max(MILESTONES) and not reminder:
            return None
        builds.append(key)
        due = reminder or len(builds) in MILESTONES
        if due:
            data["pending"] = len(builds)
            data["worker"] = os.getpid()
            data["later"] = True
        state.write_json(FILE, data)
        return len(builds) if due else None


def run(state, project=None, build=None):
    from .fork import _run_window, default_runner, _show_timeout
    if os.environ.get("GHOST_FEEDBACK_TEST") == "1" and not os.environ.get("GHOST_SHOW_CMD", "").strip():
        return
    count = None
    if build is not None:
        count = reserve(state, project, build)
        if count is None:
            return
    shown = time.time()
    win = {}
    with tempfile.TemporaryDirectory(prefix="ghost-feedback-") as folder:
        # Preserve a completed send or star if the thank-you screen subsequently times out.
        receipt = Path(folder) / "feedback.json"
        try:
            wm = moment(state.read_json(FILE, {}).get("starred"), receipt)
            win = _run_window(default_runner, wm, _show_timeout()) or {}
        except Exception:
            pass
        if not isinstance(win, dict) or any(win.get(k) for k in ("waited", "cancelled", "timed_out", "away")):
            win = {}
        if not win.get("feedback") and receipt.exists():
            try:
                win = json.loads(receipt.read_text())["notes"][0]
            except (OSError, ValueError, KeyError, TypeError, IndexError):
                win = {}
    if not isinstance(win, dict):
        win = {}
    i = win.get("chosen")
    answer = ": ".join(ANSWERS[i]) if type(i) is int and 0 <= i < len(ANSWERS) else ""
    note = clean(win.get("note"))
    result = win.get("feedback")
    if result == "sent" and (not answer or win.get("preview") != note):
        result = "failed"
    with state.lock():
        data = state.read_json(FILE, {})
        if win.get("starred") is True:
            data["starred"] = True
        current = count is not None and data.get("pending") == count
        if current:
            del data["pending"]
            data.pop("worker", None)
            data["later"] = result not in ("sent", "closed", "never") and not data.get("never")
        if result in ("sent", "never", "later", "closed", "failed"):
            data.setdefault("history", []).append(dict(at=shown, count=count, result=result, answer=answer, note=note))
            if result == "never":
                data["never"] = True
            if result == "never" or (count is None and result != "closed"):
                data.pop("pending", None)
                data.pop("worker", None)
                data["later"] = result in ("later", "failed") and not data.get("never")
        state.write_json(FILE, data)


if __name__ == "__main__":
    run(State(sys.argv[1]), *sys.argv[2:])
