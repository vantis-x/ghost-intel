"""Lane 15: a late pick wakes the agent that asked, by itself (hooks/stop-wake.sh + ghost/wake.py).

Every test runs the real hook script as a real process, against a throwaway state folder and a made-up session transcript.
No Claude, no window, no model call. The picks are written into the state folder the way `ghost-fork later-run` writes them.
Run one file: python3 -m tests.test_wake
"""
import json, os, re, subprocess, sys, time, unittest

from tests.support import REPO, HermeticCase, patient
from ghost import fork, wake
from ghost.state import State

HOOK = os.path.join(REPO, "hooks", "stop-wake.sh")


def ask_call(tool_id, command="ghost-fork ask --project alpha --question 'Which hero?' a.html b.html", name="Bash"):
    """One transcript line: the assistant calls a tool (Claude Code writes the call and its result as two separate lines)."""
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tool_id, "name": name, "input": {"command": command}}]}})


def result_line(tool_id, text, as_blocks=False):
    content = [{"type": "text", "text": text}] if as_blocks else text
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": content}]}})


def away_json(fork_id):
    out = {"action": "away", "chosen": 1, "chosen_path": "/w/b.html", "unsure": True, "later": fork_id, "fork_id": fork_id,
           "why": "the person is away; go on with option 1, marked UNSURE. The pick comes back later as a change to apply: "
                  "ghost-fork later --fork-id %s" % fork_id}
    return json.dumps(out)


def away_line(fork_id, question="Which hero?", as_blocks=False):
    """What a `ghost-fork ask` that came back away leaves in the transcript: the Bash call, then its tool result (two lines)."""
    tid = "toolu_" + fork_id
    return ask_call(tid) + "\n" + result_line(tid, away_json(fork_id), as_blocks)


class WakeCase(HermeticCase):
    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        self.state_dir = os.path.join(self.tmp, "ghost_state")
        self.state = State(self.state_dir)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GHOST_") and k != "PYTHONPATH"}
        self.env.update(HOME=os.path.join(self.tmp, "home"), TMPDIR=self.tmp, GHOST_STATE=self.state_dir, GHOST_WAKE_POLL="0.1",
                        PYTHONDONTWRITEBYTECODE="1", GHOST_AUTOSEED="0")
        self.procs = []
        self.addCleanup(self._reap)

    def _reap(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.communicate()

    # ---- state helpers
    def ask_waiting(self, fork_id):
        """the ask is kept for the person (what an away answer leaves behind)"""
        self.state.write_json("later/%s.json" % fork_id, {"fork_id": fork_id, "project": "alpha", "question": "Which hero?"})

    def pick_arrives(self, fork_id, change=True):
        self.state.write_json("later/%s.result.json" % fork_id, {"fork_id": fork_id, "project": "alpha", "question": "Which hero?",
                                                                 "change": change, "chosen": 0, "chosen_path": "/w/a.html"})
        try:
            os.remove(self.state.path("later/%s.json" % fork_id))
        except FileNotFoundError:
            pass

    def result(self, fork_id):
        return self.state.read_json("later/%s.result.json" % fork_id, None)

    def transcript(self, name, lines):
        p = os.path.join(self.tmp, name + ".jsonl")
        with open(p, "w") as f:
            f.write("\n".join(lines) + "\n")
        return p

    def wake_dir(self):
        d = os.path.join(self.state_dir, "wake")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    # ---- running the hook
    def hook_input(self, session, transcript):
        return json.dumps({"session_id": session, "transcript_path": transcript, "cwd": self.tmp, "hook_event_name": "Stop",
                           "stop_hook_active": False, "last_assistant_message": "done"})

    def start(self, session, transcript, **env):
        e = dict(self.env, **env)
        self.n = getattr(self, "n", 0) + 1
        inp = os.path.join(self.tmp, "in-%d.json" % self.n)
        with open(inp, "w") as f:
            f.write(self.hook_input(session, transcript))
        with open(inp) as stdin:
            p = subprocess.Popen(["bash", HOOK], stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e, text=True)
        self.procs.append(p)
        return p

    def run_hook(self, session, transcript, timeout=20, **env):
        p = self.start(session, transcript, **env)
        out, err = p.communicate(timeout=patient(timeout))
        return p.returncode, out, err

    def wait_for(self, cond, seconds=10):
        end = time.time() + patient(seconds)
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.05)
        return cond()


class TestShape(unittest.TestCase):
    """finish line 1: the hook entry has the shape Impeccable writes (MAP.md: Stop, background, asyncRewake, timeout 86400) and
    the shape the Claude Code hooks docs (https://code.claude.com/docs/en/hooks.md, read 2026-12-11) describe: `async` and
    `asyncRewake` are command-hook fields, asyncRewake wakes the session on exit code 2 and shows stderr (else stdout) to Claude,
    and `timeout` is still enforced on an asyncRewake hook, so it must be long."""

    def entry(self):
        with open(os.path.join(REPO, "hooks", "hooks.json")) as f:
            cfg = json.load(f)
        stops = cfg["hooks"]["Stop"]
        self.assertEqual(len(stops), 1)
        self.assertEqual(len(stops[0]["hooks"]), 1)
        return stops[0]["hooks"][0]

    def test_1_stop_entry_runs_in_the_background_and_wakes_on_exit_2_with_a_long_timeout(self):
        e = self.entry()
        self.assertEqual(e["type"], "command")
        self.assertIs(e["async"], True)
        self.assertIs(e["asyncRewake"], True)
        self.assertGreaterEqual(e["timeout"], 43200)
        self.assertIn('${CLAUDE_PLUGIN_ROOT}/hooks/stop-wake.sh', e["command"])

    def test_1_the_command_hands_exit_2_through_and_never_swallows_it(self):
        """`bash x || exit 0` (the other hooks' habit) would turn the wake code 2 into 0: this entry must not do that."""
        cmd = self.entry()["command"]
        self.assertNotIn("|| exit 0", cmd)
        root = os.path.join(REPO)
        stub = os.path.join(os.path.dirname(root), "never-exists")
        for code, want in ((2, 2), (0, 0), (1, 0), (7, 0)):
            script = "exit %d" % code
            run = cmd.replace('bash "${CLAUDE_PLUGIN_ROOT}/hooks/stop-wake.sh"', "sh -c '%s'" % script)
            self.assertNotEqual(run, cmd)
            self.assertEqual(subprocess.run(["sh", "-c", run], capture_output=True).returncode, want, (code, stub))

    def test_1_the_other_hooks_are_untouched(self):
        with open(os.path.join(REPO, "hooks", "hooks.json")) as f:
            cfg = json.load(f)
        self.assertEqual(sorted(cfg["hooks"]), ["PreToolUse", "SessionStart", "Stop", "UserPromptSubmit"])
        self.assertNotIn("async", cfg["hooks"]["SessionStart"][0]["hooks"][0])


class TestTranscriptReading(unittest.TestCase):
    def test_finds_the_fork_ids_of_this_sessions_away_answers_only(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.jsonl")
            other = json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "x", "content": json.dumps({"action": "pick", "chosen": 1, "fork_id": "fSKIP-1"})}]}})
            quoted = json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "I will run ghost-fork later --fork-id fNOT-REAL-9 soon"}]}})
            bad = away_line("../../etc/passwd")
            with open(p, "w") as f:
                f.write("\n".join([away_line("f20261211-aaaaaa"), other, "not json at all ghost-fork later --fork-id", quoted, bad,
                                   away_line("f20261211-bbbbbb", as_blocks=True), away_line("f20261211-aaaaaa")]) + "\n")
            self.assertEqual(wake.away_fork_ids(p), ["f20261211-aaaaaa", "f20261211-bbbbbb"])
            self.assertEqual(wake.away_fork_ids(os.path.join(d, "missing.jsonl")), [])

    def test_state_folder_matches_ghost_fork(self):
        for env in ({}, {"GHOST_STATE": "/x/y"}, {"GHOST_STATE": "  "}):
            old = {k: os.environ.pop(k, None) for k in ("GHOST_STATE",)}
            try:
                os.environ.update(env)
                self.assertEqual(wake.state_folder(), fork.state_folder())
            finally:
                os.environ.pop("GHOST_STATE", None)
                os.environ.update({k: v for k, v in old.items() if v is not None})
        self.assertEqual(wake.LATER, fork.LATER)


class TestWake(WakeCase):
    def test_2_no_late_pick_pending_exits_0_at_once_and_writes_nothing(self):
        t = self.transcript("plain", [json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}})])
        t0 = time.time()
        code, out, err = self.run_hook("s1", t)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertLess(time.time() - t0, 2)
        self.assertFalse(os.path.exists(os.path.join(self.state_dir, "wake")))          # not even a folder

    def test_2_an_away_answer_whose_pick_was_already_read_is_not_pending(self):
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        later = subprocess.run([os.path.join(REPO, "bin", "ghost-fork"), "later", "--fork-id", "f1-aaaaaa"], env=self.env,
                               capture_output=True, text=True)
        self.assertEqual(json.loads(later.stdout)["picks"][0]["fork_id"], "f1-aaaaaa")      # the agent read it itself
        t = self.transcript("read", [away_line("f1-aaaaaa")])
        code, out, err = self.run_hook("s1", t, timeout=5)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertEqual(self.wake_dir(), [])

    def test_2_an_away_answer_the_state_does_not_know_is_not_pending(self):
        t = self.transcript("ghost", [away_line("f9-zzzzzz")])
        self.assertEqual(self.run_hook("s1", t, timeout=5)[0], 0)

    def test_1_the_late_pick_arrives_and_the_hook_exits_2_with_the_change_as_its_message(self):
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        p = self.start("sessA", t)
        self.assertTrue(self.wait_for(lambda: self.wake_dir()), "the hook never began waiting")
        time.sleep(patient(0.4))
        self.assertIsNone(p.poll(), "woke before any pick")
        self.pick_arrives("f1-aaaaaa")
        out, err = p.communicate(timeout=patient(10))
        self.assertEqual(p.returncode, 2)
        self.assertIn("f1-aaaaaa", err)
        self.assertIn("/w/a.html", err)
        self.assertIn("change", err)
        self.assertNotIn("—", err)                                      # no em dash in text a person or agent reads
        self.assertTrue(self.result("f1-aaaaaa")["delivered_at"])            # handed over once, through ghost-fork later
        self.assertEqual(self.wake_dir(), [])                                # nothing left behind

    def test_1_a_pick_that_arrived_during_the_turn_wakes_at_once(self):
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        code, out, err = self.run_hook("sessA", t, timeout=10)
        self.assertEqual(code, 2)
        self.assertIn("/w/a.html", err)

    def test_3_a_pick_wakes_only_the_session_that_asked(self):
        self.ask_waiting("fA-aaaaaa")
        self.ask_waiting("fB-bbbbbb")
        ta = self.transcript("a", [away_line("fA-aaaaaa")])
        tb = self.transcript("b", [away_line("fB-bbbbbb")])
        pa, pb = self.start("sessA", ta), self.start("sessB", tb)
        self.assertTrue(self.wait_for(lambda: len(self.wake_dir()) >= 4))     # one lock + one list per session
        self.pick_arrives("fA-aaaaaa")
        out, err = pa.communicate(timeout=patient(10))
        self.assertEqual(pa.returncode, 2)
        self.assertIn("fA-aaaaaa", err)
        self.assertNotIn("fB-bbbbbb", err)
        time.sleep(patient(0.5))
        self.assertIsNone(pb.poll(), "B was woken by A's pick")
        self.assertIsNone((self.result("fB-bbbbbb") or {}).get("delivered_at"))
        self.pick_arrives("fB-bbbbbb")
        out, err = pb.communicate(timeout=patient(10))
        self.assertEqual(pb.returncode, 2)
        self.assertIn("fB-bbbbbb", err)
        self.assertNotIn("fA-aaaaaa", err)

    def test_3_a_session_with_no_away_answer_of_its_own_is_never_woken_by_anothers_pick(self):
        self.ask_waiting("fA-aaaaaa")
        self.pick_arrives("fA-aaaaaa")                                       # A's pick is sitting there
        t = self.transcript("other", [json.dumps({"type": "user", "message": {"role": "user", "content": "hello"}})])
        self.assertEqual(self.run_hook("sessB", t, timeout=5)[0], 0)
        self.assertIsNone(self.result("fA-aaaaaa").get("delivered_at"))

    def test_1_a_second_stop_in_the_same_session_adds_its_ask_to_the_one_waiting_hook(self):
        self.ask_waiting("f1-aaaaaa")
        self.ask_waiting("f2-bbbbbb")
        p1 = self.start("sessA", self.transcript("t1", [away_line("f1-aaaaaa")]))
        self.assertTrue(self.wait_for(lambda: self.wake_dir()))
        code, out, err = self.run_hook("sessA", self.transcript("t2", [away_line("f1-aaaaaa"), away_line("f2-bbbbbb")]), timeout=10)
        self.assertEqual((code, out, err), (0, "", ""))                       # one waiter per session: the second leaves at once
        self.pick_arrives("f2-bbbbbb")                                       # the waiter now also watches the second ask
        out, err = p1.communicate(timeout=patient(10))
        self.assertEqual(p1.returncode, 2)
        self.assertIn("f2-bbbbbb", err)

    def test_4_a_dead_session_leaves_nothing_behind(self):
        """The agent's own process dies: its wait gives up and its files go."""
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        inp = os.path.join(self.tmp, "stdin.json")
        with open(inp, "w") as f:
            f.write(self.hook_input("sessA", t))
        pidfile = os.path.join(self.tmp, "hook.pid")
        parent = subprocess.Popen(["sh", "-c", 'bash "%s" < "%s" >/dev/null 2>&1 & echo $! > "%s"; wait' % (HOOK, inp, pidfile)],
                                  env=self.env)
        self.procs.append(parent)
        self.assertTrue(self.wait_for(lambda: os.path.exists(pidfile) and self.wake_dir()))
        with open(pidfile) as f:
            pid = int(f.read())
        os.kill(pid, 0)                                                      # alive and waiting
        parent.kill()
        parent.wait()
        self.assertTrue(self.wait_for(lambda: not self._alive(pid), 15), "the wait did not give up after its session died")
        self.assertEqual(self.wake_dir(), [])
        self.assertIsNone((self.state.read_json("later/f1-aaaaaa.json", None) or {}).get("delivered_at"))   # the ask itself stays

    def _alive(self, pid):
        try:
            os.kill(pid, 0)
            r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
            return bool(r) and not r.startswith("Z")
        except OSError:
            return False

    def test_4_the_wait_gives_up_after_its_limit_and_cleans_up(self):
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        t0 = time.time()
        code, out, err = self.run_hook("sessA", t, timeout=20, GHOST_WAKE_LIMIT="1")
        self.assertEqual((code, out), (0, ""))
        self.assertLess(time.time() - t0, 10)
        self.assertEqual(self.wake_dir(), [])

    def test_4_an_ask_that_was_dropped_unanswered_ends_the_wait(self):
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        p = self.start("sessA", t)
        self.assertTrue(self.wait_for(lambda: self.wake_dir()))
        os.remove(self.state.path("later/f1-aaaaaa.json"))                   # a day passed, nobody answered: ghost-fork dropped it
        out, err = p.communicate(timeout=patient(10))
        self.assertEqual((p.returncode, out), (0, ""))
        self.assertEqual(self.wake_dir(), [])

    def test_4_files_left_by_a_killed_wait_are_swept_by_the_next_one(self):
        os.makedirs(os.path.join(self.state_dir, "wake"))
        for name in ("old.lock", "old.ids"):
            path = os.path.join(self.state_dir, "wake", name)
            with open(path, "w") as f:
                f.write("f0-oldold\n")
            os.utime(path, (time.time() - 7200, time.time() - 7200))
        fresh = os.path.join(self.state_dir, "wake", "new.ids")
        with open(fresh, "w") as f:
            f.write("f0-newnew\n")
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        self.run_hook("sessA", self.transcript("a", [away_line("f1-aaaaaa")]), timeout=10)
        self.assertEqual(self.wake_dir(), ["new.ids"])                       # the old pair went, the young file stayed

    def test_5_ghost_wake_0_turns_it_off_and_ghost_fork_later_works_as_before(self):
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        t0 = time.time()
        code, out, err = self.run_hook("sessA", t, timeout=5, GHOST_WAKE="0")
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertLess(time.time() - t0, 2)
        self.assertEqual(self.wake_dir(), [])
        self.assertIsNone(self.result("f1-aaaaaa").get("delivered_at"))      # untouched
        later = subprocess.run([os.path.join(REPO, "bin", "ghost-fork"), "later", "--fork-id", "f1-aaaaaa"], env=self.env,
                               capture_output=True, text=True)
        pick = json.loads(later.stdout)["picks"][0]
        self.assertEqual((pick["fork_id"], pick["chosen_path"]), ("f1-aaaaaa", "/w/a.html"))

    def test_a_session_id_that_is_not_safe_never_becomes_a_file_name(self):
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        code, out, err = self.run_hook("../../evil", t, timeout=5)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(self.wake_dir(), [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.lock")))

    def test_broken_input_exits_0(self):
        for raw in ("", "not json", "{}", '{"session_id": "s", "transcript_path": "/nope"}'):
            p = subprocess.run(["bash", HOOK], input=raw, capture_output=True, text=True, env=self.env, timeout=patient(10))
            self.assertEqual((p.returncode, p.stdout), (0, ""), raw)


class TestOutsideReview(WakeCase):
    """Lane 15b: one failing-first test per finding of the outside review (handoffs/ghost-intel-briefs/lane-15-neon-REVIEW.md)."""

    def _env_patch(self, **kv):
        old = {k: os.environ.get(k) for k in kv}
        os.environ.update(kv)

        def back():
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.addCleanup(back)

    # ---- finding 1: handoff and sweep races drop pending ids
    def test_f1_a_stop_that_wins_the_lock_after_the_finishing_waiter_watches_its_own_ids(self):
        """Waiter 1 is finishing: it holds the lock, then deletes the list and the lock. A second Stop appended its ids to that list
        and retried for the lock; it won it with an empty list (the old waiter had deleted the file) and quit at once."""
        import threading
        self._env_patch(GHOST_WAKE_POLL="0.05", GHOST_WAKE_LIMIT="5")
        self.ask_waiting("f2-bbbbbb")
        wdir = os.path.join(self.state_dir, "wake")
        os.makedirs(wdir)
        lock, ids = os.path.join(wdir, "sessA.lock"), os.path.join(wdir, "sessA.ids")
        held = wake._try_lock(lock)
        with open(ids, "w") as f:
            f.write("f1-aaaaaa\n")

        def finishing_waiter():
            time.sleep(0.25)
            for p in (ids, lock):
                os.remove(p)
            os.close(held)
        th = threading.Thread(target=finishing_waiter)
        th.start()
        threading.Timer(0.8, self.pick_arrives, ("f2-bbbbbb",)).start()
        t0 = time.time()
        code, text = wake.wait(self.state_dir, "sessA", ["f2-bbbbbb"])
        th.join()
        self.assertEqual(code, 2)
        self.assertIn("f2-bbbbbb", text)
        self.assertGreaterEqual(time.time() - t0, 0.6, "it quit before the pick arrived")

    def test_f1_the_sweep_leaves_a_fresh_ids_file_next_to_a_stale_lock(self):
        wdir = os.path.join(self.state_dir, "wake")
        os.makedirs(wdir)
        lock, ids = os.path.join(wdir, "sessA.lock"), os.path.join(wdir, "sessA.ids")
        open(lock, "w").close()
        os.utime(lock, (time.time() - 700, time.time() - 700))
        with open(ids, "w") as f:
            f.write("fA-fresh\n")                                       # session A wrote this a moment ago
        wake._sweep(wdir, "sessB")
        self.assertTrue(os.path.exists(ids), "the sweep deleted a fresh list")

    def test_f1_the_sweep_still_removes_a_pair_that_is_stale_on_both_files(self):
        wdir = os.path.join(self.state_dir, "wake")
        os.makedirs(wdir)
        for n in ("old.lock", "old.ids"):
            path = os.path.join(wdir, n)
            open(path, "w").close()
            os.utime(path, (time.time() - 700, time.time() - 700))
        wake._sweep(wdir, "sessB")
        self.assertEqual(os.listdir(wdir), [])

    # ---- finding 2: a corrupt or undeliverable result file must not spin
    def test_f2_an_unreadable_or_empty_result_file_is_not_a_pick(self):
        for name, body in (("corrupt", "{corrupt"), ("empty", ""), ("braces", "{}"), ("list", "[1]")):
            fid = "f1-" + name
            path = self.state.path("later/%s.result.json" % fid)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(body)
            self.assertEqual(wake.status(self.state_dir, fid), "gone", name)

    def test_f2_the_hook_does_not_spin_ghost_fork_on_a_corrupt_result(self):
        spy = os.path.join(self.tmp, "spy-count")
        self.ask_waiting("f1-bad")
        path = self.state.path("later/f1-bad.result.json")
        with open(path, "w") as f:
            f.write("{corrupt")
        t = self.transcript("a", [away_line("f1-bad")])
        t0 = time.time()
        code, out, err = self.run_hook("sessA", t, timeout=20, GHOST_WAKE_POLL="0.1", GHOST_WAKE_LIMIT="3")
        self.assertEqual((code, out), (0, ""))
        self.assertLess(time.time() - t0, 1.5, "it waited out the limit on a file that can never be delivered")
        self.assertEqual(self.wake_dir(), [])
        self.assertFalse(os.path.exists(spy))

    def test_f2_a_delivery_that_keeps_failing_is_given_up_after_a_few_tries(self):
        self._env_patch(GHOST_WAKE_POLL="0.02", GHOST_WAKE_LIMIT="5")
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")                                   # a valid, unread pick that ghost-fork cannot hand over
        calls = []
        real = wake.deliver
        wake.deliver = lambda root, ready, session: calls.append(list(ready)) or []
        self.addCleanup(setattr, wake, "deliver", real)
        t0 = time.time()
        code, text = wake.wait(self.state_dir, "sessA", ["f1-aaaaaa"])
        self.assertEqual(code, 0)
        self.assertLessEqual(len(calls), 5, "ghost-fork was started %d times" % len(calls))
        self.assertLess(time.time() - t0, 2)

    # ---- finding 3: python's own exit 2 must never wake the session
    def test_f3_a_python_that_exits_2_by_itself_does_not_wake(self):
        fake = os.path.join(self.tmp, "fakepy")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\necho 'usage: fakepy script' >&2\nexit 2\n")
        os.chmod(fake, 0o755)
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        self.ask_waiting("f1-aaaaaa")
        code, out, err = self.run_hook("sessA", t, timeout=10, GHOST_PYTHON=fake)
        self.assertEqual(code, 0)

    def test_f3_an_unreadable_wake_script_does_not_wake(self):
        if os.geteuid() == 0:
            self.skipTest("root reads any file")
        home = os.path.join(self.tmp, "plug")
        os.makedirs(os.path.join(home, "hooks"))
        os.makedirs(os.path.join(home, "ghost"))
        for rel in ("hooks/stop-wake.sh", "ghost/wake.py"):
            with open(os.path.join(REPO, rel)) as src, open(os.path.join(home, rel), "w") as dst:
                dst.write(src.read())
        os.chmod(os.path.join(home, "ghost", "wake.py"), 0)
        self.addCleanup(os.chmod, os.path.join(home, "ghost", "wake.py"), 0o644)
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        p = self.start("sessA", t, GHOST_HOME=home)
        p.communicate(timeout=patient(10))
        self.assertEqual(p.returncode, 0)

    def test_f3_wake_py_uses_its_own_code_for_a_wake(self):
        self.assertNotIn(wake.WAKE_CODE, (0, 1, 2))

    # ---- finding 4: read only the results of the agent's own Bash ghost-fork calls, every line of them
    def test_f4_every_away_answer_in_a_busy_transcript_is_found(self):
        plan = result_line("tu_plan", json.dumps({"action": "plan", "forks": 3}))
        lines = [ask_call("tu_plan", "ghost-fork plan --project alpha"), plan,
                 ask_call("tu_second"), result_line("tu_second", away_json("f1-second")),
                 ask_call("tu_prefixed"), result_line("tu_prefixed", "note: rendered {hero} variant\n" + away_json("f2-prefixed")),
                 ask_call("tu_two", "ghost-fork ask --a 1; ghost-fork ask --b 2"),
                 result_line("tu_two", away_json("f3-first") + "\n" + away_json("f4-second"))]
        p = self.transcript("busy", lines)
        self.assertEqual(wake.away_fork_ids(p), ["f1-second", "f2-prefixed", "f3-first", "f4-second"])

    def test_f4_another_tools_output_that_quotes_an_away_answer_is_not_ours(self):
        quoted = result_line("tu_read", "1\u2192" + away_json("fA-stolen"))
        lines = [ask_call("tu_read", "/tmp/sessionA.log", name="Read"), quoted,
                 ask_call("tu_cat", "cat /tmp/sessionA.log"), result_line("tu_cat", away_json("fA-cat"))]
        self.assertEqual(wake.away_fork_ids(self.transcript("b", lines)), [])

    def test_f4_a_session_that_only_read_anothers_log_never_takes_its_pick(self):
        self.ask_waiting("fA-stolen")
        self.pick_arrives("fA-stolen")
        lines = [ask_call("tu_read", "/tmp/sessionA.log", name="Read"), result_line("tu_read", away_json("fA-stolen"))]
        code, out, err = self.run_hook("sessB", self.transcript("b", lines), timeout=10)
        self.assertEqual(code, 0)
        self.assertIsNone(self.result("fA-stolen").get("delivered_at"))

    # ---- finding 5: ~ and JSON escapes in paths
    def _paths_case(self, directory, **env):
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, "t.jsonl")
        with open(path, "w") as f:
            f.write(away_line("f1-aaaaaa") + "\n")
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        return self.run_hook("sessA", path, timeout=10, **env)[0]

    def test_f5_a_path_with_non_ascii_letters(self):
        self.assertEqual(self._paths_case(os.path.join(self.tmp, "caf\u00e9")), 2)

    def test_f5_a_path_with_quotes(self):
        self.assertEqual(self._paths_case(os.path.join(self.tmp, 'my "app"')), 2)

    def test_f5_a_path_with_a_backslash(self):
        self.assertEqual(self._paths_case(os.path.join(self.tmp, "a\\b")), 2)

    def test_f5_a_transcript_path_that_starts_with_a_tilde(self):
        home = self.env["HOME"]
        os.makedirs(home, exist_ok=True)
        with open(os.path.join(home, "t.jsonl"), "w") as f:
            f.write(away_line("f1-aaaaaa") + "\n")
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        self.assertEqual(self.run_hook("sessA", "~/t.jsonl", timeout=10)[0], 2)

    def test_f5_a_ghost_home_that_starts_with_a_tilde(self):
        home = self.env["HOME"]
        os.makedirs(home, exist_ok=True)
        os.symlink(REPO, os.path.join(home, "ghost-copy"))
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        self.assertEqual(self.run_hook("sessA", t, timeout=10, GHOST_HOME="~/ghost-copy")[0], 2)

    # ---- finding 6: a session that is gone must be noticed
    def test_f6_a_wait_started_by_a_parent_that_already_left_exits(self):
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        inp = os.path.join(self.tmp, "stdin6.json")
        with open(inp, "w") as f:
            f.write(self.hook_input("sessA", t))
        pidfile = os.path.join(self.tmp, "hook6.pid")
        e = dict(self.env, GHOST_WAKE_POLL="0.05")
        subprocess.run(["sh", "-c", 'bash "%s" < "%s" >/dev/null 2>&1 & echo $! > "%s"' % (HOOK, inp, pidfile)], env=e, timeout=patient(10))
        self.assertTrue(self.wait_for(lambda: os.path.exists(pidfile) and open(pidfile).read().strip()))
        pid = int(open(pidfile).read())
        self.addCleanup(self._kill, pid)
        self.assertTrue(self.wait_for(lambda: not self._alive6(pid), 8), "the wait stayed alive with no session above it")
        self.assertTrue(self.wait_for(lambda: self.wake_dir() == [], 5))

    def _kill(self, pid):
        for sig in (15, 9):
            try:
                os.kill(pid, sig)
            except OSError:
                pass

    def _alive6(self, pid):
        r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        return bool(r) and not r.startswith("Z")

    def test_f6_a_zombie_session_counts_as_dead(self):
        """The parent was killed but nobody reaped it (a zombie): kill(pid, 0) still says it is there."""
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        inp = os.path.join(self.tmp, "stdin6z.json")
        with open(inp, "w") as f:
            f.write(self.hook_input("sessA", t))
        pidfile = os.path.join(self.tmp, "hook6z.pid")
        parent = subprocess.Popen(["sh", "-c", 'bash "%s" < "%s" >/dev/null 2>&1 & echo $! > "%s"; wait' % (HOOK, inp, pidfile)],
                                  env=dict(self.env, GHOST_WAKE_POLL="0.05"))
        self.procs.append(parent)
        self.assertTrue(self.wait_for(lambda: os.path.exists(pidfile) and self.wake_dir()))
        pid = int(open(pidfile).read())
        self.addCleanup(self._kill, pid)
        parent.kill()                                                    # killed, and not waited for: a zombie
        time.sleep(patient(0.2))
        self.assertTrue(self.wait_for(lambda: not self._alive6(pid), 10), "the wait stayed alive under a zombie parent")

    # ---- finding 7: a superseded pick is ignored
    def test_f7_a_superseded_pick_never_wakes_and_is_stamped_read(self):
        self.ask_waiting("f1-aaaaaa")
        self.state.write_json("later/f1-aaaaaa.result.json", {"fork_id": "f1-aaaaaa", "project": "alpha", "action": "superseded", "change": False,
                                                              "why": "a later refine round already ran after this one: this late answer is ignored, nothing to change"})
        os.remove(self.state.path("later/f1-aaaaaa.json"))
        t0 = time.time()
        code, out, err = self.run_hook("sessA", self.transcript("a", [away_line("f1-aaaaaa")]), timeout=10)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertLess(time.time() - t0, 3)
        self.assertTrue(self.result("f1-aaaaaa").get("delivered_at"))
        self.assertEqual(self.wake_dir(), [])

    def test_f7_a_real_pick_next_to_a_superseded_one_wakes_with_only_the_real_one(self):
        for fid in ("f1-aaaaaa", "f2-bbbbbb"):
            self.ask_waiting(fid)
        self.state.write_json("later/f1-aaaaaa.result.json", {"fork_id": "f1-aaaaaa", "action": "superseded", "change": False})
        os.remove(self.state.path("later/f1-aaaaaa.json"))
        self.pick_arrives("f2-bbbbbb")
        t = self.transcript("a", [away_line("f1-aaaaaa"), away_line("f2-bbbbbb")])
        code, out, err = self.run_hook("sessA", t, timeout=10)
        self.assertEqual(code, 2)
        self.assertIn("f2-bbbbbb", err)
        self.assertNotIn("f1-aaaaaa", err)

    def test_f7_a_superseded_pick_does_not_end_the_wait_for_the_others(self):
        for fid in ("f1-aaaaaa", "f2-bbbbbb"):
            self.ask_waiting(fid)
        t = self.transcript("a", [away_line("f1-aaaaaa"), away_line("f2-bbbbbb")])
        p = self.start("sessA", t)
        self.assertTrue(self.wait_for(lambda: self.wake_dir()))
        self.state.write_json("later/f1-aaaaaa.result.json", {"fork_id": "f1-aaaaaa", "action": "superseded", "change": False})
        os.remove(self.state.path("later/f1-aaaaaa.json"))
        time.sleep(patient(0.6))
        self.assertIsNone(p.poll(), "a superseded pick ended the wait for the other ask")
        self.pick_arrives("f2-bbbbbb")
        out, err = p.communicate(timeout=patient(10))
        self.assertEqual(p.returncode, 2)
        self.assertIn("f2-bbbbbb", err)


def real_stop_command():
    """The Stop command exactly as hooks/hooks.json ships it, with the plugin folder filled in the way Claude Code does."""
    with open(os.path.join(REPO, "hooks", "hooks.json")) as f:
        cmd = json.load(f)["hooks"]["Stop"][0]["hooks"][0]["command"]
    return cmd.replace("${CLAUDE_PLUGIN_ROOT}", REPO)


class TestRound2(WakeCase):
    """Lane 15c: what the second outside review (handoffs/ghost-intel-briefs/lane-15b-neon-REVIEW.md) found still broken."""

    # ---- new 1 (original 2): the retry cap holds while another ask waits
    def _patch_deliver(self):
        calls = []
        real = wake.deliver

        def spy(root, ready, session):
            calls.append(list(ready))
            return real(root, ready, session)
        wake.deliver = spy
        self.addCleanup(setattr, wake, "deliver", real)
        return calls

    def _env_patch(self, **kv):
        old = {k: os.environ.get(k) for k in kv}
        os.environ.update(kv)
        for k, v in old.items():
            self.addCleanup(os.environ.pop, k, None) if v is None else self.addCleanup(os.environ.__setitem__, k, v)

    def test_g1_a_failing_pick_next_to_a_waiting_ask_is_given_up_after_a_few_tries(self):
        self._env_patch(GHOST_WAKE_POLL="0.02", GHOST_WAKE_LIMIT="1.5")
        self.ask_waiting("f1-ro")
        self.pick_arrives("f1-ro")
        self.ask_waiting("f2-wait")
        calls = []
        real = wake.deliver
        wake.deliver = lambda root, ready, session: calls.append(list(ready)) or []
        self.addCleanup(setattr, wake, "deliver", real)
        code, text = wake.wait(self.state_dir, "sessA", ["f1-ro", "f2-wait"])
        self.assertEqual(code, 0)
        self.assertLessEqual(len(calls), wake.FAILS, "the failing pick was handed to ghost-fork %d times" % len(calls))

    def test_g1_the_same_with_the_real_ghost_fork_and_a_read_only_later_folder(self):
        self._env_patch(GHOST_WAKE_POLL="0.05", GHOST_WAKE_LIMIT="1.5")
        self.ask_waiting("f1-ro")
        self.pick_arrives("f1-ro")
        self.ask_waiting("f2-wait")
        later = self.state.path("later")
        os.chmod(later, 0o555)
        self.addCleanup(os.chmod, later, 0o755)
        calls = self._patch_deliver()
        code, text = wake.wait(self.state_dir, "sessA", ["f1-ro", "f2-wait"])
        self.assertEqual(code, 0)
        self.assertLessEqual(len(calls), wake.FAILS, "ghost-fork was started %d times" % len(calls))

    def test_g1_a_given_up_pick_that_a_second_stop_lists_again_is_not_retried(self):
        self._env_patch(GHOST_WAKE_POLL="0.02", GHOST_WAKE_LIMIT="1.5")
        self.ask_waiting("f1-ro")
        self.pick_arrives("f1-ro")
        self.ask_waiting("f2-wait")
        calls = []
        real = wake.deliver
        wake.deliver = lambda root, ready, session: calls.append(list(ready)) or []
        self.addCleanup(setattr, wake, "deliver", real)
        os.makedirs(os.path.join(self.state_dir, "wake"), exist_ok=True)
        with open(os.path.join(self.state_dir, "wake", "sessA.ids"), "w") as f:
            f.write("f1-ro\nf1-ro\nf2-wait\n")
        wake.wait(self.state_dir, "sessA", ["f1-ro", "f2-wait"])
        self.assertLessEqual(len(calls), wake.FAILS)

    # ---- new 2 (original 5): ~ and JSON escapes
    def _own_python(self):
        home = self.env["HOME"]
        os.makedirs(home, exist_ok=True)
        py = os.path.join(home, "my-py")
        with open(py, "w") as f:
            f.write('#!/bin/sh\nexec "%s" "$@"\n' % sys.executable)
        os.chmod(py, 0o755)
        return py

    def test_g2_a_ghost_python_that_starts_with_a_tilde_wakes(self):
        self._own_python()
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        code, out, err = self.run_hook("sessA", t, timeout=15, GHOST_PYTHON="~/my-py")
        self.assertEqual(code, 2, err)
        self.assertIn("f1-aaaaaa", err)

    def test_g2_deliver_hands_ghost_fork_an_expanded_ghost_python(self):
        self._own_python()
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        self._env_patch(HOME=self.env["HOME"], GHOST_PYTHON="~/my-py")
        picks = wake.deliver(self.state_dir, ["f1-aaaaaa"])
        self.assertEqual([x["fork_id"] for x in picks], ["f1-aaaaaa"])

    def test_g2_a_tilde_and_a_unicode_escape_in_one_transcript_path(self):
        home = self.env["HOME"]
        d = os.path.join(home, "caf\u00e9 \"app\"")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "t.jsonl"), "w") as f:
            f.write(away_line("f1-aaaaaa") + "\n")
        self.ask_waiting("f1-aaaaaa")
        self.pick_arrives("f1-aaaaaa")
        code, out, err = self.run_hook("sessA", "~/caf\u00e9 \"app\"/t.jsonl", timeout=15)
        self.assertEqual(code, 2, err)

    def test_g2_every_escape_through_the_real_stop_command(self):
        for name in ("caf\u00e9", 'my "app"', "a\\b", "sp ace"):
            with self.subTest(name=name):
                d = os.path.join(self.tmp, "esc", name)
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, "t.jsonl"), "w") as f:
                    f.write(away_line("f1-aaaaaa") + "\n")
                self.ask_waiting("f1-aaaaaa")
                self.pick_arrives("f1-aaaaaa")
                inp = os.path.join(self.tmp, "esc-in.json")
                with open(inp, "w") as f:
                    f.write(self.hook_input("sessA", os.path.join(d, "t.jsonl")))
                with open(inp) as stdin:
                    r = subprocess.run(["sh", "-c", real_stop_command()], stdin=stdin, capture_output=True, text=True, env=self.env, timeout=patient(15))
                self.assertEqual(r.returncode, 2, r.stderr)

    # ---- new 3 (original 6): the real Stop command, parent leaves or dies
    def _tree(self, pid):
        """pid and everything below it, from one ps look."""
        rows = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,stat="], capture_output=True, text=True).stdout.splitlines()
        kids, stat = {}, {}
        for r in rows:
            f = r.split()
            if len(f) >= 3:
                kids.setdefault(int(f[1]), []).append(int(f[0]))
                stat[int(f[0])] = f[2]
        out, todo = [], [pid]
        while todo:
            p = todo.pop()
            if p in stat and not stat[p].startswith("Z"):
                out.append(p)
            todo += kids.get(p, [])
        return out

    def _kill_tree(self, pid):
        for p in self._tree(pid):
            for sig in (15, 9):
                try:
                    os.kill(p, sig)
                except OSError:
                    pass

    def _hook_input_file(self, name):
        self.ask_waiting("f1-aaaaaa")
        t = self.transcript("a", [away_line("f1-aaaaaa")])
        inp = os.path.join(self.tmp, name)
        with open(inp, "w") as f:
            f.write(self.hook_input("sessA", t))
        return inp

    def test_g3_the_real_stop_command_started_by_a_parent_that_already_left_exits(self):
        inp = self._hook_input_file("stdin-g3.json")
        pidfile = os.path.join(self.tmp, "g3.pid")
        e = dict(self.env, GHOST_WAKE_POLL="0.05")
        subprocess.run(["sh", "-c", 'sh -c "$CMD" < "%s" >/dev/null 2>&1 & echo $! > "%s"' % (inp, pidfile)],
                       env=dict(e, CMD=real_stop_command()), timeout=patient(10))
        self.assertTrue(self.wait_for(lambda: os.path.exists(pidfile) and open(pidfile).read().strip()))
        pid = int(open(pidfile).read())
        self.addCleanup(self._kill_tree, pid)
        self.assertTrue(self.wait_for(lambda: not self._tree(pid), 8), "the real Stop command stayed alive with no session above it: %s" % self._tree(pid))
        self.assertTrue(self.wait_for(lambda: self.wake_dir() == [], 5))

    def test_g3_the_real_stop_command_under_a_session_that_is_killed(self):
        inp = self._hook_input_file("stdin-g3k.json")
        parent = subprocess.Popen(["sh", "-c", 'sh -c "$CMD" < "%s" >/dev/null 2>&1 & wait' % inp],
                                  env=dict(self.env, GHOST_WAKE_POLL="0.05", CMD=real_stop_command()))
        self.procs.append(parent)
        self.assertTrue(self.wait_for(lambda: any(n.endswith(".lock") for n in self.wake_dir())))
        self.addCleanup(self._kill_tree, parent.pid)
        kids = [p for p in self._tree(parent.pid) if p != parent.pid]
        self.assertTrue(kids)
        parent.kill()                                                    # the session dies, nobody reaps it
        self.assertTrue(self.wait_for(lambda: not [p for p in kids if p in self._tree(p)], 10), "the wait outlived its session")
        self.assertTrue(self.wait_for(lambda: self.wake_dir() == [], 5))

    def test_g3_the_real_stop_command_keeps_waiting_while_its_session_is_alive(self):
        inp = self._hook_input_file("stdin-g3a.json")
        parent = subprocess.Popen(["sh", "-c", 'sh -c "$CMD" < "%s" >/dev/null 2>&1 & wait' % inp],
                                  env=dict(self.env, GHOST_WAKE_POLL="0.05", CMD=real_stop_command()))
        self.procs.append(parent)
        self.addCleanup(self._kill_tree, parent.pid)
        self.assertTrue(self.wait_for(lambda: any(n.endswith(".lock") for n in self.wake_dir())))
        time.sleep(patient(2.5))                                         # longer than the alive check: still waiting, not mistaken for orphaned
        self.assertTrue(any(n.endswith(".lock") for n in self.wake_dir()), "it gave up although its session was alive")

    # ---- new 4: the transcript reader
    def test_g4_ghost_fork_run_through_a_quoted_path_with_spaces(self):
        cmd = '"/opt/plugin cache/ghost-intel/bin/ghost-fork" ask --project alpha a.html b.html'
        lines = [ask_call("tu_q", cmd), result_line("tu_q", away_json("f1-quoted")),
                 ask_call("tu_s", "'/opt/x y/bin/ghost-fork' ask a.html b.html"), result_line("tu_s", away_json("f2-single")),
                 ask_call("tu_c", "cd 'a b' && \"ghost-fork\" ask a.html b.html"), result_line("tu_c", away_json("f3-bare"))]
        self.assertEqual(wake.away_fork_ids(self.transcript("q", lines)), ["f1-quoted", "f2-single", "f3-bare"])

    def test_g4_an_away_answer_after_another_json_object_on_the_same_line(self):
        text = '{"info": "ok"} ' + away_json("f6-sameline")
        self.assertEqual(wake.away_fork_ids(self.transcript("s", [ask_call("tu_1"), result_line("tu_1", text)])), ["f6-sameline"])

    def test_g4_several_objects_and_nested_braces_on_one_line(self):
        text = 'x {"a": {"b": 1}} then {"action": "plan"} and ' + away_json("f7-one") + " " + away_json("f8-two")
        lines = [ask_call("tu_1"), result_line("tu_1", text)]
        self.assertEqual(wake.away_fork_ids(self.transcript("n", lines)), ["f7-one", "f8-two"])

    def test_g4_a_quoted_search_word_is_not_a_call(self):
        """A command that only SEARCHES for or prints the word ghost-fork (another session's log, say) must never make that log's away
        answers ours: the pick would be stolen and stamped delivered."""
        not_calls = ["grep 'ghost-fork' other-session.log", 'grep -rn "ghost-fork later" /tmp/logs', 'echo "ghost-fork"',
                     "grep ghost-fork other-session.log", "rg -n 'ghost-fork ask' ~/logs", "cat other.log | grep \"ghost-fork\"",
                     "echo 'ghost-fork' && cat /tmp/x.log", "cat /tmp/ghost-fork.log", "tail -n 5 ghost-fork",
                     "grep '`ghost-fork`' docs/wake.md", 'echo "run `date`, then ghost-fork later"', "git log --grep='(ghost-fork)'", "grep '$(ghost-fork ask)' docs/wake.md"]
        lines = []
        for n, cmd in enumerate(not_calls):
            lines += [ask_call("tu_%d" % n, cmd), result_line("tu_%d" % n, away_json("fS-%d" % n))]
        self.assertEqual(wake.away_fork_ids(self.transcript("search", lines)), [])

    def test_g4_real_calls_in_every_shape_are_still_calls(self):
        calls = ['ghost-fork ask a.html b.html', '"/opt/plugin cache/bin/ghost-fork" ask a.html b.html', "'/opt/x y/bin/ghost-fork' ask a b",
                 'cd site && ghost-fork ask a b', 'ghost-fork plan; ghost-fork ask a b', 'echo hi | ghost-fork ask a b',
                 'GHOST_STATE=/tmp/s ghost-fork ask a b', 'env GHOST_STATE=/tmp/s /opt/bin/ghost-fork ask a b', 'time ghost-fork ask a b',
                 'x=$(ghost-fork ask a b)', 'echo `ghost-fork ask a b`', "bash -c 'ghost-fork ask a b'", 'echo start\nghost-fork ask a b',
                 'cd "my dir" && "$PLUGIN/bin/ghost-fork" ask a b',
                 'OUT="$(ghost-fork ask a b)"; echo "$OUT"', 'echo "$(/opt/bin/ghost-fork ask a b)"']
        lines = []
        for n, cmd in enumerate(calls):
            lines += [ask_call("tu_%d" % n, cmd), result_line("tu_%d" % n, away_json("fR-%d" % n))]
        self.assertEqual(wake.away_fork_ids(self.transcript("real", lines)), ["fR-%d" % n for n in range(len(calls))])

    # every shape below is also run by a real bash (test_g5_the_verdicts_agree_with_bash): $B is the folder holding ghost-fork
    RUNS = ["if true; then ghost-fork ask a b; fi", "for f in a; do ghost-fork ask a b; done", "while true; do ghost-fork ask; break; done",
            "if ghost-fork ask; then :; fi", "if false; then :; else ghost-fork ask; fi", "! ghost-fork ask", "{ ghost-fork ask; }",
            "(ghost-fork ask)", "case x in x) ghost-fork ask;; esac", "cd .  # go there\nghost-fork ask a b", "# don't\nghost-fork ask",
            'bash "$B/ghost-fork" ask a b', "bash -lc 'ghost-fork ask a b'", 'sh -o errexit -c "ghost-fork ask"', "timeout 600 ghost-fork ask a b",
            "timeout -s KILL 5m ghost-fork ask", "nice -n 5 ghost-fork ask", "nohup ghost-fork ask", "eval 'ghost-fork ask'",
            "cd . && \\\nghost-fork ask a b", "ghost-fork \\\n  ask a b", 'echo "got: $(ghost-fork ask a b)"', 'echo "got: `ghost-fork ask`"',
            'x="a $(echo "$(ghost-fork ask)") b"', "cat <<EOF\ndon't\nEOF\nghost-fork ask a b", "cat <<-'END' >/dev/null\n\tit's\n\tEND\nghost-fork ask",
            "cat <<EOF\n$(ghost-fork ask)\nEOF", "echo $((1<<2))\nghost-fork ask", "2>/dev/null ghost-fork ask", ">out ghost-fork ask",
            "ghost-fork ask 2>&1 | tail -1", "cat < <(ghost-fork ask)", "echo a#b; ghost-fork ask"]
    ONLY_MENTIONS = ["echo \"$(date)\"; grep '$(ghost-fork ask)' other.log", "echo \"a\" 'say \"$(ghost-fork ask)\"'",
                     'echo "it is \'$(date)\' not ghost-fork ask"', "true # then; ghost-fork ask", "echo x # $(ghost-fork ask)",
                     "cat <<'EOF'\nghost-fork ask a b\n$(ghost-fork ask)\nEOF", "cat <<EOF\nghost-fork ask; it's\nEOF",
                     'echo "$(cat <<\'EOF\'\nit\'s: ghost-fork ask\nEOF\n)"', "echo '\nghost-fork ask\n'", "echo \"\nghost-fork ask\n\"",
                     "echo if then ghost-fork ask", "echo do; echo '; ghost-fork ask'", "command -v ghost-fork", "bash -c 'echo ghost-fork'",
                     "bash other.sh ghost-fork", "echo \\$\\(ghost-fork ask\\)", "echo \"\\$(ghost-fork ask)\"", "cat <<< 'ghost-fork ask'",
                     "grep -e x > ghost-fork"]

    def test_g5_real_calls_after_keywords_comments_shells_and_heredocs(self):
        self.assertEqual([c for c in self.RUNS if not wake.runs_ghost_fork(c)], [])

    def test_g5_mentions_in_searches_comments_and_heredoc_text_are_not_calls(self):
        self.assertEqual([c for c in self.ONLY_MENTIONS if wake.runs_ghost_fork(c)], [])

    def test_g5_the_verdicts_agree_with_bash(self):
        """The oracle: run each line in a real bash with a stand-in ghost-fork that leaves a mark."""
        work = os.path.join(self.tmp, "bash-oracle")
        bindir = os.path.join(work, "bin")
        os.makedirs(bindir)
        mark = os.path.join(work, "ran")
        stubs = {"ghost-fork": '#!/bin/sh\necho x >>"%s"\n' % mark,
                 "timeout": '#!/bin/sh\n[ "$1" = -s ] && shift 2\nshift\nexec "$@"\n'}     # macOS has no timeout
        for name, body in stubs.items():
            with open(os.path.join(bindir, name), "w") as f:
                f.write(body)
            os.chmod(os.path.join(bindir, name), 0o755)
        env = dict(self.env, B=bindir, PATH=bindir + os.pathsep + self.env["PATH"])
        for cmd, expected in [(c, True) for c in self.RUNS] + [(c, False) for c in self.ONLY_MENTIONS]:
            with self.subTest(cmd=cmd):
                if os.path.exists(mark):
                    os.remove(mark)
                subprocess.run(["bash", "-c", cmd + "\nwait"], cwd=work, env=env, capture_output=True, timeout=patient(20), stdin=subprocess.DEVNULL)
                self.assertEqual(os.path.exists(mark), expected, "bash disagrees with this test's own expectation")
                if os.path.exists(os.path.join(work, "ghost-fork")):
                    os.remove(os.path.join(work, "ghost-fork"))

    def test_g4_a_plain_word_after_ghost_fork_is_still_not_a_call(self):
        lines = [ask_call("tu_1", "cat ghost-fork.md"), result_line("tu_1", away_json("fA-nope")),
                 ask_call("tu_2", "echo ghost-forks"), result_line("tu_2", away_json("fB-nope"))]
        self.assertEqual(wake.away_fork_ids(self.transcript("w", lines)), [])


if __name__ == "__main__":
    unittest.main()
