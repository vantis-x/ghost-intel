"""Shared test helpers: a fake model, a fake picture-drawer, a fake window, and base test classes that keep every test hermetic.

Hermetic means: no network, no real `claude` call, no real window, and no read or write outside a fresh temp folder.
Every test file imports from here, never from another test file.
Run them from the repo root: all with `python3 -m unittest discover -s tests -t .`, one file with `python3 -m tests.test_page`.
"""
import contextlib, fcntl, json, os, re, shutil, sys, tempfile, threading, unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from ghost import dials, fork, learn as learn_mod, llm, memory, predict as predict_mod, see
from ghost.state import State


# ---- waits that stretch on a busy machine (lane 21f)
# A test's fixed wait (a wait_for deadline, a subprocess timeout, a pause that lets a step get somewhere, the robot person's think
# time) was set on a quiet machine. With four builders and an image job at load 25-30 on 18 cores, the same tests ran 4x slower and
# their waits ran out before the work did ("ask blog 1 never reached the queue"). So every such wait goes through patient(): it never
# changes what a test asserts, only how long it gives the machine to get there.
#   factor = 1-minute load average / CPU count, floor 1 (a quiet machine waits exactly as before), cap 8.
#   GHOST_TEST_SLOW=<number> sets the factor by hand (read once here: HermeticCase drops GHOST_* from the environment).
SLOW_CAP = 8.0
_SLOW_OVERRIDE = os.environ.get("GHOST_TEST_SLOW", "").strip()


def patient_factor():
    """How many times longer than on a quiet machine a fixed wait should be right now. Read fresh at every call: load changes."""
    if _SLOW_OVERRIDE:
        try:
            return min(SLOW_CAP, max(1.0, float(_SLOW_OVERRIDE)))
        except ValueError:
            pass
    try:
        load = os.getloadavg()[0]
    except (AttributeError, OSError):
        return 1.0
    return min(SLOW_CAP, max(1.0, load / float(os.cpu_count() or 1)))


def patient(seconds):
    """A fixed wait, stretched by patient_factor()."""
    return seconds * patient_factor()


def patient_list(seconds):
    """A comma list of seconds (GHOST_ROBOT_DELAY: the robot person's think time per picker), each stretched by patient_factor()."""
    f = patient_factor()
    return ",".join("%g" % (float(s) * f) for s in str(seconds).split(","))


CLAUDE_GUARD ="#!/bin/sh\necho 'a test tried to run the real claude command' >&2\nexit 97\n"


def hermetic_env(tmp):
    """Environment for one test: HOME and TMPDIR point inside tmp, any GHOST_* setting from the caller's shell is dropped,
    and the first `claude` on PATH is a stand-in that fails at once, so no test can reach the real model. The session id of a
    Claude Code that runs the tests is dropped too: a card a test makes belongs to nobody until the test says whose it is."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GHOST_") and k not in ("WARMER_DATA", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID")}
    guard = os.path.join(tmp, "guard-bin")
    os.makedirs(guard, exist_ok=True)
    with open(os.path.join(guard, "claude"), "w") as f:
        f.write(CLAUDE_GUARD)
    os.chmod(os.path.join(guard, "claude"), 0o755)
    env.update(HOME=os.path.join(tmp, "home"), TMPDIR=tmp,      # HOME is not created: the default state folder (~/...) lands inside tmp
               PATH=guard + os.pathsep + env.get("PATH", os.defpath),
               GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1",
               GHOST_AUTOSEED="0")                           # no background history seed unless a test turns it on (tests/test_autoseed.py)
    return env


class HermeticCase(unittest.TestCase):
    """A TestCase with its own temp folder (self.tmp) and a hermetic environment for the length of the test."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix="ghost-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patch = mock.patch.dict(os.environ, hermetic_env(self.tmp), clear=True)
        patch.start()
        self.addCleanup(patch.stop)


@contextlib.contextmanager
def writer_locks(state):
    """Mock locking without intercepting directory opens or closing made-up descriptors."""
    with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fcntl, "flock"), \
            mock.patch.object(state, "path", side_effect=lambda *parts: os.path.join(tmp, *parts)):
        yield


class HeldPicker:
    """For tests that run real ghost-fork processes with the robot picker as the window (they set self.env and self.tmp). A test that
    needs asks waiting behind an open picker holds that picker open until every one of them is in the queue, then lets go. A think
    time is not enough: on a busy Mac an ask can take longer to start than any fixed time, find no picker up, and never wait."""

    def hold_picker(self):
        """Call before starting the ask whose picker must stay open. Every picker opened from now to let_go() stays open."""
        self._hold = os.path.join(self.tmp, "robot.hold")
        with open(self._hold, "w"):
            pass
        self.env["GHOST_ROBOT_HOLD"] = self._hold
        self.addCleanup(self.let_go)                  # a failed test never leaves a robot holding

    def let_go(self):
        if os.path.exists(self._hold):
            os.unlink(self._hold)

    def in_queue(self, p):
        """Is the ask running as process p waiting in the queue: a whole ticket that is its own? A ticket file by itself proves
        nothing: it can be another ask's, a killed ask's that nobody cleared yet, or half written."""
        d = os.path.join(self.env["HOME"], "Library", "Caches", "ghost-intel", "queue")
        for name in os.listdir(d) if os.path.isdir(d) else []:
            if not re.match(r"\d{12}\.json$", name):
                continue
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    ticket = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(ticket, dict) and ticket.get("pid") == p.pid:
                return True
        return False


# ---- the fake model, the fake picture-drawer, the base test
def page(divs):
    """an option whose 'density' is just how many boxes it has"""
    return "<html><body>%s</body></html>" % ("<div>box</div>" * divs)


def moment(i, divs, project="alpha"):
    return {"pick_id": "M%03d" % i, "project": project, "options": [page(d) for d in divs]}


ANY_LINE = mock.patch.object(predict_mod, "earned", lambda line: True)


class FakeModel:
    """Stands in for the model. Reads the prompt the real code built and answers the way a careful model would."""

    def __init__(self):
        self.calls = []
        self.prompts = []

    def __call__(self, system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
        self.calls.append(tag)
        self.prompts.append((tag, prompt))
        kind = tag.split(":")[0]
        if kind == "see":
            out = {}
            for name in sorted(os.listdir(image_dir)):
                with open(os.path.join(image_dir, name), "rb") as fh:
                    n = int(re.search(rb"DIVS=(\d+)", fh.read()).group(1))
                out[name] = "A light page with density %d, a single column, short copy, even spacing." % n
            return json.dumps(out)
        if kind == "predict":
            return json.dumps(self.predict(prompt))
        if kind == "learn":
            return json.dumps(self.learn(prompt))
        raise AssertionError("unexpected call " + tag)

    @staticmethod
    def dens(prompt):
        """[(letter, density)] in the order the options are LISTED in the prompt (random letters, not the shown order)"""
        return [(m[0], int(m[1])) for m in re.findall(r"OPTION ([A-Z]): .*?density (\d+)", prompt)]

    def predict(self, prompt):
        d = self.dens(prompt)
        if len(d) < 2:          # options described in plain words with no density (a card's choices): take them in listed order
            d = [(m, 0) for m in re.findall(r"OPTION ([A-Z]):", prompt)]
        rule = re.search(r"\[([SP]\d+)\] [^\n]*(?:densest|dense)[^\n]*", prompt)
        air = re.search(r"\[(P\d+)\] [^\n]*airy[^\n]*", prompt.split("FOR THE USER IN GENERAL")[0])
        if air:
            best = min(d, key=lambda x: x[1])[0]
            return {"pick": best, "second": None, "line": air.group(1), "reason": "You go for airy pages on this project (%s)." % air.group(1), "sure": 85}
        if rule:
            best = max(d, key=lambda x: x[1])[0]
            return {"pick": best, "second": None, "line": rule.group(1), "reason": "You always go for the densest option (%s)." % rule.group(1), "sure": 90}
        return {"pick": d[0][0], "second": d[1][0], "line": "none", "reason": "Nothing on the sheet covers this yet.", "sure": 60}

    def learn(self, prompt):
        lines = re.findall(r"\[([SP]\d+)\] ([^\n]*)", prompt)
        wins = re.findall(r"winner: [^\n]*density (\d+)[^\n]*\n\s*loser: [^\n]*density (\d+)", prompt)
        if not wins:
            return {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        dense_wins = all(int(w) > int(l) for w, l in wins)
        have = [lid for lid, t in lines if "dens" in t]
        if dense_wins:
            if have:
                return {"supports": have, "contradicts": [], "new": [], "rewrite": []}
            return {"supports": [], "contradicts": [], "rewrite": [],
                    "new": [{"scope": "sheet", "topic": "density", "stance": "dense", "text": "You always go for the densest option."}]}
        return {"supports": [], "contradicts": have, "new": [], "rewrite": []}


def fake_render(html_text, out_path):
    n = html_text.count("<div>")
    with open(out_path, "wb") as f:
        f.write(("DIVS=%d" % n).encode().ljust(800, b"."))


class Base(HermeticCase):
    """A temp state folder (self.state), the fake model in place of every model call, and the fake picture-drawer."""

    def setUp(self):
        super().setUp()
        self.state = State(os.path.join(self.tmp, "ghost_state"))
        self.fake = FakeModel()
        self._saved = (llm.call, see.render_png, llm.calls_made, llm.call_cap)
        llm.call, see.render_png = self.fake, fake_render
        llm.calls_made, llm.call_cap = 0, None

    def tearDown(self):
        llm.call, see.render_png, llm.calls_made, llm.call_cap = self._saved
        super().tearDown()

    def fresh_state(self, name):
        """Start over inside the same test: a new, empty state folder under self.tmp becomes self.state."""
        self.state = State(os.path.join(self.tmp, name, "ghost_state"))
        return self.state


# ---- make one named write fail once
class FailOnce:
    """Make ONE named write fail once (every other write still works), so a test can cut a learn off at each step."""

    def __init__(self, state, kind, match):
        self.state, self.kind, self.match, self.armed = state, kind, match, True
        self.orig = getattr(state, kind)
        setattr(state, kind, self)

    def __call__(self, rel, *a, **k):
        if self.armed and rel == self.match:
            self.armed = False
            raise OSError("disk full (test): %s %s" % (self.kind, rel))
        return self.orig(rel, *a, **k)

    def off(self):
        setattr(self.state, self.kind, self.orig)


# ---- options whose dial positions are already known
def dial_page(tag, **dv):
    return "<html><body><p>%s</p><!--%s--></body></html>" % (tag, json.dumps(dv, sort_keys=True))   # the tag is visible: options a person could not tell apart are refused


class DialBase(Base):
    """Options whose dial positions are already in the see cache, so no picture call is needed. Any dial not given is null."""

    def opts(self, tag, *vectors):
        cache = self.state.read_json("see.json", {})
        rated = self.state.read_json(see.DIALS_FILE, {})
        out, fork = [], {}
        for i, v in enumerate(vectors):
            h = dial_page("%s-%d" % (tag, i), **v)
            cache[see.option_key(h)] = {"text": "A page, option %s-%d, density %d." % (tag, i, i + 1), "source": "picture"}
            fork[see.option_key(h)] = dict({n: None for n in dials.NAMES}, **v)
            out.append(h)
        rated[see.fork_key(out)] = fork
        self.state.write_json("see.json", cache)
        self.state.write_json(see.DIALS_FILE, rated)
        return out

    def click(self, tag, vectors, chosen, project="alpha", shown=None, ms=15000):
        m = {"pick_id": tag, "project": project, "options": self.opts(tag, *vectors)}
        p = predict_mod.predict(m, project, self.state)
        out = learn_mod.learn(m, p, {"chosen": chosen, "ms_to_pick": ms, "action": "ask"}, project, self.state, shown=shown)
        return p, out

    def ask(self, tag, vectors, project="alpha"):
        m = {"pick_id": tag, "project": project, "options": self.opts(tag, *vectors)}
        return predict_mod.predict(m, project, self.state)



def rated_taste_options(n=3):
    """A patch: any fork of n options reads as n places on the roominess dial. The fake model rates no dials by itself, so without
    this a taste pick between plain pages moves no dial (and the popup tour rightly says "learned: no" for it)."""
    rated = learn_mod._option_dials

    def with_taste_dials(moment, prediction, state):
        if len(moment["options"]) == n:
            return [dict({name: None for name in dials.NAMES}, roominess=1 + 2 * i) for i in range(n)]
        return rated(moment, prediction, state)
    return mock.patch.object(learn_mod, "_option_dials", with_taste_dials)


# ---- a fixed fork id
class mock_fork_id:
    """Make the next fork id a fixed one (the early order is seeded by it)."""

    def __init__(self, fork, fid):
        self.fork, self.fid = fork, fid

    def __enter__(self):
        import uuid as _uuid
        self._real = (self.fork.uuid.uuid4, self.fork.time.strftime)
        self.fork.uuid.uuid4 = lambda: _uuid.UUID(int=0)
        self.fork.time.strftime = lambda fmt, *a: "20261203000000"
        return self

    def __exit__(self, *a):
        self.fork.uuid.uuid4, self.fork.time.strftime = self._real


# ---- raw window signals
def raw_signals(n, dwell, visits=None, hover=None, first=None):
    return {"dwell_ms": dwell, "visits": visits or [1] * n, "hover_order": hover or [], "first_hover": first}


# ---- the fake window and the fork base test
PROJECT = "alpha"


class FakeWindow:
    """Stands in for `ghost show`. Remembers what it was asked to show, answers with canned JSON."""

    def __init__(self, answer):
        self.answer = answer          # dict, or a function(shown_html_list) -> dict, or an Exception to raise
        self.calls = 0
        self.shown = []               # the html list of each call, in on-screen order
        self.question = None
        self.timeouts = []

    def __call__(self, moment_path, timeout):
        self.calls += 1
        self.timeouts.append(timeout)
        with open(moment_path) as f:
            m = json.load(f)
        self.question = m["question"]
        html = [o["html"] for o in m["options"]]
        self.shown.append(html)
        a = self.answer(html) if callable(self.answer) else self.answer
        if isinstance(a, Exception):
            raise a
        return a


def click_at(pos, **extra):
    n = extra.pop("cards", 4)
    out = {"chosen": pos, "none": False, "ms_to_pick": 4321, "hover_order": [pos], "shown_at": "2026-12-03T10:00:00.000Z",
           "signals": {"dwell_ms": [100 * (i + 1) for i in range(n)], "visits": [i + 1 for i in range(n)], "first_hover": pos,
                       "first_hover_ms": 700, "first_move_ms": 250, "path": [[0, 0, 0], [100, 300, 400], [200, 300, 400]]}}   # [ms, x, y]: 500 px; the window sends no mouse_px
    out.update(extra)
    return out


class ForkBase(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"TMPDIR": self.tmp})     # `ask` leaves a stamp there: never in the real temp folder
        env.start()
        self.addCleanup(env.stop)
        self.files = []
        for i, divs in enumerate((1, 2, 3, 4)):
            p = os.path.join(self.tmp, "opt%d.html" % i)
            with open(p, "w") as f:
                f.write(page(divs))
            self.files.append(p)
        self.learned = []
        self.learned_shown = []
        self._early = fork.EARLY_WINDOW
        fork.EARLY_WINDOW = False      # these tests check the FULL path (gate order, subsets, acts); TestEarlyWindow checks the early one
        self._real = (predict_mod.predict, learn_mod.learn)
        real_learn = learn_mod.learn

        def spy(moment, prediction, click, project, state, descs=None, shown=None, **kw):
            self.learned.append(click)
            self.learned_shown.append(shown)
            return real_learn(moment, prediction, click, project, state, descs, shown, **kw)
        learn_mod.learn = spy
        self.sure = 40                 # under 50 = the gate always asks and shows all 4

    def tearDown(self):
        fork.EARLY_WINDOW = self._early
        predict_mod.predict, learn_mod.learn = self._real
        super().tearDown()

    def set_sure(self, sure, evidence=0.0):
        real = self._real[0]
        self.sure = sure

        def p(moment, project, state, descs=None):
            out = real(moment, project, state, descs)
            return dict(out, sure=sure, line="none", evidence=evidence, used="line", probs=None, line_strength=None)
        predict_mod.predict = p

    def ask(self, window, files=None, question="what the empty list looks like"):
        files = self.files if files is None else files
        return fork.ask(PROJECT, question, files, self.state, runner=window)

    def seed_record(self, sure, right, wrong=0):
        for i in range(right + wrong):
            self.state.append_jsonl("record.jsonl", {"pick_id": "seed%d" % i, "project": PROJECT, "sure": sure, "right": i < right})


class Spawner:
    """Stands in for the detached background step: remembers which forks were handed over, and runs them when told (in a thread or inline)."""

    def __init__(self, state):
        self.state, self.ids, self.threads = state, [], []

    def __call__(self, state, fork_id):
        self.ids.append(fork_id)

    def run(self, fork_id=None):
        fid = fork_id or self.ids[-1]
        return fork.learn_pending(self.state, fid)

    def run_in_thread(self, fork_id=None):
        fid = fork_id or self.ids[-1]
        t = threading.Thread(target=lambda: fork.run_pending(self.state, fid))
        t.start()
        self.threads.append(t)
        return t


def memory_sheet_learned(state):
    return memory.sheet(state).learned


class FailOnceWrite:
    """The one named jsonl append fails once."""

    def __init__(self, state, rel):
        self.state, self.rel, self.armed, self.orig = state, rel, True, state.append_jsonl
        state.append_jsonl = self

    def __call__(self, rel, obj):
        if self.armed and rel == self.rel:
            self.armed = False
            raise OSError("disk full (test)")
        return self.orig(rel, obj)

    def off(self):
        self.state.append_jsonl = self.orig


# ---- one past pick on disk, the way live writes it
def seed_pick(state, i, question, divs=(2, 5, 8, 3), chosen=1, reading="none", project="alpha", shown=None):
    """One past pick on disk the way live writes it: a fork row, a record row, and the cached one-line descriptions."""
    htmls = [page(d) for d in divs]
    fid = "P%04d" % i
    state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": fid, "project": project, "question": question, "options": htmls})
    cache = state.read_json("see.json", {})
    for h, d in zip(htmls, divs):
        cache[see.option_key(h)] = {"text": "A light page with density %d, a single column, short copy, even spacing." % d, "source": "picture"}
    state.write_json("see.json", cache)
    row = {"pick_id": fid, "project": project, "chosen": chosen, "predicted": 0, "sure": 40, "right": False, "action": "ask",
           "shown_order": shown if shown is not None else list(range(len(divs)))}
    if reading != "none":
        row["reading"] = reading
    state.append_jsonl("record.jsonl", row)
    return fid


# ---- one line of the sheet, the way ghost/sleep.py reads it (same as tests/test_sleep.py's own helper)
def sleep_line(lid, topic="density", stance="dense", held=0, broke=0, where="", text=None, **extra):
    l = memory.new_line(lid, text or "You go for %s %s (%s)." % (stance, topic, lid), topic, stance, 1, where=where)
    l.update(held=float(held), broke=float(broke), n_held=int(held), n_broke=int(broke))
    l.update(extra)
    return l
