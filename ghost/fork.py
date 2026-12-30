"""One command a building agent calls at a fork.   python -m ghost.fork ask|undo|stats   (see docs/agent-protocol.md)

ask   : options -> a cheap no-model estimate: can this fork possibly be acted on?
          no  (the early path): the window opens AT ONCE, in an order drawn from the fork id; see + predict + gate run in the background
              while the user looks and are finished before the user's click is saved or learned. The fork row says "path": "early".
          yes (the full path, "path": "full"): see -> predict -> gate -> (act: return the pick, show nothing) or (ask: window -> click ->
              save the click -> return), as before.
        Options may be pages (.html) or anything else a person picks between: text (.txt, .md: a title, a line of copy, a bill) or code.
        Non-HTML options are wrapped into a clean readable card (large type for a title, mono for code) here; the window is not changed.
        The dial counts and links move at click time (no model), so the next fork sees the click even while the learn still runs.
        Learning from the click does NOT hold the answer back: the click is saved first in <state>/pending/<fork_id>.json (the
        durable journal), `ask` returns, and a detached background step (`learn-pending`, with a time limit) finishes the learn.
        The next `ask` never waits for it; a step that died is started again by the next `ask`, and the learn itself counts once.
away  : (part of ask) the person has not touched the picker for the away limit, or pressed "Decide later": the agent gets its best guess
        at once, marked unsure; the ask waits in the background and its pick comes back later as a change to apply.
later : the deferred picks that arrived since (each handed back once) and the asks still waiting for the person.
undo  : the brain acted on its own and the user did not like it: record that call as wrong, learn from the correction.
stats : forks, asked, acted, undone, the asked-rate over the last 10 forks, the trend of the last 20 (chance and asked or acted),
        and the size of what a prediction reads.
seed  : (with GHOST_AUTOSEED=1 it also runs by itself, once per project, from the SessionStart hook: ghost/autoseed.py; off by default) read about 100 days of the user's history (git diffs of UI files, the user's own words in notes) into a few plain CONTEXT lines on the general layer (ghost/seed.py). Context only: it never moves a pick, a sure number or an ask.
review: a run as steps (a folder of screenshots or a recording) in the card window; approve, or needs work with pinned notes.
        The engine is ghost/review.py; the answer is its one JSON line (see "review a run" below).
collect: gather a click and nothing else: shows ALL options (shuffled from the set and fork names), records the user's click and mouse signals, makes
        no model call, no prediction, no learn, no background step (see collect() below).
compare: practice only. Each past fork, from only what came before it: the brain's guess against a plain notes file (ghost/compare.py).

Every command prints exactly one JSON object. Errors print {"action": "error", "error": "..."} and exit 1; nothing is
learned or saved when a command errors. The window is run by a function you can swap (tests do): runner(moment_path, timeout) -> dict.
Forks live in <state>/forks.jsonl (append only: a "fork" row per fork, an "undo" row per undo).
"""
import argparse, base64, contextlib, fcntl, hashlib, io, json, math, os, random, re, shlex, shutil, signal, statistics, struct, subprocess, sys, tempfile, threading, time, uuid, zlib


import html as html_mod

from ghost import builds as builds_mod, cardcheck as cardcheck_mod, cards as cards_mod, decisions as decisions_mod, dials as dials_mod, focus as focus_mod, gate as gate_mod, learn as learn_mod, links as links_mod, llm as llm_mod, memory as memory_mod, predict as predict_mod, review as review_mod, see as see_mod, window as window_mod
from ghost.state import REPO, State, StateNameError, true_path
from ghost.wake import SESSION_ENV, WAKE_SESSION_ENV, _owner

FORKS = "forks.jsonl"
ASK_STAMP = "ghost-intel-last-ask"   # in $TMPDIR; hooks/fork-nudge.sh reads its age. Same name there.
DEFAULT_STATE = os.path.join("~", ".vantis", "ghost_state")   # ghost/state.py defines no default, so this one (from the brief)


def state_folder(flag=None):
    """The state folder for ghost-fork, ghost-page and ghost-sleep: --state if given, else env GHOST_STATE if set and not empty, else
    DEFAULT_STATE. ~ expanded. The name rule in ghost/state.py still applies when the folder is opened."""
    return os.path.expanduser(flag or os.environ.get("GHOST_STATE", "").strip() or DEFAULT_STATE)


WINDOW_GRACE = 15             # extra seconds past the window's own --timeout before we kill it
WINDOW_TIMEOUT = 300         # seconds the user gets to click before the window gives up (env GHOST_SHOW_TIMEOUT)
PENDING = "pending"          # <state>/pending/<fork_id>.json = a saved click whose learn has not finished
LEARN_LIMIT = 900            # seconds a background learn may run before it is stopped (env GHOST_LEARN_LIMIT); the next ask starts it again
LEARN_TRIES = 3              # a click whose learn keeps dying is moved to pending/failed/ after this many starts (stats shows the count)
LEARN_RETRY_AFTER = 600      # seconds in pending/failed/ before the next ask puts a click back in the queue with a fresh 3 tries (never lost)
EARLY_WINDOW = os.environ.get("GHOST_EARLY_WINDOW", "1") != "0"   # False = always the full path (see + predict before the window)
def _seconds(text, default):
    try:
        n = float(text)
    except (TypeError, ValueError):
        return default
    return n if 0 < n < 3600 else default          # 0, negative, nan, inf or odd: the default


GUESS_WAIT = _seconds(os.environ.get("GHOST_GUESS_WAIT"), 8)   # lane 35: seconds a person may wait for a guess; past it the card opens without one

BLIND_NOTE = ("a test build: before the person picks, never say or hint which option is your guess, their usual, or the one you "
              "recommend, in the chat or in an option's name")


def blind():
    """Lane 31: GHOST_BLIND=1 makes a test build whose guesses can be scored. Every pick card opens before its guess exists, with every
    option, in an order drawn from the fork id, and no "Your usual" mark; it never acts alone. Why: in test E all 4 guesses matched,
    but the card had drawn each guess selected (the owner's yes, 2026-12-16: "Yes, hide it"). Off, every card is as it was."""
    return os.environ.get("GHOST_BLIND", "").strip().lower() in ("1", "on", "true", "yes")


STAGES = ("see", "predict", "window", "learn")      # the four stage timings (ms) stored on every fork row, plus "gate" and "before_window"


class ForkError(Exception):
    """A plain-words problem. Nothing was learned or saved."""


# ---------------------------------------------------------------- the window

def _window_proc(cmd, timeout, lock_fd, watch=None):
    """Run the window program and wait for it. watch() is asked every 0.2 s while it runs: True = stop it now (the person is away).
    -> (returncode, stdout, stderr), or None when watch() stopped it. Raises subprocess.TimeoutExpired past timeout + WINDOW_GRACE."""
    # its own process group: stopping it stops a wrapper (GHOST_SHOW_CMD="sh script", a launcher) AND the real window under it,
    # so no window lives on holding the inherited picker lock
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, pass_fds=(lock_fd,),
                         start_new_session=True)
    # ...which also takes it out of the agent's group, so Ctrl-C (sent to that group), SIGTERM and SIGHUP no longer reach it. Whatever
    # stops this ask stops its window first: the group is killed, then the stop goes on as it would have (an exception is re-raised,
    # a signal ends this process the default way).
    old = _stop_on_signals()
    deadline = time.monotonic() + timeout + WINDOW_GRACE
    try:
        while True:
            try:
                out, err = p.communicate(timeout=0.2)
                return subprocess.CompletedProcess(cmd, p.returncode, out, err)
            except subprocess.TimeoutExpired:
                stop = watch is not None and watch()
                if stop or time.monotonic() >= deadline:
                    _kill_group(p)
                    try:
                        p.communicate(timeout=1)
                    except subprocess.TimeoutExpired:        # a helper outside the group still holds the pipe
                        pass
                    if stop:
                        return None
                    raise subprocess.TimeoutExpired(cmd, timeout)
    except _Signalled as e:
        _kill_group(p)
        _restore_signals(old)
        old = None
        os.kill(os.getpid(), e.signum)               # handlers are back to what they were: the signal does what it always did
        raise
    except BaseException:
        _kill_group(p)                               # Ctrl-C (KeyboardInterrupt) or any error: never leave the window up
        raise
    finally:
        if old is not None:
            _restore_signals(old)


class _Signalled(BaseException):
    def __init__(self, signum):
        super().__init__(signum)
        self.signum = signum


_STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)


def _stop_on_signals():
    """While a window is open: SIGTERM / SIGHUP raise _Signalled, so the window can be closed first. Main thread only (Python
    allows handlers nowhere else); a handler someone else set is left alone. -> the handlers to put back."""
    if threading.current_thread() is not threading.main_thread():
        return {}
    old = {}
    for sig in _STOP_SIGNALS:
        cur = signal.getsignal(sig)
        if cur in (signal.SIG_DFL, None):
            def handler(signum, frame):
                raise _Signalled(signum)
            old[sig] = signal.signal(sig, handler)
    return old


def _restore_signals(old):
    for sig, h in (old or {}).items():
        signal.signal(sig, h if h is not None else signal.SIG_DFL)


def _kill_group(p):
    """Stop the window's whole process tree (it was started as its own session, so its group id is its pid), and reap it."""
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        p.kill()
    except ProcessLookupError:
        pass
    try:
        p.wait(timeout=5)
    except Exception:
        pass


def default_runner(moment_path, timeout, kind="live", not_before=0.0):
    """Wait for this ask's turn in the one queue every terminal shares (ghost/window.py), then run `<window program> show --moment FILE`
    (or GHOST_SHOW_CMD, e.g. "/path/ghost show") and read its one JSON line. The window program is built from window/ the first time it
    is needed. The moment file gets the queue's "N more waiting" and the next projects' names before the window reads it.
    kind "live" = an agent is waiting on this answer: when the person has not touched the picker for the away limit (while this ask
    waits, or while its own picker is open) the answer is {"away": true} and the agent goes on with its best guess. kind "later" = a
    deferred ask (no agent waits): it waits however long it takes."""
    cmd = shlex.split(os.environ.get("GHOST_SHOW_CMD") or "")
    if not cmd:
        try:
            cmd = [window_mod.binary(), "show"]
        except window_mod.BuildError as e:
            raise ForkError(str(e))
        # the clone's own window/ghost, built before its source changed, would answer Looks good as none and drop every note (round 2 #8)
        if os.path.realpath(cmd[0]) == os.path.realpath(os.path.join(window_mod.SRC, "ghost")) and window_mod.outdated():
            raise ForkError("the window program is older than its source and would lose your answer. Build it again:  bash window/build.sh")
    try:
        with open(moment_path) as f:
            m = json.load(f)
        m = m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        m = {}
    away = window_mod.away_limit()
    cmd += ["--moment", moment_path, "--timeout", str(int(timeout)), "--touch", window_mod.touch_path()]
    if os.environ.get("GHOST_NOTE", "1").strip() != "0":   # the "Add a note" pill and the TAB hint: on unless GHOST_NOTE=0
        cmd.append("--note")
    try:
        c = m.get("card") if isinstance(m.get("card"), dict) else {}
        about = {"title": str(c.get("title") or m.get("question") or ""), "agent": str(c.get("agent") or ""),
                 "size": str(c.get("size") or "large")}          # a plain taste fork fills the screen: large
        if c.get("kind") == "feedback":
            about["feedback"] = True
        job = m.get("later_job") if kind == "later" and isinstance(m.get("later_job"), str) else None
        wanted = (lambda: os.path.exists(job)) if job else None      # lane 19: a deferred card whose build finished is never shown
        with window_mod.turn(str(m.get("project") or ""), str(m.get("pick_id") or ""), kind=kind, not_before=not_before,
                             about=about, wanted=wanted) as (lock_fd, info):
            if m:
                try:
                    with open(moment_path, "w") as f:
                        json.dump(dict(m, queue=m.get("sample_queue") or info), f)     # the tour's sample Up Next
                except OSError:
                    pass
            # Yielding feedback is unseen. It must not mark the person away for the next picker.
            watch = window_mod.feedback_should_yield if about.get("feedback") else lambda: _gone(away)
            # the window inherits the lock: if this ask is killed while the window is open, the lock stays held until the window closes
            p = _window_proc(cmd, timeout, lock_fd, watch)
            answered_at = time.time()                # read while this ask still holds the picker: the next card is answered after it
    except window_mod.Away:
        return {"away": True, "waited": True}
    except window_mod.Cancelled:
        return {"cancelled": True}
    except subprocess.TimeoutExpired:
        raise ForkError("the window did not answer in %d seconds" % timeout)
    except OSError as e:
        raise ForkError("The card window could not start (%s). Check GHOST_SHOW_CMD, or build the window again with: bash window/build.sh"
                        % (e.strerror or "it failed").lower())
    if p is None:
        return {"away": True, "open": True}             # its own picker went untouched for the away limit: closed, shown again later
    if p.returncode < 0:
        raise ForkError("The card window was stopped before a pick (signal %d), so nothing was saved. Ask again." % -p.returncode)
    if p.returncode != 0:
        raise ForkError("the window failed (exit %d): %s" % (p.returncode, (p.stderr or p.stdout or "").strip()[:200]))
    lines = [l for l in (p.stdout or "").splitlines() if l.strip()]
    try:
        win = json.loads(lines[-1])
    except (IndexError, ValueError):
        raise ForkError("the window printed no answer I could read")
    if isinstance(win, dict):
        win = _Answer(win)
        win.answered_at = answered_at
        if not win.get("timed_out"):
            window_mod._touch()                          # an answer (a click, None, Decide later) = the person is here: no longer away
    return win


class _Answer(dict):
    """The window's answer as it printed it. When it came rides beside it (answered_at), never among its keys."""
    answered_at = None


def _gone(away):
    """The open picker's watch: untouched for the away limit = the person is away. Written down BEFORE the window is stopped, so the
    ask next in line never takes the freed picker and restarts the clock (it goes on with Away at once)."""
    if window_mod.untouched_for() >= away:
        window_mod.mark_away()
        return True
    return False


default_runner.queued = True        # takes kind= and not_before=; a runner a test passes in is called with (moment_path, timeout) only


def _run_window(runner, wm, timeout, kind="live", not_before=0.0):
    """Write the window's moment to a temp file and run it."""
    with tempfile.TemporaryDirectory(prefix="ghost-fork-") as tmp:
        mpath = os.path.join(tmp, "moment.json")
        with open(mpath, "w") as f:
            json.dump(wm, f)
        if getattr(runner, "queued", False):
            return runner(mpath, timeout, kind=kind, not_before=not_before)
        return runner(mpath, timeout)


def _noted(d, note):
    """Put the user's note in a dict, only when there is one."""
    if note:
        d["note"] = note
    return d


def _note_data(d, win):
    """How the user used the note line, as the window measured it: only the numbers it really sent."""
    for k in learn_mod.NOTE_DATA:
        v = win.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < float("inf"):
            d[k] = v
    return d


def _path_px(path):
    """Total distance the mouse travelled, from the window's path: a list of [ms, x, y] points. None if there is no usable path."""
    pts = []
    for q in path if isinstance(path, list) else []:
        try:
            if isinstance(q, (list, tuple)) and len(q) >= 3:
                pts.append((float(q[1]), float(q[2])))
            elif isinstance(q, (list, tuple)) and len(q) == 2:
                pts.append((float(q[0]), float(q[1])))
        except (TypeError, ValueError):
            continue
    if len(pts) < 2:
        return None
    return round(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])), 1)


def _remap(win, order, n):
    """The window counts cards by where they sat on screen. The brain counts options as the agent gave them.
    Per-card lists (dwell_ms, visits) and card numbers (first_hover, hover_order) are moved to the original numbering;
    everything else (path, first_move_ms, first_hover_ms, mouse_px ...) is passed through untouched."""
    sig = dict(win.get("signals") or {})
    if sig.get("mouse_px") is None:                    # the window sends the path, not the total: work the distance out here so wander counts
        px = _path_px(sig.get("path"))
        if px is not None:
            sig["mouse_px"] = px
    for k in ("dwell_ms", "visits"):
        v = sig.get(k)
        if isinstance(v, list):
            full = [0] * n
            for pos, orig in enumerate(order):
                if pos < len(v):
                    full[orig] = v[pos]
            sig[k] = full
    fh = sig.get("first_hover")
    if isinstance(fh, int) and 0 <= fh < len(order):
        sig["first_hover"] = order[fh]
    ho = win.get("hover_order")
    if isinstance(ho, list):
        sig["hover_order"] = [order[p] for p in ho if isinstance(p, int) and 0 <= p < len(order)]
    return sig


# ---------------------------------------------------------------- ask

CODE_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".swift", ".go", ".rs", ".rb", ".java", ".kt", ".c", ".h", ".cpp", ".cs", ".php",
            ".css", ".scss", ".sql", ".sh", ".json", ".yaml", ".yml", ".svelte", ".vue", ".lua", ".m"}
TEXT_EXT = {".txt", ".md", ".markdown", ".text", ""}


PICTURE_EXT = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}     # lane 19n: shown as the picture, never its bytes
PICTURE_LIST = ", ".join(sorted(PICTURE_EXT))
PICTURE_MAX = 1_500_000      # a bigger picture is shrunk (sips, to 1600 px, JPEG) so the moment file and fork row stay small


def option_kind(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".html", ".htm"):
        return "page"
    if ext in PICTURE_EXT:
        return "picture"
    if ext in CODE_EXT:
        return "code"
    return "text"


def wrap(text, kind):
    """A non-HTML option as a clean readable card for the window: a short single line is a title (large type), other text is set as
    reading copy, code is set in mono. The kind marker tells the dials which scales can apply (a wording fork never moves roundness)."""
    if kind == "page":
        return text
    body = text.strip("\n")
    esc = html_mod.escape(body)
    if kind == "code":
        inner = '<pre style="font:15px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre-wrap;margin:0">%s</pre>' % esc
    elif "\n" not in body and len(body) <= 90:
        inner = '<div style="font:600 44px/1.2 -apple-system,system-ui,sans-serif;letter-spacing:-0.01em">%s</div>' % esc
    else:
        paras = "".join("<p style=\"margin:0 0 14px\">%s</p>" % html_mod.escape(p).replace("\n", "<br>") for p in body.split("\n\n"))
        inner = '<div style="font:18px/1.6 -apple-system,system-ui,sans-serif;max-width:62ch">%s</div>' % paras
    return ('<!doctype html><html><head><meta charset="utf-8"><meta name="ghost-kind" content="%s"></head>'
            '<body style="margin:0;background:#fff;color:#111"><div style="padding:48px">%s</div></body></html>' % (kind, inner))


def _is_picture(data, kind):
    if kind == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "jpeg":
        return data.startswith(b"\xff\xd8\xff")
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


def _smaller(path, data):
    """A picture over PICTURE_MAX as a 1600 px JPEG (sips, part of macOS); the original when that cannot be done."""
    if len(data) <= PICTURE_MAX or not shutil.which("sips"):
        return data, None
    tmp = tempfile.mkdtemp(prefix="ghost-pic-")
    try:
        out = os.path.join(tmp, "p.jpg")
        subprocess.run(["sips", "-Z", "1600", "-s", "format", "jpeg", "-s", "formatOptions", "82", path, "--out", out],
                       capture_output=True, timeout=30)
        if os.path.exists(out) and os.path.getsize(out) > 200:
            with open(out, "rb") as f:
                return f.read(), "jpeg"
        return data, None
    except (OSError, subprocess.SubprocessError):
        return data, None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def picture_card(data, mime):
    """Lane 19n: a picture option as a card: the whole picture, scaled to fit the card (never cropped, never stretched), on a dark mat."""
    return ('<!doctype html><html><head><meta charset="utf-8"><meta name="ghost-picture" content="%s"><style>html,body{margin:0;height:100%%;'
            'background:#151515;overflow:hidden}img{display:block;width:100vw;height:100vh;object-fit:contain}</style></head>'
            '<body><img alt="" src="data:image/%s;base64,%s"></body></html>' % (mime, mime, base64.b64encode(data).decode("ascii")))


def _not_an_option(p, why):
    return ForkError("option file %s %s: give a page (.html), text or code, or a picture (%s)" % (p, why, PICTURE_LIST))


def _read_options(paths):
    if not 1 <= len(paths) <= 4:
        raise ForkError("give 1 to 4 option files, got %d" % len(paths))
    out = []
    for p in paths:
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError as e:
            raise ForkError("cannot read option file %s: %s" % (p, e.strerror or e))
        if not data.strip():
            raise ForkError("option file %s is empty" % p)
        kind = option_kind(p)
        if kind == "picture":                        # lane 19n: a screenshot is shown as itself, scaled to fit the card
            mime = PICTURE_EXT[os.path.splitext(p)[1].lower()]
            if not _is_picture(data, mime):
                raise _not_an_option(p, "is not a real %s picture" % mime.upper())
            data, smaller = _smaller(p, data)
            out.append(picture_card(data, smaller or mime))
            continue
        text = data.decode("utf-8", errors="replace")
        if b"\x00" in data[:65536] or text.count("\ufffd") > max(8, len(text) // 50):
            raise _not_an_option(p, "is not a page, text or a supported picture")   # never its bytes printed as text on a card
        out.append(wrap(text, kind))
    return out


def _refuse_harm(htmls, paths, ref=None):
    """Lane 20b: what is still refused, in one plain line before any window: a page that would draw blank, and options whose bytes are
    the same (or a refine variant that is the current page byte for byte). Everything that only LOOKS alike is a warning instead."""
    for h, p in zip(htmls, paths):
        if option_kind(p) == "page" and _page_blank(h):
            raise ForkError("option file %s would draw blank: the page has no words, pictures or scripts. Nothing was shown" % p)
    for i in range(len(htmls)):
        for j in range(i + 1, len(htmls)):
            if htmls[i] == htmls[j]:
                raise ForkError("options %d and %d are the same file contents byte for byte (%s, %s). Nothing was shown: make options "
                                "that differ" % (i + 1, j + 1, os.path.basename(str(paths[i])), os.path.basename(str(paths[j]))))
    if ref is not None:
        for i, h in enumerate(htmls):
            if h == ref:
                raise ForkError("variant %d (%s) is the current page byte for byte. Nothing was shown: make a change"
                                % (i + 1, os.path.basename(str(paths[i]))))


def _warn(warn, pair, line):
    """Lane 20b: one look-alike, kept for the card (pair, in the agent's order; j may be "current") and the answer (line)."""
    if warn is None:
        return
    pairs, lines = warn
    if list(pair) not in pairs:
        pairs.append(list(pair))
        lines.append(line)


def _display(htmls, paths, ref=None, labels=None, base=None, shots=None, section=None, warn=None, blank_ok=False):
    """What the window shows for these options (learning keeps reading `htmls`). Lane 20b: every page option is drawn WHOLE, scaled to fit
    its card (ghost/focus.py), with a small change outlined on it; never zoomed in on the part that differs.
    section (lane 19, `ask --section SELECTOR`): every option is framed on that whole section of its page, wherever it sits.
    warn = ([pairs], [lines]) that get the look-alikes (lane 20b: a warning, never a refusal). Refused here only: _refuse_harm."""
    _refuse_harm(htmls, paths, ref)
    if base:
        _local_only(base)                                # the picker and the card check load from here: this machine only
        htmls = [focus_mod.base_tag(h, base) if option_kind(p) == "page" else h for h, p in zip(htmls, paths)]
        ref = focus_mod.base_tag(ref, base) if ref is not None else None
    if not all(option_kind(p) == "page" for p in paths):
        for i in range(len(htmls)):
            for j in range(i + 1, len(htmls)):
                if htmls[i].strip() == htmls[j].strip():
                    _warn(warn, (i, j), "options %d and %d look nearly the same (%s, %s)"
                          % (i + 1, j + 1, os.path.basename(str(paths[i])), os.path.basename(str(paths[j]))))
        return [focus_mod.whole(h, labels[i]) if labels and i < len(labels) and labels[i] else h for i, h in enumerate(htmls)]
    if len(htmls) < 2 and ref is None:
        return [focus_mod.whole(h, labels[0] if labels else None) for h in htmls]
    p = focus_mod.plan(htmls, ref)
    if p.verdict == "same":                              # lane 20b: said on the card and in the answer, the options are still shown
        _warn(warn, (0, "current") if ref is not None and len(htmls) == 1 else (0, 1),
              "these options may look the same to the person (%s)" % p.why)
    if section:
        cards = [focus_mod.section(h, section, labels[i] if labels and i < len(labels) else None) for i, h in enumerate(htmls)]
    else:
        cards = focus_mod.prepare(htmls, ref=ref, labels=labels, p=p)
    found = [] if section else None
    blank = None if blank_ok else []                     # lane 32: an option that draws blank where the options differ is refused
    words = ["%s %s" % (os.path.basename(str(pth)), labels[i] if labels and i < len(labels) and labels[i] else "") for i, pth in enumerate(paths)]
    try:                                                 # drawn at card size: a 1 px nudge or a color one step off is a warning
        plain = ([focus_mod.section(h, section) for h in htmls] if section else focus_mod.prepare(htmls, ref=ref, p=p)) if labels else cards
        if ref is None:
            same = cardcheck_mod.check(plain, pictures=cards if shots is not None else None, out=shots, sections=found, blank=blank, words=words)
        else:
            refs = [focus_mod.prepare([ref], ref=h)[0] for h in htmls]      # the current page drawn the same way as each variant
            same = cardcheck_mod.check(plain, refs, pictures=cards if shots is not None else None, out=shots, blank=blank, words=words)
    except cardcheck_mod.Skip:
        same = None                                      # no headless shell here: the HTML check above is all there is
    if found:                                            # lane 19b: a section that was not found is said, never drawn as the top of the page
        _section_found(section, found, paths)
    if blank:
        raise ForkError("option %d (%s) looks blank: where the options differ, %s shows content and it shows an empty area, so its content "
                        "may be hidden or missing (often the CSS rule or script that shows this variant). Nothing was shown. Fix it and ask "
                        "again; if it is meant to look like that (an empty state, a removal), ask again with --blank-ok"
                        % (blank[0] + 1, os.path.basename(str(paths[blank[0]])), "the current page" if ref is not None else "another option"))
    if same:
        i, j, n_px = same
        _warn(warn, (i, j), "options %d and %s look nearly the same at card size (%d pixels differ). They are all shown anyway. If the "
              "difference is a background, texture or motion a still card does not show, ask with screenshots: ghost-fork ask "
              "--options a.png b.png" % (i + 1, "the current page" if j == "current" else str(j + 1), n_px))
    return cards


def _section_found(selector, found, paths):
    """`ask --section`: every option's page said, when its picture was taken, whether the selector found a drawn element there
    (ghost/focus.py frame()). Anything but "ok" on any option is an error for the agent: the card would show the top of the page."""
    if "invalid" in found:
        raise ForkError("--section \"%s\" is not a valid CSS selector. Nothing was shown. Pass a selector such as \"#subscriptions\" "
                        "or \".pricing\" that is on every option's page" % selector)
    lost = [i for i, st in enumerate(found) if st != "ok"]
    if lost:
        names = ", ".join("option %d (%s)" % (i + 1, os.path.basename(str(paths[i]))) for i in lost)
        raise ForkError("--section \"%s\" matches nothing drawn on %s, so that card would show the top of the page instead. Nothing was "
                        "shown. Use a selector that is on every option's page within a second of it loading (check the id and its "
                        "spelling in each file), or leave --section out" % (selector, names))


def _show_timeout():
    """Seconds the user gets to click. Never under 1: 0 would mean 'no timeout' to the window."""
    try:
        v = float(os.environ.get("GHOST_SHOW_TIMEOUT") or WINDOW_TIMEOUT)
    except ValueError:
        raise ForkError("GHOST_SHOW_TIMEOUT must be a number of seconds")
    return max(1.0, v)


def _rewrite_without(state, rel, drop):
    """Atomically rewrite a jsonl file without the rows `drop(row)` says to remove. Call it holding state.lock()."""
    rows = state.read_jsonl(rel)
    keep = [r for r in rows if not drop(r)]
    if len(keep) != len(rows):
        p = state.path(rel)
        tmp = p + ".%d.tmp" % os.getpid()
        with state.open_private(tmp) as f:
            f.write("".join(json.dumps(r) + "\n" for r in keep))
        os.replace(tmp, p)


def _mark_kept(project, state):
    """An act that is still not undone when the NEXT fork of the same project starts counts as right, once. A later undo of it
    takes that row back and writes the wrong one in its place (see undo). Without this the record only ever hears the bad news."""
    rows = _events(state)
    undone = {r["fork_id"] for r in rows if r.get("event") == "undo"}
    rec = state.read_jsonl("record.jsonl")
    have = {r.get("pick_id") for r in rec} | {r.get("kept_for") for r in rec}
    for r in rows:
        fid = r.get("fork_id")
        if r.get("event") == "fork" and memory_mod.same_project(r.get("project"), project) and r.get("action") == "act" and fid not in undone and fid not in have:
            pred = r.get("prediction") or {}
            state.append_jsonl("record.jsonl", {"kept_for": fid, "project": project, "predicted": pred.get("pick"), "sure": r["sure"],
                                                "claim": pred.get("claim"), "chance": r.get("chance"), "n": len(r.get("options") or []),
                                                "chosen": r.get("chosen"), "right": True, "action": "act", "source": "kept", "overrode": False,
                                                "line": pred.get("line"), "reason": pred.get("reason"), "jid": "fork-kept#%s" % fid})
            have.add(fid)


FORK_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")


def fork_id_ok(fid):
    """Every fork id a command is given passes here before it is joined into a file name. -> the id, or ForkError."""
    if not isinstance(fid, str) or not FORK_ID.fullmatch(fid):
        raise ForkError("not a fork id: %r" % (fid,))
    return fid


def new_fork_id():
    """A fresh fork id. Live: clock time plus random hex, exactly as before. A test or a simulation may replace this function with
    one that hands out repeatable ids (the shown order is drawn from the id, so a repeatable id makes a repeatable run)."""
    return "f%s-%s" % (time.strftime("%Y%m%d%H%M%S"), uuid.uuid4().hex[:6])


def _ms(t0):
    return int(round((time.monotonic() - t0) * 1000))


def ask(project, question, paths, state, runner=None, timeout=None, spawner=None, build=None, show=None, later_spawner=None, card=None):
    """One fork (see the top of this file). card = a card from ghost/cards.py build() (lane 14): its choices are the options, the window
    draws it at its size, and the answer names the card and its pick. later_spawner(state, fork_id) starts the background step that shows an "away" ask again once
    the person is back (default: spawn_later when the real window runs, nothing when a test passes its own runner). A pick made after
    "away" is never attached here: it belongs to the agent that asked, which reads it with `ghost-fork later --fork-id <its fork_id>`
    (two terminals on one project must never take each other's picks)."""
    if later_spawner is None and runner is None:
        later_spawner = spawn_later
    said = len(state.notes)
    if later_spawner is not None:
        _quietly(state, _resume_later, later_spawner)
    asked_card = card is not None                    # a plain ask keeps its answer keys as before; only the window changed
    if card is None:                                 # lane 18: every look choice and refine round opens the card window, never the old picker
        card = cards_mod.build("refine" if (show or {}).get("refine") else "taste", question or "", project,
                               choices=list((show or {}).get("labels") or []) if (show or {}).get("refine") else (show or {}).get("names"))
    if (show or {}).get("open_page") and not (card.get("details") or {}).get("open"):
        card["details"] = dict(card.get("details") or {}, open={"after": show["open_page"], "before": None})   # lane 22b: card-wide Open
    show = dict(show or {}, card=card)
    if show.get("given") is None and card["kind"] in cards_mod.PAGE_KINDS:
        show["warn"] = ([], [])                      # lane 20b: look-alikes are said on the card and in the answer, never refused
    out = _ask(project, question, paths, state, runner=runner, timeout=timeout, spawner=spawner, build=build, show=show,
               later_spawner=later_spawner)
    if asked_card:
        out = cards_mod.answer(out, card)
    if show.get("warn") is not None and show["warn"][1]:
        out["warnings"] = list(show["warn"][1])
    elif card.get("warn"):
        out["warnings"] = list(card["warn"])
    if out.get("note") and card["kind"] != "loopback":     # lane 18: every note or "this one, but..." comes back to the person as a result
        before = out.get("chosen_path") if out.get("chosen_path") and os.path.isfile(str(out.get("chosen_path"))) else None
        # lane 19b: the command carries the build, so `finish` collects a loop-back the person answers with Decide later
        named = [("--project", project)] + [(flag, value) for flag, value in (("--build", build), ("--before", before)) if value]
        # quoted for the shell: a "$", a quote or a backtick in a name must reach loopback as typed, or the answer is saved elsewhere
        out["loop_back"] = ("apply the note, then show the person the result: ghost-fork loopback %s --after <screenshot or page> "
                            "--question \"<what you changed>\"" % " ".join("%s %s" % (flag, shlex.quote(str(value))) for flag, value in named))
    lines = state.notes[said:] + state.unsaid()
    if lines:
        out["trouble"] = " ".join(dict.fromkeys(lines))      # lane 35: what went wrong, said once, in plain words
    return out


def _quietly(state, fn, *a):
    """Lane 35: a step the card does not need (resuming old work, a kept-act count): if it fails the card still opens, and says so."""
    try:
        return fn(state, *a)
    except Exception as e:
        state.notes.append("A background step was skipped (%s)." % _plain(e).rstrip("."))


def _not_saved(state, lost, what, e):
    """Lane 35: an answer that could not be kept still goes back to the agent. This is its one plain line: why, and what to do."""
    if isinstance(e, OSError):
        why, fix = (e.strerror or "the disk refused it").lower(), "to keep the next ones, free some disk space or make the memory folder writable"
    else:
        why = "Ghost Intel hit something it did not expect: %s" % (" ".join(str(e).split())[:160] or "no detail")
        fix = "if it repeats, send this line to whoever looks after it"
    state.notes.append("%s (%s). Use the %s as it is; %s." % (lost, why, what, fix))


def _kept(state, lost, save, *a):
    """The final review's saves: -> True when `save` wrote it. Whatever stops one (a full disk, a read only folder, a build file with
    the wrong shape) is said in the answer's "trouble" as `lost`, never raised: the person already answered, and the window is closed."""
    try:
        save(*a)
        return True
    except Exception as e:
        _not_saved(state, lost, "answer", e)
        return False


def _plain(e):
    """Lane 35: what went wrong and what to do, in words a person reads: never a Python name."""
    if isinstance(e, (ForkError, StateNameError, review_mod.ReviewError, RuntimeError)) and not isinstance(e, NotImplementedError):
        return re.sub(r"^model call failed \d+ times? \([^)]*\): ", "the model did not answer: ", str(e))
    if isinstance(e, OSError):
        return "Ghost Intel could not use %s (%s). Check that the folder exists and can be written, then ask again" % (
            e.filename or "a file it needs", (e.strerror or "it failed").lower())
    return "Ghost Intel hit something it did not expect (%s). Ask again; if it repeats, send this line to whoever looks after it" % (
        " ".join(str(e).split())[:160] or "no detail")


def _ask(project, question, paths, state, runner=None, timeout=None, spawner=None, build=None, show=None, later_spawner=None):
    """spawner None = learn inside this call (tests). spawner(state, fork_id) = save the click, hand the learn to it, return at once.
    build = the build this fork belongs to (counted by `finish`). show = a refine round: {"ref": current page html, "labels": [...],
    "done_label": ..., "history": [...], "base": url}; a refine round always shows the window (it never acts)."""
    if not (question or "").strip():
        raise ForkError("--question is required: say what this fork decides")
    if not (project or "").strip():
        raise ForkError("--project is required")
    runner = runner or default_runner
    timeout = max(1.0, float(timeout)) if timeout else _show_timeout()
    show = dict(show or {})
    card = show.get("card")
    word_card = card is not None and card["kind"] not in cards_mod.PAGE_KINDS
    if word_card:                                    # a word card: its choices are the options (fixed pages), nothing to read from disk
        question = cards_mod.brain_question(card["kind"], question)
        htmls, paths = list(card["htmls"]), list(card["choices"])
    elif show.get("given") is not None:             # lane 19p: `show` read and checked its own options (2 to 12, any content)
        paths = list(paths)
        htmls = list(show["given"])
    else:
        paths = [true_path(os.path.expanduser(p)) for p in paths]      # chosen_path always comes back absolute, whatever folder the agent is in
        htmls = _read_options(paths)
        if card is not None and card.get("names_text"):             # lane 19l: a name holding a comma is one name, fitted to the options
            card["names"] = cards_mod.fit_names(card.pop("names_text"), len(htmls))[:4]
        if card is not None and card["kind"] == "taste" and not card.get("names"):
            card["names"] = cards_mod.guess_names(htmls, paths)          # a short name under each card, never "Option N"
    n = len(htmls)
    if build:
        _build_key(build)                            # a bad build name is refused before anything is shown
    show["blind"] = blind() and (card is None or card["kind"] == "taste") and show.get("given") is None and not show.get("refine")
    usual = show.get("usual")
    if usual is not None:
        if not (isinstance(usual, int) and not isinstance(usual, bool) and 0 <= usual < n):
            raise ForkError("--usual must be the number of one option, 0 to %d" % (n - 1))
        if not show["blind"]:
            show["labels"] = [USUAL_LABEL if i == usual else None for i in range(n)]
    elif show["blind"] and show.get("spot_check"):
        raise ForkError("--spot-check needs --usual <n>: the number of the option that follows the settled line")
    if word_card:
        show["options"] = htmls                      # the window draws the card, not these pages
        cards_mod.prime(state, card)                 # where each choice sits on the card's dial: no picture call, ever
    elif show.get("given") is not None:
        show["options"] = htmls                      # lane 19p: drawn as they are; look-alikes are a warning (show), never a refusal
    else:
        shots = []
        show["options"] = _display(htmls, paths, ref=show.get("ref"), labels=show.get("labels"), base=show.get("base"), shots=shots,
                                   section=show.get("section"), warn=show.get("warn"), blank_ok=show.get("blank_ok"))
        show["shots"] = shots
    t_start = time.monotonic()
    fork_id = new_fork_id()
    moment = {"pick_id": fork_id, "project": project, "options": htmls, "question": question.strip()}
    if show.get("usual") is not None:
        moment["must_show"] = show["usual"]          # the gate never leaves the usual out when it shows a subset
    _quietly(state, lambda st: _locked(st, _mark_kept, project))
    _quietly(state, _resume_pending, spawner)        # a learn that died last time is started again here; this call never waits for one that is running
    ms = {}
    t = time.monotonic()
    if card is not None and card["kind"] == "assign":        # who gets a job is never decided alone; the guess goes by name
        who = cards_mod.assign_guess(_events(state), project, card["choices"])
        show["by_name"], show["guess"] = who, (who, None)
        might, est, why_early = False, None, "an assign card always asks"
    elif show.get("given") is not None:
        might, est, why_early = False, None, "the person asked to see options"
    elif show.get("refine"):
        might, est, why_early = False, None, "a refine round always asks"
    elif card is not None and card["kind"] == "loopback":
        might, est, why_early = False, None, "a loop-back always shows the person the result"
    elif card is not None and card["kind"] in cards_mod.OWN_ANSWER_KINDS:
        might, est, why_early = False, None, "an approval is always the person's own answer"
    elif show["blind"]:
        might, est, why_early = False, None, "a blind test build: the card never knows the guess"
    else:
        might, est, why_early = might_act(moment, project, state) if EARLY_WINDOW else (True, None, "early window off")   # (a) no model call
    ms["estimate"] = _ms(t)
    if not might:
        return _ask_early(moment, project, question, paths, htmls, n, fork_id, state, runner, timeout, spawner, t_start, ms, est, why_early,
                          build=build, show=show, later_spawner=later_spawner)
    guess = _start_guess(moment, project, htmls, n, state, show)    # (c) it might act: see and predict first, a few seconds at most
    guess[0].join(GUESS_WAIT)
    t = time.monotonic()
    card_row = False
    try:
        if guess[0].is_alive() or "error" in guess[1]:
            raise ForkError("no guess")
        ms.update(see=guess[1]["see"], predict=guess[1]["predict"])
        pred = guess[1]["pred"]
        with state.lock():
            if word_card:                            # hold on the left, action on the right, every time: the gate finds this order row
                state.append_jsonl("shown.jsonl", {"pick_id": fork_id, "project": project, "display_order": list(range(n)),
                                                   "predicted_position": None, "path": "card"})
                card_row = True
            if pred is None:                         # no prediction to gate: ask, every option on screen
                g = _ask_unsure(fork_id, project, n, state, drawn=word_card)
            else:
                g = gate_mod.gate(moment, project, state, prediction=pred)
    except Exception as e:                           # lane 35: no guess (the model is down, slow, or a file failed): the card opens anyway
        if not guess[0].is_alive():
            guess[1].setdefault("error", e)          # a late guess is still taken if it arrives before the click
        return _ask_early(moment, project, question, paths, htmls, n, fork_id, state, runner, timeout, spawner, t_start, ms, est,
                          "no guess yet", build=build, show=show, later_spawner=later_spawner, guess=guess, drawn=card_row)
    ms["gate"] = _ms(t)
    pred = g["prediction"]
    base = {"fork_id": fork_id, "sure": g["sure"], "why": g["why"], "chance": g["chance"], "chance_low": g["chance_low"],
            "wanted_n": g["wanted_n"], "torn_expected": g["torn_expected"]}
    failed = _failed_count(state)
    if failed:
        base["why"] += " | WARNING: %d earlier click(s) could not be learned yet; they are tried again later" % failed
    row = {"event": "fork", "fork_id": fork_id, "project": project, "question": question.strip(), "paths": list(paths),
           "options": htmls, "prediction": pred, "sure": g["sure"], "ts": time.time(), "ms": ms, "chance": g["chance"],
           "chance_low": g["chance_low"], "wanted_n": g["wanted_n"], "show_n": g["show_n"], "torn_expected": g["torn_expected"],
           "kinds": [dials_mod.kind_of(h) for h in htmls], "path": "full"}
    if card is not None:
        row["card"] = card["kind"]
        show["guess"] = (pred.get("pick"), g["chance"]) if pred else None   # known before the window opens: the card says "Then I go with ..."
    if build:
        row["build"] = builds_mod.safe(build)        # matched by the same key as the build record
    if show.get("usual") is not None:
        row["usual"] = show["usual"]

    if g["action"] == "act":
        row.update(action="act", chosen=pred["pick"], ms_to_pick=None)
        with state.lock():
            state.append_jsonl(FORKS, row)
        # lane 20c's quiet line (ghost/learn.py decided_line), with THIS fork's id: what was decided, why, and how to undo it
        decided = learn_mod.decided_line(fork_id, pred, _line_text(state, project, pred.get("line")))
        return dict(base, action="act", chosen=pred["pick"], chosen_path=paths[pred["pick"]], ms_to_pick=None, decided=decided,
                    why=decided + " | " + str(base.get("why") or ""))

    try:
        return _show_and_learn(list(g["display_order"]), lambda: pred, moment, row, base, paths, htmls, n, question, project, fork_id,
                               state, runner, timeout, spawner, t_start, show=show, later_spawner=later_spawner)
    except Exception:
        with state.lock():
            if os.path.exists(state.path(learn_mod.JOURNAL)):
                # learn got as far as its commit: the user's click IS saved and the next command finishes it. Keep the order row it belongs to.
                raise ForkError("the user's click was saved but the last step failed; the next command finishes it. Use the user's pick, do not ask again")
            _quietly(state, _drop_shown, fork_id)    # the gate wrote its order row before the window ran: take it back, nothing half-saved
        raise


def agent_labels(show):
    """Lane 21d: the agent's own label per option (what the change is and why it proposed it), for the reading of the options. Only a
    refine round's labels: they are the agent's words for each change. A "Your usual" mark or a guessed name is not the agent's why."""
    show = show or {}
    labels = show.get("labels") if show.get("refine") else None
    return list(labels) if labels and any(labels) else None


def _line_text(state, project, line_id):
    """The words of the memory line a prediction rested on (by its id), or None (no line: recent picks, the dials, a guess)."""
    if not line_id or line_id in ("none", "recent"):
        return None
    try:
        kept, mine, _ = memory_mod.effective_lines(memory_mod.sheet(state), memory_mod.lean(state, project))
    except Exception:
        return None
    return next((l.get("text") for l in list(mine) + list(kept) if l.get("id") == line_id), None)


def _picks_of(dv):
    ds = dv.get("dials") or []
    v = [d["picks_claim"] for d in ds if d.get("picks_claim") is not None]      # the picks behind THIS call, the same count the gate uses
    return max(v) if v else None


def might_act(moment, project, state):
    """(a) The cheap check: could this fork possibly be ACTED on? No model call, nothing drawn. -> (might, best chance or None, why).
    It works out the BEST case the brain could reach here from what is on file, and asks the gate's own estimate whether even that clears
    the bar: the cached dial ratings of these very options if there are any (else the strongest dial evidence on file, as if the options
    were as far apart as they can be), and every line that has earned the right to override and fits this fork (each at full sure).
    If not even the best case can act, the window opens at once."""
    n = len(moment["options"])
    if n < 2:
        return True, None, "one option"
    sh, ln = memory_mod.sheet(state), memory_mod.lean(state, project)
    vecs = see_mod.option_dials_cached(moment["options"], state)
    cands = []
    if all(vecs):
        play = dials_mod.in_play(vecs)
        ctx = links_mod.context(project, moment.get("question"), vecs)
        dv = dials_mod.view(vecs, sh.dials, ln.dials, project, tilt=links_mod.tilt(sh.links, ctx, play), kind=ctx.get("thing"))
        if dv["opinion"] and dv.get("live_evidence"):               # history alone never acts, so it cannot be the best case either
            cands.append({"used": "dial", "sure": dv["sure"], "evidence": dv["evidence"], "picks": _picks_of(dv)})
    else:
        # not rated yet: the MOST the dials could say about n options from what is on file (an upper bound, see dials.best_case), as a
        # dial call: the full gate treats a dial's sure as already shrunk by its evidence, so this must not be shrunk a second time
        bc = dials_mod.best_case(sh.dials, ln.dials, project, n, kind=ctx.get("thing") if all(vecs) else links_mod.thing_of(moment.get("question")))
        if bc and bc["live_evidence"] > 0:
            cands.append({"used": "dial", "sure": bc["sure"], "evidence": bc["evidence"], "picks": bc["picks"], "upper_bound": True})
    kept, lean_lines, _ = memory_mod.effective_lines(sh, ln)
    for l in lean_lines + kept:
        if predict_mod.earned(l) and predict_mod.where_fits(l, moment.get("question")):
            cands.append({"used": "line", "sure": 100, "evidence": float(l.get("n_held", 0) + l.get("n_broke", 0)), "upper_bound": True,
                          "line_strength": memory_mod.strength(l)})
    top = None
    for c in cands:
        e = gate_mod.estimate(dict(c, pick=0, second=None, probs=None), n, state, project)
        top = max(top or 0, int(round(100 * e["chance"])))
        if e["low"] >= gate_mod.NEED:
            return True, top, "it might act"
    if not cands:
        return False, None, "nothing on file can reach the bar here yet"
    return False, top, "its best case here is a chance of %d, which cannot clear the bar" % top


def _ask_unsure(fork_id, project, n, state, drawn):
    """The gate's answer when there is no prediction: ask. drawn = the order row is already written (a word card: left to right)."""
    order = list(range(n))
    if not drawn:
        random.Random("early|%s" % fork_id).shuffle(order)
        state.append_jsonl("shown.jsonl", {"pick_id": fork_id, "project": project, "display_order": order, "predicted_position": None,
                                           "path": "early"})
    return {"action": "ask", "prediction": None, "sure": 0, "chance": None, "chance_low": None, "wanted_n": None, "torn_expected": None,
            "show_n": n, "display_order": order, "why": "no prediction, so it asks"}


def _locked(state, fn, *a):
    with state.lock():
        return fn(*a, state)


def _start_guess(moment, project, htmls, n, state, show):
    """See + predict in a thread (lane 35: one model try, no waiting between tries; the caller waits a few seconds at most).
    -> (thread, box): box gets see, predict, pred (the prediction) or error, or skip."""
    box = {}

    def work():
        if n > BRAIN_MAX and (show or {}).get("given") is not None:
            box["skip"] = True                       # lane 19p: a show of 5 to 12; the brain reads 4 at most, so it guesses nothing here
            return
        try:
            with llm_mod.hurry():
                t = time.monotonic()
                descs = see_mod.describe_options(htmls, state, labels=agent_labels(show))   # ONE picture call describes and rates them all
                box["see"] = _ms(t)
                t = time.monotonic()
                box["pred"] = predict_mod.predict(_lead(moment, show), project, state, descs)  # dials first; a model call only when a line is in play
                box["predict"] = _ms(t)
        except BaseException as e:                   # noqa: B036 - reported with the answer, never lost
            box["error"] = e
    th = threading.Thread(target=work, name="ghost-predict-%s" % moment["pick_id"], daemon=True)
    th.start()
    return th, box


def _no_guess(box):
    e = box.get("error")
    return "No guess this time, so the card showed every option (%s)." % (
        "the model took longer than %g seconds" % GUESS_WAIT if e is None or str(e) == "no guess" else _plain(e).rstrip("."))


def _ask_early(moment, project, question, paths, htmls, n, fork_id, state, runner, timeout, spawner, t_start, ms, est, why_early,
               build=None, show=None, later_spawner=None, guess=None, drawn=False):
    """(b) The brain is going to ask anyway, so the user does not wait for the model: the window opens AT ONCE with every option, in an order
    drawn from the fork id BEFORE any prediction exists (so where the guess sits cannot be biased), and see + predict run in the background
    while the user looks. The prediction is finished and saved before the user's click is read into learn; it runs on the options alone and the user's click
    is not written anywhere until it has finished, so it can never see the click."""
    order = list(range(n))
    card = (show or {}).get("card")
    if card is None or card["kind"] in cards_mod.PAGE_KINDS:
        random.Random("early|%s" % fork_id).shuffle(order)      # a word card keeps hold left, action right
    if not drawn:                                    # a word card's order row may be written already (the full path, lane 35)
        _quietly(state, lambda st: _locked(st, lambda s: s.append_jsonl("shown.jsonl", {
            "pick_id": fork_id, "project": project, "display_order": order, "predicted_position": None, "path": "early"})))
    th, box = guess or _start_guess(moment, project, htmls, n, state, show)
    base = {"fork_id": fork_id, "sure": None, "why": "asked at once (%s)" % why_early, "chance": None, "chance_low": None,
            "wanted_n": None, "torn_expected": None}
    row = {"event": "fork", "fork_id": fork_id, "project": project, "question": question.strip(), "paths": list(paths),
           "options": htmls, "prediction": None, "sure": None, "ts": time.time(), "ms": ms, "path": "early",
           "kinds": [dials_mod.kind_of(h) for h in htmls]}
    if card is not None:
        row["card"] = card["kind"]
    if build:
        row["build"] = builds_mod.safe(build)        # matched by the same key as the build record
    if (show or {}).get("usual") is not None:
        row["usual"] = show["usual"]
    if (show or {}).get("refine"):
        row["refine"] = show["refine"]

    def finished():
        """Wait for the background prediction (it must be done before the click is learned) and fill in what it said."""
        t = time.monotonic()
        th.join(GUESS_WAIT)                          # lane 35: a guess still on its way gets a few more seconds, never more
        ms["waited_for_predict"] = _ms(t)
        ms.update({k: box[k] for k in ("see", "predict") if k in box})
        if box.get("skip"):
            base["why"] += "; no guess for %d options (the brain reads 4 at most), the pick is learned against the ones looked at most" % n
            return None
        try:
            if th.is_alive() or "error" in box:
                raise ForkError("no guess")          # box keeps the real reason; a guess that tried to end the run never ends this answer
            with state.lock():
                g = gate_mod.gate(moment, project, state, prediction=box["pred"])     # finds the order row above: it never moves the cards
        except Exception as e:
            box.setdefault("error", e)
            base["why"] += " | WARNING: the prediction failed (%s): the user's pick is learned without one and not scored" % _plain(box["error"])[:120]
            base["sure"] = 0
            state.notes.append(_no_guess(box))
            return None
        pred = g["prediction"]
        row.update(prediction=pred, sure=g["sure"], chance=g["chance"], chance_low=g["chance_low"], wanted_n=g["wanted_n"],
                   show_n=n, torn_expected=g["torn_expected"])
        base.update(sure=g["sure"], chance=g["chance"], chance_low=g["chance_low"], wanted_n=g["wanted_n"], torn_expected=g["torn_expected"])
        base["why"] += "; prediction made while the user looked: " + g["why"]
        failed = _failed_count(state)
        if failed:
            base["why"] += " | WARNING: %d earlier click(s) could not be learned yet; they are tried again later" % failed
        return pred
    try:
        return _show_and_learn(order, finished, moment, row, base, paths, htmls, n, question, project, fork_id, state, runner, timeout,
                               spawner, t_start, show=show, later_spawner=later_spawner)
    except Exception:
        th.join(GUESS_WAIT)
        with state.lock():
            if os.path.exists(state.path(learn_mod.JOURNAL)):
                raise ForkError("the user's click was saved but the last step failed; the next command finishes it. Use the user's pick, do not ask again")
            _quietly(state, _drop_shown, fork_id)
        raise


def _drop_shown(state, fork_id):
    _rewrite_without(state, "shown.jsonl", lambda r: r.get("pick_id") == fork_id)


def _window_moment(fork_id, project, question, cards, show=None):
    """moment.json for the window: the cards in screen order, plus a refine round's extras (a "This is it" button, earlier picks)."""
    m = {"pick_id": fork_id, "project": project, "question": question.strip(), "options": [{"html": h} for h in cards]}
    for k in ("done_label", "none_label", "history"):
        if (show or {}).get(k):
            m[k] = show[k]
    return m


def _show_and_learn(order, get_pred, moment, row, base, paths, htmls, n, question, project, fork_id, state, runner, timeout, spawner, t_start,
                    show=None, later_spawner=None):
    """order = what is on screen, in this order (from the gate, or drawn from the fork id on the early path; never the given order).
    get_pred() = the finished prediction; called after the window answers and BEFORE the click is saved or learned."""
    order = list(order)
    where = _pick_folder()
    row["ms"]["before_window"] = _ms(t_start)      # the dead air the user sits through before the window opens
    cards = (show or {}).get("options") or htmls
    shown = [cards[i] for i in order]
    if (show or {}).get("show_meta"):            # lane 19v: a show card draws its own options (card.html): not again here
        shown = ["<p>option %d</p>" % (k + 1) for k in range(len(order))]
    wm = _window_moment(fork_id, project, question, shown, show)
    wm["later"] = True                               # the "Decide later" button
    card = (show or {}).get("card")
    if card is not None:
        g_pick, g_chance = (show or {}).get("guess") or (None, None)
        shots = show.get("shots") or []
        wm["card"] = cards_mod.window_card(card, order, guess=g_pick, sure=g_chance, away=window_mod.away_limit(),
                                           pages=[cards[i] for i in order] if card["kind"] in cards_mod.PAGE_KINDS else None,
                                           meter=cards_mod.meter(_events(state)),
                                           shots=[shots[i] if i < len(shots) else None for i in order]
                                           if card["kind"] in cards_mod.PAGE_KINDS else None,
                                           extra={"subs": show.get("labels") if show.get("usual") is not None else None,
                                                  "done_label": show.get("done_label"), "none_label": show.get("none_label"),
                                                  "history": show.get("history"), "items": show.get("items"),
                                                  "alike": (show.get("show_meta") or {}).get("alike") or (show.get("warn") or ([],))[0],
                                                  "opens": _opens(paths, show)})
        pre = wm["card"]["keys"].get("return")
        if card["kind"] in cards_mod.PAGE_KINDS and pre is not None:
            show["preselected"] = order[pre]         # the guess drawn selected (agent order): Enter confirms it, kept on the pick
    # read before the window opens: a build that finishes while this card is up still closes it
    finishes = _quietly(state, lambda st: builds_mod.finishes(builds_mod.load(st, row["build"], project))) if row.get("build") else 0
    t = time.monotonic()
    win = _run_window(runner, wm, timeout)
    row["ms"]["window"] = _ms(t)
    if not isinstance(win, dict):
        raise ForkError("the window gave no answer")
    if win.get("away") or win.get("later") or win.get("timed_out"):
        return _go_away(win, wm, order, get_pred, moment, row, base, paths, n, project, fork_id, state, show, later_spawner, where,
                        finishes or 0)
    return _take_click(win, order, get_pred, moment, row, base, paths, n, project, fork_id, state, spawner, show, where)


def _saved_folder(where):
    """A pick's folder as a file gave it back: only the whole record counts. A bare path (an older or damaged file) is refused: read
    again now it would describe whatever folder sits at that path today."""
    ok = isinstance(where, dict) and isinstance(where.get("dir"), str) and all(type(where.get(k)) is int for k in ("dev", "ino"))
    return where if ok else None


def _pick_folder():
    """With the intent files on: the folder the asking command stands in (intent.here), saved with the pick so the project's file is
    written there and nowhere else. A background step never reads its own: that is the plugin's folder, or another project's."""
    from ghost import intent
    return intent.here() if intent.on() else None


def _take_click(win, order, get_pred, moment, row, base, paths, n, project, fork_id, state, spawner, show, where=None):
    """The person answered the window: save the click, learn from it (inline, or handed to `spawner`), write the fork row."""
    # read before the wait for the prediction: a slow session writes its row late, and that row must not pass for the newer answer
    at = decisions_mod.a_time(getattr(win, "answered_at", None)) or time.time()
    pos = win.get("chosen")
    done = bool(win.get("done")) and bool((show or {}).get("done_label"))     # "This is it": no change wanted (learned as none of these)
    sig_in = win.get("signals") if isinstance(win.get("signals"), dict) else {}
    # lane 20b: "Something else": a note sent with no option chosen is an answer of its own (action "note"), never "none of these"
    note_only = bool(sig_in.get("note_only")) and bool(learn_mod.clean_note(win.get("note"))) and not done
    if note_only:
        win = dict(win, chosen=None, none=False, signals={k: v for k, v in sig_in.items() if k != "note_only"})
        pos = None
    if done or win.get("none") or pos is None:
        chosen = None
    elif isinstance(pos, int) and not isinstance(pos, bool) and 0 <= pos < len(order):
        chosen = order[pos]                          # the card the user clicked -> the option as the agent gave it
    else:
        raise ForkError("the window answered with a card that was not shown: %r" % (pos,))
    click = {"chosen": chosen, "ms_to_pick": win.get("ms_to_pick"), "signals": _remap(win, order, n), "source": "click",
             "action": "ask", "shown_order": order, "hover_order": _remap(win, order, n).get("hover_order"),
             "shown_at": win.get("shown_at")}
    if chosen is None and win.get("none") and not done:
        click["none"] = True                         # lane 19e round 2: ONLY this turns the options down; "This is it" (done) never does
    note = learn_mod.clean_note(win.get("note"))
    _note_data(_noted(click, note), win)
    row.update(action="note" if note_only else "none" if chosen is None else "asked", chosen=chosen, ms_to_pick=win.get("ms_to_pick"),
               shown_order=order, answered_at=at)
    if win.get("key") in CARD_KEYS:                  # a card answered from the keyboard: which key (1 to 4, return), kept like any signal
        click["key"] = row["key"] = win["key"]
    if (show or {}).get("blind"):
        click["blind"] = row["blind"] = True         # lane 31: this pick can be scored; a late answer never is (the guess was built by then)
        if show.get("spot_check"):                   # lane 33: a settled choice asked anyway: was "sure" right?
            click["spot_check"] = row["spot_check"] = True
            click["settled_picked"] = row["settled_picked"] = chosen == show["usual"]
    if isinstance((show or {}).get("preselected"), int):
        # the owner's yes 2026-12-14: the option drawn selected (the guess). key "return" with chosen == preselected = he confirmed
        # the guess with Enter; chosen != preselected = he chose differently (a number or a click)
        click["preselected"] = row["preselected"] = show["preselected"]
    act = _show_action(win) if chosen is not None and (show or {}).get("show_meta") else None
    if act:
        click["show_action"] = row["show_action"] = act      # lane 19p: "More like this" / "Push it further" on the chosen card
    click["signals"].pop("show_action", None)
    if done:
        row["done"] = True                           # "This is it": stored as none of these (what every reader already knows), flagged
    _note_data(_noted(row, note), win)
    pred = get_pred()                                # the prediction is finished (and in the row) BEFORE the user's click is saved or learned
    rel = _pending_rel(fork_id)
    full_moment, full_click = moment, click
    if (show or {}).get("show_meta") and n > BRAIN_MAX:
        moment, click, order = _brain_view(moment, click, order)     # lane 19p: the learn reads the pick against the ones looked at most
    saved = {"fork_id": fork_id, "project": project, "moment": moment, "prediction": pred, "click": click,
             "shown": order, "tries": 0, "saved_at": time.time()}
    if where:
        saved["where"] = where
    if (show or {}).get("show_meta"):
        saved["show_meta"] = show["show_meta"]       # lane 19p: the record row (card "show") and the plain line are written after the learn
        saved["show_click"], saved["show_n"] = full_click, n
    unsaved = None
    if spawner is None:                              # inline: learn right here (tests); a failed learn keeps the click for a later one (lane 35)
        try:
            with state.lock():
                state.write_json(rel, saved)         # THE save: from this write on, the user's click survives a crash
        except OSError as e:
            unsaved = e
        t = time.monotonic()
        warn = "the user's pick was learned" if unsaved is None else "the user's pick could not be saved"
        try:
            if unsaved is None:
                with llm_mod.hurry(GUESS_WAIT):      # an agent waits on this one: a model that is not answering costs seconds
                    learned = learn_mod.learn(moment, pred, click, project, state, shown=order, folder=where)
                if saved.get("show_meta"):
                    _after_show_learn(state, saved, learned)
                with state.lock():
                    _drop_pending(state, fork_id)
        except Exception as e:
            warn = "the user's pick was kept and is learned on a later ask"
            why = _plain(e).rstrip(".")
            state.notes.append("The pick is kept and is learned on a later ask%s." % (
                "" if any(why in n for n in state.notes) else " (learning failed this time: %s)" % why))
        row["ms"]["learn"] = _ms(t)
        try:
            with state.lock():
                _append_fork(state, row, base, warn)
        except OSError as e:                         # the lock itself (lane 35): the pick still goes back to the agent
            unsaved = unsaved or e
    else:
        warn = "the user's pick was saved and is being learned in the background"
        try:
            with state.lock():                       # the save and the fork row go in together: a learn that finishes can always find its row
                state.write_json(rel, saved)
                _append_fork(state, row, base, warn)
        except OSError as e:
            unsaved = e
        try:                                         # the cheap part of the learn, now: dial counts and links move before the next fork
            if unsaved is None:
                learn_mod.quick(moment, pred, click, project, state, shown=order)
        except Exception:
            pass                                     # the full learn does it again, counted once
    if unsaved is not None:                          # lane 35: the person's pick still goes back to the agent, with why it was not kept
        spawner = None
        _not_saved(state, "The pick was not saved, so it will not be learned", "pick", unsaved)
    if spawner is not None:
        try:
            spawner(state, fork_id)
        except Exception:
            pass                                     # nothing is lost: the next ask starts it again from pending/
    order = full_click.get("shown_order") or order
    out = dict(base, action="done" if done else row["action"], chosen=chosen, chosen_path=None if chosen is None else paths[chosen], ms_to_pick=win.get("ms_to_pick"))
    if unsaved is not None:
        out["saved"] = False
    if act:
        out["show_action"] = act
    out.update(_usual_answer(row, order, chosen))
    return _noted(out, note)       # the agent applies "this one, but ..." from here


# ---------------------------------------------------------------- review a run (the engine is ghost/review.py; here: the card and the command)

REVIEW_QUESTION = "Review this run?"
REVIEW_TIMEOUT = 3600                    # seconds: going through a run and writing notes takes far longer than one click (env GHOST_REVIEW_TIMEOUT)
REVIEW_MAX_BYTES = 48 * 1024 * 1024      # all screenshots of one run together: they are written into the page the window draws
REVIEW_PENDING = "review-pending"        # <state>/review-pending/: saved notes the brain has not learned yet
REVIEW_CHOICES = ("Needs work", "Approve")
REVIEW_DRAFTS = "review-drafts"          # <state>/review-drafts/: notes typed and not sent yet; the window writes them on every keystroke


def _draft_path(state, project, source, came_from, run_id):
    """Where the unsent notes of one review live. The same command asks again with the same name: a loop-back by the run it came from,
    a named run by its id, any other by the screenshots it was given."""
    what = ["from", came_from] if came_from else (["run", run_id] if run_id else ["steps", os.path.realpath(os.path.expanduser(source))])
    return state.path(REVIEW_DRAFTS, hashlib.sha256(json.dumps([project] + what).encode()).hexdigest()[:32] + ".json")


def _draft_notes(path, n_steps):
    """The unsent notes kept there. A note on a step that is gone moves to the last step: its words matter more than its place."""
    try:
        with open(path, encoding="utf-8") as f:
            kept = json.load(f)["notes"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    out = []
    for n in kept if isinstance(kept, list) else []:
        try:
            step, x, y = int(n["step"]), float(n["x"]), float(n["y"])
            if isinstance(n["text"], str):
                out.append({"step": max(1, min(step, n_steps)), "x": max(0.0, min(x, 1.0)), "y": max(0.0, min(y, 1.0)), "text": n["text"]})
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return out[:50]


@contextlib.contextmanager
def _draft_lock(state, path):
    """One review at a time per draft file, so one window never writes over the notes typed in another."""
    state.dirs(os.path.dirname(path))
    fd = os.open(path[:-len(".json")] + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ForkError("a review of these screenshots is already waiting for the person; wait for its answer")
        yield
    finally:
        os.close(fd)


def _review_card(project, title, agent, steps, round_no, earlier, draft):
    """The card block for a run: the medium review card with every step's screenshot in the page."""
    try:
        total = sum(os.path.getsize(s["image"]) for s in steps)
        if total > REVIEW_MAX_BYTES:
            raise ForkError("the screenshots are too big together (%d MB; the limit is %d MB). Use smaller pictures or fewer steps"
                            % (total // (1024 * 1024), REVIEW_MAX_BYTES // (1024 * 1024)))
        shown = [{"n": s["n"], "title": s["title"], "src": cards_mod._image(s["image"])} for s in steps]
    except cards_mod.CardError as e:
        raise ForkError(str(e))
    except OSError as e:
        raise ForkError("cannot read a screenshot: %s" % (e.strerror or e))
    run = {"round": round_no, "steps": shown, "earlier": [{"round": n.get("round"), "step": n.get("step"), "text": n.get("text")} for n in earlier],
           "draft": draft}
    spec = {"kind": "review", "size": "medium", "width": cards_mod.SIZES["medium"],
            "label": "Review a run" + (", round %d" % round_no if round_no > 1 else ""), "title": title, "agent": agent or "",
            "project": project, "choices": [{"label": l} for l in REVIEW_CHOICES], "action": 1, "keys": {"1": 0, "2": 1, "return": 1},
            "guess": None, "sure": None, "away": int(window_mod.away_limit()), "details": {"run": run}}
    spec["html"] = cards_mod.page(spec)
    spec["details"] = {"run": dict(run, steps=[{"n": s["n"], "title": s["title"]} for s in shown])}      # the pictures travel once, in the page
    return spec


def _review_answer(win, run_id, steps):
    """What the window said -> the engine's answer. Notes always mean needs work; only the action with no notes approves."""
    notes, chosen = win.get("notes"), win.get("chosen")
    if notes is not None:
        if isinstance(notes, list):              # a step counted as 2.0 is step 2
            notes = [dict(n, step=int(n["step"])) if isinstance(n, dict) and isinstance(n.get("step"), float) and n["step"].is_integer() else n
                     for n in notes]
        answer = review_mod.needs_work(run_id, notes)
    elif chosen == 1 and not isinstance(chosen, bool):
        answer = review_mod.approve(run_id)
    else:
        raise ForkError("the window answered needs work with no note, so nothing was kept")
    return review_mod.read_answer(review_mod.answer_line(answer), len(steps))


def _review_marker(state, project, run_id):
    memory_mod.require_keys(state)
    return state.path(memory_mod.review_marker(project, run_id))


def review_learn(state, project, run_id):
    """Feed one kept "needs work" run to the brain. Its marker stays until that worked, so a failed or killed learn is tried again."""
    review_mod._run_id(run_id)
    try:
        fd = os.open(_review_marker(state, project, run_id), os.O_RDWR)
    except OSError:
        return "gone"
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return "busy"
        rec = review_mod.load_run(state, run_id, project)
        review_mod.learn_review(state, project, rec["steps"], rec["answer"])
        with contextlib.suppress(FileNotFoundError):
            os.remove(_review_marker(state, project, run_id))
        return "learned"
    finally:
        os.close(fd)


def spawn_review_learn(state, project, run_id):
    """review_learn in the background, so the agent gets the answer at once."""
    subprocess.Popen([sys.executable, "-m", "ghost.fork", "review-learn", "--state", state.root, "--project", project, "--run-id", run_id],
                     cwd=REPO, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def _start_review_learn(state, project, run_id, spawner):
    """-> True when the learn is on its way or done. It never takes the answer away from the agent."""
    try:
        if spawner is not None:
            spawner(state, project, run_id)
        else:
            review_learn(state, project, run_id)
        return True
    except Exception:
        return False


def _resume_review_learns(state, spawner):
    memory_mod.require_keys(state)
    d = state.path(REVIEW_PENDING)
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        job = state.read_json("%s/%s" % (REVIEW_PENDING, name), None)
        if isinstance(job, dict) and job.get("project") and job.get("run_id"):
            _start_review_learn(state, job["project"], job["run_id"], spawner)


def review_run(project, state, source, runner=None, spawner=None, question=None, run_id=None, came_from=None, frames=None, agent=None,
               timeout=None):
    """Show a run (a folder of screenshots or a recording) in the review card and take the answer.
    -> the engine's answer dict (approve / needs_work; "warning" added when something could not be kept or learned), or
    {"answer": "later" | "away", ...} when the person did not answer: nothing is approved, kept or learned then.
    came_from = the run id this is the fixed version of: the card asks "How does it look now?" and lists the earlier notes.
    spawner(state, project, run_id) learns in the background; None = learn inside this call (tests)."""
    if not (project or "").strip():
        raise ForkError("--project is required")
    if came_from and run_id:
        raise ForkError("--came-from makes its own run id; do not pass --run-id with it")
    try:
        timeout = max(1.0, float(timeout or os.environ.get("GHOST_REVIEW_TIMEOUT") or REVIEW_TIMEOUT))
    except ValueError:
        timeout = REVIEW_TIMEOUT
    if runner is None and not os.environ.get("GHOST_SHOW_CMD") and window_mod.outdated():
        raise ForkError("the window program is older than its source and would lose your notes. Build it again:  bash window/build.sh")
    _resume_review_learns(state, spawner)
    draft = _draft_path(state, project, source, came_from, run_id)
    with _draft_lock(state, draft):
        return _review(project, state, source, draft, runner, spawner, question, run_id, came_from, frames, agent, timeout)


def _review(project, state, source, draft, runner, spawner, question, run_id, came_from, frames, agent, timeout):
    """review_run once its draft file is its own."""
    with tempfile.TemporaryDirectory(prefix="ghost-review-") as tmp:      # a recording's frames; gone when the answer is in
        steps = review_mod.build_steps(source, tmp, steps=frames)
        title, round_no, earlier = (question or "").strip() or REVIEW_QUESTION, 1, []
        if came_from:
            back = review_mod.loop_back(state, came_from, steps, project=project)
            run_id, title, round_no, earlier = back["run_id"], back["question"], back["round"], back["earlier_notes"]
        else:
            run_id = run_id or new_fork_id()
            review_mod.approve(run_id)                   # refuses a bad id before anything is shown
            # a taken id is refused now, not after the person has written their notes
            if any(os.path.exists(state.path(f(project, run_id))) for f in (review_mod._rel, review_mod._approved_rel)):
                raise ForkError("a run called %r is already kept; give a new --run-id, or --came-from %s for its fixed version" % (run_id, run_id))
        wm = _window_moment(run_id, project, title, [cards_mod.choice_html("review", l) for l in REVIEW_CHOICES])
        wm["later"] = True
        wm["card"] = _review_card(project, title, agent, steps, round_no, earlier, _draft_notes(draft, len(steps)))
        wm["card"]["draft_file"] = draft
        win = _run_window(runner or default_runner, wm, timeout)
    if not isinstance(win, dict):
        raise ForkError("the window gave no answer")
    if win.get("away") or win.get("timed_out") or win.get("later") or win.get("chosen") is None:
        word = "away" if win.get("away") or win.get("timed_out") else "later"
        why = "the person has not answered: nothing is approved and nothing was sent. Ask again with the same command"
        if _draft_notes(draft, len(steps)):
            why += "; their unsent notes are kept and will be on the card"
        return {"answer": word, "run_id": run_id, "why": why}
    answer = _review_answer(win, run_id, steps)
    line = review_mod.answer_line(answer)
    if answer["answer"] == "approve":
        approved = review_mod.submit(state, project, steps, line, came_from=came_from)["answer"]
        with contextlib.suppress(FileNotFoundError):
            os.remove(draft)
        return approved
    try:
        review_mod.save_run(state, project, steps, answer, came_from=came_from)
        with state.lock():
            state.write_json("%s/%s" % (REVIEW_PENDING, os.path.basename(_review_marker(state, project, run_id))),
                             {"project": project, "run_id": run_id})
    except (review_mod.ReviewError, OSError) as e:      # the person's notes still reach the agent
        return dict(answer, warning="these notes could not be kept (%s): act on them now, they cannot be sent back as a loop" % e)
    with contextlib.suppress(FileNotFoundError):     # sent and kept: they are no longer a draft
        os.remove(draft)
    if not _start_review_learn(state, project, run_id, spawner):
        return dict(answer, warning="the notes are kept, but the brain could not learn them yet; the next review tries again")
    return answer


REVIEW_SHOTS = "review-shots"            # <state>/review-shots/: the one-step run an `ask --card review --shot` is shown as


def _review_one_shot(args, state, runner, inline):
    """Lane 19g: `ask --card review --shot X` used to open a one-picture card the person could not read ("I don't know what this is even
    showing"). It now opens the step-through review-a-run card with that picture as its one step (titled by the first --steps name, else
    the question), and the agent's --notes come onto that step as pins the person checks before sending. The reply keeps the old
    card fields (card, action, pick) next to the review answer, so an agent that read the old card still reads this one."""
    try:
        cards_mod._image(args.shot)                  # the same picture checks as before: a bad file is a plain error and nothing opens
    except cards_mod.CardError as e:
        raise ForkError(str(e))
    src = true_path(os.path.expanduser(args.shot))
    with open(src, "rb") as f:
        data = f.read()
    names, _ = cards_mod._steps(args.steps)
    title = names[0] if names else ((args.question or "").strip() or "The screen")
    folder = state.path(REVIEW_SHOTS, hashlib.sha256(data + title.encode()).hexdigest()[:32])     # the same ask again = the same run
    state.dirs(folder)
    name = "1-%s%s" % (re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-")[:60] or "screen", os.path.splitext(src)[1].lower())
    with state.open_private(os.path.join(folder, name), "wb") as f:
        f.write(data)
    draft = _draft_path(state, args.project, folder, None, None)
    if args.notes and not os.path.exists(draft):     # unsent notes of the person's own win over the agent's
        notes = cards_mod._notes(args.notes, 1)
        pins = [{"step": 1, "x": n["at"][0] / 100.0 if n["at"] else 0.5, "y": n["at"][1] / 100.0 if n["at"] else (k + 1) / (len(notes) + 1.0),
                 "text": n["title"] + (": " + n["body"] if n["body"] else "")} for k, n in enumerate(notes)]
        with state.lock():
            state.write_json(os.path.relpath(draft, state.root), {"notes": pins})
    out = review_run(args.project, state, folder, runner=runner, spawner=None if inline else spawn_review_learn,
                     question=args.question, agent=args.agent)
    answered = out.get("answer") in ("approve", "needs_work")
    return dict(out, card="review", action="asked" if answered else "away", chosen_path=None,
                pick=REVIEW_CHOICES[1 if out.get("answer") == "approve" else 0] if answered else None)


# ---------------------------------------------------------------- away and "Decide later"
#
# An agent never waits on a person who is not there. When the person has not touched the picker for the away limit (ghost/window.py),
# or presses "Decide later", the agent gets action "away": the brain's best guess, marked unsure, and it goes on. The ask itself is kept
# in <state>/later/<fork_id>.json and a background step (later-run) puts it back in the queue, behind every ask an agent is waiting on
# (a "Decide later" one rests LATER_REST seconds first). When the person picks, the click is saved and learned like any other, and the
# pick is kept in <state>/later/<fork_id>.result.json for the agent that asked: `ghost-fork later --fork-id <the away answer's fork_id>`.
# Only that fork id reads it (two terminals on one project never take each other's picks). change = true means the person picked
# something other than the guess: apply it.

CARD_KEYS = ("1", "2", "3", "4", "5", "6", "7", "8", "9", "return")     # 5 to 9: a show card (lane 19p) holds up to 12


LATER = "later"
LATER_WINDOW_TIMEOUT = 3600      # a deferred picker's own timeout; when it runs out it simply waits its turn again
LATER_MAX_AGE = 24 * 3600        # a deferred ask nobody answered in a day is dropped (nothing learned, the guess stands)
LATER_MAX_REOPENS = 3            # a deferred card comes back at most this many times; then it is closed as not answered (lane 19b)


def _later_rel(fork_id, ext="json"):
    return "%s/%s.%s" % (LATER, fork_id, ext)


# not in a waiting card's fingerprint: what a wait rewrites (held, not_before, reopens), and what is read through a check of its
# own (its age in _valid_card_fields, why it waits, its build's finish count in _build_finished, its folder in _saved_folder)
UNSEALED = ("seal", "held", "not_before", "reopens", "created", "why", "finishes", "where")
# what every waiting card holds, as it is read: a file that lacks one was not saved by _go_away, whatever its fingerprint says
CARD = {"project": str, "question": str, "paths": list, "n": int, "order": list, "moment": dict, "row": dict, "base": dict,
        "window_moment": dict, "show": dict}


def _seal(job):
    """A waiting card's fingerprint, kept in its file: which card it is, what it shows, what a click on it means and what is
    learned from it. A file that changed on disk no longer matches it."""
    kept = {k: v for k, v in job.items() if k not in UNSEALED}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()


def _matches_card_fields(record, **expected):
    """Copies of the same saved card must agree exactly, including the project spelling shown to the person."""
    return isinstance(record, dict) and all(record.get(k) == v for k, v in expected.items())


def _buttons_match(job, kind):
    """A fingerprint can preserve a disagreement between the order, the labels and the page the person sees."""
    card, page = job["show"].get("card"), job["window_moment"].get("card")
    if not isinstance(card, dict) or not isinstance(page, dict) or not isinstance(page.get("html"), str):
        return False
    paths, order = job["paths"], job["order"]
    if not (2 <= len(paths) <= 4 and all(isinstance(p, str) and p for p in paths)
            and order == list(range(len(paths))) and all(type(i) is int for i in order)):
        return False
    # The template can change across an update. Compare only the button data embedded by cards.page.
    html, marker = page["html"], "const CARD = "
    try:
        drawn, _ = json.JSONDecoder().raw_decode(html, html.index(marker) + len(marker))
    except (ValueError, RecursionError, OverflowError):
        return False
    for spec in (page, drawn):
        if not _matches_card_fields(spec, kind=kind, project=job["project"]):
            return False
        buttons, keys = spec.get("choices"), spec.get("keys")
        if not isinstance(buttons, list) or not isinstance(keys, dict) or len(buttons) != len(paths):
            return False
        if any(not isinstance(b, dict) or b.get("label") != label for b, label in zip(buttons, paths)):
            return False
        if any(type(i) is not int for i in keys.values()) or any(keys.get(str(i + 1)) != i for i in order):
            return False
        if kind in cards_mod.OWN_ANSWER_KINDS and (job["guess"] is not None or type(spec.get("action")) is not int
                                                  or spec["action"] != order[-1] or keys.get("return") != order[-1]):
            return False
    return _matches_card_fields(card, kind=kind, project=job["project"], choices=paths)


def _valid_card_fields(job, fork_id):
    """Older cards have no fingerprint. A fingerprint that is present but wrong is always damage."""
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    try:
        return (isinstance(job, dict) and job.get("fork_id") == fork_id and ("seal" not in job or job["seal"] == _seal(job))
                and all(isinstance(job.get(k), kind) for k, kind in CARD.items()) and number(job.get("created"))
                and "guess" in job and "pred" in job and type(job["n"]) is int and job["n"] == len(job["paths"])
                and (job.get("not_before") is None or number(job["not_before"]))
                and (job.get("reopens") is None or type(job["reopens"]) is int))
    except (TypeError, ValueError, RecursionError, OverflowError):
        return False                                 # a shape that cannot be fingerprinted or counted with is not what was saved


def _later_job(state, fork_id):
    """Only a matching fingerprint lets a card reopen. An older file can corroborate an answer already in the log."""
    rel = _later_rel(fork_id)
    there = os.path.lexists(state.path(rel))
    job = state.read_json(rel, None)                 # a file that does not read is moved aside by the read rule: still a card lost
    if _valid_card_fields(job, fork_id):
        if "seal" in job:
            card = job["show"].get("card")
            kind = card.get("kind") if isinstance(card, dict) else None
            if kind not in cards_mod.OWN_ANSWER_KINDS and job["row"].get("card") not in cards_mod.OWN_ANSWER_KINDS:
                return job
            if kind in cards_mod.OWN_ANSWER_KINDS and _buttons_match(job, kind):
                return job
        else:
            with state.lock():
                if _answered(state, job):
                    _waiting_changed(state)
                    return None
    if there or job is not None:
        _close_damaged(state, fork_id)
    return None


def _close_damaged(state, fork_id):
    """A file that is not the card saved under this id leaves the queue, and the agent that asked reads one answer: nothing was
    picked or approved, ask again. Nothing in the file is copied into it. An answer already there stands: closing twice writes once."""
    with state.lock():
        if not os.path.lexists(state.path(_later_rel(fork_id, "result.json"))):
            _drop_shown(state, fork_id)
            state.write_json(_later_rel(fork_id, "result.json"), dict(
                fork_id=fork_id, action="unanswered", chosen=None, chosen_path=None, guess=None, guess_path=None,
                change=False, at=time.time(),
                why="this waiting card's saved file is not what was saved (it changed on disk, or has no fingerprint to check), so "
                    "it was closed without being shown: nothing was picked and nothing is approved. Do not act on it. If you still "
                    "need the person's answer, ask again with a fresh card."))
        _drop_later(state, fork_id)
    _waiting_changed(state)


def _asking_session():
    """The session this command was run from, or None when its shell does not say (another agent, an older Claude Code)."""
    s = os.environ.get(SESSION_ENV, "").strip()
    return s if FORK_ID.fullmatch(s) else None


def _guess(pred, show, n):
    who = (show or {}).get("by_name")                # an assign card: the name this project picks, wherever it sits today
    if who is not None:
        return who, "the person's usual"
    pick = (pred or {}).get("pick")
    if isinstance(pick, int) and not isinstance(pick, bool) and 0 <= pick < n:
        return pick, "the brain's prediction"
    usual = (show or {}).get("usual")
    if usual is not None:
        return usual, "the person's usual"
    return 0, "the first option (the brain had no prediction)"


def _go_away(win, wm, order, get_pred, moment, row, base, paths, n, project, fork_id, state, show, later_spawner, where=None,
             finishes=0):
    """The person is away, or pressed "Decide later": answer the agent now with the best guess, keep the ask for later.
    finishes = how many times its build name had been finished when it was asked (builds.finishes)."""
    pred = get_pred()                                # finished, so the guess is the brain's; it never sees a click (there is none)
    asked = bool((show or {}).get("show_meta"))      # lane 19v: the person asked to see these; nobody guesses for them
    own = ((show or {}).get("card") or {}).get("kind") in cards_mod.OWN_ANSWER_KINDS
    guess, how = (None, None) if asked or own else _guess(pred, show, n)
    pressed = bool(win.get("later"))
    now = time.time()
    job = {"fork_id": fork_id, "project": project, "question": moment.get("question"), "paths": list(paths), "n": n,
           "moment": moment, "pred": pred, "row": row, "base": base, "order": list(order), "window_moment": wm, "guess": guess,
           "show": {k: show[k] for k in ("done_label", "usual", "refine", "labels", "card", "loop_item", "show_meta", "preselected")
                    if (show or {}).get(k) is not None},
           "why": "later" if pressed else "away", "created": now, "finishes": finishes,
           # lane 20b review: a card that timed out is HELD until he opens it (the pill, `waiting --open`); it never comes back by
           # itself and has no background step, so it can never block or delay a new card. Decide later still rests and comes back.
           "held": not pressed, "not_before": now + (window_mod.later_rest() if pressed else LATER_MAX_AGE)}
    if where:
        job["where"] = where
    job["seal"] = _seal(json.loads(json.dumps(job)))     # of the card as a reader gets it back from the file
    # lane 20b: a card that timed out does not pop straight back up (it held every card behind it): it waits in the list, the pill
    # at the top right says so, and `ghost-fork waiting --open` (a click on the pill) shows it again now. It still comes back by itself
    # after the rest (GHOST_LATER_REST), as Decide later does.
    session = _asking_session()
    with state.lock():
        if session:                                  # the card's owner: ghost/wake.py hands its late pick to this session only
            with state.open_private(state.path(_later_rel(fork_id, "owner"))) as f:
                f.write(session + "\n")
        state.write_json(_later_rel(fork_id), job)
    _waiting_changed(state, pill=later_spawner is spawn_later)
    if later_spawner is not None and pressed:
        try:
            later_spawner(state, fork_id)
        except Exception:
            pass                                     # the next ask starts it again (_resume_later)
    if pressed:
        why = "the person pressed Decide later"
    elif win.get("timed_out"):
        why = "the picker timed out with no answer"
    else:
        why = "the person is away (the picker went untouched for %d seconds)" % window_mod.away_limit()
    if asked or own:
        why += ("; nothing is approved: do not do this step until the person answers. Their answer arrives with: "
                "ghost-fork later --fork-id %s" % fork_id if own else
                "; go on without a choice until the late answer arrives (nothing was picked): ghost-fork later --fork-id %s" % fork_id)
        out = dict(base, action="away", chosen=None, chosen_path=None, ms_to_pick=None, later=fork_id,
                   why=why + " | " + str(base.get("why") or ""))
        return dict(out, unsure=True, guess_from=None) if own else out      # the keys an away answer always had: no guess behind them
    why += ("; go on with option %d (%s), marked UNSURE. The pick comes back later as a change to apply: "
            "ghost-fork later --fork-id %s" % (guess, how, fork_id))
    out = dict(base, action="away", chosen=guess, chosen_path=paths[guess], unsure=True, guess_from=how, ms_to_pick=None, later=fork_id,
               why=why + " | " + str(base.get("why") or ""))
    return out


def _open_target(where):
    """A page the person can open in the browser: an http(s) address, or an absolute path to a page file. Pictures and missing files:
    None (nothing to open)."""
    if not where or not isinstance(where, str):
        return None
    if re.match(r"^https?://", where, re.I):
        return where
    p = true_path(os.path.expanduser(where))
    return p if os.path.isfile(p) and option_kind(p) == "page" else None


def _opens(paths, show):
    """Lane 20b: what the "Open" control on each option opens in the person's browser (agent order): the option's own file or URL.
    A word card's choices are not pages: nothing to open."""
    show = show or {}
    card = show.get("card") or {}
    if show.get("open_all"):
        return [show["open_all"]] * len(paths)
    if card.get("kind") not in cards_mod.PAGE_KINDS:
        return None
    return [p if isinstance(p, str) and (re.match(r"^https?://", p, re.I) or (os.path.isabs(p) and option_kind(p) == "page")) else None
            for p in paths]


def _waiting_changed(state, pill=False):
    """Lane 20b: THE one place that owns the pill's count. It is derived from the real list of waiting cards every time that list
    changes (an away answer, a late answer, a finished build, the reopen cap, an expired card, `waiting --open`, `waiting --refresh`).
    pill=True also puts the pill up when a card waits (only the real paths ask for it). Never raises. -> the count."""
    try:
        n = len(_later_ids(state))
        window_mod.set_waiting(n, [sys.executable, "-m", "ghost.fork", "waiting", "--open", "--state", state.root])
        if pill and n and not (os.environ.get("GHOST_SHOW_CMD") and not os.environ.get("GHOST_PILL_CMD")):   # a test robot: no pill
            window_mod.start_pill()
        return n
    except Exception:
        return None


def _hold(state, fork_id):
    """A timed-out card waits for him: held, no background step, never shown by itself (lane 20b review)."""
    with state.lock():
        job = _later_job(state, fork_id)
        if job:
            job.update(held=True, not_before=time.time() + LATER_MAX_AGE)
            state.write_json(_later_rel(fork_id), job)


def _ago(s):
    s = max(0, int(s))
    return "%d s ago" % s if s < 90 else "%d min ago" % (s // 60) if s < 5400 else "%d h ago" % (s // 3600)


def waiting_list(state, project=None):
    """`ghost-fork waiting`: the cards that timed out (or got Decide later) and are still unanswered, oldest first: the question, the
    project, when, and the guess the agent went on with."""
    rows, now = [], time.time()
    for fid in _later_ids(state):
        job = _later_job(state, fid)
        if not job or (project is not None and not memory_mod.same_project(job.get("project"), project)):
            continue
        g, paths = job.get("guess"), job.get("paths") or []
        card = (job.get("show") or {}).get("card") or {}
        ok = isinstance(g, int) and not isinstance(g, bool) and 0 <= g < len(paths)
        guess = None
        if ok:
            guess = card["choices"][g] if card.get("kind") in cards_mod.WORD_KINDS and g < len(card.get("choices") or []) else paths[g]
        rows.append({"fork_id": fid, "project": job.get("project"), "question": job.get("question"), "card": card.get("kind"),
                     "at": job.get("created"), "when": _ago(now - (job.get("created") or now)), "guess": g if ok else None,
                     "guess_used": guess, "why": job.get("why")})
    rows.sort(key=lambda r: r.get("at") or 0)
    return rows


def waiting_open(state, project=None, runner=None, spawner=None):
    """`ghost-fork waiting --open`: show the waiting cards again now, one after another. A late answer goes the usual later path (the
    agent reads it with `ghost-fork later --fork-id`, and the wake hook sees it). With a runner (tests): each shown once, here.
    Without: each one's rest ends now and its background step is started if it is not running; the queue shows them in order."""
    out = []
    for row in waiting_list(state, project):
        fid = row["fork_id"]
        if runner is not None:
            out.append({"fork_id": fid, "result": run_later(state, fid, runner=runner, spawner=spawner)})
            continue
        with state.lock():
            job = _later_job(state, fid)
            if job:
                job["not_before"], job["held"] = 0, False
                state.write_json(_later_rel(fid), job)
        try:
            window_mod.bring_forward(fid)
        except OSError:
            pass
        fd = _later_lock(state, fid)
        if fd is not None:                           # no background step holds it: start one
            os.close(fd)
            try:
                spawn_later(state, fid)
            except OSError:
                pass
        out.append({"fork_id": fid, "result": "opening"})
    _waiting_changed(state, pill=runner is None)
    return out


def _later_lock(state, fork_id):
    state.dirs(state.path(LATER))
    fd = os.open(state.path(LATER, fork_id + ".run"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _later_ids(state):
    """The cards still waiting for the person. A card whose answer is published is not one of them: a worker stopped right after
    it published leaves the ask behind, and that last step (take it out of the queue) is finished here."""
    d = state.path(LATER)
    ids = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json") and FORK_ID.fullmatch(f[:-5])) if os.path.isdir(d) else []
    done = [fid for fid in ids if _late_answer(state, fid) is not None]
    if done:
        with state.lock():
            for fid in done:
                _drop_later(state, fid)
    return [fid for fid in ids if fid not in done]


def _late_answer(state, fork_id):
    """The person's published answer to a deferred card, or None. "unanswered" is no answer: it says nobody touched the card."""
    res = state.read_json(_later_rel(fork_id, "result.json"), None)
    return res if isinstance(res, dict) and res.get("action") not in (None, "unanswered") else None


def _matches_recorded_page(job, row):
    """Page picks name original files, even when the window shuffled them or showed only a subset."""
    show, paths, kind = job["show"], job["paths"], row["card"]
    card = show.get("card")
    if not _matches_card_fields(card, kind=kind, project=row["project"]):
        return False
    if row.get("question") != job["question"] or row.get("paths") != paths or not all(isinstance(p, str) and p for p in paths):
        return False
    if show.get("refine") != row.get("refine"):
        return False
    if "refine" in show:
        labels = show.get("labels")
        if (kind != "refine" or type(show["refine"]) is not int or show["refine"] < 1
                or not isinstance(labels, list) or len(labels) != len(paths) or labels != card.get("names")):
            return False
    if show.get("show_meta"):
        return kind == "show" and isinstance(show["show_meta"], dict) and job["guess"] is None
    return type(job["guess"]) is int and job["guess"] in job["order"]


def _matches_recorded_choice(job, row):
    """Only publish an older answer when the independent log identifies the same question, options and click."""
    kind, order, guess = row.get("card"), job["order"], job["guess"]
    if kind in cards_mod.OWN_ANSWER_KINDS or row.get("late") is not True:
        return False
    if any(row.get(k) != job["row"].get(k) for k in ("event", "fork_id", "project", "card", "build", "question", "paths")):
        return False
    if (not _matches_card_fields(job, project=row.get("project"), question=row.get("question", job["question"]))
            or job["moment"].get("question") != job["question"]
            or "guessed" not in row or type(row["guessed"]) is not type(guess) or row["guessed"] != guess):
        return False
    if (not order or row.get("shown_order") != order or not all(type(i) is int for i in row["shown_order"])
            or not all(type(i) is int and 0 <= i < job["n"] for i in order) or len(set(order)) != len(order)
            or (row["action"] == "asked") != (row.get("chosen") is not None)
            or (row.get("chosen") is not None and row["chosen"] not in order)):
        return False
    if kind in cards_mod.PAGE_KINDS:
        return _matches_recorded_page(job, row)
    if kind not in cards_mod.WORD_KINDS or job["show"].get("refine") or job["show"].get("show_meta"):
        return False
    recorded = row.get("paths", list(cards_mod.KINDS[kind][2] or ()))
    return type(guess) is int and guess in order and recorded == job["paths"] and _buttons_match(job, kind)


def _answered(state, job):
    """True = the person answered this deferred card: never show it again or close it as unanswered. A worker stopped between
    saving the click and publishing it left the ask queued, so the click (its fork row) is published here. Hold the state lock."""
    fid = job["fork_id"]
    if _late_answer(state, fid) is not None:
        _drop_later(state, fid)
        return True
    paths = job.get("paths") or []
    for row in reversed(state.read_jsonl(FORKS)):
        chosen = row.get("chosen")
        picked = isinstance(chosen, int) and not isinstance(chosen, bool) and 0 <= chosen < len(paths)
        if row.get("event") == "fork" and row.get("fork_id") == fid and row.get("action") in ("asked", "none", "note") \
                and (picked or chosen is None):
            if "seal" not in job and not _matches_recorded_choice(job, row):
                return False
            out = {"action": "done" if row.get("done") else row["action"], "chosen": chosen, "note": row.get("note"),
                   "chosen_path": paths[chosen] if picked else None, "show_action": row.get("show_action")}
            _publish_late(state, job, out, bool(row.get("after_build")))
            return True
    return False


def _drop_later(state, fork_id):
    """The ask leaves the queue. Its owner note stays while an answer is kept for the agent, and goes with a card that got none."""
    kept = os.path.exists(state.path(_later_rel(fork_id, "result.json")))
    for ext in ("json", "run") if kept else ("json", "run", "owner"):
        try:
            os.remove(state.path(_later_rel(fork_id, ext)))
        except FileNotFoundError:
            pass


def run_later(state, fork_id, runner=None, spawner=None, timeout=None):
    """The background step for one deferred ask: wait its turn (behind every ask an agent waits on), show it, and save the pick.
    One step per ask (a lock). With a runner a test passes in, one show only: "waiting" when that show was not answered."""
    fd = _later_lock(state, fork_id_ok(fork_id))
    if fd is None:
        return "running"
    real = runner is None
    runner = runner or default_runner
    try:
        while True:
            job = _later_job(state, fork_id)
            if not job:
                return "gone"
            with state.lock():
                if _answered(state, job):            # an earlier worker was stopped after the click was saved: never asked twice
                    return "picked"
            if _build_finished(state, job):          # lane 19: the build ended; the card never pops up again, the agent gets its answer
                _close_unanswered(state, job, "the build finished before the person answered")
                return "build-finished"
            if time.time() - job.get("created", 0) > LATER_MAX_AGE:
                with state.lock():
                    _drop_shown(state, fork_id)
                    _drop_later(state, fork_id)
                _waiting_changed(state)
                return "expired"
            win = _run_window(runner, dict(job["window_moment"], later_job=state.path(_later_rel(fork_id))),
                              timeout or LATER_WINDOW_TIMEOUT, "later", job.get("not_before") or 0)
            if isinstance(win, dict) and win.get("cancelled"):
                continue                             # finish collected it while it waited: the loop finds it gone
            answered = isinstance(win, dict) and not (win.get("away") or win.get("timed_out") or win.get("later"))
            ended = _build_finished(state, job)
            if ended and not answered:               # the build ended while it was open and he did not answer it: it never comes back
                _close_unanswered(state, job, "the build finished before the person answered")
                return "build-finished"
            # review round 1: a card that was on screen and got a real click keeps that click, even when the build ended (and `finish`
            # collected it as unanswered) while it was open. It is learned, and the agent's answer becomes the pick, marked after_build.
            if job.get("why") == "away" and not (isinstance(win, dict) and win.get("later")) and (
                    not isinstance(win, dict) or win.get("away") or win.get("timed_out")):
                _hold(state, fork_id)                # lane 20b review: opened from the list and left untouched: held again, no rest
                return "held"
            if not isinstance(win, dict) or win.get("away") or win.get("timed_out") or win.get("later"):
                # lane 19: an unanswered deferred card rests before it comes back (it reopened itself over and over for 21 minutes).
                # "Decide later" again is the same: rest, then wait again. Lane 19b: only LATER_MAX_REOPENS times, build or no build.
                if not _rest(state, fork_id, job):
                    return "gave-up"
                if real:
                    continue
                return "rested" if isinstance(win, dict) and win.get("later") else "waiting"
            row, base = job["row"], job["base"]
            row["late"] = True                       # picked after the agent went on with its guess
            if ended:
                row["after_build"] = True
            row["guessed"] = job["guess"]
            row.setdefault("ms", {})["away_s"] = int(round(time.time() - job["created"]))
            out = _take_click(win, job["order"], lambda: job["pred"], job["moment"], row, base, job["paths"], job["n"], job["project"],
                              fork_id, state, spawner, job["show"], _saved_folder(job.get("where")))
            _publish_late(state, job, out, ended)
            _waiting_changed(state)
            return "picked"
    finally:
        os.close(fd)


def _publish_late(state, job, out, ended):
    """The late answer becomes what the asking agent reads (later/<id>.result.json), is kept on its build, and the ask leaves the
    queue. Safe to run again for the same answer (_answered): a worker stopped part way records nothing twice."""
    fork_id, g = job["fork_id"], job["guess"]
    ok = isinstance(g, int) and not isinstance(g, bool) and 0 <= g < len(job["paths"])
    res = {"fork_id": fork_id, "project": job["project"], "question": job["question"], "guess": g,
           "guess_path": job["paths"][g] if ok else None, "action": out["action"], "chosen": out["chosen"],
           "chosen_path": out["chosen_path"], "change": out["chosen"] != g, "at": time.time()}
    if out.get("note"):
        res["note"] = out["note"]
    card = (job.get("show") or {}).get("card")
    if card is not None:                     # a card: name it, and the pick and the guess as the agent reads them
        named = cards_mod.answer({"chosen": out["chosen"], "chosen_path": out["chosen_path"]}, card)
        res.update({k: named[k] for k in ("card", "pick", "person", "handoff") if k in named})
        res["guess_pick"] = cards_mod.answer({"chosen": g, "chosen_path": job["paths"][g]}, card)["pick"] if ok else None
    if (job.get("show") or {}).get("show_meta"):     # lane 19v: a show card answers late as it answers live
        _late_show(res, out)
    elif out["action"] == "note":              # lane 20b: "Something else" with no option chosen: the note is the instruction
        res["change"] = True
        res["why"] = "the person chose none of the options and wrote what they want instead: apply the note"
    elif out["action"] == "done":              # "This is it" on a refine round: no change wanted, the build is finished
        res["change"] = False
        res["why"] = "the person said This is it: the build is finished, keep the page as it is"
    elif not ok:                               # nobody guessed for the person (an approval): the answer itself is the instruction
        res["change"] = True
        res["why"] = ("the person wanted none of these: redo this part" if out["chosen"] is None else
                      "nobody guessed for the person, and they answered %s: act on that answer"
                      % (res.get("pick") or "option %d" % out["chosen"]))
    else:
        res["why"] = ("the person kept your guess: nothing to change" if not res["change"] else
                      "the person wanted none of these: redo this part" if out["chosen"] is None else
                      "the person picked option %d, not your guess %d: apply it" % (out["chosen"], g))
    if ended:
        res["after_build"] = True
        res["why"] = "answered after the build finished: " + res["why"]
    _late_loop(state, job, out, res)
    if not _late_round(state, job, out):     # a newer refine round already ran: this late answer no longer applies
        res.update(action="superseded", change=False,
                   why="a later refine round already ran after this one: this late answer is ignored, nothing to change")
    with state.lock():
        state.write_json(_later_rel(fork_id, "result.json"), res)       # replaces an "unanswered" that finish wrote meanwhile
        try:
            os.remove(state.path(_later_rel(fork_id)))
        except FileNotFoundError:
            pass


def _late_show(res, out):
    """A show card answered after Later or away: the same answer a live one gives (picked | none | more | further, never ask's "asked"),
    and a why line that says what the person did. There was no guess, so every answer is something to do."""
    c = out["chosen"]
    act = out.get("show_action") or ("none" if c is None else "picked")
    res.update(action=act, change=True, why=(
        "the person wanted none of these: make new options and show them" if c is None else
        "the person wants more like option %d: make new options like it and show them" % c if act == "more" else
        "the person wants option %d pushed further: make new options that go further and show them" % c if act == "further" else
        "the person picked option %d: apply it" % c))


def _rest(state, fork_id, job):
    """A deferred card was shown again and not answered. -> True: it rests and comes back. False: it has come back LATER_MAX_REOPENS
    times, so it is closed as not answered and never shown again (a card with no build has no `finish` to stop it otherwise).
    The job file is only ever written back while it still exists: `finish` may have collected it while its window was open."""
    job["reopens"] = int(job.get("reopens") or 0) + 1
    if job["reopens"] >= LATER_MAX_REOPENS:      # lane 19g: _close_unanswered checks the job is still there under the lock
        _close_unanswered(state, job, "the person did not answer it, and it came back %d times" % LATER_MAX_REOPENS)
        return False
    job["not_before"] = time.time() + window_mod.later_rest()
    with state.lock():
        if os.path.exists(state.path(_later_rel(fork_id))):
            state.write_json(_later_rel(fork_id), job)
    return True


def _drop_unanswered_loop(state, build, fork_id, project):
    with state.lock():
        rec = builds_mod.load(state, build, project)
        loops = rec.get("loops") or []
        keep = [l for l in loops if not (isinstance(l, dict) and l.get("fork_id") == fork_id and l.get("unanswered"))]
        if len(keep) != len(loops):
            rec["loops"] = keep
            builds_mod.save(state, build, rec, project)


def _build_finished(state, job):
    """Has this card's build finished since the card was asked? A card saved before it kept the count was asked before any finish."""
    build = (job.get("row") or {}).get("build")
    seen = job.get("finishes")
    seen = seen if isinstance(seen, int) and not isinstance(seen, bool) and seen > 0 else 0
    return bool(build) and builds_mod.finishes(builds_mod.load(state, build, job.get("project"))) > seen


def _close_unanswered(state, job, why):
    """A deferred card that will never be shown again (its build finished, or it came back too often): the agent that asked still gets an
    answer (its guess stood, nothing to change), a loop-back is kept on the build as unanswered, and the card leaves the later queue.
    Lane 19g: all of it under the state lock, and only while the job file is still there, so the reopen cap and `finish` closing the same
    card at the same moment close it once, with one unanswered entry. -> the answer written, or None when it was already closed."""
    fid = job["fork_id"]
    with state.lock():
        if not os.path.exists(state.path(_later_rel(fid))) or _answered(state, job):
            return None                              # closed a moment ago, or the person did answer: that answer stands
        g = job.get("guess")
        paths = job.get("paths") or []
        ok = isinstance(g, int) and not isinstance(g, bool) and 0 <= g < len(paths)
        res = {"fork_id": fid, "project": job.get("project"), "question": job.get("question"), "guess": g,
               "guess_path": paths[g] if ok else None, "action": "unanswered", "chosen": None, "chosen_path": None, "change": False,
               "at": time.time(), "why": why + ": your guess stood, nothing to change. Tell the person it was not answered."}
        show = job.get("show") or {}
        if show.get("show_meta"):                    # lane 19v: a show card had no guess; nothing was chosen
            res["why"] = why + ": nobody picked, so there is no choice to apply. Tell the person it was not answered."
        card = show.get("card")
        if (card or {}).get("kind") in cards_mod.OWN_ANSWER_KINDS:
            res["card"] = card["kind"]
            res["why"] = why + ": nobody answered, so nothing is approved. Do not do this step; tell the person it was not answered."
        if card is not None and ok:
            res["card"] = card.get("kind")
            res["guess_pick"] = cards_mod.answer({"chosen": g, "chosen_path": paths[g]}, card)["pick"]
        build = (job.get("row") or {}).get("build")
        if (card or {}).get("kind") == "loopback" and build and not any(
                isinstance(l, dict) and l.get("fork_id") == fid
                for l in (builds_mod.load(state, build, job.get("project")).get("loops") or [])):
            builds_mod.record_loop(state, build, {"item": show.get("loop_item") or job.get("question") or "", "pick": None,
                                                  "closed": False, "unanswered": True, "fork_id": fid, "at": time.time()},
                                   job.get("project"))
        _drop_shown(state, fid)
        state.write_json(_later_rel(fid, "result.json"), res)
        try:
            os.remove(state.path(_later_rel(fid)))
        except FileNotFoundError:
            pass
    _waiting_changed(state)                          # lane 20b review: a finished build, the reopen cap: the pill count follows
    return res


def close_build_later(state, project, build, ended=False):
    """`finish`: every card of this build still waiting for the person is collected now (lane 19), so nothing pops up after the build and
    each agent's `later --fork-id` gets an answer. -> the closed ones, for the finish answer.
    ended=True (what `finish` passes, after the record says finished) leaves a card another terminal asked after that finish."""
    key = builds_mod.safe(build)
    out = []
    for fid in _later_ids(state):
        job = _later_job(state, fid)
        if not job or not memory_mod.same_project(job["project"], project) or job["row"].get("build") not in (key, build):
            continue
        if ended and not _build_finished(state, job):
            continue
        fd = _later_lock(state, fid)
        res = _close_unanswered(state, job, "the build finished before the person answered")
        if fd is not None:
            os.close(fd)
        if res is not None:                          # None: the reopen cap closed it a moment ago
            out.append({k: res.get(k) for k in ("fork_id", "question", "card", "guess_pick", "action")})
    return out


def _late_round(state, job, out):
    """A refine round answered after "away": record it now as that build's round (refine() kept only its number, in "pending").
    -> False when a later round has run since (superseded: nothing recorded)."""
    build, show = (job.get("row") or {}).get("build"), job.get("show") or {}
    if not build or not show.get("refine"):
        return True
    labels, chosen = show.get("labels") or [], out.get("chosen")
    entry = _noted({"round": show["refine"], "action": out["action"], "chosen": chosen, "fork_id": job["fork_id"], "at": time.time(),
                    "late": True, "picked_label": labels[chosen] if isinstance(chosen, int) and chosen < len(labels) else None},
                   out.get("note"))
    return builds_mod.settle_pending(state, build, job["fork_id"], entry, job.get("project"))


def take_later(state, fork_ids):
    """The picks that arrived for these fork ids, and only these: a pick goes back to the agent that asked, never to another agent of the
    same project. Reading one again gives it again (marked again = true); the first read is stamped delivered_at."""
    session = os.environ.get(WAKE_SESSION_ENV)
    out = []
    with state.lock():
        for fid in fork_ids:
            rel = _later_rel(fork_id_ok(fid), "result.json")
            if session is not None and (not FORK_ID.fullmatch(session) or _owner(state.root, fid) != session):
                continue
            res = state.read_json(rel, None)
            job = None if res else _later_job(state, fid)
            # answered, but its worker was stopped before it published: published now. A damaged card was closed: that is its answer
            if not res and (not job or _answered(state, job)):
                res = state.read_json(rel, None)
            if not res or (session is not None and (not isinstance(res, dict) or res.get("fork_id") != fid)):
                continue
            if res.get("delivered_at"):
                res = dict(res, again=True)
            else:
                res["delivered_at"] = time.time()
                state.write_json(rel, res)
            out.append(res)
    return out


def later_status(state, fork_ids=None, project=None):
    """`ghost-fork later --fork-id ID ...`: the picks for YOUR away answers (by their fork_id), and which of them still wait for the
    person. Without --fork-id nothing is handed out: it only counts what is waiting and arrived (per project when --project is given),
    with each question, so an agent that lost its fork id can find it."""
    if fork_ids:
        picks = take_later(state, fork_ids)
        got = {p["fork_id"] for p in picks}
        waiting = [f for f in fork_ids if f not in got and _later_job(state, f)]
        unknown = [f for f in fork_ids if f not in got and f not in waiting]
        out = {"action": "later", "picks": picks, "waiting": waiting,
               "why": "%d pick(s) arrived (apply those with change = true), %d still waiting for the person" % (len(picks), len(waiting))}
        if unknown:
            out["unknown"] = unknown
        return out
    d = state.path(LATER)
    waiting, arrived = [], []
    # an answered card whose ask was left behind is not waiting; a damaged one is closed by this read and listed as arrived
    still = {fid + ".json": job for fid in _later_ids(state) for job in [_later_job(state, fid)] if job}
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if not name.endswith(".result.json") and name not in still:
                continue
            r = still.get(name) or state.read_json("%s/%s" % (LATER, name), None) or {}
            if project is not None and not memory_mod.same_project(r.get("project"), project):
                continue
            item = {"fork_id": r.get("fork_id"), "project": r.get("project"), "question": r.get("question")}
            (arrived if name.endswith(".result.json") else waiting).append(item)
    return {"action": "later", "picks": [], "waiting": waiting, "arrived": arrived,
            "why": "pass --fork-id <the fork_id of your away answer> to read your pick; picks are never handed to another agent"}


def _resume_later(state, later_spawner):
    """A deferred ask whose background step died (or never started) gets one started. Never waits."""
    for fid in _later_ids(state):
        job = _later_job(state, fid)
        if not job or job.get("held"):               # closed just now, or (lane 20b review) held: it waits for him, never for a step
            continue
        fd = _later_lock(state, fid)
        if fd is None:
            continue                                 # its step is alive
        os.close(fd)
        try:
            later_spawner(state, fid)
        except Exception:
            pass


def spawn_later(state, fork_id):
    """Start the background step for a deferred ask: its own session, no pipes shared, so the agent's command returns now."""
    subprocess.Popen([sys.executable, "-m", "ghost.fork", "later-run", "--state", state.root, "--fork-id", fork_id],
                     cwd=REPO, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def _usual_answer(row, order, chosen):
    """usual_picked: did the person pick their usual again? Said only when the usual was really on screen."""
    u = row.get("usual")
    return {"usual_picked": chosen == u} if u is not None and u in order else {}


def _append_fork(state, row, base, warn):
    try:
        state.append_jsonl(FORKS, row)
    except Exception as e:
        # the click IS saved and its order row stays; only the fork log line is missing. Say so, and still hand back the user's pick.
        base["why"] = "%s | WARNING: %s, but the fork log line could not be saved (%s), so stats will miss this fork" % (base["why"], warn, e)


# ---------------------------------------------------------------- after the build: "Satisfied with this?" and the refine rounds

USUAL_LABEL = "Your usual"
DONE_SHIP = "Looks good, ship it"           # the closing card's done button (lane 18, the owner's words)
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "0.0.0.0")


def _local_only(url):
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() not in ("http", "https") or host not in LOCAL_HOSTS:
        raise ForkError("only a page running on this machine (localhost) can be shown, not %s" % (host or url))


def read_page(where):
    """The current page: a file path, or the app running on this machine (http://localhost:PORT/...). Never any other address:
    Ghost Intel does not go on the network. Returns (html, base url or None)."""
    if re.match(r"^https?://", where or "", re.I):
        from urllib import request as rq
        _local_only(where)

        class StayLocal(rq.HTTPRedirectHandler):
            """A redirect is followed only when it stays on this machine: urlopen would otherwise go wherever the app points."""
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                _local_only(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)
        opener = rq.build_opener(StayLocal, rq.ProxyHandler({}))     # no proxy either: a proxy is another machine
        try:
            with opener.open(where, timeout=10) as r:
                final = r.geturl()
                _local_only(final)
                return r.read().decode("utf-8", "replace"), final
        except ForkError:
            raise
        except OSError as e:
            raise ForkError("could not open %s: %s (is the app running?)" % (where, e))
    path = true_path(os.path.expanduser(where or ""))
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        raise ForkError("cannot read the current page %s: %s" % (where, e.strerror or e))
    if not text.strip():
        raise ForkError("the current page %s is empty" % where)
    return text, None


def _build_key(build):
    try:
        return builds_mod.safe(build)
    except ValueError as e:
        raise ForkError(str(e))


def _sections(specs):
    """--section "Name=CSS selector" (up to 3) -> [(name, selector)]."""
    out = []
    for sp in specs or []:
        name, sep, sel = str(sp).partition("=")
        if not sep or not name.strip() or not sel.strip():
            raise ForkError('a --section looks like "Taxes=#taxes" (a name, =, a CSS selector): got %r' % sp)
        out.append((name.strip(), sel.strip()))
    if len(out) > 3:
        raise ForkError("at most 3 --section: the picker shows the whole page plus 3 sections")
    return out


def _missing_in_html(html, selectors):
    # Without a browser only simple selectors on a static page can be ruled out.
    from html.parser import HTMLParser
    if not all(re.fullmatch(r"[.#]?[\w-]+", sel) for sel in selectors):
        return False
    wanted = {s if s.startswith(("#", ".")) else s.lower() for s in selectors}

    class Parts(HTMLParser):
        found = False

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "script" or tag in wanted or "#" + (attrs.get("id") or "") in wanted or any(
                    "." + name in wanted for name in (attrs.get("class") or "").split()):
                self.found = True

    parts = Parts()
    parts.feed(html)
    parts.close()
    return not parts.found


def _check_current(current, html, page, selectors, pictures=None):
    frames = []
    if len(selectors) >= 2:
        frames = pictures[1:] if pictures else [focus_mod.section(page, sel) for sel in selectors]
    found, shots = [], []
    try:
        cardcheck_mod.check(frames, pictures=pictures, out=shots, sections=found)
    except cardcheck_mod.Skip:
        shots = []
    if not frames or "ok" in found:
        return shots
    if len(found) != len(selectors) or None in found:
        if not _missing_in_html(html, selectors):
            return shots
    raise ForkError("The page at %s does not look like this build. None of the named parts were found. "
                    "Check the address and port. The server may be running another app. Fix the address and ask again." % current)


def satisfied(project, current, state, build, runner=None, timeout=None, base=None, sections=None):
    """The final review after a build: the finished page, and up to 3 of its main sections as their own cards, each framed on that
    section. "Looks good, ship it" ends the build. A click on a section (with a note: Tab) says "change this part": action "refine" with
    `section`. A click on the whole page, or "Keep refining", is action "refine" for the page as a whole; refine rounds follow.
    Nothing is learned from it (the cards are parts of one page, not options); it is kept on the build record."""
    _build_key(build)                                # before the window opens: a click is never taken and then lost
    runner = runner or default_runner
    timeout = max(1.0, float(timeout)) if timeout else _show_timeout()
    secs = _sections(sections)
    html, url = read_page(current)
    base = base or url
    if base:
        _local_only(base)
    page = focus_mod.base_tag(html, base) if base else html
    cards = [focus_mod.whole(page, "The whole page" if secs else None)] + [focus_mod.section(page, sel, "Change: %s" % name) for name, sel in secs]
    selectors = [sel for _, sel in secs]
    shots = _check_current(current, html, page, selectors if url else [], cards)
    _remember_page(state, project, current, html, base, build)     # lane 22b: the before of the next loop-back of this page
    question = "Satisfied with this? Or pick the part to change" if secs else "Satisfied with this?"
    fork_id = new_fork_id()
    labels = {"done_label": DONE_SHIP, "none_label": "Keep refining"}
    wm = _window_moment(fork_id, project, question, cards, labels)
    wm["later"] = True
    card = cards_mod.build("satisfied", question, project, choices=["The whole page"] + ["Change: %s" % nm for nm, _ in secs])
    target = _open_target(current)                   # lane 20b: every card's Open shows the real page in the browser
    # lane 22b (test D, item 8): O with the mouse anywhere on the card (the header, a gap, the buttons) opens the page, not only on an option
    card["details"] = {"open": {"after": target, "before": None}}
    wm["card"] = cards_mod.window_card(card, list(range(len(cards))), away=window_mod.away_limit(), pages=cards, shots=shots or None,
                                       meter=cards_mod.meter(_events(state)), extra=dict(labels, opens=[target] * len(cards)))
    win = _run_window(runner, wm, timeout)
    if not isinstance(win, dict):
        raise ForkError("the window gave no answer")
    entry = {"at": time.time(), "check_id": fork_id, "page": current, "project": project, "selectors": selectors}
    if win.get("away") or win.get("timed_out") or win.get("later"):
        # lane 19b: kept on the build (not as an answer), so "saved" is true of it and the build shows the review was put off
        entry["why"] = "later" if win.get("later") else "timed_out" if win.get("timed_out") else "away"
        out = {"action": "away", "check_id": fork_id, "build": build,
               "why": "the person is away from the picker: carry on, and run satisfied again when the person is back"}
        if not _kept(state, "The build could not note that the review was put off", builds_mod.record_put_off, state, build, entry):
            out["saved"] = False
        return out
    note = learn_mod.clean_note(win.get("note"))
    pos = win.get("chosen")
    action = "done" if win.get("done") else "refine"
    section = secs[pos - 1][0] if action == "refine" and isinstance(pos, int) and not isinstance(pos, bool) and 1 <= pos <= len(secs) else None
    selector = secs[pos - 1][1] if section else None
    entry["action"] = action
    if section:
        entry["section"] = section
    saved = (_kept(state, "The review answer was not saved, so the build does not show it and the finish line will not count it",
                   builds_mod.record_check, state, build, _noted(entry, note))
             and _kept(state, "The review answer is on the build, but part of its log was not saved, so counts and learning can miss it",
                       _record_satisfied, state, project, build, fork_id, question, win, action, section, note, len(cards), selector))
    if action == "done":
        why = "the person said Looks good, ship it: the build is done and approved to ship"
    elif section:
        why = ("the person wants the %s section changed%s: apply it, then show it with refine or loopback --section %s (loopback "
               "frames it by itself on this build) so the card shows that section, not the whole page"
               % (section, " as the note says" if note else "", shlex.quote(selector)))
    else:
        why = "the person wants to keep refining: start refine rounds"
    out = {"action": action, "check_id": fork_id, "build": build, "why": why}
    if section:
        out["section"] = section
        out["section_selector"] = selector
    if not saved:
        out["saved"] = False
    return _noted(out, note)


SATISFIED_CHOICES = ("Keep refining", DONE_SHIP)       # the closing card as a pick on its own dial: refine (hold) left, ship it right


def _satisfied_signals(win):
    """The closing card's mouse signals, in two parts. -> (the pick's own: timing and the mouse path; per card the window showed).
    The window's cards are the page and its sections, NOT the two answers ("Keep refining" / "Looks good, ship it"), so the per-card
    numbers (dwell, visits, hover order) are kept apart: read as per-answer signals they would invent a near miss between the two."""
    sig = dict(win.get("signals")) if isinstance(win.get("signals"), dict) else {}
    shown = {k: sig.pop(k) for k in ("dwell_ms", "visits", "first_hover", "hover_order") if k in sig}
    if isinstance(win.get("hover_order"), list):
        shown["hover_order"] = win["hover_order"]
    if sig.get("mouse_px") is None:                  # as _remap does: the window sends the path, not the distance
        px = _path_px(sig.get("path"))
        if px is not None:
            sig["mouse_px"] = px
    return sig, shown


def _record_satisfied(state, project, build, fork_id, question, win, action, section, note, shown=1, selector=None):
    """Lane 19: the closing card's answer is a pick like any other: a fork row (counted per build, on the meter and in the score) and the
    quick learn on its own dial (verdict_satisfied: does this person ship or keep refining at the end of a build). The CLICK is never a
    taste lesson: the cards are parts of one page, not options, so shipping or refining moves only that dial. The NOTE is a lesson (lane
    21a, 21d): the record row below keeps it, and learn.learn_notes reads it into the written memory on the next background learn.
    Lane 19b: and a record row (record.jsonl) with its signals, so every reader of the record sees it. shown = cards in the window."""
    card = {"kind": "satisfied", "choices": list(SATISFIED_CHOICES),
            "htmls": [cards_mod.choice_html("satisfied", l) for l in SATISFIED_CHOICES], "values": cards_mod.positions(2)}
    chosen = 1 if action == "done" else 0
    q = cards_mod.brain_question("satisfied", question)
    row = _noted({"event": "fork", "fork_id": fork_id, "project": project, "question": q, "paths": list(SATISFIED_CHOICES),
                  "options": card["htmls"], "prediction": None, "sure": None, "ts": time.time(), "ms": {}, "action": "asked",
                  "chosen": chosen, "ms_to_pick": win.get("ms_to_pick"), "shown_order": [0, 1], "card": "satisfied",
                  "build": builds_mod.safe(build), "kinds": ["card", "card"], "path": "card", "satisfied": action}, note)
    _note_data(row, win)                             # lane 22b: how long the note took is on the fork row too, as on every other card
    if section:
        row["section"] = section
        if selector:
            row["section_selector"] = selector       # lane 21c: the loop-back after it frames this section by itself
    sig, per_card = _satisfied_signals(win)
    learned = []
    try:
        cards_mod.prime(state, card)
        moment = {"pick_id": fork_id, "project": project, "options": card["htmls"], "question": q}
        click = {"chosen": chosen, "ms_to_pick": win.get("ms_to_pick"), "signals": sig, "source": "click", "action": "ask",
                 "shown_order": [0, 1]}
        learned = learn_mod.quick(moment, None, click, project, state, shown=[0, 1]) or []
        row["learned"] = bool(learned)
    except Exception as e:                           # the answer itself is never lost to a learn that failed: it is in the row and the build
        row["learned"] = False
        row["learn_error"] = "%s: %s" % (type(e).__name__, e)
    rec = {"pick_id": fork_id, "project": project, "chosen": chosen, "action": "ask", "source": "click", "n": 2, "card": "satisfied",
           "satisfied": action, "build": row["build"], "ms_to_pick": win.get("ms_to_pick"), "signals": sig,
           "shown_signals": dict(per_card, cards=shown), "shown_order": [0, 1], "shown_at": win.get("shown_at"),
           "dials_learned": list(learned), "ts": row["ts"]}
    if section:
        rec["section"] = section
    with state.lock():                               # after the quick learn (which counts a pick once, by its record row), with the fork row
        state.append_jsonl("record.jsonl", _note_data(_noted(rec, note), win))
        state.append_jsonl(FORKS, row)
    return row


def refine(project, current, paths, labels, state, build, runner=None, timeout=None, spawner=None, base=None, question=None, section=None,
           blank_ok=False):
    """One refine round: up to 4 variants of the CURRENT page, each one concrete change (an add-on, a removal, a wording or a layout
    change), shown as the real page with that change marked, plus "This is it" and "None of these" and the note. The pick is learned
    like any fork. The agent applies it to the project, and the next round starts from the new current page."""
    _build_key(build)                                # before the window opens: a click is never taken and then lost
    rec = builds_mod.load(state, build, project)
    if len(rec.get("rounds") or []) >= builds_mod.ROUND_CAP:
        return {"action": "done", "capped": True, "round": builds_mod.next_round(rec) - 1, "build": build,
                "why": "the %d-round cap is reached: finish the build and tell the person" % builds_mod.ROUND_CAP}
    n = builds_mod.next_round(rec)                   # never reused: an away round still waiting keeps its number
    labels = [l.strip() for l in (labels or [])]
    if len(labels) != len(paths) or not all(labels):
        raise ForkError("give one short --labels entry per variant, saying the change (e.g. \"Add: a due-date banner\")")
    ref, url = read_page(current)
    if url:
        reviews = (rec.get("checks") or []) + (rec.get("put_off") or [])
        last = max((r for r in reviews if isinstance(r, dict) and memory_mod.same_project(r.get("project"), project)),
                   key=lambda r: r.get("at", 0), default={})
        selectors = last.get("selectors") or []
        if len(selectors) >= 2:
            _local_only(base or url)
            page = focus_mod.base_tag(ref, base or url)
            _check_current(current, ref, page, selectors)
    _remember_page(state, project, current, ref, base or url, build)    # lane 22b: the before of the loop-back after this round
    q = (question or "").strip() or "Round %d: pick a change to make, or This is it" % n
    show = {"refine": n, "ref": ref, "labels": labels, "done_label": "This is it", "history": builds_mod.history(rec), "base": base or url,
            "open_page": _open_target(current),     # lane 22b: O anywhere on the card opens the current page
            "lead_note": opening_note(rec), "blank_ok": blank_ok}     # lane 32: what he just asked to change leads the guess
    if (section or "").strip():                      # lane 21c: every variant framed on that section, at the card's full width
        show["section"] = section.strip()
    out = ask(project, q, paths, state, runner=runner, timeout=timeout, spawner=spawner, build=build, show=show)
    if out["action"] == "away":                      # not answered yet: no cap slot and nothing in EARLIER, but the number is taken;
        builds_mod.record_pending(state, build, {"round": n, "fork_id": out.get("fork_id"), "at": time.time()}, project)   # the late pick settles it
        out.update(round=n, rounds_left=builds_mod.ROUND_CAP - len(rec.get("rounds") or []), label=None, build=build)
        return out
    chosen = out.get("chosen")
    entry = _noted({"round": n, "action": out["action"], "chosen": chosen, "fork_id": out.get("fork_id"), "at": time.time(),
                    "picked_label": labels[chosen] if isinstance(chosen, int) else None}, out.get("note"))
    builds_mod.record_round(state, build, entry, project)
    out.update(round=n, rounds_left=builds_mod.ROUND_CAP - len(rec.get("rounds") or []) - 1, label=entry["picked_label"], build=build)
    if out["action"] == "done":
        out["why"] = "the person said This is it: the build is finished. " + out.get("why", "")
    return out


def _lead(moment, show):
    """Lane 32: the moment as the guesser reads it: with the refine round's note when there is one (else exactly as before)."""
    return dict(moment, lead_note=show["lead_note"]) if (show or {}).get("lead_note") else moment


def opening_note(rec):
    """Lane 32: the note that opened this refine round: the newest review ("Keep refining") or round of the build, when it carries the
    person's note; None when the newest says nothing. His words about THIS build: they lead its guess and are never a memory line here."""
    said = [e for e in (rec.get("checks") or []) + (rec.get("rounds") or []) if isinstance(e, dict) and isinstance(e.get("at"), (int, float))]
    return learn_mod.clean_note(max(said, key=lambda e: e["at"]).get("note")) if said else None


def _live_after(where, section=None):
    """Lane 22c: the after page as the loop-back card plays it live (framed as its picture is: the whole page, or `section`), when that
    page MOVES (ghost/see.py, cached: the picture's drawing already read it). None for a still page or a picture file (a picture is shown
    as it is), and when the page cannot be read again (the card still shows its picture)."""
    if not where or (not re.match(r"^https?://", where, re.I) and os.path.splitext(where)[1].lower() not in (".html", ".htm")):
        return None
    try:
        html, url = read_page(where)
    except ForkError:
        return None
    page = focus_mod.base_tag(html, url) if url else html
    card = focus_mod.section(page, section) if section else focus_mod.whole(page)
    m = see_mod.motion(card)
    return card if m and m["moves"] else None


# ---------------------------------------------------------------- the loop back (lane 18)

def _as_picture(where, tmp, name, section=None):
    """--after / --before: a picture file is used as it is; a page (a file or the app on localhost) is drawn after its scripts ran.
    section (lane 21c): a CSS selector: the picture is that section at full width; the whole page when it is not on the page."""
    if not where:
        return None
    if not re.match(r"^https?://", where, re.I) and os.path.splitext(where)[1].lower() not in (".html", ".htm"):
        return where
    html, url = read_page(where)
    page = focus_mod.base_tag(html, url) if url else html
    shots = []
    if section:
        found = []
        try:
            sec = focus_mod.section(page, section)
            cardcheck_mod.check([sec], pictures=[sec], out=shots, sections=found)
        except cardcheck_mod.Skip:
            shots = []
        if not found or found[0] != "ok":
            shots = []                               # not on this page: the whole page instead, never the top passed off as the section
    try:                                             # lane 20b: the whole page (lane 21c: at the card's width; the card scrolls it)
        if not shots:
            cardcheck_mod.check([], pictures=[focus_mod.whole(page)], out=shots)
    except cardcheck_mod.Skip:
        shots = []
    if not shots or not shots[0]:
        raise ForkError("could not draw %s as a picture (no headless shell): pass a screenshot of it instead" % where)
    head, data = shots[0].split(",", 1)
    path = os.path.join(tmp, name + (".jpg" if "jpeg" in head else ".png"))
    with open(path, "wb") as f:
        f.write(base64.b64decode(data))
    return path


def _same_file(a, b):
    try:
        with open(a, "rb") as fa, open(b, "rb") as fb:
            return fa.read() == fb.read()
    except (OSError, TypeError):
        return False


LOOKS_GOOD = "Looks good"


def _late_loop(state, job, out, res):
    """A loop-back answered after "away" or Decide later (round 2 #6): kept on the build like an answer at the time, marked late."""
    show = job.get("show") or {}
    card = show.get("card") or {}
    if card.get("kind") != "loopback":
        return
    res["closed"] = res.get("pick") == LOOKS_GOOD
    build = (job.get("row") or {}).get("build")
    rec = builds_mod.load(state, build, job.get("project")) if build else {}
    kept = next((l for l in rec.get("loops") or [] if isinstance(l, dict) and l.get("fork_id") == job["fork_id"]
                 and not l.get("unanswered")), None)
    if kept:                                         # a worker stopped after this step already kept it: once is enough
        res["round"] = builds_mod.loop_rounds(rec, kept.get("item"))
    elif build:
        _drop_unanswered_loop(state, build, job["fork_id"], job.get("project"))     # the person did answer after all: one entry for this card, the real one
        rec = builds_mod.record_loop(state, build, _noted({"item": show.get("loop_item") or job.get("question") or "", "pick": res.get("pick"),
                                                            "closed": res["closed"], "fork_id": job["fork_id"], "at": time.time(),
                                                            "late": True}, out.get("note")), job.get("project"))
        res["round"] = builds_mod.loop_rounds(rec, show.get("loop_item") or job.get("question") or "")


PICKED_BEFORE_MAX_S = 300      # lane 22b: a picked option is a loop-back's before only this soon after the pick


def _loop_item(r, loops):
    """The item a loop-back fork row was about: from the build's loop record, else its own question (the item when none was given)."""
    q = str(r.get("question") or "")
    return str(loops.get(r.get("fork_id")) or (q[len("card:loopback "):] if q.startswith("card:loopback ") else q)).strip()


def _picked_before(state, project, build=None, item=None, now=None):
    """The file of the option the person picked on the latest pick with a note ("this one, but ...") in this project (and this build when
    one is given): what the loop-back shows as the before. None when there is no such pick or its file is gone. Only picks between
    pages count: a noted answer on a card of words (the closing "Satisfied with this?" card included) is passed over.
    Lane 22b (test D: Relay's quotes change showed a hero option picked 6 minutes earlier as its before): the pick counts only when it
    is recent (PICKED_BEFORE_MAX_S), and, with an item, only when no loop-back of ANOTHER item came after it (it was for that one)."""
    key = builds_mod.safe(build) if build else None
    now = time.time() if now is None else now
    loops = {}
    if build and item is not None:
        loops = {l.get("fork_id"): l.get("item") for l in builds_mod.load(state, build, project).get("loops") or [] if isinstance(l, dict)}
    for r in reversed(_events(state)):
        if r.get("event") != "fork" or not memory_mod.same_project(r.get("project"), project):
            continue
        if key is not None and r.get("build") not in (key, build):
            continue
        if item is not None and r.get("card") == "loopback":
            if _loop_item(r, loops) != item.strip():
                return None                          # a loop-back of another item came after: any pick before it was for that item
            continue                                 # an earlier round of this same item
        if not r.get("note") or r.get("card") in cards_mod.WORD_KINDS:
            continue
        if r.get("card") == "satisfied" or "card" in (r.get("kinds") or []):
            continue                                 # lane 19b: its answers are words ("Keep refining"), not page files: never the before
        if not (isinstance(r.get("ts"), (int, float)) and now - r["ts"] <= PICKED_BEFORE_MAX_S):
            return None                              # lane 22b: an old pick is not what he is looking at now
        c, paths = r.get("chosen"), r.get("paths") or []
        if isinstance(c, int) and not isinstance(c, bool) and 0 <= c < len(paths) and os.path.isfile(str(paths[c])):
            return paths[c]
        return None
    return None


# ---------------------------------------------------------------- lane 22b: the last page shown, per project (the loop-back's before)
# Test D (2026-12-14): 15 of 21 loop-backs had no --before and the card showed the result alone, or an old option of another item.
# Every card that shows a page (the Satisfied card, a refine round, a loop-back's after) keeps the page as it was shown, one per page
# (file or URL) and project. A loop-back with no --before draws that same page, framed as its after is, as the before: the page as it
# was before this change. The same page source again means nothing changed; a slider whose sides look the same is never shown.
PAGE_SHOTS = "page-shots"            # <state>/page-shots/<sha>.html: a page as a card showed it
PAGE_SHOTS_INDEX = "page-shots.json"  # {"<project>\n<page>": {"where", "project", "build", "at", "sha", "base"}}
PAGE_SHOTS_KEEP = 40                 # pages kept per state folder (the one shown longest ago leaves first)
SAME_AS_BEFORE = "looks the same as before"
NO_BEFORE = "no before picture"


def _is_page(where):
    return bool(where) and isinstance(where, str) and (bool(re.match(r"^https?://", where, re.I)) or
                                                       os.path.splitext(where)[1].lower() in (".html", ".htm"))


def _page_id(project, where):
    """(store key, the page as kept). A file: its absolute path. An address (reviewer, round 1): one spelling per page, so
    http://127.0.0.1:8731, http://localhost:8731/ and HTTP://LOCALHOST:8731/#top are the same page: the scheme and host in lower case, any
    local host name as localhost, no default port, no fragment, no trailing slash (the bare host is "/"). A file and the address that
    serves it are still two pages (a known gap: the file's server is not known here)."""
    w = str(where or "").strip()
    if not re.match(r"^https?://", w, re.I):
        w = true_path(os.path.expanduser(w))
        return "%s\n%s" % (project, w), w
    from urllib.parse import urlsplit, urlunsplit
    try:
        p = urlsplit(w)
        scheme, host, port = p.scheme.lower(), (p.hostname or "").lower(), p.port
    except ValueError:
        return "%s\n%s" % (project, w.split("#", 1)[0]), w.split("#", 1)[0]     # not a clean address: kept as written
    host = "localhost" if host in LOCAL_HOSTS else ("[%s]" % host if ":" in host else host)
    if port and (scheme, port) not in (("http", 80), ("https", 443)):
        host += ":%d" % port
    w = urlunsplit((scheme, host, p.path.rstrip("/") or "/", p.query, ""))
    return "%s\n%s" % (project, w), w


def _page_sha(html):
    return hashlib.sha256((html or "").encode("utf-8", "replace")).hexdigest()[:24]


def _keep_shot(state, name, data):
    """One file under page-shots/, written whole (a temp file, then a rename). Call with the state lock held."""
    rel = os.path.join(PAGE_SHOTS, name)
    if not os.path.exists(state.path(rel)):
        state.dirs(state.path(PAGE_SHOTS))
        tmp = state.path(rel + ".%d.tmp" % os.getpid())
        with state.open_private(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, state.path(rel))


def _remember_page(state, project, where, html, base=None, build=None, picture=None):
    """Keep the page as this card shows it: the before of the next loop-back of the same page, and the page a picture-only loop-back
    opens. picture = (the picture file the card showed, the section it frames or None): kept too, as the exact before of the next
    loop-back in that frame. Never raises: a page that cannot be kept only means the next loop-back may show no before."""
    try:
        key, w = _page_id(project, where)
        sha = _page_sha(html)
        entry = {"where": w, "project": project, "build": builds_mod.safe(build) if build else None, "at": time.time(),
                 "sha": sha, "base": base}
        shot = None
        if picture and os.path.splitext(picture[0])[1].lower() in PICTURE_EXT:
            with open(picture[0], "rb") as f:
                shot = f.read()
            entry["pic"] = hashlib.sha256(shot).hexdigest()[:24] + os.path.splitext(picture[0])[1].lower()
            entry["pic_section"] = picture[1] or None
        with state.lock():
            _keep_shot(state, sha + ".html", html.encode("utf-8"))
            if shot is not None:
                _keep_shot(state, entry["pic"], shot)
            index = state.read_json(PAGE_SHOTS_INDEX, {})
            index.pop(key, None)
            index[key] = entry
            for k in list(index)[:max(0, len(index) - PAGE_SHOTS_KEEP)]:
                del index[k]                         # newest last: the file's order is the age order
            state.write_json(PAGE_SHOTS_INDEX, index)
            kept = [e for e in index.values() if isinstance(e, dict)]
            used = {"%s.html" % e.get("sha") for e in kept} | {e.get("pic") for e in kept}
            for name in os.listdir(state.path(PAGE_SHOTS)):
                if os.path.splitext(name)[1].lower() in (".html",) + tuple(PICTURE_EXT) and name not in used:
                    os.remove(state.path(PAGE_SHOTS, name))
    except (OSError, ValueError):
        pass


def _page_index(state):
    """page-shots.json for reading. An unreadable one reads as no page known (the card then says "no before picture"); it is left as
    it is on disk, and _remember_page never writes over it (its own read fails first), so nothing is lost by reading past it."""
    try:
        got = state.read_json(PAGE_SHOTS_INDEX, {})
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _shown_page(state, project, where):
    """The page as the last card of this project showed it: (entry, its html) or (None, None)."""
    key, _ = _page_id(project, where)
    e = _page_index(state).get(key)
    if not isinstance(e, dict) or not e.get("sha"):
        return None, None
    try:
        with open(state.path(PAGE_SHOTS, e["sha"] + ".html"), encoding="utf-8") as f:
            return e, f.read()
    except OSError:
        return None, None


def _shown_picture(state, project, where, section, tmp):
    """The picture the last card of this project showed for this page in this frame (the whole page, or one section), copied into
    tmp so the card can read it while another command writes; None when none was kept."""
    key, _ = _page_id(project, where)
    e = _page_index(state).get(key)
    name = e.get("pic") if isinstance(e, dict) else None
    if not isinstance(name, str) or os.path.basename(name) != name or (e.get("pic_section") or None) != (section or None):
        return None
    out = os.path.join(tmp, "shown-before" + os.path.splitext(name)[1])
    try:
        shutil.copyfile(state.path(PAGE_SHOTS, name), out)
    except OSError:
        return None
    return out


def _working_page(state, project, build=None):
    """The page the builder is working on, as far as Ghost Intel knows: the last page any card of this project (and build, when one is
    given and has one) showed. None when no card has shown a page."""
    pages = [e for e in _page_index(state).values() if isinstance(e, dict) and memory_mod.same_project(e.get("project"), project)]
    key = builds_mod.safe(build) if build else None
    mine = [e for e in pages if key and e.get("build") == key] or pages
    return mine[-1]["where"] if mine else None


PNG_READ_MAX = 2_000_000     # pixels: a bigger PNG is not unpacked in Python (too slow); its packed data is still compared
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}     # color type -> bytes a pixel


def _png_parts(path):
    """What decides a PNG's pixels: (width, height, color type, palette, transparency, the unpacked scanlines). Raises ValueError
    for a file this reader does not cover (not a PNG, not 8 bits a channel, interlaced, cut short)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    at, head, parts, packed = 8, None, {b"PLTE": b"", b"tRNS": b""}, []
    while at + 8 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, at)
        body = data[at + 8: at + 8 + size]
        at += 12 + size
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            packed.append(body)
        elif kind in parts:
            parts[kind] = body
        elif kind == b"IEND":
            break
    if not head or head[2] != 8 or head[3] not in PNG_CHANNELS or head[6] != 0:
        raise ValueError("a PNG this reader does not cover")
    w, h, kind = head[0], head[1], head[3]
    raw = zlib.decompress(b"".join(packed))
    if len(raw) != h * (w * PNG_CHANNELS[kind] + 1):
        raise ValueError("a PNG cut short")
    return w, h, kind, parts[b"PLTE"], parts[b"tRNS"], raw


def _png_rows(parts):
    """(width, height, 3, rows) as cardcheck reads pictures: each row R, G, B per pixel, see-through parts laid on white."""
    w, h, kind, palette, clear, raw = parts
    n = PNG_CHANNELS[kind]
    stride, rows, prev = w * n, [], bytearray(w * n)
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride if f else 0):
            left = line[i - n] if i >= n else 0
            up = prev[i]
            if f == 1:
                add = left
            elif f == 2:
                add = up
            elif f == 3:
                add = (left + up) >> 1
            else:
                corner = prev[i - n] if i >= n else 0
                p = left + up - corner
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - corner)
                add = left if pa <= pb and pa <= pc else (up if pb <= pc else corner)
            line[i] = (line[i] + add) & 255
        prev = line
        out = bytearray()
        for x in range(w):
            px = line[x * n:(x + 1) * n]
            if kind == 3:
                rgb, a = palette[px[0] * 3:px[0] * 3 + 3], (clear[px[0]] if px[0] < len(clear) else 255)
            elif kind in (0, 4):
                rgb, a = bytes((px[0],) * 3), (px[1] if kind == 4 else 255)
            else:
                rgb, a = px[:3], (px[3] if kind == 6 else 255)
            if len(rgb) != 3:
                raise ValueError("a PNG color outside its palette")
            out += rgb if a == 255 else bytes((c * a + 255 * (255 - a)) // 255 for c in rgb)
        rows.append(bytes(out))
    return w, h, 3, rows


def _near(a, b):
    """Two pictures as cardcheck reads them: too few changed pixels to see, and no page-wide shift of color."""
    if a[:2] != b[:2]:
        return False
    n = cardcheck_mod.changed_pixels(a, b, stop=cardcheck_mod.NEAR_PIXELS, shift=1)
    return n < cardcheck_mod.NEAR_PIXELS and not cardcheck_mod.wide_change(a, b, 1)


def _same_png(a, b):
    """Two PNG files read here, with no image tool: do they look the same? False when either cannot be read (not known to match)."""
    try:
        pa, pb = _png_parts(a), _png_parts(b)
        if pa == pb:
            return True                              # the same pixels, packed or labelled another way
        if pa[:2] != pb[:2] or pa[0] * pa[1] > PNG_READ_MAX:
            return False
        return _near(_png_rows(pa), _png_rows(pb))
    except (OSError, ValueError, IndexError, struct.error, zlib.error):
        return False


def _looks_same(a, b):
    """Two pictures a slider would show with nothing to see: the same bytes, or (both read by sips at card width) fewer changed pixels
    than the card check counts as a change and no page-wide shift of color. When sips cannot read them, PNG files are read here
    (_same_png); pictures nothing can read are compared by bytes only."""
    if _same_file(a, b):
        return True
    work = tempfile.mkdtemp(prefix="ghost-same-")
    try:
        bmps = []
        for i, p in enumerate((a, b)):
            out = os.path.join(work, "%d.bmp" % i)
            r = subprocess.run(["sips", "--resampleWidth", "640", "-s", "format", "bmp", str(p), "--out", out], capture_output=True, timeout=30)
            if r.returncode != 0 or not os.path.exists(out):
                return _same_png(a, b)
            bmps.append(cardcheck_mod._bmp(out))
        return _near(bmps[0], bmps[1])
    except (OSError, ValueError, struct.error, subprocess.SubprocessError, cardcheck_mod.Skip):
        return _same_png(a, b)                       # sips is missing or gave nothing readable
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _last_section(state, project, build, item):
    """Lane 21c: the CSS selector of the section the person picked on the latest "Satisfied?" card of THIS build, while the work is still
    on it; else None (the whole page). It ends (reviewer round 1) when: no build is given; that pick was the whole page; any newer pick
    on the build (a refine round, a show, another card) came after it; or the loop-backs since it are about another item, or closed
    theirs with "Looks good". The first item looped back after the pick is the one it belongs to."""
    if not build:
        return None
    key = builds_mod.safe(build)
    rows = [r for r in _events(state) if r.get("event") == "fork" and memory_mod.same_project(r.get("project"), project) and r.get("build") in (key, build)]
    last = max((i for i, r in enumerate(rows) if r.get("card") == "satisfied"), default=None)
    if last is None or not rows[last].get("section_selector"):
        return None
    later = rows[last + 1:]
    if any(r.get("card") != "loopback" for r in later):
        return None                                  # the work moved on: a newer pick on this build
    loops = {l.get("fork_id"): l for l in builds_mod.load(state, build, project).get("loops") or [] if isinstance(l, dict)}
    answered = [loops[r.get("fork_id")] for r in later if r.get("fork_id") in loops]
    if answered and (answered[0].get("item") != item or any(l.get("closed") for l in answered if l.get("item") == item)):
        return None                                  # another item, or this one is closed
    return rows[last]["section_selector"]


def loopback(project, question, state, after, before=None, item=None, build=None, steps=None, runner=None, timeout=None, spawner=None,
             section=None, whole=False):
    """After a note, a refine pick or any change the person asked for: show them the result (and the before, when there is one) with
    "Looks good" / "Not yet" and the note line. Looks good closes the item; Not yet (with its note) goes round again. Learned like any
    card (verdict_loopback); with --build each answer is kept per item, so the rounds an item took are counted."""
    if not after:
        raise ForkError("--after is required: the result to show (a screenshot, the page file, or the app on localhost)")
    item = (item or question or "").strip()
    if build:
        _build_key(build)
    # lane 21c: working on one section = the before and after show that section; --whole (or no section picked) = the whole page
    section = None if whole else ((section or "").strip() or _last_section(state, project, build, item))
    fallback = before_note = None
    same = False
    now_html = now_base = None
    if _is_page(after):                              # lane 22b: the page as it is now, to compare with the one the last card showed
        try:
            now_html, now_base = read_page(after)
        except ForkError:
            now_html = None                          # _as_picture below says why it cannot be drawn
    with tempfile.TemporaryDirectory(prefix="ghost-loop-") as tmp:
        pic = lambda where, name: _as_picture(where, tmp, name, section) if section else _as_picture(where, tmp, name)
        before_pic = pic(before, "before") if before else None
        before_src = before if before_pic else None
        before_open = before_src
        if before_pic is None and now_html is not None:
            # no --before = the picture the last card showed for this page: what he saw, whatever changed since (page, style, script)
            before_pic = _shown_picture(state, project, after, section, tmp)
        if before_pic is None and now_html is not None:
            # lane 22b: no picture kept = the same page as the last card showed it, before this change (framed as the after is)
            shown, old_html = _shown_page(state, project, after)
            if shown and shown["sha"] == _page_sha(now_html):
                # the page source did not change since it was shown: the same picture (an app's scripts and styles may have changed
                # without its page: then nothing is known about how it looked)
                before_note = NO_BEFORE if re.match(r"^https?://", after, re.I) else SAME_AS_BEFORE
            elif shown:
                old = os.path.join(tmp, "shown-before.html")
                with open(old, "w", encoding="utf-8") as f:
                    f.write(focus_mod.base_tag(old_html, shown["base"]) if shown.get("base") else old_html)
                try:
                    before_pic, before_src = pic(old, "before"), old
                except ForkError:
                    before_pic = None                # it cannot be drawn here: the card shows only the result, no slider
        if before_pic is None and before_note is None:
            # lane 19: no --before = the option the person picked (the pick that carried the note); lane 22b: only for this item, recent
            picked = _picked_before(state, project, build, item)
            if picked:
                try:
                    before_pic = pic(picked, "before")
                    before_src = before_open = picked
                except ForkError:
                    before_pic = None                # it cannot be drawn here: the card shows only the result, no slider
        after_pic = pic(after, "after")
        if section and before_src and _same_file(before_pic, after_pic):
            # reviewer round 1: the section looks the same before and after, so the change is elsewhere: when the whole pages
            # differ, show the whole pages; never a frame that hides the change he is asked to judge
            wb, wa = _as_picture(before_src, tmp, "before-whole"), _as_picture(after, tmp, "after-whole")
            if not _same_file(wb, wa):
                before_pic, after_pic, section = wb, wa, None
                fallback = "the section looked the same before and after: the whole page is shown, where the change is"
        if before_pic and _looks_same(before_pic, after_pic):
            before_pic, same = None, True            # lane 22b: never a slider whose two sides match (its page still opens)
            before_note = SAME_AS_BEFORE
        try:
            card = cards_mod.build("loopback", question or "", project, after=after_pic,
                                   before=before_pic, steps=steps)
        except cards_mod.CardError as e:
            raise ForkError(str(e))
        if now_html is not None:                     # this after is the next loop-back's before
            _remember_page(state, project, after, now_html, now_base, build, picture=(after_pic, section))
    det = card.setdefault("details", card.get("details") or {})
    # lane 20b: the real pages open in the browser (O), and a before that looks like the after is said, never refused
    # lane 22b (test D: 7 of 21 loop-backs sent a screenshot as --after, so O opened nothing): a picture opens the page the builder is
    # working on, the last page a card of this project showed
    det["open"] = {"after": _open_target(after) or (None if _is_page(after) else _open_target(_working_page(state, project, build))),
                   "before": _open_target(before_open)}
    if not det.get("before"):
        det["before_note"] = before_note or NO_BEFORE                       # lane 22b: the card says why there is no slider
    if same:
        card["warn"] = ["the before and the after look the same"]
    live = _live_after(after, section)               # lane 22c: an after page that moves plays live on the card (window/card.html)
    if live:
        card.setdefault("details", {})["after_live"] = live
    out = ask(project, question, [], state, runner=runner, timeout=timeout, spawner=spawner, build=build, card=card,
              show={"loop_item": item})
    if section:
        out["section"] = section
    if fallback:
        out["section_fallback"] = fallback
    if out.get("action") == "note":                  # lane 20b: "Something else": not closed, the note says what to do
        out["closed"] = False
        out["next"] = "loop_again"
        if build:
            rec = builds_mod.record_loop(state, build, _noted({"item": item, "pick": None, "closed": False,
                                                                "fork_id": out.get("fork_id"), "at": time.time()}, out.get("note")),
                                         project)
            out["round"] = builds_mod.loop_rounds(rec, item)
        out["why"] = "the person wrote what they want instead: apply the note, then loop back again with the new result | " + out.get("why", "")
    if out.get("action") in ("asked", "act"):
        closed = out.get("pick") == LOOKS_GOOD
        # lane 22b (test D: twice he pressed "Not yet" to say "good, and also do X"): "Looks good, and also..." (or Looks good with a
        # note) closes this item and the note is the next ask. Learned as the Looks good it is: an approval, never a rejection.
        also = closed and bool(out.get("note"))
        out["closed"], out["also"] = closed, also
        still_open = []
        if build:
            rec = builds_mod.record_loop(state, build, _noted(dict({"item": item, "pick": out.get("pick"), "closed": closed,
                                                                     "fork_id": out.get("fork_id"), "at": time.time()},
                                                                    **({"also": True} if also else {})), out.get("note")), project)
            out["round"] = builds_mod.loop_rounds(rec, item)
            still_open = _open_items(rec)
        out["next"], said = _loop_next(closed, also, still_open)
        out["why"] = said + " | " + out.get("why", "")
    return out


# lane 22b: the builder's standing rule after a loop-back, in the answer it reads (test D: 13 of 14 Satisfied cards came about 2 s
# after a "Looks good", and twice his "Not yet" meant "good, and also do X")
LOOP_RULE = ("After \"Looks good\" on the last open item the next card is the closing one (ghost-fork satisfied). After \"Looks good, "
             "and also...\" apply the note and loop back with the result: no Satisfied card in between.")


def _open_items(rec):
    """The items on this build whose latest loop-back answer did not close them."""
    last = {}
    for l in rec.get("loops") or []:
        if isinstance(l, dict) and l.get("item") is not None:
            last[l["item"]] = l
    return [i for i, l in last.items() if not l.get("closed")]


def _loop_next(closed, also, still_open):
    """-> (what the builder does next: apply_note | satisfied | next_item | loop_again, the plain words it reads)."""
    if also:
        return "apply_note", ("the person says it looks good AND asks for more: this item is closed. Apply the note as the next change, "
                              "then loop back with the new result. Show no Satisfied card in between. " + LOOP_RULE)
    if closed and still_open:
        return "next_item", ("the person says it looks good: this item is closed. Still open: %s. Go on with those; the closing card "
                             "(ghost-fork satisfied) comes after the last one. " % "; ".join(still_open[:3]) + LOOP_RULE)
    if closed:
        return "satisfied", ("the person says it looks good: this item is closed. If it was the last open item, show the closing card "
                             "next: ghost-fork satisfied. " + LOOP_RULE)
    return "loop_again", "not yet: apply the note, then loop back again with the new result. " + LOOP_RULE


# ---------------------------------------------------------------- collect (clicks only, no model)

def collect_order(n, set_name, fork_name, question=""):
    """The on-screen order for a collect fork: seeded from the set and fork names, so a rerun shows the same order and the option file
    order never decides the screen position. (No names given: the question text stands in for the fork name.)"""
    order = list(range(n))
    random.Random("collect|%s|%s" % (set_name or "", fork_name or (question or "").strip())).shuffle(order)
    return order


def _append_durable(state, rel, obj):
    """Append one jsonl row (one write, under the lock: ghost/state.py) and force it to disk before returning."""
    state.append_jsonl(rel, obj)
    fd = os.open(state.path(rel), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def collected(state, set_name, fork_name):
    """Is this set + fork already recorded in this state (a fork row from collect AND its record row)?"""
    rows = [r for r in state.read_jsonl(FORKS) if r.get("event") == "fork" and r.get("source") == "collect"
            and r.get("set") == set_name and r.get("fork") == fork_name]
    if not rows:
        return False
    have = {r.get("pick_id") for r in state.read_jsonl("record.jsonl") if r.get("source") == "collect"}
    return any(r.get("fork_id") in have for r in rows)


def collect(project, question, paths, state, runner=None, timeout=None, set_name=None, fork_name=None):
    """Show EVERY option (2 to 4), record the user's click and the user's mouse signals, nothing else. No model call, no prediction, no gate, no learn,
    no background process. Writes one fork row (forks.jsonl) and one record row (record.jsonl) with source "collect". "None of these"
    is saved the same way with chosen = None and action "none". The window times out or gives no answer at all = nothing is recorded
    and the answer is {"action": "skipped"}."""
    if not (question or "").strip():
        raise ForkError("--question is required: say what this fork decides")
    if not (project or "").strip():
        raise ForkError("--project is required")
    if not 2 <= len(paths) <= 4:
        raise ForkError("collect needs 2 to 4 option files, got %d" % len(paths))
    runner = runner or default_runner
    timeout = max(1.0, float(timeout)) if timeout else _show_timeout()
    paths = [true_path(os.path.expanduser(p)) for p in paths]
    htmls = _read_options(paths)
    n = len(htmls)
    fork_id = new_fork_id()
    order = collect_order(n, set_name, fork_name, question)
    cards = _display(htmls, paths)
    with tempfile.TemporaryDirectory(prefix="ghost-collect-") as tmp:
        mpath = os.path.join(tmp, "moment.json")
        with open(mpath, "w") as f:
            json.dump(_window_moment(fork_id, project, question, [cards[i] for i in order]), f)
        t = time.monotonic()
        win = runner(mpath, timeout)
        window_ms = _ms(t)
    base = {"fork_id": fork_id, "set": set_name, "fork": fork_name}
    if not isinstance(win, dict):
        raise ForkError("the window gave no answer")
    pos = win.get("chosen")
    note = learn_mod.clean_note(win.get("note"))
    if win.get("timed_out") or win.get("away") or (pos is None and not win.get("none")):
        return dict(base, action="skipped", chosen=None, chosen_path=None, ms_to_pick=None)
    if pos is None:                                  # "None of these" (the button or Esc: the window cannot tell them apart) is an ANSWER: saved, chosen = None
        sig = _remap(win, order, n)
        ms_pick = win.get("ms_to_pick")
        now = time.time()
        rec = {"pick_id": fork_id, "project": project, "chosen": None, "action": "none", "source": "collect", "n": n,
               "ms_to_pick": ms_pick, "signals": sig, "hover_order": sig.get("hover_order"), "shown_order": order,
               "shown_at": win.get("shown_at"), "set": set_name, "fork": fork_name, "ts": now}
        row = {"event": "fork", "fork_id": fork_id, "project": project, "question": question.strip(), "paths": list(paths), "options": htmls,
               "ts": now, "ms": {"window": window_ms}, "path": "collect", "action": "none", "source": "collect", "chosen": None,
               "ms_to_pick": ms_pick, "shown_order": order, "set": set_name, "fork": fork_name}
        with state.lock():
            _append_durable(state, "record.jsonl", _note_data(_noted(rec, note), win))
            _append_durable(state, FORKS, _note_data(_noted(row, note), win))
        return dict(base, action="none", chosen=None, chosen_path=None, ms_to_pick=ms_pick)
    if not (isinstance(pos, int) and not isinstance(pos, bool) and 0 <= pos < n):
        raise ForkError("the window answered with a card that was not shown: %r" % (pos,))
    chosen = order[pos]                              # the card the user clicked -> the option as the file list gave it
    sig = _remap(win, order, n)                      # signals renumbered to the original option order
    ms_pick = win.get("ms_to_pick")
    now = time.time()
    rec = {"pick_id": fork_id, "project": project, "chosen": chosen, "action": "collect", "source": "collect", "n": n,
           "ms_to_pick": ms_pick, "signals": sig, "hover_order": sig.get("hover_order"), "shown_order": order,
           "shown_at": win.get("shown_at"), "set": set_name, "fork": fork_name, "ts": now}
    row = {"event": "fork", "fork_id": fork_id, "project": project, "question": question.strip(), "paths": list(paths), "options": htmls,
           "ts": now, "ms": {"window": window_ms}, "path": "collect", "action": "collect", "source": "collect", "chosen": chosen,
           "ms_to_pick": ms_pick, "shown_order": order, "set": set_name, "fork": fork_name}
    with state.lock():                               # the record first: a crash between the two leaves a record nothing reads, never a fork row without a click
        _append_durable(state, "record.jsonl", _note_data(_noted(rec, note), win))
        _append_durable(state, FORKS, _note_data(_noted(row, note), win))
    return dict(base, action="collect", chosen=chosen, chosen_path=paths[chosen], ms_to_pick=ms_pick)


# ---------------------------------------------------------------- show: the person asked to see options (lane 19p)
# `ghost-fork show` is the picker opened on purpose ("give me 10 variations"). It is a fork like ask (the same window, signals, fork
# row and learn), with what a request needs: 2 to 12 options of any content, no plan, and guides, not gates. Options that look alike
# are a warning on the card and in "warnings"; only real harm is refused, in one line, before any window opens.

SHOW_MIN, SHOW_MAX = 2, 12
SHOW_MAX_BYTES = 5 * 1024 * 1024           # one option file; a bigger one is refused (the window would choke, the answer could be lost)
SHOW_MAX_TOTAL = 40 * 1024 * 1024          # lane 19v: all options together, as the card carries them (12 GIFs of 5 MB made a 420 MB window file)
SHOW_LINES = 40                             # a text or code card shows this many lines; the panel scrolls inside its card
SHOW_PICTURES = dict(PICTURE_EXT, **{".gif": "gif", ".svg": "svg+xml"})
SHOW_ALIKE = 0.97                           # two options this close (same text, near the same words) get a warning
SHOW_ACTIONS = ("more", "further")


def show_kind(path):
    """page | picture | code | text, for a show option (ask's option_kind, plus .gif and .svg as pictures)."""
    ext = os.path.splitext(path)[1].lower()
    return "picture" if ext in SHOW_PICTURES else option_kind(path)


def _show_picture(p, data):
    """(mime, bytes) of a real picture, else a ForkError."""
    mime = SHOW_PICTURES[os.path.splitext(p)[1].lower()]
    ok = (data[:6] in (b"GIF87a", b"GIF89a") if mime == "gif" else
          re.search(rb"<svg[\s>]", data[:4096], re.I) is not None if mime == "svg+xml" else _is_picture(data, mime))
    if not ok:
        raise ForkError("option file %s is not a real %s picture. Nothing was shown" % (p, mime.split("+")[0].upper()))
    if mime in PICTURE_EXT.values():
        data, smaller = _smaller(p, data)
        mime = smaller or mime
    return mime, data


_INVISIBLE = re.compile(r"<(script|style|head|template|noscript)\b.*?</\1\s*>|<!--.*?-->", re.I | re.S)
_DRAWS = re.compile(r"<(img|svg|canvas|video|picture|iframe|object|embed|input|button|select|textarea)\b|background(-image)?\s*:|<script\b", re.I)


def _page_blank(html):
    """True when a page would draw nothing: no words, no picture, no drawing, no script that could draw."""
    if _DRAWS.search(html):
        return False
    return not re.sub(r"\s+|&nbsp;", "", html_mod.unescape(re.sub(r"<[^>]+>", " ", _INVISIBLE.sub(" ", html))))


def _show_text_card(text, kind, summary):
    """What the brain keeps for a text or code option: the readable card (ask's wrap) with the agent's one-line summary on top."""
    page = wrap(text, kind)
    if summary:
        page = page.replace('<div style="padding:48px">', '<div style="padding:48px"><p style="font:600 22px/1.4 -apple-system,system-ui,'
                            'sans-serif;margin:0 0 20px" data-summary>%s</p>' % html_mod.escape(summary), 1)
    return page


def _alike(keys, paths):
    """Pairs (i, j) of options that look nearly the same: the same content, or text this close."""
    import difflib
    out = []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = keys[i], keys[j]
            same = a == b or (isinstance(a, str) and isinstance(b, str) and max(len(a), len(b)) < 40000
                              and difflib.SequenceMatcher(None, a, b).quick_ratio() >= SHOW_ALIKE
                              and difflib.SequenceMatcher(None, a, b).ratio() >= SHOW_ALIKE)
            if same:
                out.append((i, j))
    return out


def _show_read(paths, labels, summaries):
    """Read and check every option. -> (htmls the brain keeps, items the window draws, look-alike pairs, byte-identical pairs). Refuses
    (ForkError, one line, nothing shown) only what would hurt: a missing or unreadable file, a count outside 2 to 12, a file over 5 MB,
    options over 40 MB together, an option that would draw blank or as garbage, text or code without the summary a person needs to
    choose without reading it."""
    n = len(paths)
    if not SHOW_MIN <= n <= SHOW_MAX:
        raise ForkError("show takes 2 to 12 option files, got %d" % n)
    for name, given in (("--labels", labels), ("--summaries", summaries)):
        if given is not None and len(given) != n:
            raise ForkError("%s has %d entries for %d options: give one per option, in the order of --options" % (name, len(given), n))
    htmls, items, keys, raw, total = [], [], [], [], 0
    for i, p in enumerate(paths):
        summary = " ".join(str((summaries or [None] * n)[i] or "").split())[:300]
        try:
            size = os.path.getsize(p)
            if not os.path.isfile(p):
                raise IsADirectoryError(21, "it is a folder")
        except FileNotFoundError:
            raise ForkError("option file %s does not exist. Nothing was shown" % p)
        except OSError as e:
            raise ForkError("cannot read option file %s: %s. Nothing was shown" % (p, e.strerror or e))
        if size > SHOW_MAX_BYTES:
            raise ForkError("option file %s is %.1f MB, over the 5 MB a card can carry. Nothing was shown: make it smaller (a picture at "
                            "1600 px is plenty)" % (p, size / 1048576.0))
        try:
            with open(p, "rb") as f:
                data = f.read()
        except OSError as e:
            raise ForkError("cannot read option file %s: %s. Nothing was shown" % (p, e.strerror or e))
        if not data.strip():
            raise ForkError("option file %s is empty, so its card would draw blank. Nothing was shown" % p)
        raw.append(hashlib.sha256(data).hexdigest())
        kind = show_kind(p)
        item = {"kind": kind}
        if summary:
            item["summary"] = summary
        if kind == "picture":
            mime, data = _show_picture(p, data)
            total += len(data)
            htmls.append(picture_card(data, mime))
            item["src"] = "data:image/%s;base64,%s" % (mime, base64.b64encode(data).decode("ascii"))
            keys.append(hashlib.sha256(data).hexdigest())
            items.append(item)
            continue
        total += len(data)
        text = data.decode("utf-8", errors="replace")
        if b"\x00" in data[:65536] or text.count("�") > max(8, len(text) // 50):
            raise ForkError("option file %s is not a page, text, code or a picture (%s, .gif, .svg), so its card would draw garbage. "
                            "Nothing was shown" % (p, PICTURE_LIST))
        if kind == "page":
            if _page_blank(text):
                raise ForkError("option file %s would draw blank: the page has no words, pictures or scripts. Nothing was shown" % p)
            htmls.append(text)
        else:
            if not summary:
                raise ForkError("option file %s is %s: add --summaries with one plain line per option saying what each means for the person, "
                                "so they can choose without reading it. Nothing was shown" % (p, "code" if kind == "code" else "text"))
            lines = text.strip("\n").splitlines()
            item["text"] = "\n".join(lines[:SHOW_LINES])
            item["cut"] = len(lines) > SHOW_LINES
            htmls.append(_show_text_card(text, kind, summary))
        keys.append(" ".join(text.split()))
        items.append(item)
    if total > SHOW_MAX_TOTAL:                    # lane 19v: the card carries every option at once; refused before any window opens
        raise ForkError("the options are %.1f MB together; the picker takes up to %d MB: use smaller files or fewer options"
                        % (total / 1048576.0, SHOW_MAX_TOTAL // 1048576))
    twins = [[i, j] for i in range(n) for j in range(i + 1, n) if raw[i] == raw[j]]
    return htmls, items, _alike(keys, paths), twins


BRAIN_MAX = 4                               # options the brain (see, predict, learn: ghost/blind.py letters) reads at once


def _brain_view(moment, click, order):
    """A show of 5 to 12 as the brain can read it: the chosen option and the ones the person looked at longest, 4 in all (None of these:
    the 4 looked at longest). -> (moment, click, shown order) renumbered to those 4. The record row keeps the whole click."""
    sig = click.get("signals") or {}
    n = len(moment["options"])
    dwell = sig.get("dwell_ms") if isinstance(sig.get("dwell_ms"), list) else []
    look = lambda i: (dwell[i] if i < len(dwell) and isinstance(dwell[i], (int, float)) else 0, -order.index(i) if i in order else 0)
    chosen = click.get("chosen")
    keep = [chosen] if isinstance(chosen, int) else []
    keep += sorted((i for i in range(n) if i not in keep), key=look, reverse=True)[:BRAIN_MAX - len(keep)]
    keep.sort()
    at = {o: k for k, o in enumerate(keep)}
    sub_sig = dict(sig)
    for k in ("dwell_ms", "visits"):
        if isinstance(sig.get(k), list):
            sub_sig[k] = [sig[k][o] if o < len(sig[k]) else 0 for o in keep]
    sub_sig["first_hover"] = at.get(sig.get("first_hover"))
    if isinstance(sig.get("hover_order"), list):
        sub_sig["hover_order"] = [at[o] for o in sig["hover_order"] if o in at]
    shown = [at[o] for o in order if o in at]
    sub = dict(click, chosen=at.get(chosen) if isinstance(chosen, int) else None, signals=sub_sig, shown_order=shown,
               hover_order=[at[o] for o in (click.get("hover_order") or []) if o in at], show_kept=keep)
    return dict(moment, options=[moment["options"][o] for o in keep]), sub, shown


def _show_action(win):
    """more | further when the person pressed "More like this" or "Push it further" (top level, or carried in the signals), else None."""
    for v in (win.get("show_action"), (win.get("signals") or {}).get("show_action") if isinstance(win.get("signals"), dict) else None):
        if v in SHOW_ACTIONS:
            return v
    return None


# ---------------------------------------------------------------- spread (lane 21c, finding 40): variations as far apart as directions
#
# Test C (2026-12-13): his "five background variations" were a faint grid, a faint glow, an off-white, a pinstripe and plus marks on the
# same near-white page: 1.0 to 7.3 apart (average change per pixel at card size, of 255), and he still typed "add a bit more glow".
# Directions on the same builds were 5 to 230 apart, and the dashboard backgrounds he picked from without a word 22 to 24. So a pair under
# ALIKE_GAP looks the same to him at card size. `spread` says so BEFORE a card is shown, names the pairs and the axes nobody used, and
# the agent pushes them apart. It is advice, never a refusal (guides, not gates): show and ask still show whatever they are given.
ALIKE_GAP = 8.0
AXIS_USED = 0.15          # options that span less than this on an axis have not used it
SPREAD_ADVICE = ("spread the variations across named axes (light to dark, quiet to loud, flat to textured, warm to cool), every one still "
                 "true to the ask, and make one clearly bolder than the rest")


def spread_report(htmls, names=None):
    """How far apart these page options look at card size. -> {"pairs": [[i, j, gap]] too close (0-based), "gaps", "places" (each option
    on the AXES, 0 to 1), "unused" axes, "bolder" (the option that stands out, or None), "far_apart", "advice"}. Raises cardcheck.Skip."""
    bmps = cardcheck_mod.drawn(list(htmls))
    places = [cardcheck_mod.place(b) for b in bmps]
    n = len(bmps)
    gaps = {(i, j): cardcheck_mod.gap(bmps[i], bmps[j]) for i in range(n) for j in range(i + 1, n)}
    pairs = [[i, j, g] for (i, j), g in sorted(gaps.items()) if g < ALIKE_GAP and not see_mod.moves_apart(htmls[i], htmls[j])]   # 22c: motion counts
    unused = [ax for ax in cardcheck_mod.AXES if max(p[ax] for p in places) - min(p[ax] for p in places) < AXIS_USED]
    away = [sum(gaps[tuple(sorted((i, j)))] for j in range(n) if j != i) / max(n - 1, 1) for i in range(n)]
    top = max(range(n), key=lambda i: away[i]) if n else None
    rest = sorted(a for i, a in enumerate(away) if i != top)
    bolder = top if n > 2 and rest and away[top] >= max(2 * ALIKE_GAP, 1.5 * rest[len(rest) // 2]) else None
    name = lambda i: "%d" % (i + 1) + (" (%s)" % names[i] if names and i < len(names) and names[i] else "")
    out = {"pairs": pairs, "gaps": {"%d-%d" % (i + 1, j + 1): g for (i, j), g in sorted(gaps.items())}, "places": places,
           "unused": unused, "bolder": bolder, "far_apart": not pairs, "min_gap": min(gaps.values()) if gaps else None}
    if pairs:
        said = ", ".join("%s and %s (%.1f)" % (name(i), name(j), g) for i, j, g in pairs)
        out["advice"] = ("Options %s look nearly the same at card size (under %d of 255 per pixel apart; directions are 5 to 230 apart). "
                         "Push them apart before you show them: %s.%s%s Then run ghost-fork spread again."
                         % (said, ALIKE_GAP, SPREAD_ADVICE, " Not used yet: %s." % ", ".join(unused) if unused else "",
                            "" if bolder is not None else " None of them is clearly bolder yet."))
    elif bolder is None and n > 2:
        out["advice"] = "Far enough apart. None is clearly bolder than the rest: make one of them the loud one."
    else:
        out["advice"] = "Far enough apart."
    return out


def spread(paths, labels=None, base=None):
    """`ghost-fork spread`: the spread report for these page files. No window, nothing learned or kept."""
    paths = [true_path(os.path.expanduser(p)) for p in paths]
    if not SHOW_MIN <= len(paths) <= SHOW_MAX:
        raise ForkError("spread takes 2 to 12 page files, got %d" % len(paths))
    htmls = []
    for p in paths:
        if option_kind(p) != "page":
            raise ForkError("spread reads pages (.html): %s is not one" % p)
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                htmls.append(f.read())
        except OSError as e:
            raise ForkError("cannot read option file %s: %s" % (p, e.strerror or e))
    if base:
        _local_only(base)
        htmls = [focus_mod.base_tag(h, base) for h in htmls]
    try:
        out = spread_report(htmls, names=labels)
    except cardcheck_mod.Skip as e:
        raise ForkError("spread cannot draw the options here (%s): no headless shell" % e)
    return dict(out, action="spread", pairs=[[i + 1, j + 1, g] for i, j, g in out["pairs"]],
                bolder=None if out["bolder"] is None else out["bolder"] + 1)


def show(project, question, paths, state, labels=None, summaries=None, build=None, runner=None, timeout=None, spawner=None,
         later_spawner=None):
    """`ghost-fork show`: the options the person asked to see, in the large card window. -> ask's answer plus
    action picked | none | later | more | further and "warnings" (look-alikes; they never stop anything)."""
    if not (question or "").strip():
        raise ForkError("--question is required: say what the person is choosing")
    if not (project or "").strip():
        raise ForkError("--project is required")
    paths = [true_path(os.path.expanduser(p)) for p in paths]
    htmls, items, alike, twins = _show_read(paths, labels, summaries)
    pages = [i for i, it in enumerate(items) if it["kind"] == "page"]
    push = None
    if len(pages) >= 2:                              # lane 21c: pages look alike when they DRAW alike, not when their code reads alike
        try:
            rep = spread_report([htmls[i] for i in pages], names=[labels[i] if labels else None for i in pages])
            alike = sorted([p for p in alike if not (p[0] in pages and p[1] in pages)] +
                           [(pages[i], pages[j]) for i, j, _ in rep["pairs"]])
            if rep["pairs"]:
                push = {"pairs": [[pages[i] + 1, pages[j] + 1, g] for i, j, g in rep["pairs"]], "unused": rep["unused"],
                        "advice": rep["advice"]}
        except cardcheck_mod.Skip:
            pass                                     # no headless shell: the code check above is all there is
    base = lambda i: os.path.basename(paths[i])
    warnings = ["options %d and %d look nearly the same (%s, %s)" % (i + 1, j + 1, base(i), base(j)) for i, j in alike]
    names = [" ".join(str(l or "").split())[:160] for l in labels] if labels else cards_mod.guess_names(htmls, paths)
    card = cards_mod.build("show", question or "", project, choices=names)
    meta = {"labels": names, "summaries": [it.get("summary", "") for it in items], "kinds": [it["kind"] for it in items],
            "alike": [list(p) for p in alike], "twins": twins}
    out = ask(project, question, paths, state, runner=runner, timeout=timeout, spawner=spawner, build=build, later_spawner=later_spawner,
              show={"given": htmls, "items": items, "show_meta": meta}, card=card)
    act = out.get("action")
    if act in ("asked", "done"):
        act = out.pop("show_action", None) or "picked"
    elif act == "away":
        act = "later"
    out.pop("show_action", None)
    out["action"] = act
    out["warnings"] = warnings
    if push:                                         # lane 21c: what to do about the look-alikes next time: named pairs, the axes
        out["push_apart"] = push
    return out


def _show_line(question, meta, chosen, note):
    """The plain line a show pick writes when nothing else was learned: (text, stance, where) from the labels, summaries and note."""
    labels, sums = meta.get("labels") or [], meta.get("summaries") or []
    say = lambda i: (labels[i] if i < len(labels) and labels[i] else "") or (sums[i] if i < len(sums) and sums[i] else "") or "option %d" % (i + 1)
    n = max(len(labels), len(sums))
    if not isinstance(chosen, int) or not 0 <= chosen < n:
        return None
    twin = {j for p in (meta.get("twins") or []) if chosen in p for j in p}      # lane 19v: the same bytes are not a choice
    rest = [i for i in range(n) if i != chosen and i not in twin]
    if not rest:
        return None
    won = say(chosen)
    if sums and chosen < len(sums) and sums[chosen] and sums[chosen] != won:
        won = "%s (%s)" % (won, sums[chosen])
    others = [say(i) for i in rest][:2]
    where = " ".join(re.sub(r"[?.!]+$", "", question or "").split())[:80] or "this choice"
    text = "For %s you picked %s over %s." % (where, won, " and ".join(others) if others else "the rest")
    if note:
        text += " Your note: \"%s\"." % note[:200]
    return text, say(chosen)[:40], where


def _after_show_learn(state, p, outcome):
    """After a show pick is learned: its record row says card "show", and a pick that taught nothing else writes one plain line on the
    project (labels, summaries, note), so every show teaches. Safe to run twice: the row is written or marked once."""
    fork_id, project, click, meta = p["fork_id"], p["project"], p.get("show_click") or p["click"], p["show_meta"]
    chosen = click.get("chosen")
    note = learn_mod.clean_note(click.get("note"))
    applied = [a for a in ((outcome or {}).get("applied") or []) if isinstance(a, str) and not a.startswith(("retired:", "archived", "empty", "refused"))]
    plain = None
    with state.lock():
        rows = state.read_jsonl("record.jsonl")
        mine = [r for r in rows if r.get("pick_id") == fork_id]
        if any(r.get("card") == "show" for r in mine):
            return
        if chosen is not None and not applied and not (outcome or {}).get("dials") and not (outcome or {}).get("skipped"):
            line = _show_line(p["moment"].get("question"), meta, chosen, note)
            if line:
                ln = memory_mod.lean(state, project)
                res = ln.add(line[0], "layout", line[1], where=line[2])
                ln.save()
                ln.flush()
                plain = res
        extra = {"card": "show", "labels": meta.get("labels"), "kinds": meta.get("kinds")}
        if click.get("show_action"):
            extra["show_action"] = click["show_action"]
        if plain:
            extra["plain_line"] = plain
        if mine:                                     # the learn wrote the row (it had a prediction): mark it, one atomic rewrite
            for r in rows:
                if r.get("pick_id") == fork_id:
                    r.update(extra)
            path = state.path("record.jsonl")
            tmp = path + ".%d.tmp" % os.getpid()
            with state.open_private(tmp) as f:
                f.write("".join(json.dumps(r) + "\n" for r in rows))
            os.replace(tmp, path)
            return
        sig = click.get("signals") or {}
        rec = dict({"pick_id": fork_id, "project": project, "predicted": None, "sure": None, "chosen": chosen,
                    "action": "none" if click.get("none") else "ask", "source": click.get("source", "click"), "n": p.get("show_n") or len(p["moment"]["options"]),
                    "ms_to_pick": click.get("ms_to_pick"), "signals": sig, "hover_order": click.get("hover_order"),
                    "shown_order": click.get("shown_order"), "shown_at": click.get("shown_at"), "ts": time.time()}, **extra)
        if note:
            rec["note"] = note
        rec.update({k: click[k] for k in learn_mod.NOTE_DATA if k in click})
        state.append_jsonl("record.jsonl", rec)


# ---------------------------------------------------------------- the learn that runs after the answer

def _pending_rel(fork_id):
    return "%s/%s.json" % (PENDING, fork_id)


def _drop_pending(state, fork_id):
    for rel in (_pending_rel(fork_id), "%s/%s.run" % (PENDING, fork_id)):
        try:
            os.remove(state.path(rel))
        except FileNotFoundError:
            pass


def _pending_ids(state):
    d = state.path(PENDING)
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []


def _run_lock(state, fork_id):
    """Take the 'a learn for this fork is running' lock without waiting. Returns the open file (keep it open) or None if another step holds it."""
    state.dirs(state.path(PENDING))
    fd = os.open(state.path(PENDING, fork_id + ".run"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def _patch_fork_row(state, fork_id, **ms):
    """Add stage timings to the fork row once they are known (the learn time arrives after the row was written). One atomic rewrite."""
    with state.lock():
        rows = state.read_jsonl(FORKS)
        hit = next((r for r in rows if r.get("event") == "fork" and r.get("fork_id") == fork_id), None)
        if hit is None:                              # the row is not there (yet): keep the time as its own row, stats puts it back together
            state.append_jsonl(FORKS, {"event": "ms", "fork_id": fork_id, "ms": ms})
            return False
        hit.setdefault("ms", {}).update(ms)
        p = state.path(FORKS)
        tmp = p + ".%d.tmp" % os.getpid()
        with state.open_private(tmp) as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))
        os.replace(tmp, p)
        return True


def run_pending(state, fork_id):
    """Finish the learn of one saved click. Safe to run twice, or at the same time as another: learn() counts a pick once, and
    only its short commit holds the state lock (the model call does not). Raises if the learn fails: the file stays for a retry."""
    p = state.read_json(_pending_rel(fork_id), None)
    if not p:
        return "gone"
    t = time.monotonic()
    out = learn_mod.learn(p["moment"], p["prediction"], p["click"], p["project"], state, shown=p["shown"],
                          folder=_saved_folder(p.get("where")))
    if p.get("show_meta"):
        _after_show_learn(state, p, out)
    ms = _ms(t)
    with state.lock():
        _drop_pending(state, fork_id)
    if not out.get("skipped"):
        _patch_fork_row(state, fork_id, learn=ms)
    return "skipped" if out.get("skipped") else "learned"


def _failed_ids(state):
    d = state.path(PENDING, "failed")
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []


def _failed_count(state):
    return len(_failed_ids(state))


def _requeue_failed(state):
    """A click set aside after LEARN_TRIES dead starts is not given up on: after LEARN_RETRY_AFTER seconds it goes back in the queue with fresh tries."""
    for fid in _failed_ids(state):
        src = state.path(PENDING, "failed", fid + ".json")
        try:
            if 0 <= time.time() - os.path.getmtime(src) < LEARN_RETRY_AFTER:     # a time ahead of now: the clock went back, so retry
                continue
            with state.lock():
                p = state.read_json("%s/failed/%s.json" % (PENDING, fid), None)
                if p:
                    p["tries"] = 0
                    state.write_json(_pending_rel(fid), p)
                os.remove(src)
        except OSError:
            continue


def _resume_pending(state, spawner):
    """Saved clicks whose learn is not running (the step died, or never started) get one started. Never waits on one that is running.
    Inline (no spawner, lane 35): every old pick shares one deadline of a few seconds before the card; one not learned stays for later."""
    _requeue_failed(state)
    with contextlib.nullcontext() if spawner is not None else llm_mod.hurry(GUESS_WAIT):
        for fid in _pending_ids(state):
            fd = _run_lock(state, fid)
            if fd is None:
                continue                             # a step is working on it right now: leave it alone
            os.close(fd)                             # let the new step take the lock
            if spawner is not None:
                try:
                    spawner(state, fid)
                except Exception:
                    pass
                continue
            if llm_mod.time_left() <= 0:
                break
            fd = _run_lock(state, fid)
            if fd is not None:
                try:
                    run_pending(state, fid)
                except Exception:
                    pass                             # the file stays for the next ask
                finally:
                    os.close(fd)


def spawn_learn(state, fork_id):
    """Start the background step and do not wait for it: its own session, no pipes shared with this command, so the caller gets its answer now."""
    subprocess.Popen([sys.executable, "-m", "ghost.fork", "learn-pending", "--state", state.root, "--fork-id", fork_id],
                     cwd=REPO, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def spawn_reflect(state, project, build):
    """Lane 21d: start the build writer (ghost/reflect.py) and do not wait for it, like spawn_learn. He never waits on it."""
    where = _pick_folder()               # lane 25: the intent writer runs after it and needs the folder this command stands in
    subprocess.Popen([sys.executable, "-m", "ghost.fork", "reflect", "--state", state.root, "--project", project] +
                     (["--build", build] if build else []) +
                     (["--dir-id", "%d:%d" % (where["dev"], where["ino"]), "--dir", where["dir"]] if where else []),
                     cwd=REPO, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, close_fds=True)


def _stop(signum, frame):
    raise SystemExit("the background learn ran past its time limit")


def learn_pending(state, fork_id):
    """The background step. Takes the run lock (or exits quietly if another step has it), counts this start, learns, exits.
    It always ends: a time limit (the alarm below, set first thing) raises SystemExit, which passes through subprocess.run inside the model
    call; subprocess.run kills its child on any exception, so no model process is left behind (tests.test_fork proves it). The next ask starts
    the learn again, up to LEARN_TRIES starts, then the click waits in pending/failed/ and is queued again after LEARN_RETRY_AFTER."""
    fd = _run_lock(state, fork_id_ok(fork_id))
    if fd is None:
        return "busy"
    armed = False
    try:
        try:
            limit = int(float(os.environ.get("GHOST_LEARN_LIMIT") or LEARN_LIMIT))
        except ValueError:
            limit = LEARN_LIMIT
        if threading_main():
            signal.signal(signal.SIGALRM, _stop)
            signal.alarm(max(1, limit))
            armed = True
        with state.lock():
            p = state.read_json(_pending_rel(fork_id), None)
            if not p:
                return "gone"
            if p.get("tries", 0) >= LEARN_TRIES:
                state.dirs(state.path(PENDING, "failed"))
                os.replace(state.path(_pending_rel(fork_id)), state.path(PENDING, "failed", fork_id + ".json"))
                try:
                    os.remove(state.path(PENDING, fork_id + ".run"))
                except FileNotFoundError:
                    pass
                return "failed"
            p["tries"] = p.get("tries", 0) + 1
            state.write_json(_pending_rel(fork_id), p)
        return run_pending(state, fork_id)
    finally:
        if armed:
            signal.alarm(0)
        os.close(fd)


def threading_main():
    import threading
    return threading.current_thread() is threading.main_thread()


# ---------------------------------------------------------------- undo and stats

def _events(state):
    return state.read_jsonl(FORKS)


def undo(fork_id, correct, state):
    fork_id_ok(fork_id)
    with state.lock():                                   # two undos of the same fork at once must write one wrong row, not two
        return _undo(fork_id, correct, state)


def _undo(fork_id, correct, state):
    rows = _events(state)
    fork = next((r for r in rows if r.get("event") == "fork" and r.get("fork_id") == fork_id), None)
    if not fork:
        raise ForkError("no fork with id %s" % fork_id)
    if fork["action"] != "act":
        raise ForkError("fork %s was asked, not acted: there is nothing to undo" % fork_id)
    base = {"fork_id": fork_id, "sure": fork["sure"]}
    if any(r.get("event") == "undo" and r.get("fork_id") == fork_id for r in rows):
        return dict(base, action="undo", already_undone=True, why="already undone: nothing changed")
    n = len(fork["options"])
    if correct is not None:
        if not 0 <= correct < n:
            raise ForkError("--correct must be 0 to %d" % (n - 1))
        if correct == fork["chosen"]:
            raise ForkError("--correct is the option the brain already picked: leave it out to just undo")
    pred, project = fork["prediction"], fork["project"]
    if correct is not None:
        # learn() is skipped when this fork already has a record row, so a retry after a failed undo-row write learns nothing twice
        moment = {"pick_id": fork_id, "project": project, "options": fork["options"]}
        click = {"chosen": correct, "ms_to_pick": None, "signals": None, "source": "override", "action": "act",
                 "shown_order": [fork["chosen"]]}
        if not any(r.get("pick_id") == fork_id for r in state.read_jsonl("record.jsonl")):
            learn_mod.learn(moment, pred, click, project, state, shown=[fork["chosen"], correct])   # the user only ever compared these two; writes its own record row (wrong)
    elif not any(r.get("pick_id") == fork_id for r in state.read_jsonl("record.jsonl")):
        state.append_jsonl("record.jsonl", {"pick_id": fork_id, "project": project, "predicted": pred["pick"], "sure": fork["sure"],
                                            "claim": pred.get("claim"), "chance": fork.get("chance"), "n": n,
                                            "chosen": None, "right": False, "action": "act", "source": "override", "overrode": True,
                                            "line": pred.get("line"), "reason": pred.get("reason"),
                                            "jid": "fork-undo#%s" % fork_id})
    _rewrite_without(state, "record.jsonl", lambda r: r.get("kept_for") == fork_id)   # the "kept = right" row is replaced by the wrong one above
    state.append_jsonl(FORKS, {"event": "undo", "fork_id": fork_id, "project": project, "correct": correct, "ts": time.time()})
    return dict(base, action="undo", already_undone=False, correct=correct, why="recorded as wrong" + (", learned the correction" if correct is not None else ""))


def stats(project, state):
    forks = [r for r in _events(state) if r.get("event") == "fork" and memory_mod.same_project(r.get("project"), project)]
    undone = {r["fork_id"] for r in _events(state) if r.get("event") == "undo"}
    last = forks[-10:]
    shown = lambda rs: sum(1 for r in rs if r["action"] in ("asked", "none"))
    late = {}
    for r in _events(state):                               # timings that arrived before their fork row existed
        if r.get("event") == "ms":
            late.setdefault(r["fork_id"], {}).update(r["ms"])
    med = {}
    for k in STAGES + ("gate", "before_window"):          # the middle value of each stage, over the forks that have it (acts have no window or learn)
        have = [dict(late.get(r["fork_id"], {}), **(r.get("ms") if isinstance(r.get("ms"), dict) else {})) for r in forks]
        vals = [m[k] for m in have if isinstance(m.get(k), (int, float))]
        med[k] = int(round(statistics.median(vals))) if vals else None
    mine = {r["fork_id"] for r in forks}
    return {"project": project, "forks": len(forks), "asked": shown(forks), "acted": sum(1 for r in forks if r["action"] == "act"),
            "undone": sum(1 for r in forks if r["fork_id"] in undone), "last10_forks": len(last),
            "asked_rate_last10": round(shown(last) / len(last), 3) if last else None, "median_ms": med,
            "learns_pending": sum(1 for f in _pending_ids(state) if f in mine),
            "learns_failed": sum(1 for f in _failed_ids(state) if f in mine),
            "dials": dials_mod.readout(memory_mod.sheet(state).dials, memory_mod.lean(state, project).dials, project),
            "used": {k: sum(1 for r in forks if (r.get("prediction") or {}).get("used") == k) for k in ("line", "dial", "guess")},
            # the last 20 forks in order: the chance it gave, and whether it asked or acted, so the drop in asking shows as it happens
            "trend": [{"chance": r.get("chance"), "did": "acted" if r["action"] == "act" else "asked", "shown": r.get("show_n"),
                       "wanted": r.get("wanted_n")} for r in forks[-20:]],
            "torn": _torn_check(state, project),
            "links": [links_mod.text(l) for l in sorted(memory_mod.sheet(state).links, key=lambda l: -links_mod.score(l))
                      if l["s"] >= links_mod.USE_MIN and links_mod._agree_rate(l) >= links_mod.TILT_AGREE][:10],
            "reads_chars": memory_mod.reads_chars(state, project)}


def stats_all(state):
    """`stats` with no --project: one short row per project (forks, asked, acted, undone, asked rate over its last 10 forks), most forks
    first, and a hint that --project NAME gives one project's full readout."""
    rows = _events(state)
    undone = {r["fork_id"] for r in rows if r.get("event") == "undo"}
    by, spelled = {}, {}                             # one row per project: its key decides, its first spelling is shown
    for r in rows:
        if r.get("event") == "fork":
            name = r.get("project")
            key = memory_mod.safe_name(name) if isinstance(name, str) and name.strip() else name
            by.setdefault(key, []).append(r)
            spelled.setdefault(key, name)
    projects = []
    for key, forks in by.items():
        name, last = spelled[key], forks[-10:]
        shown = lambda rs: sum(1 for r in rs if r["action"] in ("asked", "none"))
        projects.append({"project": name, "forks": len(forks), "asked": shown(forks), "acted": sum(1 for r in forks if r["action"] == "act"),
                         "undone": sum(1 for r in forks if r["fork_id"] in undone),
                         "asked_rate_last10": round(shown(last) / len(last), 3)})
    projects.sort(key=lambda p: (-p["forks"], str(p["project"])))
    return {"projects": projects, "forks": sum(p["forks"] for p in projects),
            "hint": "pass --project NAME for one project's full readout" if projects else "no forks recorded yet: nothing to count"}


def _torn_check(state, project):
    """Did 'it expects the user to be torn' come true? Counted over this project's recorded clicks that have the mouse signals."""
    rows = [r for r in state.read_jsonl("record.jsonl") if memory_mod.same_project(r.get("project"), project) and r.get("torn_real") is not None
            and r.get("torn_expected") is not None]
    hit = lambda a, b: sum(1 for r in rows if bool(r["torn_expected"]) == a and bool(r["torn_real"]) == b)
    return {"clicks": len(rows), "expected_and_torn": hit(True, True), "expected_not_torn": hit(True, False),
            "torn_not_expected": hit(False, True), "neither": hit(False, False)}


# ---------------------------------------------------------------- command line

def _stamp_ask():
    """Leave a mark that an ask happened, so the plug's reminder stays quiet. Best effort: it never fails the ask."""
    try:
        path = os.path.join(os.environ.get("TMPDIR") or "/tmp", ASK_STAMP)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)   # never follows a link or hangs on a pipe
        try:
            os.utime(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def main(argv=None, runner=None, spawner=None):
    """Every `ask`, whatever its outcome, stamps when it starts (a killed command still counts) and again when it ends."""
    argv = sys.argv[1:] if argv is None else list(argv)
    asking = argv[:1] in (["ask"], ["refine"], ["review"])
    if asking:
        _stamp_ask()
    try:
        return _command(argv, runner, spawner)
    finally:
        if asking:
            _stamp_ask()


def _command(argv, runner, spawner):
    """spawner None and runner None (the real command) = hand the learn to a background step. A test that passes its own runner learns inline,
    unless it also passes a spawner. GHOST_LEARN_INLINE=1 forces inline."""
    ap = argparse.ArgumentParser(prog="python -m ghost.fork")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask")
    a.add_argument("--project", required=True)
    a.add_argument("--question", default="")
    a.add_argument("--options", nargs="+", default=None)    # required, except on a word card (--card ship ...)
    a.add_argument("--build", default=None)
    a.add_argument("--usual", type=int, default=None)
    a.add_argument("--blank-ok", dest="blank_ok", action="store_true")      # lane 32: skip only the blank option check
    a.add_argument("--spot-check", dest="spot_check", action="store_true")   # lane 33: the plan's spot check fork (GHOST_BLIND only)
    a.add_argument("--section", default=None)            # lane 19: a CSS selector; each option is drawn framed on that section of its page     # the option that is the person's usual for this kind (0 = the first file)
    to = sub.add_parser("tour")                          # lane 19: one real window of each kind, answers kept in a throwaway state
    to.add_argument("--state", dest="tour_state", default=None)     # default: a new temp folder (never the person's own state)
    lb = sub.add_parser("loopback")                      # lane 18: show the result of a note or change, Looks good / Not yet
    lb.add_argument("--project", required=True)
    lb.add_argument("--question", default="")
    lb.add_argument("--after", required=True)
    lb.add_argument("--before", default=None)
    lb.add_argument("--item", default=None)
    lb.add_argument("--build", default=None)
    lb.add_argument("--steps", default=None)
    lb.add_argument("--section", default=None)           # lane 21c: a CSS selector: the before and after show that section, full width
    lb.add_argument("--whole", action="store_true")      # lane 21c: the whole page even when the last Satisfied pick was a section
    a.add_argument("--card", default=None)                # lane 14: ship | rename | approve | compare | review | assign | taste
    for flag in ("--choices", "--to", "--old", "--new", "--before", "--after", "--shot", "--steps", "--details", "--agent", "--notes", "--what"):
        a.add_argument(flag, default=None)              # --what (lane 19e): an approve card's one line on what changes
    rv = sub.add_parser("review")                        # a run as steps, approve or notes (ghost/review.py)
    rv.add_argument("--project", required=True)
    rv.add_argument("--steps", required=True)            # a folder of screenshots, or a screen recording
    rv.add_argument("--frames", type=int, default=None)  # at most this many steps
    rv.add_argument("--question", default="")
    rv.add_argument("--run-id", dest="run_id", default=None)
    rv.add_argument("--came-from", dest="came_from", default=None)   # the run id this is the fixed version of
    rv.add_argument("--agent", default=None)
    rl = sub.add_parser("review-learn", help=argparse.SUPPRESS)      # internal: the background step `review` starts. Not for agents.
    rl.add_argument("--project", required=True)
    rl.add_argument("--run-id", dest="run_id", required=True)
    pl = sub.add_parser("plan")
    pl.add_argument("--project", required=True)
    pl.add_argument("--build", required=True)
    pl.add_argument("--change", action="store_true")     # a change to an existing page (default: a new page or app)
    pl.add_argument("--sections", nargs="*", default=[])
    pl.add_argument("--kinds", nargs="*", default=[])
    pl.add_argument("--given", nargs="*", default=[])    # kinds the person's request already decided (e.g. brand-color layout:summary)
    pl.add_argument("--goal", default=None)              # lane 29: who uses this and what it must do for them, in the agent's own words
    dc = sub.add_parser("decided")                       # lane 34: a decision the person stated in chat, in the agent's own words
    dc.add_argument("--project", default=None)          # not needed with --card: the card knows its project
    dc.add_argument("--what", required=True)
    dc.add_argument("--why", default=None)
    dc.add_argument("--build", default=None)
    dc.add_argument("--replaces", default=None)          # the id of an earlier decision that is no longer true (retired)
    dc.add_argument("--changes", default=None)           # a choice this build carried over (as given to reused --fork): he changed it
    dc.add_argument("--card", default=None)              # a card's fork_id: its decision in plain words, right after the pick
    ru = sub.add_parser("reused")                        # lane 34: a fork built from an earlier page's decision instead of asked
    ru.add_argument("--build", required=True)
    ru.add_argument("--project", default=None)          # needed only when two projects have a build of this name
    ru.add_argument("--fork", dest="choice", required=True)
    ru.add_argument("--from", dest="src", required=True)
    sub.add_parser("feedback").add_argument("--state", default=None)
    sa = sub.add_parser("satisfied")
    sa.add_argument("--project", required=True)
    sa.add_argument("--build", required=True)
    sa.add_argument("--current", required=True)          # the page file, or the running app: http://localhost:PORT/
    sa.add_argument("--base", default=None)
    sa.add_argument("--section", action="append", default=[])   # "Name=CSS selector", up to 3: the main sections as their own cards
    rf = sub.add_parser("refine")
    rf.add_argument("--project", required=True)
    rf.add_argument("--build", required=True)
    rf.add_argument("--current", required=True)
    rf.add_argument("--options", nargs="+", required=True)
    rf.add_argument("--labels", nargs="+", required=True)
    rf.add_argument("--question", default="")
    rf.add_argument("--base", default=None)
    rf.add_argument("--section", default=None)           # lane 21c: a CSS selector: every variant shows that section, full width
    rf.add_argument("--blank-ok", dest="blank_ok", action="store_true")
    fi = sub.add_parser("finish")
    fi.add_argument("--project", required=True)
    fi.add_argument("--build", required=True)
    sh = sub.add_parser("show")                          # lane 19p: the person asked to see options: 2 to 12, any content, never refused for count or plan
    sh.add_argument("--project", required=True)
    sh.add_argument("--question", default="")
    sh.add_argument("--options", nargs="+", required=True)
    sh.add_argument("--labels", nargs="+", default=None)
    sh.add_argument("--summaries", nargs="+", default=None)
    sh.add_argument("--build", default=None)
    sp = sub.add_parser("spread")                        # lane 21c: are these variations far apart? No window; run it before show or ask
    sp.add_argument("--options", nargs="+", required=True)
    sp.add_argument("--labels", nargs="+", default=None)
    sp.add_argument("--base", default=None)
    c = sub.add_parser("collect")
    c.add_argument("--project", required=True)
    c.add_argument("--question", default="")
    c.add_argument("--options", nargs="+", required=True)
    c.add_argument("--set", dest="set_name", default=None)
    c.add_argument("--fork", dest="fork_name", default=None)
    u = sub.add_parser("undo")
    u.add_argument("--fork-id", required=True)
    u.add_argument("--correct", type=int, default=None)
    s = sub.add_parser("stats")
    s.add_argument("--project", default=None)          # omitted = a summary of every project
    lt = sub.add_parser("later")
    lt.add_argument("--fork-id", dest="fork_ids", action="append", default=[])   # the away answer's fork_id; repeat for several
    lt.add_argument("--project", default=None)          # without --fork-id: only list what waits / arrived
    wt = sub.add_parser("waiting")                       # lane 20b: the cards that timed out and wait for the person; --open shows them now
    wt.add_argument("--project", default=None)
    wt.add_argument("--open", action="store_true")
    wt.add_argument("--refresh", action="store_true")       # the pill asks: rewrite the true count, print it
    lr = sub.add_parser("later-run", help=argparse.SUPPRESS)          # internal: the background step an "away" ask starts. Not for agents.
    lr.add_argument("--fork-id", required=True)
    lp = sub.add_parser("learn-pending", help=argparse.SUPPRESS)       # internal: the background step `ask` starts. Not for agents.
    lp.add_argument("--fork-id", required=True)
    sd = sub.add_parser("seed")
    sd.add_argument("--project", required=True)
    sd.add_argument("--days", type=int, default=100)
    sd.add_argument("--repo", action="append", default=[])
    sd.add_argument("--dry-run", action="store_true")
    sd.add_argument("--max-calls", type=int, default=200)
    sd.add_argument("--forget", action="store_true")       # remove the history context this repo added (live picks untouched)
    sd.add_argument("--no-notes", action="store_true")     # read git history only, not the repo's own .md notes
    rx = sub.add_parser("reflect", help=argparse.SUPPRESS)     # internal (lane 21d): the build writer `satisfied` starts at ship-it
    rx.add_argument("--project", required=True)
    rx.add_argument("--build", default=None)
    rx.add_argument("--dir", default=None)               # lane 25: the project's folder, for the intent files (GHOST_INTENT_FILES)
    rx.add_argument("--dir-id", default=None)            # that folder as the asking command saw it: "device:inode" (intent.here)
    au = sub.add_parser("autoseed", help=argparse.SUPPRESS)    # internal: what the SessionStart hook starts in the background
    au.add_argument("--project", required=True)
    au.add_argument("--dir", default="")
    cp = sub.add_parser("compare")
    cp.add_argument("--from", dest="src", required=True)
    cp.add_argument("--project", default=None)
    cp.add_argument("--max-calls", type=int, default=60)
    cp.add_argument("--fix-seconds", type=float, default=90)
    for p in (a, c, u, s, lp, sd, au, pl, sa, rf, fi, lt, lr, rv, rl, lb, sh, wt, sp, rx, dc, ru):
        p.add_argument("--state", default=None)              # None = GHOST_STATE, else DEFAULT_STATE (state_folder)
    try:
        with contextlib.redirect_stderr(io.StringIO()):          # argparse's own usage text would be a second thing printed: one JSON object only
            args = ap.parse_args(argv)
    except SystemExit as e:
        if e.code in (0, None):
            raise
        print(json.dumps({"action": "error", "error": "bad command line (see docs/agent-protocol.md)"}))
        return 1
    if args.cmd == "ask" and not args.options and args.card in (None, "taste"):
        print(json.dumps({"action": "error", "error": "bad command line (see docs/agent-protocol.md)"}))   # as before: --options is required
        return 1
    if args.cmd == "tour":                               # plain lines a person reads, one per kind
        from ghost import tour as tour_mod
        root, rows = tour_mod.run(args.tour_state, runner=runner, spawner=spawner)
        print("Popup tour: answers kept in %s (a throwaway folder)" % root)
        print("\n".join(tour_mod.lines(rows)))
        return 0 if all(r["saved"] for r in rows) else 1
    if args.cmd == "autoseed":                           # the hook's background start: never an error line, never a wait
        try:
            from ghost import autoseed as autoseed_mod
            print(json.dumps({"action": "autoseed", "result": autoseed_mod.start(state_folder(args.state), args.project, args.dir)}))
        except Exception as e:
            print(json.dumps({"action": "autoseed", "result": "error", "error": _plain(e)}))
        return 0
    if args.cmd in ("seed", "compare"):                  # these two print plain text a person reads (errors are still one JSON line)
        try:
            if args.cmd == "seed" and args.forget:
                from ghost import seed as seed_mod
                text = seed_mod.forget(args.project, State(state_folder(args.state)))
            elif args.cmd == "seed":
                from ghost import seed as seed_mod
                repos = [true_path(os.path.expanduser(r)) for r in args.repo] or [os.getcwd()]
                st = State(state_folder(args.state)) if not args.dry_run else None
                text, counts = seed_mod.run(args.project, repos, args.days, st, dry_run=args.dry_run, max_calls=args.max_calls,
                                            repo_md=not args.no_notes)
                if not args.dry_run:
                    seed_mod.write_record(st, args.project, {"status": "seeded", "by": "hand", "repo": repos[0],
                                                             "repo_key": seed_mod.repo_key(repos[0]), "days": args.days,
                                                             "commits": counts["commits"], "context": counts.get("added", 0)})
            else:
                from ghost import compare as compare_mod
                text, _ = compare_mod.compare(args.src, args.project, args.max_calls, args.fix_seconds)
        except Exception as e:
            print(json.dumps({"action": "error", "error": _plain(e)}))
            return 1
        print(text)
        return 0
    try:
        state = State(state_folder(args.state))
        state.background = args.cmd in ("learn-pending", "later-run", "review-learn", "reflect")
        if args.cmd == "ask":
            inline = os.environ.get("GHOST_LEARN_INLINE") == "1" or (runner is not None and spawner is None)
            card = None
            if args.card is not None:
                if args.card not in cards_mod.ASK_KINDS:
                    raise ForkError("unknown card %r: use one of %s (satisfied and refine have their own commands)"
                                    % (args.card, ", ".join(cards_mod.ASK_KINDS)))
                if args.card in cards_mod.WORD_KINDS and args.options:     # its choices are its words: pages would be dropped unseen
                    raise ForkError("a %s card takes no --options: its choices are words (set them with --choices); pages go on "
                                    "--card taste" % args.card)
                if args.card == "review" and args.shot:     # lane 19g: one review card, the step-through one (one step for one shot)
                    print(json.dumps(_review_one_shot(args, state, runner, inline)))
                    return 0
                try:
                    card = cards_mod.build(args.card, args.question or "", args.project, choices=args.choices, to=args.to, old=args.old,
                                           new=args.new, before=args.before, after=args.after, shot=args.shot, steps=args.steps,
                                           details=args.details, agent=args.agent, notes=args.notes, what=args.what)
                except cards_mod.CardError as e:
                    raise ForkError(str(e))
            out = ask(args.project, args.question, args.options or [], state, runner=runner, spawner=None if inline else (spawner or spawn_learn),
                      build=args.build, show=dict({"usual": args.usual} if args.usual is not None else {},
                                                  **({"spot_check": True} if args.spot_check else {}),
                                                  **({"blank_ok": True} if args.blank_ok else {}),
                                                  **({"section": args.section} if args.section else {}),
                                                  **({"names": args.choices} if args.choices and card is None else {})) or None, card=card)
        elif args.cmd == "spread":
            out = spread(args.options, labels=args.labels, base=args.base)
        elif args.cmd == "show":
            inline = os.environ.get("GHOST_LEARN_INLINE") == "1" or (runner is not None and spawner is None)
            out = show(args.project, args.question, args.options, state, labels=args.labels, summaries=args.summaries, build=args.build,
                       runner=runner, spawner=None if inline else (spawner or spawn_learn))
        elif args.cmd == "loopback":
            inline = os.environ.get("GHOST_LEARN_INLINE") == "1" or (runner is not None and spawner is None)
            out = loopback(args.project, args.question, state, args.after, before=args.before, item=args.item, build=args.build,
                           steps=args.steps, runner=runner, spawner=None if inline else (spawner or spawn_learn),
                           section=args.section, whole=args.whole)
        elif args.cmd == "review":
            inline = os.environ.get("GHOST_LEARN_INLINE") == "1" or (runner is not None and spawner is None)
            out = review_run(args.project, state, args.steps, runner=runner, spawner=None if inline else spawn_review_learn,
                             question=args.question, run_id=args.run_id, came_from=args.came_from, frames=args.frames, agent=args.agent)
            print(review_mod.answer_line(out))
            return 0
        elif args.cmd == "review-learn":
            out = {"action": "review-learn", "result": review_learn(state, args.project, args.run_id)}
        elif args.cmd == "refine":
            inline = os.environ.get("GHOST_LEARN_INLINE") == "1" or (runner is not None and spawner is None)
            out = refine(args.project, args.current, args.options, args.labels, state, args.build, runner=runner,
                         spawner=None if inline else (spawner or spawn_learn), base=args.base, question=args.question, section=args.section,
                         blank_ok=args.blank_ok)
        elif args.cmd == "feedback":
            from . import feedback
            feedback.run(state)
            out = {"action": "feedback"}
        elif args.cmd == "satisfied":
            out = satisfied(args.project, args.current, state, args.build, runner=runner, base=args.base, sections=args.section)
            if out.get("action") == "done" and runner is None and spawner is None:
                try:                             # lane 21d: ship-it ends the build: the build writer runs in the background
                    spawn_reflect(state, args.project, args.build)
                except Exception:
                    pass                         # the next background learn reflects instead (reflect.maybe)
        elif args.cmd == "reflect":
            from ghost import reflect as reflect_mod
            ids = re.fullmatch(r"([0-9]{1,20}):([0-9]{1,20})", args.dir_id or "")
            folder = {"dir": args.dir, "dev": int(ids.group(1)), "ino": int(ids.group(2))} if ids and args.dir else None
            out = {"action": "reflect", "result": reflect_mod.run(state, args.project, args.build, folder=folder)}
        elif args.cmd == "plan":
            try:
                out = builds_mod.plan(state, args.project, args.build, new=not args.change, sections=args.sections, kinds=args.kinds,
                                      given=args.given, goal=args.goal, spot_check=blind())
                if blind():
                    out["blind"] = BLIND_NOTE
            except ValueError as e:
                raise ForkError(str(e))
        elif args.cmd in ("decided", "reused"):
            try:
                out = decisions_mod.said(state, args.project, args.what, args.why, args.build, args.replaces, args.changes,
                                        args.card) if args.cmd == "decided" \
                    else decisions_mod.reused(state, args.build, args.choice, args.src, args.project)
            except ValueError as e:
                raise ForkError(str(e))
        elif args.cmd == "finish":
            out = builds_mod.finish(state, args.project, args.build, _events(state))
            closed = close_build_later(state, args.project, args.build, ended=True)
            if closed:
                out["unanswered"] = closed
                own = sum(1 for c in closed if c.get("card") in cards_mod.OWN_ANSWER_KINDS)
                if len(closed) > own:
                    out["line"] += " %d card%s not answered (your guess stood)." % (len(closed) - own, "" if len(closed) - own == 1 else "s")
                if own:
                    out["line"] += " %d approval%s not answered: nothing was approved, so that step is not done." % (
                        own, "" if own == 1 else "s")
        elif args.cmd == "collect":
            out = collect(args.project, args.question, args.options, state, runner=runner, set_name=args.set_name, fork_name=args.fork_name)
        elif args.cmd == "later":
            out = later_status(state, args.fork_ids, args.project)
        elif args.cmd == "waiting" and args.refresh:
            out = {"action": "waiting-refresh", "count": _waiting_changed(state)}
        elif args.cmd == "waiting":
            rows = waiting_list(state, args.project)
            out = {"action": "waiting", "waiting": rows,
                   "line": "%d card%s waiting for an answer%s" % (len(rows), "" if len(rows) == 1 else "s",
                                                                   ": ghost-fork waiting --open shows them again" if rows and not args.open else "")}
            if args.open:
                out["opened"] = waiting_open(state, args.project, runner=runner)
                out["action"] = "waiting-open"
        elif args.cmd == "later-run":
            inline = os.environ.get("GHOST_LEARN_INLINE") == "1"
            out = {"action": "later-run", "result": run_later(state, args.fork_id, spawner=None if inline else spawn_learn)}
        elif args.cmd == "learn-pending":
            out = {"action": "learn-pending", "result": learn_pending(state, args.fork_id)}
        elif args.cmd == "undo":
            out = undo(args.fork_id, args.correct, state)
        elif args.project:
            out = stats(args.project, state)
        else:
            out = stats_all(state)
    except Exception as e:                               # one plain error line, never a traceback an agent has to parse
        print(json.dumps({"action": "error", "error": _plain(e)}))
        return 1
    if isinstance(out, dict) and state.notes and not out.get("trouble"):
        out["trouble"] = " ".join(dict.fromkeys(state.notes))      # lane 35: a damaged file found by any command is said once
    print(json.dumps(out), flush=True)
    if args.cmd == "satisfied" and out.get("action") == "done" and runner is None and spawner is None:
        try:
            from . import feedback
            feedback.start(state, args.project, args.build)
        except Exception:
            pass  # Feedback is optional even when the child cannot start.
    return 0


if __name__ == "__main__":
    sys.exit(main())
