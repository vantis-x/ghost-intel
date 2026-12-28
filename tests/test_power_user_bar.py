"""The "power user bar": a power user with about 20 terminals a day. Real processes, a fake window script and a fake model, never a real
window on screen.

  * first use from an installed plugin copy builds the window with no PYTHONPATH set (needs swiftc, skipped without it)
  * 20 concurrent `ghost-fork ask` callers (different projects and the same project), concurrent hook calls and a `ghost-sleep run`
    in the middle: no torn state file, no lost pick, no crash, and never two pickers at once
  * a second ask behind a picker nobody touches gets "away" (its best guess, unsure) and leaves nothing half-saved; its ask is shown
    again once the picker is free (lane 12: tests/test_queue.py has the full queue)
  * `ghost-fork stats` with no --project prints an all-projects summary
"""
import concurrent.futures, json, os, shutil, signal, subprocess, sys, tempfile, threading, time, unittest
from tests.support import patient

from tests.support import REPO, HermeticCase, page, ForkBase
from ghost import fork, window
from ghost.state import State

ASKERS = 20


def _env(tmp, **extra):
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env.update(HOME=os.path.join(tmp, "home"), TMPDIR=tmp, WARMER_CHROME="/usr/bin/false", PYTHONDONTWRITEBYTECODE="1")
    env.update(extra)
    return env


class TestFirstUseBuild(HermeticCase):
    @unittest.skipUnless(shutil.which("swiftc"), "no swiftc: the window cannot be built here")
    def test_installed_plugin_copy_builds_the_window_with_no_pythonpath(self):
        plugin = os.path.join(self.tmp, "plugins", "cache", "ghost-intel", "0.1.0")
        for folder in ("bin", "ghost", "window"):
            shutil.copytree(os.path.join(REPO, folder), os.path.join(plugin, folder),
                            ignore=shutil.ignore_patterns("__pycache__", "ghost", ".build", "shots") if folder == "window" else shutil.ignore_patterns("__pycache__"))
        # the plugin copy has no built window/ghost, exactly like an install
        self.assertFalse(os.path.exists(os.path.join(plugin, "window", "ghost")))
        # a stand-in Python so the REAL bin/ghost-fork wrapper runs (and sets up the import path itself) but the program only builds
        shim = os.path.join(self.tmp, "shim.sh")
        with open(shim, "w") as f:
            f.write("#!/bin/sh\nexec python3 -c 'from ghost import window; print(window.binary())'\n")
        os.chmod(shim, 0o755)
        env = _env(self.tmp, GHOST_PYTHON=shim)
        self.assertNotIn("PYTHONPATH", env)
        t = time.monotonic()
        p = subprocess.run(["sh", os.path.join(plugin, "bin", "ghost-fork"), "ask"], cwd="/", env=env, capture_output=True, text=True, timeout=patient(300))
        seconds = time.monotonic() - t
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        built = p.stdout.strip()
        self.assertTrue(built.startswith(os.path.join(self.tmp, "home", "Library", "Caches", "ghost-intel", "window-")), built)
        self.assertTrue(os.access(built, os.X_OK))
        self.assertEqual(sorted(os.listdir(os.path.join(plugin, "window"))), ["Sources", "Tests", "build.sh", "card.html", "test-render.sh", "test.sh"])   # nothing written in the copy (card.html = the card page, shipped)
        print("first-use window build from a plugin copy, no PYTHONPATH: %.1f s" % seconds, file=sys.stderr)
        t = time.monotonic()                                           # and the next ask finds it
        p = subprocess.run(["sh", os.path.join(plugin, "bin", "ghost-fork"), "ask"], cwd="/", env=env, capture_output=True, text=True, timeout=patient(60))
        self.assertEqual(p.stdout.strip(), built)
        self.assertLess(time.monotonic() - t, 5)


FAKE_WINDOW = """\
# a stand-in picker: it must never overlap another one. mkdir is atomic, so a second one at the same time is caught.
D="$GHOST_TEST_DIR"
mkdir "$D/occupied" 2>/dev/null || echo overlap >> "$D/violations"
echo $$ >> "$D/shown"
while [ -e "$D/hold" ]; do sleep 0.05; done      # a test can keep this picker open by creating $D/hold
sleep 0.05
rmdir "$D/occupied" 2>/dev/null
while [ $# -gt 0 ]; do [ "$1" = "--touch" ] && touch "$2"; shift; done      # the click: the mouse moved, like the real window
echo '{"chosen": 1, "none": false, "ms_to_pick": 400, "signals": {}}'
"""

STUB = ("from ghost import llm, see\nfrom tests import support\n"
        "llm.call = support.FakeModel()\nsee.render_png = support.fake_render\nllm.call_cap = None\n")


class TestTwentySessions(HermeticCase):
    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        self.dir = os.path.join(self.tmp, "t")
        os.makedirs(self.dir)
        self.state_dir = os.path.join(self.tmp, "ghost_state")
        stub = os.path.join(self.tmp, "stub")
        os.makedirs(stub)
        with open(os.path.join(stub, "sitecustomize.py"), "w") as f:
            f.write(STUB)
        win = os.path.join(self.tmp, "win.sh")
        with open(win, "w") as f:
            f.write(FAKE_WINDOW)
        self.env = _env(self.tmp, PYTHONPATH=stub, GHOST_SHOW_CMD="sh %s" % win, GHOST_TEST_DIR=self.dir, GHOST_STATE=self.state_dir,
                        GHOST_AWAY="120")
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)
        for i, name in enumerate(("a.html", "b.html")):
            with open(os.path.join(self.work, name), "w") as f:
                f.write(page(i + 1))

    def run_bin(self, name, args, stdin=None, timeout=None, **env):
        return subprocess.run([os.path.join(REPO, "bin", name)] + args, cwd=self.work, env=dict(self.env, **env), input=stdin,
                              capture_output=True, text=True, timeout=timeout or patient(240))

    def test_twenty_callers_hooks_and_a_sleep_at_once(self):
        projects = ["same"] * (ASKERS // 2) + ["proj%d" % i for i in range(ASKERS // 2)]
        hook_json = json.dumps({"cwd": self.work, "tool_name": "Write", "tool_input": {"file_path": "/x/y.html", "content": "<p>"},
                                "session_id": "s1", "prompt": "make a page"})
        started = threading.Event()

        def ask(project):
            started.set()
            return self.run_bin("ghost-fork", ["ask", "--project", project, "--question", "q", "--options", "a.html", "b.html"])

        def hook(name):
            started.wait()
            e = dict(self.env, GHOST_HOME=REPO)
            return subprocess.run(["bash", os.path.join(REPO, "hooks", name)], input=hook_json, env=e, capture_output=True, text=True, timeout=patient(60))

        def sleep():
            started.wait()
            time.sleep(patient(1.0))                                   # in the middle of the asks
            return self.run_bin("ghost-sleep", ["run"])

        with concurrent.futures.ThreadPoolExecutor(max_workers=ASKERS + 12) as ex:
            asks = [ex.submit(ask, p) for p in projects]
            hooks = [ex.submit(hook, n) for n in ("fork-nudge.sh", "session-start.sh", "prompt-nudge.sh") * 4]
            slept = ex.submit(sleep)
            ask_results = [f.result() for f in asks]
            hook_results = [f.result() for f in hooks]
            sleep_result = slept.result()

        # no crash: every ask is one JSON line, exit 0, and a pick
        outs = []
        for p in ask_results:
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            out = json.loads(p.stdout)
            self.assertEqual(out["action"], "asked", out)
            outs.append(out)
        self.assertEqual(len({o["fork_id"] for o in outs}), ASKERS)
        for p in hook_results:
            self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sleep_result.returncode, 0, sleep_result.stdout + sleep_result.stderr)
        self.assertEqual(json.loads(sleep_result.stdout).get("action"), None)       # a report, not an error line

        # at most ONE picker at a time, and every ask did show one
        self.assertFalse(os.path.exists(os.path.join(self.dir, "violations")), "two pickers were open at once")
        with open(os.path.join(self.dir, "shown")) as f:
            self.assertEqual(len(f.read().split()), ASKERS)

        # the background learns finish (a real detached step each)
        st = State(self.state_dir)
        deadline = time.monotonic() + patient(90)
        while time.monotonic() < deadline and (fork._pending_ids(st) or len(st.read_jsonl("record.jsonl")) < ASKERS):
            time.sleep(0.2)
        self.assertEqual(fork._pending_ids(st), [])
        self.assertEqual(fork._failed_ids(st), [])

        # no corrupted or half-written state file, no leftover temp files
        for base, _dirs, names in os.walk(self.state_dir):
            for n in names:
                p = os.path.join(base, n)
                self.assertFalse(n.endswith(".tmp"), "left over: " + p)
                if n.endswith(".json"):
                    with open(p) as f:
                        json.load(f)
                elif n.endswith(".jsonl"):
                    with open(p) as f:
                        for line in f:
                            if line.strip():
                                json.loads(line)

        # no lost pick: one fork row and one record row per ask, and the recorded pick is the one the agent was told
        forks = {r["fork_id"]: r for r in st.read_jsonl("forks.jsonl") if r.get("event") == "fork"}
        self.assertEqual(set(forks), {o["fork_id"] for o in outs})
        rec = {r["pick_id"]: r for r in st.read_jsonl("record.jsonl") if r.get("pick_id")}
        for o in outs:
            self.assertEqual(rec[o["fork_id"]]["chosen"], o["chosen"], o)
            self.assertEqual(forks[o["fork_id"]]["chosen"], o["chosen"])
        self.assertEqual(sum(1 for r in forks.values() if r["project"] == "same"), ASKERS // 2)

        # stats with no --project sees every project
        s = json.loads(self.run_bin("ghost-fork", ["stats"]).stdout)
        self.assertEqual(s["forks"], ASKERS)
        self.assertEqual(len(s["projects"]), ASKERS // 2 + 1)
        self.assertEqual(s["projects"][0]["project"], "same")
        self.assertEqual(s["projects"][0]["forks"], ASKERS // 2)

    def later_done(self, timeout=60):
        d = os.path.join(self.state_dir, "later")
        deadline = time.monotonic() + patient(timeout)
        while time.monotonic() < deadline:
            if not os.path.isdir(d) or not [n for n in os.listdir(d) if n.endswith(".json") and not n.endswith(".result.json")]:
                return True
            time.sleep(0.1)
        return False

    def test_a_second_ask_behind_a_busy_picker_goes_away_cleanly(self):
        holder = subprocess.Popen([sys.executable, "-c",
                                   "import fcntl,os,sys,time\nfrom ghost import window\nos.makedirs(window.cache_root(),exist_ok=True)\n"
                                   "fd=os.open(os.path.join(window.cache_root(),'picker.lock'),os.O_CREAT|os.O_RDWR)\n"
                                   "fcntl.flock(fd,fcntl.LOCK_EX)\nprint('held',flush=True)\ntime.sleep(60)\n"],
                                  cwd=REPO, env=dict(self.env, PYTHONPATH=REPO), stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        # Only the ask behind the busy picker has the short wait: any ask that must be answered keeps setUp's long one, or a picker
        # slow to start on a busy Mac is taken for a person who left.
        p = self.run_bin("ghost-fork", ["ask", "--project", "busy", "--question", "q", "--options", "a.html", "b.html"], GHOST_AWAY="1")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["action"], "away")                          # never an error, never a wait on a person who is not there
        self.assertTrue(out["unsure"])
        st = State(self.state_dir)
        self.assertEqual([r for r in st.read_jsonl("forks.jsonl") if r.get("event") == "fork"], [])      # nothing half-saved
        self.assertEqual(fork._pending_ids(st), [])
        holder.kill()                                                    # a killed holder frees the lock at once: the deferred ask is shown
        holder.wait()
        self.run_bin("ghost-fork", ["waiting", "--open"])               # lane 20b review: a timed-out card waits until he opens it
        self.assertTrue(self.later_done(), "the deferred ask was never shown")
        rows = [r for r in st.read_jsonl("forks.jsonl") if r.get("event") == "fork"]
        self.assertEqual([(r["fork_id"], r["late"]) for r in rows], [(out["fork_id"], True)])
        p = self.run_bin("ghost-fork", ["ask", "--project", "busy", "--question", "q", "--options", "a.html", "b.html"])
        self.assertEqual(json.loads(p.stdout)["action"], "asked", p.stdout + p.stderr)

    def test_a_killed_ask_with_its_picker_still_open_keeps_the_lock_until_the_picker_closes(self):
        hold = os.path.join(self.dir, "hold")
        open(hold, "w").close()                                          # the fake picker stays open until this file is removed
        first = subprocess.Popen([os.path.join(REPO, "bin", "ghost-fork"), "ask", "--project", "k", "--question", "q", "--options", "a.html", "b.html"],
                                 cwd=self.work, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(first.wait)
        self.addCleanup(first.stdout.close)
        self.addCleanup(first.stderr.close)
        self.addCleanup(lambda: os.path.exists(hold) and os.remove(hold))
        deadline = time.monotonic() + patient(30)
        while not os.path.exists(os.path.join(self.dir, "shown")) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "shown")), "the first picker never opened")
        first.send_signal(signal.SIGKILL)                                # the ask dies; its picker is still on screen
        first.wait()
        try:
            p = self.run_bin("ghost-fork", ["ask", "--project", "k2", "--question", "q", "--options", "a.html", "b.html"], timeout=patient(25),
                             GHOST_AWAY="1")                             # the short wait is this ask's alone (see the busy-picker test)
        except subprocess.TimeoutExpired:                                # it opened its own picker and is sitting in it
            os.remove(hold)
            self.fail("a second picker opened while the first was still on screen")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout)["action"], "away", "a second picker opened while the first was still on screen: " + p.stdout)
        with open(os.path.join(self.dir, "shown")) as f:
            self.assertEqual(len(f.read().split()), 1)                   # still only the one picker ever opened
        os.remove(hold)                                                  # the first picker closes: the lock frees
        p = self.run_bin("ghost-fork", ["ask", "--project", "k3", "--question", "q", "--options", "a.html", "b.html"])
        self.assertEqual(json.loads(p.stdout)["action"], "asked", p.stdout + p.stderr)
        self.run_bin("ghost-fork", ["waiting", "--open"])               # lane 20b review: a timed-out card waits until he opens it
        self.assertTrue(self.later_done(), "the deferred k2 ask was never shown")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "violations")), "two pickers were open at once")


class TestStatsAll(ForkBase):
    def test_no_project_summarises_every_project(self):
        out = fork.stats_all(self.state)
        self.assertEqual(out["projects"], [])
        self.assertIn("no forks", out["hint"])
        for pr, act in (("a", "asked"), ("a", "act"), ("b", "none")):
            self.state.append_jsonl(fork.FORKS, {"event": "fork", "fork_id": "%s-%s-%d" % (pr, act, time.time_ns()), "project": pr, "action": act})
        out = fork.stats_all(self.state)
        self.assertEqual([(p["project"], p["forks"], p["asked"], p["acted"]) for p in out["projects"]], [("a", 2, 1, 1), ("b", 1, 1, 0)])
        self.assertEqual(out["forks"], 3)
        self.assertIn("--project", out["hint"])


class TestPluginIcon(unittest.TestCase):
    """The manifest points at a real icon, and `claude plugin validate --strict` agrees: no ICON_MISSING finding with it, one without it."""

    def findings(self, root):
        p = subprocess.run(["claude", "plugin", "validate", root, "--strict", "--json"], capture_output=True, text=True, timeout=patient(120))
        return [f["code"] for f in (json.loads(p.stdout).get("directory") or {}).get("findings") or []]

    def test_plugin_json_names_a_square_png_in_range(self):
        with open(os.path.join(REPO, ".claude-plugin", "plugin.json")) as f:
            rel = json.load(f)["icon"]
        path = os.path.join(REPO, rel)
        with open(path, "rb") as f:
            head = f.read(24)
        self.assertEqual(head[:8], b"\x89PNG\r\n\x1a\n")
        w, h = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        self.assertEqual(w, h)
        self.assertTrue(512 <= w <= 2048, w)
        self.assertLess(os.path.getsize(path), 2 * 1024 * 1024)

    @unittest.skipUnless(shutil.which("claude"), "claude is not on PATH")
    def test_strict_validate_flags_no_icon_and_is_clean_with_it(self):
        tmp = tempfile.mkdtemp(prefix="ghost-icon-")
        self.addCleanup(shutil.rmtree, tmp, True)
        copy = os.path.join(tmp, "plugin")
        for folder in (".claude-plugin", "bin", "hooks", "skills"):
            shutil.copytree(os.path.join(REPO, folder), os.path.join(copy, folder), ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("README.md", "LICENSE"):
            shutil.copy(os.path.join(REPO, name), copy)
        self.assertEqual(self.findings(copy), [])                       # as shipped: no finding at all (only the allowed bin/ warning)
        os.remove(os.path.join(copy, ".claude-plugin", "icon.png"))
        manifest = os.path.join(copy, ".claude-plugin", "plugin.json")
        with open(manifest) as f:
            m = json.load(f)
        del m["icon"]
        with open(manifest, "w") as f:
            json.dump(m, f)
        self.assertEqual(self.findings(copy), ["ICON_MISSING"])         # the same plugin without the icon: the warning is back


if __name__ == "__main__":
    unittest.main()
