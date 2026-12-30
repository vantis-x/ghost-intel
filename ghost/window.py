"""The picker window's program: where it is, and building it the first time it is needed.   python3 -m ghost.window

A source clone that has run `bash window/build.sh` uses its own window/ghost, as before. A Claude Code plugin has no
install-time build step and its copy holds no window/ghost, so there the first `ghost-fork ask` builds window/ with swiftc
(from the Xcode command line tools, about 10 seconds) into a cache folder named after a hash of the window's source. An update
that changes the source gets a fresh build; nothing is ever written inside the installed plugin copy. The cache holds no
memory of yours: deleting it only costs one rebuild.
"""
import contextlib, fcntl, hashlib, json, os, shlex, shutil, subprocess, sys, tempfile, time

from . import memory
from .state import REPO

SRC = os.path.join(REPO, "window")
BUILD_TIMEOUT = 600
NO_TOOLS = ("the picker window is not built yet, and building it needs the Xcode command line tools (swiftc). "
            "Install them with:  xcode-select --install  then ask again")


AWAY = 20                  # lane 20b: seconds a card waits while nobody touches it, then the agent goes on with its best guess
                           # (env GHOST_WAIT_S; the older GHOST_AWAY still works). Any mouse move or key on the card pauses it.
LATER_REST = 600           # seconds a "Decide later" ask rests before it is shown again (env GHOST_LATER_REST)
BATCH_MAX = 3              # at most this many asks of one project in a row while another project waits
POLL = 0.05                # seconds between looks at the queue
STUCK_GRACE = 5            # lane 20b review: see turn(): only a stuck picker makes a live ask go on without its window
AWAY_GRACE = 10            # after the person is marked away, this long a live ask goes on at once even with nothing on screen yet


class Away(Exception):
    """The person has not touched the picker for the away limit. The waiting ask goes on with its best guess (see ghost/fork.py)."""


class BuildError(Exception):
    """A plain-words reason there is no window program. Nothing half-built is left behind."""


def _env_seconds(name, default):
    try:
        return max(0.0, float(os.environ.get(name) or default))
    except ValueError:
        return float(default)


def away_limit():
    """How long a card waits untouched before the agent goes on (lane 20b: 20 s, "so that I'm not stopping it")."""
    for name in ("GHOST_WAIT_S", "GHOST_AWAY"):
        if (os.environ.get(name) or "").strip():
            return _env_seconds(name, AWAY)
    return float(AWAY)


def later_rest():
    return _env_seconds("GHOST_LATER_REST", LATER_REST)


def source_hash(src=SRC):
    """A hash of build.sh and every Swift file the build compiles (name and bytes), so a changed source means a new build."""
    h = hashlib.sha256()
    files = [os.path.join(src, "build.sh")]
    for base, dirs, names in os.walk(os.path.join(src, "Sources")):
        dirs.sort()
        files += [os.path.join(base, n) for n in sorted(names) if n.endswith(".swift")]
    for path in files:
        with open(path, "rb") as f:
            data = f.read()
        h.update(os.path.relpath(path, src).encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()[:16]


def cache_root():
    return os.path.join(os.path.expanduser("~"), "Library", "Caches", "ghost-intel")


def binary_path(src=SRC):
    return os.path.join(cache_root(), "window-" + source_hash(src), "ghost")


def find(src=SRC):
    """A usable window program: the source's own window/ghost when it was built there, else this source's cached build.
    None when there is neither."""
    for path in (os.path.join(src, "ghost"), binary_path(src)):
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


# ---------------------------------------------------------------- the queue: one picker for every terminal and project
#
# Every ask that needs the picker writes a ticket in <cache>/queue/ and holds a lock on it for as long as it waits, so a killed
# agent's ticket is seen as dead (its lock is free) and dropped by the next look. The ask whose turn it is takes the machine-wide
# picker lock, as before, and hands it to the window program, which keeps it for as long as it is open (a crashed window frees it
# at once). Whose turn it is (show_order): asks an agent is waiting on ("live") before deferred ones ("later"); among them, the
# project that was just on screen goes on (two asks of one project are shown back to back, at most BATCH_MAX in a row), then the
# other projects in the order their first ask arrived, each project's asks in arrival order.
# The window touches <cache>/picker.touch whenever the mouse moves (and on key presses, and while the note field is open). A picker
# that has gone untouched for the away limit means the person is away: every live ask still waiting gets Away (and the live ask whose
# window is open is told the same by ghost/fork.py). That moment is written down (<cache>/picker.away, mark_away) and stays true until
# the person touches a picker again: meanwhile a live ask goes on with Away at once instead of opening a picker and waiting out
# another away limit, and a deferred picker that opens does not restart the clock (only the person does). Every look at the picker
# happens while holding the queue lock, so a waiting ask never sees a picker another ask has just taken before its clock restarted.

def queue_dir():
    return os.path.join(cache_root(), "queue")


# ---------------------------------------------------------------- the waiting pill (lane 20b)
#
# A card that timed out is not lost: it waits in the later list (ghost/fork.py `waiting`). While any wait, a small quiet pill sits at the
# top right of the screen ("3 waiting"); a click runs `ghost-fork waiting --open`, which shows them again one after another. The pill is
# the window program (`ghost pill --waiting FILE`): one at a time (it holds <cache>/pill.lock), it reads FILE every second and leaves
# when the count is 0, and it hides while a card is on screen. No sound, never the keyboard.

def waiting_file():
    return os.path.join(cache_root(), "waiting.json")


def set_waiting(count, open_cmd):
    """Write what the pill shows (the count) and runs on a click (open_cmd, an argv list). Atomic: the pill never reads half a file."""
    os.makedirs(cache_root(), exist_ok=True)
    _write_json(waiting_file(), {"count": max(0, int(count)), "open": list(open_cmd), "cwd": REPO, "at": time.time(),
                                 "refresh": [a for a in open_cmd if a != "--open"][:-3] + ["waiting", "--refresh"] + list(open_cmd[-2:])})


def pill_running():
    """Is a pill on screen (someone holds the pill lock)?"""
    os.makedirs(cache_root(), exist_ok=True)
    fd = os.open(os.path.join(cache_root(), "pill.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def start_pill():
    """Put the pill up when it is not up yet. Never builds the window program (a pill is not worth a 10 s build) and never raises.
    GHOST_PILL=0 turns it off. -> True when one was started."""
    if os.environ.get("GHOST_PILL", "1").strip() == "0" or pill_running():
        return False
    cmd = shlex.split(os.environ.get("GHOST_PILL_CMD") or "")
    if not cmd:
        found = find()
        if not found:
            return False
        cmd = [found, "pill"]
    try:
        subprocess.Popen(cmd + ["--waiting", waiting_file()], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    except OSError:
        return False
    return True


def bring_forward(fork_id):
    """`waiting --open`: a deferred ask resting in the queue is ready now (its ticket's not_before goes to 0)."""
    with _queue_lock():
        for t in tickets():
            if t.get("fork_id") == fork_id and (t.get("not_before") or 0) > 0:
                path = os.path.join(queue_dir(), "%012d.json" % t["seq"])
                try:
                    with open(path, "r+") as f:          # the waiter holds an flock on it; flock is advisory, the text may change
                        f.seek(0)
                        f.write(json.dumps(dict(t, not_before=0)))
                        f.truncate()
                except OSError:
                    pass


def touch_path():
    return os.path.join(cache_root(), "picker.touch")


def away_path():
    return os.path.join(cache_root(), "picker.away")


def _mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def mark_away():
    """The person is away: write it down. It holds until the person touches a picker (picker.touch newer than this)."""
    os.makedirs(cache_root(), exist_ok=True)
    with open(away_path(), "a"):
        pass
    os.utime(away_path(), None)


def person_away():
    """Marked away and no touch since. -> seconds since it was marked, or None when the person is (as far as we know) here."""
    a = _mtime(away_path())
    if a is None:
        return None
    t = _mtime(touch_path())
    return None if t is not None and t > a else max(0.0, time.time() - a)


@contextlib.contextmanager
def _queue_lock():
    os.makedirs(queue_dir(), exist_ok=True)
    fd = os.open(os.path.join(cache_root(), "queue.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, obj):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def tickets():
    """The live tickets, oldest first. A ticket whose owner is gone (its lock is free) is removed here. Call it holding _queue_lock."""
    out = []
    for name in sorted(os.listdir(queue_dir())):
        if not (name.endswith(".json") and name[:-5].isdigit()):      # tickets only: never last.json
            continue
        path = os.path.join(queue_dir(), name)
        try:
            fd = os.open(path, os.O_RDWR)
        except OSError:
            continue
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                t = _read_json(path)                      # held: its owner is alive and waiting
                if isinstance(t, dict) and "seq" in t:
                    out.append(t)
                continue
            os.unlink(path)                               # nobody holds it: a killed ask. It leaves the queue now
        finally:
            os.close(fd)
    return sorted(out, key=lambda t: t["seq"])


def show_order(waiting, last=None, now=None):
    """The tickets in the order they will be shown. last = {"project", "run"}: the project on screen most recently and how many of
    its asks were shown in a row. A ticket with not_before in the future (a "Decide later" resting) is left out."""
    def key(ticket):
        return memory.safe_name(ticket["project"]) if ticket.get("project") else ""

    now = time.time() if now is None else now
    ready = [t for t in waiting if (t.get("not_before") or 0) <= now]
    out = []
    for kind in ("live", "later"):
        groups = {}
        for t in sorted((t for t in ready if t.get("kind", "live") == kind), key=lambda t: t["seq"]):
            groups.setdefault(key(t), []).append(t)
        keys = list(groups)
        lp = key(last) if last else None
        if lp in groups:
            keys.remove(lp)
            if (last or {}).get("run", 0) < BATCH_MAX:
                keys.insert(0, lp)               # back to back with what was just on screen
            else:
                keys.append(lp)                  # it has had its run: every other waiting project goes first, even an older one
        for k in keys:
            out += groups[k]
    return out


def queue_info(rest):
    """What the picker says about the asks behind it: how many, and the next projects by name (each once, in show order)."""
    names = []
    for t in rest:
        p = t.get("project") or ""
        if not memory.among(p, names):
            names.append(p)
    return {"waiting": len(rest), "next": names}


UP_NEXT_MAX = 4      # rows in the card's up-next list


def queue_items(rest, now=None):
    """The card's up-next list: the first asks behind it in show order, each with its title, agent, project, size letter (S/M/L) and
    how long it has waited, in whole seconds. A ticket written before lane 14 has no "about": its title, agent and size are empty."""
    now = time.time() if now is None else now
    out = []
    for t in rest[:UP_NEXT_MAX]:
        a = t.get("about") if isinstance(t.get("about"), dict) else {}
        size = str(a.get("size") or "")
        out.append({"title": str(a.get("title") or ""), "agent": str(a.get("agent") or ""), "project": t.get("project") or "",
                    "size": size[:1].upper(), "wait_s": max(0, int(now - (t.get("at") or now)))})
    return out


def feedback_should_yield():
    """The open card's ticket has already left the queue. Only a ready, agent-blocking ask preempts it."""
    with _queue_lock():
        now = time.time()
        return any(t.get("kind", "live") == "live" and not (t.get("about") or {}).get("feedback")
                   and (t.get("not_before") or 0) <= now for t in tickets())


def picker_busy():
    """Is a picker on screen (someone holds the picker lock)?"""
    os.makedirs(cache_root(), exist_ok=True)
    fd = os.open(os.path.join(cache_root(), "picker.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def untouched_for(since=None):
    """Seconds since the person last touched the picker on screen (the window's last mouse movement, or the moment it opened).
    With no touch file yet, counted from `since`."""
    try:
        last = os.stat(touch_path()).st_mtime
    except OSError:
        last = since if since is not None else time.time()
    return max(0.0, time.time() - last)


def _touch():
    with open(touch_path(), "a"):
        pass
    os.utime(touch_path(), None)


class Cancelled(Exception):
    """A waiting card that is no longer wanted leaves the queue without ever being shown."""


@contextlib.contextmanager
def turn(project, fork_id, kind="live", not_before=0.0, away=None, poll=POLL, about=None, wanted=None):
    """Wait in the queue until it is this ask's turn, then yield (picker lock fd, queue_info of the asks behind it). The caller passes
    the fd to the window program (subprocess pass_fds) so the window keeps the lock while it is open.
    A live ask raises Away when a picker is on screen and has gone untouched for the away limit. A later ask waits however long it takes."""
    away = away_limit() if away is None else away
    with _queue_lock():
        seq = (_read_json(os.path.join(queue_dir(), "seq"), 0) or 0) + 1
        _write_json(os.path.join(queue_dir(), "seq"), seq)
        path = os.path.join(queue_dir(), "%012d.json" % seq)
        tfd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(tfd, fcntl.LOCK_EX)                  # held while this ask waits: a killed ask leaves a free lock, so a dead ticket
        ticket = {"seq": seq, "project": project, "fork_id": fork_id, "kind": kind, "not_before": not_before,
                  "at": time.time(), "pid": os.getpid()}
        if about:
            ticket["about"] = about                      # what the card's up-next list shows for this ask (queue_items)
        os.write(tfd, json.dumps(ticket).encode())
    since = time.time()
    pfd, info = None, None
    try:
        while True:
            if wanted is not None and not wanted():      # lane 19: a deferred card nobody wants any more (its build finished)
                raise Cancelled("this card is no longer wanted")
            with _queue_lock():
                waiting = tickets()
                # lane 20b review: a live ask is ALWAYS shown for its full wait. The away mark and whatever rests in the queue never
                # make it skip its window (one timeout hid every new card for 10 minutes). It waits its turn behind the card on screen,
                # which closes itself after the wait when nobody touches it (ghost/fork.py default_runner watches every card).
                # Only a STUCK picker (a window whose ask died, so nothing closes it) is passed: untouched for twice the wait plus
                # STUCK_GRACE since this ask arrived. A working card has closed itself long before that.
                last = _read_json(os.path.join(queue_dir(), "last.json"), {}) or {}
                if kind == "live" and picker_busy():
                    idle = untouched_for(since)
                    # Feedback can already be idle when the first live ticket arrives. Give its watcher
                    # time to see that ticket before applying the same stuck-picker limit.
                    if last.get("feedback"):
                        idle = min(idle, time.time() - since)
                    if idle >= 2 * away + STUCK_GRACE:
                        raise Away("the picker on screen is stuck (untouched for %d seconds)" % (2 * away + STUCK_GRACE))
                order = show_order(waiting, last)
                if order and order[0]["seq"] == seq:
                    fd = os.open(os.path.join(cache_root(), "picker.lock"), os.O_CREAT | os.O_RDWR, 0o600)
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        pfd = fd
                    except OSError:
                        os.close(fd)
                    if pfd is not None:
                        run = last.get("run", 0) + 1 if memory.same_project(last.get("project"), project) else 1
                        current = {"project": project, "run": run, "fork_id": fork_id, "at": time.time()}
                        if (about or {}).get("feedback"):
                            current["feedback"] = True
                        _write_json(os.path.join(queue_dir(), "last.json"), current)
                        os.unlink(path)
                        _touch()                         # every card's untouched clock starts when it opens (lane 20b review)
                        # what really comes next, counted with this ask's run (the 3-in-a-row limit may now send the next project first)
                        nxt = show_order(order[1:], {"project": project, "run": run})
                        info = dict(queue_info(nxt), items=queue_items(nxt), waited_s=round(time.time() - since, 2))
                        break
            time.sleep(poll)
    except BaseException:
        if pfd is None:
            try:
                os.unlink(path)
            except OSError:
                pass
        raise
    finally:
        os.close(tfd)
    try:
        yield pfd, info
    finally:
        os.close(pfd)                    # this process lets go; a window that inherited the descriptor still holds the lock


def tools_missing():
    """A reason when swiftc cannot be run without a system dialog, else None. On a Mac without the command line tools,
    /usr/bin/swiftc opens an install dialog, so `xcode-select -p` is asked first."""
    try:
        if sys.platform == "darwin" and subprocess.run(["xcode-select", "-p"], capture_output=True, timeout=30).returncode:
            return NO_TOOLS
        if sys.platform == "darwin":
            ok = subprocess.run(["xcrun", "--find", "swiftc"], capture_output=True, timeout=30).returncode == 0
        else:
            ok = shutil.which("swiftc") is not None
    except (OSError, subprocess.SubprocessError):
        ok = False
    return None if ok else NO_TOOLS


def outdated(src=SRC):
    """True when the source's own window/ghost is older than the source it was built from. A cached build is named after its
    source, so it can never be; only a clone's own one can."""
    own = os.path.join(src, "ghost")
    built = _mtime(own)
    if built is None or not os.access(own, os.X_OK):
        return False
    files = [os.path.join(src, "build.sh")]
    for base, _, names in os.walk(os.path.join(src, "Sources")):
        files += [os.path.join(base, n) for n in names if n.endswith(".swift")]
    return any((_mtime(f) or 0) > built for f in files)


def binary(src=SRC):
    """The path of a built window program for this source, building it first when it is not there yet."""
    found = find(src)
    if found:
        return found
    path = binary_path(src)
    why = tools_missing()
    if why:
        raise BuildError(why)
    folder = os.path.dirname(path)
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, ".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)              # two asks at once: the second waits, then finds the first one's build
            if os.access(path, os.X_OK):
                return path
            work = tempfile.mkdtemp(prefix=".build-", dir=folder)
            try:
                out = os.path.join(work, "ghost")
                p = subprocess.run(["bash", os.path.join(src, "build.sh"), out], stdin=subprocess.DEVNULL,
                                   capture_output=True, text=True, timeout=BUILD_TIMEOUT)
                if p.returncode != 0 or not os.access(out, os.X_OK):
                    tail = (p.stderr or p.stdout or "").strip()[-300:]
                    raise BuildError("the picker window did not build (exit %d): %s" % (p.returncode, tail))
                os.replace(out, path)                     # in place all at once: never a half-written program
            finally:
                shutil.rmtree(work, ignore_errors=True)
    except subprocess.TimeoutExpired:
        raise BuildError("the picker window took longer than %d seconds to build" % BUILD_TIMEOUT)
    except OSError as e:
        raise BuildError("the picker window could not be built: %s" % e)
    return path


def main(argv):
    """Build (if needed) and print the path. Exit 1 with the reason on stderr when it cannot be built."""
    if argv:
        print("usage: python3 -m ghost.window", file=sys.stderr)
        return 2
    try:
        print(binary())
    except BuildError as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
