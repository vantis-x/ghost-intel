"""Asking a fork (ghost/fork.py ask, the stamp, the wiring, bin/ghost-fork). The window is ALWAYS a fake: no real window, no GUI, no Dock icon."""
import contextlib, io, json, os, re, shutil, signal, subprocess, sys, time, unittest
from tests.support import patient, patient_factor


from tests.support import REPO, ForkBase, FakeWindow, PROJECT, page, click_at
from ghost import dials as dials_mod, fork
from ghost.state import State


class TestAsk(ForkBase):
    def setUp(self):
        super().setUp()
        self.set_sure(40)

    def test_screen_order_comes_from_the_gate_and_every_card_maps_back(self):
        guess_positions, identity = set(), 0
        for pos in (0, 1, 2, 3):
            w = FakeWindow(lambda html, pos=pos: click_at(pos))
            out = self.ask(w)
            shown = self.state.read_jsonl("shown.jsonl")[-1]
            fid = out["fork_id"]
            self.assertEqual(shown["pick_id"], fid)
            order = shown["display_order"]
            self.assertEqual(len(order), 4)
            htmls = [page(d) for d in (1, 2, 3, 4)]
            cards = fork._display(htmls, self.files)                          # what the window shows: framed on what differs (ghost/focus.py)
            self.assertEqual(w.shown[0], [cards[i] for i in order])         # on screen = the gate's display order
            self.assertEqual(out["action"], "asked")
            self.assertEqual(out["chosen"], order[pos])                       # the clicked card, as the agent gave the options
            self.assertEqual(out["chosen_path"], self.files[order[pos]])
            self.assertEqual(self.learned[-1]["chosen"], order[pos])
            self.assertEqual(self.learned[-1]["shown_order"], order)
            guess_positions.add(shown["predicted_position"])
            identity += order == [0, 1, 2, 3]
        for k in range(4, 12):                                               # more forks: the guess must not always sit first
            w = FakeWindow(click_at(0))
            self.ask(w)
            shown = self.state.read_jsonl("shown.jsonl")[-1]
            guess_positions.add(shown["predicted_position"])
            identity += shown["display_order"] == [0, 1, 2, 3]
        # not luck: the gate puts the guess at (forks so far in this project) mod 4, so 12 forks hit every slot exactly 3 times
        self.assertEqual(guess_positions, {0, 1, 2, 3})
        self.assertLess(identity, 12)                                        # the given order is not what the screen follows

    def test_learn_gets_every_signal_from_the_window(self):
        w = FakeWindow(click_at(2))
        out = self.ask(w)
        order = self.state.read_jsonl("shown.jsonl")[-1]["display_order"]
        c = self.learned[-1]
        win = click_at(2)
        self.assertEqual(c["ms_to_pick"], win["ms_to_pick"])
        self.assertEqual(c["source"], "click")
        self.assertEqual(c["action"], "ask")
        self.assertEqual(c["shown_at"], win["shown_at"])
        s = c["signals"]
        for k in ("first_hover_ms", "first_move_ms", "path"):                  # not about card numbers: untouched
            self.assertEqual(s[k], win["signals"][k])
        self.assertEqual(s["mouse_px"], 500.0)                                 # worked out from the path, so the brain's wander weight is live
        for pos, orig in enumerate(order):                                     # per-card numbers moved to the original numbering
            self.assertEqual(s["dwell_ms"][orig], win["signals"]["dwell_ms"][pos])
            self.assertEqual(s["visits"][orig], win["signals"]["visits"][pos])
        self.assertEqual(s["first_hover"], order[2])
        self.assertEqual(s["hover_order"], [order[2]])
        self.assertEqual(out["ms_to_pick"], 4321)

    def test_a_subset_is_shown_only_for_a_sharper_call(self):
        self.set_sure(99, evidence=8)                                          # a sharp call with some evidence -> asks with 2 cards
        w = FakeWindow(click_at(1, cards=2))
        out = self.ask(w)
        self.assertEqual(len(w.shown[0]), 2)
        order = self.state.read_jsonl("shown.jsonl")[-1]["display_order"]
        self.assertEqual(out["chosen"], order[1])
        self.assertEqual(len(self.learned[-1]["signals"]["dwell_ms"]), 4)     # still one slot per original option
        self.assertEqual(self.learned[-1]["signals"]["dwell_ms"][order[1]], 200)
        unshown = [i for i in range(4) if i not in order]
        self.assertTrue(all(self.learned[-1]["signals"]["dwell_ms"][i] == 0 for i in unshown))

    def test_none_of_these_is_learned_and_returns_none(self):
        w = FakeWindow({"chosen": None, "none": True, "ms_to_pick": 900, "hover_order": [], "signals": {"dwell_ms": [0] * 4}})
        out = self.ask(w)
        self.assertEqual((out["action"], out["chosen"], out["chosen_path"]), ("none", None, None))
        self.assertEqual(len(self.learned), 1)
        self.assertIsNone(self.learned[0]["chosen"])
        rows = self.state.read_jsonl("record.jsonl")
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["chosen"])
        self.assertEqual(self.state.read_jsonl(fork.FORKS)[0]["action"], "none")

    def test_question_is_passed_to_the_window(self):
        w = FakeWindow(click_at(0))
        self.ask(w, question="  what the empty list looks like ")
        self.assertEqual(w.question, "what the empty list looks like")

    def test_missing_or_blank_question_is_refused_before_anything_happens(self):
        for q in (None, "", "   "):
            w = FakeWindow(click_at(0))
            args = ["ask", "--project", PROJECT, "--options"] + self.files + ["--state", self.state.root]
            if q is not None:
                args += ["--question", q]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = fork.main(args, runner=w)
            out = json.loads(buf.getvalue())
            self.assertEqual(code, 1)
            self.assertEqual(out["action"], "error")
            self.assertIn("question", out["error"])
            self.assertEqual(w.calls, 0)
        self.assertEqual(self.fake.calls, [])                                  # not even a model call
        self.assertEqual(self.state.read_jsonl(fork.FORKS), [])

    def test_option_count_is_1_to_4(self):
        for files in ([], self.files + [self.files[0]]):
            with self.assertRaises(fork.ForkError):
                self.ask(FakeWindow(click_at(0)), files=files)

    def test_window_failure_learns_and_saves_nothing(self):
        record_before = self.state.read_jsonl("record.jsonl")
        shown_before = self.state.read_jsonl("shown.jsonl")
        # a timed-out window is not a failure any more: it is "away" (the agent goes on with its guess, tests/test_queue.py)
        for bad in (fork.ForkError("the window failed (exit 1): boom"), RuntimeError("crash"), click_at(9), None):
            w = FakeWindow(bad)
            with self.assertRaises(Exception):
                self.ask(w)
            self.assertEqual(self.learned, [])
            self.assertEqual(self.state.read_jsonl("record.jsonl"), record_before)
            self.assertEqual(self.state.read_jsonl(fork.FORKS), [])
            self.assertEqual(self.state.read_jsonl("shown.jsonl"), shown_before)   # no orphan order row from the gate
            self.assertFalse(os.path.exists(self.state.path("journal.json")))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["ask", "--project", PROJECT, "--question", "q", "--options"] + self.files + ["--state", self.state.root],
                             runner=FakeWindow(fork.ForkError("the window did not answer in 300 seconds")))
        out = json.loads(buf.getvalue())
        self.assertEqual((code, out["action"]), (1, "error"))
        self.assertIn("window", out["error"])
        self.assertEqual(self.learned, [])

    def test_the_real_runner_turns_a_hang_or_a_crash_into_a_plain_error(self):
        saved = (os.environ.get("GHOST_SHOW_CMD"), fork.WINDOW_GRACE)
        try:
            fork.WINDOW_GRACE = 0
            os.environ["GHOST_SHOW_CMD"] = "sh -c 'exec sleep 30' ghost"        # a command that never answers; no window, no GUI
            with self.assertRaises(fork.ForkError) as cm:
                fork.default_runner(os.path.join(self.tmp, "m.json"), 1)
            self.assertIn("did not answer", str(cm.exception))
            os.environ["GHOST_SHOW_CMD"] = "sh -c 'echo nope >&2; exit 3' ghost"
            with self.assertRaises(fork.ForkError) as cm:
                fork.default_runner(os.path.join(self.tmp, "m.json"), 5)
            self.assertIn("exit 3", str(cm.exception))
            os.environ["GHOST_SHOW_CMD"] = "sh -c 'echo not-json' ghost"
            with self.assertRaises(fork.ForkError):
                fork.default_runner(os.path.join(self.tmp, "m.json"), 5)
        finally:
            fork.WINDOW_GRACE = saved[1]
            if saved[0] is None:
                os.environ.pop("GHOST_SHOW_CMD", None)
            else:
                os.environ["GHOST_SHOW_CMD"] = saved[0]

    def test_cli_prints_exactly_one_json_object_with_the_agreed_keys(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["ask", "--project", PROJECT, "--question", "q", "--options"] + self.files + ["--state", self.state.root],
                             runner=FakeWindow(click_at(1)))
        out = json.loads(buf.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(set(out), {"action", "chosen", "chosen_path", "fork_id", "sure", "ms_to_pick", "why",
                                    "chance", "chance_low", "wanted_n", "torn_expected"})       # added, nothing renamed


class TestAskStamp(ForkBase):
    """Every `ask` through main() touches the stamp the plug's reminder reads."""

    def setUp(self):
        super().setUp()
        self.set_sure(40)
        self.stamp = os.path.join(self.tmp, fork.ASK_STAMP)

    def run_main(self, window, args=None):
        args = args or ["ask", "--project", PROJECT, "--question", "q", "--options"] + self.files + ["--state", self.state.root]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(args, runner=window)
        return code, json.loads(buf.getvalue())

    def assert_fresh(self):
        self.assertLess(abs(time.time() - os.path.getmtime(self.stamp)), 60)

    def test_stamped_when_asked(self):
        code, out = self.run_main(FakeWindow(click_at(0)))
        self.assertEqual((code, out["action"]), (0, "asked"))
        self.assert_fresh()

    def test_stamped_when_it_acts(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 8)
        code, out = self.run_main(FakeWindow(click_at(0)))
        self.assertEqual((code, out["action"]), (0, "act"))
        self.assert_fresh()

    def test_stamped_on_an_error_and_on_a_bad_command_line(self):
        for args in (None, ["ask", "--bogus"]):
            code, out = self.run_main(FakeWindow(fork.ForkError("the window broke")), args)
            self.assertEqual((code, out["action"]), (1, "error"))
            self.assert_fresh()
            os.remove(self.stamp)

    def test_an_old_stamp_is_renewed_and_it_exists_while_the_window_is_open(self):
        with open(self.stamp, "w"):
            pass
        os.utime(self.stamp, (100, 100))
        seen = []

        def window(html):
            seen.append(os.path.getmtime(self.stamp))
            os.utime(self.stamp, (100, 100))           # the user took longer than the stamp lasts
            return click_at(0)
        self.run_main(FakeWindow(window))
        self.assertGreater(seen[0], 100)
        self.assert_fresh()

    def test_other_commands_leave_no_stamp(self):
        self.run_main(None, ["stats", "--project", PROJECT, "--state", self.state.root])
        self.assertFalse(os.path.exists(self.stamp))

    def test_a_stamp_that_cannot_be_written_never_fails_the_ask(self):
        os.mkdir(self.stamp)                           # a folder in the way
        code, out = self.run_main(FakeWindow(click_at(0)))
        self.assertEqual((code, out["action"]), (0, "asked"))

    def test_the_real_hook_goes_quiet_after_an_ask(self):
        repo = REPO
        hook = os.path.join(repo, "hooks", "fork-nudge.sh")

        def nudge(session):
            stdin = json.dumps({"session_id": session, "tool_name": "Write", "tool_input": {"file_path": "/work/App.tsx"}})
            p = subprocess.run(["bash", hook], input=stdin, env=dict(os.environ, GHOST_NUDGE="1"),   # no GHOST_HOME: the hook finds bin/ next to itself
                               capture_output=True, text=True, timeout=patient(30))
            self.assertEqual(p.returncode, 0, p.stderr)
            return p.stdout
        self.assertIn("additionalContext", nudge("before"))
        self.run_main(FakeWindow(click_at(0)))
        self.assertEqual(nudge("after"), "")


class TestAskWiring(ForkBase):
    def setUp(self):
        super().setUp()
        self.set_sure(99, evidence=8)

    def learn_prompt(self):
        return [p for t, p in self.fake.prompts if t.startswith("learn")][-1]

    def test_a_pick_with_a_subset_shown_never_teaches_about_unshown_options(self):
        w = FakeWindow(click_at(0, cards=2))
        out = self.ask(w)
        self.assertEqual(len(w.shown[0]), 2)
        order = self.state.read_jsonl("shown.jsonl")[-1]["display_order"]
        self.assertEqual(self.learned_shown[-1], order)
        self.assertEqual(len(re.findall(r" beat ", self.learn_prompt())), 1)      # one shown loser, not three
        self.assertEqual(out["chosen"], order[0])

    def test_none_of_these_with_a_subset_shown_rejects_only_the_shown(self):
        w = FakeWindow({"chosen": None, "none": True, "ms_to_pick": 900, "hover_order": [], "signals": {"dwell_ms": [0, 0]}})
        self.ask(w)
        self.assertEqual(len(re.findall(r"The user rejected", self.learn_prompt())), 2)   # 2 shown, not 4

    def test_wander_is_worked_out_from_the_path_when_the_window_sends_none(self):
        self.set_sure(40)
        far = click_at(1)
        far["signals"]["path"] = [[0, 0, 0], [50, 3000, 0], [100, 3000, 4000]]              # 3000 + 4000 px
        self.ask(FakeWindow(far))
        self.assertEqual(self.learned[-1]["signals"]["mouse_px"], 7000.0)
        none = click_at(1)
        none["signals"].pop("path")
        self.ask(FakeWindow(none))
        self.assertNotIn("mouse_px", self.learned[-1]["signals"])

    def test_the_fork_row_failing_after_the_click_was_learned_tells_the_truth(self):
        real = self.state.append_jsonl

        def flaky(rel, obj):
            if rel == fork.FORKS:
                raise OSError("disk full")
            return real(rel, obj)
        self.state.append_jsonl = flaky
        out = self.ask(FakeWindow(click_at(0, cards=2)))
        self.state.append_jsonl = real
        self.assertEqual(out["action"], "asked")                                  # the user's pick still comes back
        self.assertIn("was learned", out["why"])
        self.assertIn("disk full", out["why"])
        self.assertEqual(len(self.learned), 1)
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)           # the click is on record
        self.assertEqual(len(self.state.read_jsonl("shown.jsonl")), 1)            # and its order row was NOT thrown away

    def test_a_timeout_under_one_second_never_becomes_no_timeout(self):
        saved = os.environ.get("GHOST_SHOW_TIMEOUT")
        self.set_sure(40)                          # a call it is unsure of: it always asks, so the window runs every time
        try:
            for val in ("0", "0.2", "-5"):
                os.environ["GHOST_SHOW_TIMEOUT"] = val
                w = FakeWindow(click_at(0, cards=2))
                self.ask(w)
                self.assertGreaterEqual(w.timeouts[0], 1)
            os.environ["GHOST_SHOW_TIMEOUT"] = "42"
            w = FakeWindow(click_at(0, cards=2))
            self.ask(w)
            self.assertEqual(w.timeouts[0], 42)
        finally:
            if saved is None:
                os.environ.pop("GHOST_SHOW_TIMEOUT", None)
            else:
                os.environ["GHOST_SHOW_TIMEOUT"] = saved

    def test_when_the_window_prints_two_lines_the_last_one_is_the_answer(self):
        script = os.path.join(self.tmp, "win.sh")
        with open(script, "w") as f:
            f.write("echo 'starting up'\n"
                    "echo '{\"chosen\": 0, \"none\": false, \"ms_to_pick\": 1, \"signals\": {}}'\n"
                    "echo '{\"chosen\": 1, \"none\": false, \"ms_to_pick\": 77, \"signals\": {}}'\n"
                    "echo ''\n")
        saved = os.environ.get("GHOST_SHOW_CMD")
        os.environ["GHOST_SHOW_CMD"] = "sh %s" % script
        try:
            win = fork.default_runner(os.path.join(self.tmp, "m.json"), 5)
        finally:
            if saved is None:
                os.environ.pop("GHOST_SHOW_CMD", None)
            else:
                os.environ["GHOST_SHOW_CMD"] = saved
        self.assertEqual((win["chosen"], win["ms_to_pick"]), (1, 77))


class TestLauncher(ForkBase):
    """bin/ghost-fork from a folder that is NOT the repo, with relative option paths. The window is a tiny script, the model a stub."""
    def run_launcher(self, args, cwd, extra_env=None, launcher=None):
        env = dict(os.environ, WARMER_CHROME="/usr/bin/false")
        env.update(extra_env or {})
        p = subprocess.run([launcher or os.path.join(REPO, "bin", "ghost-fork")] + args, cwd=cwd, env=env, capture_output=True, text=True, timeout=patient(60))
        return p

    def test_runs_from_any_folder_with_relative_paths_and_returns_absolute_chosen_path(self):
        work = os.path.join(self.tmp, "somewhere", "else")
        os.makedirs(work)
        for i, name in enumerate(("a.html", "b.html")):
            with open(os.path.join(work, name), "w") as f:
                f.write(page(i + 1))
        stub = os.path.join(self.tmp, "stub")
        os.makedirs(stub)
        # stands in for the model and the picture-drawer inside the launched Python. `ghost` and `tests` import because
        # bin/ghost-fork puts the repo first on PYTHONPATH (PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}").
        with open(os.path.join(stub, "sitecustomize.py"), "w") as f:
            f.write("from ghost import llm, see\nfrom tests import support\n"
                    "llm.call = support.FakeModel()\nsee.render_png = support.fake_render\nllm.call_cap = None\n")
        win = os.path.join(self.tmp, "win.sh")
        with open(win, "w") as f:
            f.write("echo '{\"chosen\": 1, \"none\": false, \"ms_to_pick\": 500, \"signals\": {}}'\n")
        p = self.run_launcher(["ask", "--project", "alpha", "--question", "q", "--options", "a.html", "b.html", "--state", os.path.join(self.tmp, "ghost_state_cli")],
                              work, {"PYTHONPATH": stub, "GHOST_SHOW_CMD": "sh %s" % win, "GHOST_LEARN_INLINE": "1"})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        out = json.loads(p.stdout)                                           # exactly one JSON object on stdout
        self.assertEqual(out["action"], "asked")
        self.assertTrue(os.path.isabs(out["chosen_path"]), out["chosen_path"])
        self.assertIn(os.path.realpath(out["chosen_path"]), (os.path.realpath(os.path.join(work, "a.html")), os.path.realpath(os.path.join(work, "b.html"))))
        self.assertEqual(p.stderr, "")

    def test_the_real_command_answers_first_and_a_detached_step_finishes_the_learn_and_exits(self):
        work = os.path.join(self.tmp, "bg")
        os.makedirs(work)
        for i, name in enumerate(("a.html", "b.html")):
            with open(os.path.join(work, name), "w") as f:
                f.write(page(i + 1))
        stub = os.path.join(self.tmp, "stub_bg")
        os.makedirs(stub)
        go = os.path.join(self.tmp, "go")                                     # the learn model call waits until this file exists: no clock involved
        with open(os.path.join(stub, "sitecustomize.py"), "w") as f:
            f.write("import os, time\nfrom ghost import llm, see\nfrom tests import support\n"
                    "_m = support.FakeModel()\n"
                    "def _call(*a, **k):\n    if a[3].startswith('learn'):\n        end = time.time() + support.patient(40)\n"
                    "        while not os.path.exists(%r) and time.time() < end:\n            time.sleep(0.05)\n    return _m(*a, **k)\n"
                    "llm.call = _call\nsee.render_png = support.fake_render\nllm.call_cap = None\n" % go)
        win = os.path.join(self.tmp, "win_bg.sh")
        with open(win, "w") as f:
            f.write("echo '{\"chosen\": 1, \"none\": false, \"ms_to_pick\": 500, \"signals\": {}}'\n")
        state_dir = os.path.join(self.tmp, "ghost_state_bg")
        self.addCleanup(self.stop_detached_learn, go, state_dir)      # runs even when an assertion below fails, before the temp folder goes
        p = self.run_launcher(["ask", "--project", "alpha", "--question", "q", "--options", "a.html", "b.html", "--state", state_dir],
                              work, {"PYTHONPATH": stub, "GHOST_SHOW_CMD": "sh %s" % win})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)            # it returned while the learn is still stuck waiting for `go`
        out = json.loads(p.stdout)
        self.assertEqual(out["action"], "asked")
        st = State(state_dir)
        self.assertFalse(os.path.exists(go))
        self.assertEqual(st.read_jsonl("record.jsonl"), [])                  # so the answer did not wait for the learn
        self.assertEqual(fork._pending_ids(st), [out["fork_id"]])            # and the click was saved
        with open(go, "w") as f:
            f.write("go")
        deadline = time.monotonic() + patient(30)
        while time.monotonic() < deadline and (fork._pending_ids(st) or not st.read_jsonl("record.jsonl")):
            time.sleep(0.2)
        self.assertEqual(fork._pending_ids(st), [])
        self.assertEqual(len(st.read_jsonl("record.jsonl")), 1)              # learned once, by the detached step
        self.assertIsInstance(st.read_jsonl(fork.FORKS)[0]["ms"]["learn"], int)
        for _ in range(int(50 * patient_factor())):                          # the step has exited: no process of it is left
            left = self.detached_learn_pids(state_dir)
            if not left:
                break
            time.sleep(0.1)
        self.assertEqual(left, [])

    @staticmethod
    def detached_learn_pids(state_dir):
        """Process ids of the detached learn step for this test's own state folder (a temp path no other process uses)."""
        out = subprocess.run(["pgrep", "-f", "learn-pending --state " + state_dir], capture_output=True, text=True).stdout
        return [int(x) for x in out.split()]

    def stop_detached_learn(self, go, state_dir):
        """Let a still-waiting learn step go, then end it by its process id if it has not exited within a few seconds."""
        if not os.path.exists(go):
            with open(go, "w") as f:
                f.write("go")
        deadline = time.monotonic() + patient(5)
        while time.monotonic() < deadline and self.detached_learn_pids(state_dir):
            time.sleep(0.1)
        for pid in self.detached_learn_pids(state_dir):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def test_a_bad_import_is_one_json_error_not_a_traceback(self):
        fake_repo = os.path.join(self.tmp, "norepo")
        os.makedirs(os.path.join(fake_repo, "bin"))
        launcher = os.path.join(fake_repo, "bin", "ghost-fork")
        shutil.copy(os.path.join(REPO, "bin", "ghost-fork"), launcher)
        os.chmod(launcher, 0o755)                                            # a repo with no ghost/ package in it
        p = self.run_launcher(["stats", "--project", "x"], self.tmp, launcher=launcher)
        self.assertEqual(p.returncode, 1)
        out = json.loads(p.stdout)
        self.assertEqual(out["action"], "error")
        self.assertIn("could not start", out["error"])
        self.assertNotIn("Traceback", p.stdout + p.stderr)

    def test_a_bad_command_line_is_one_json_error_and_nothing_else(self):
        p = self.run_launcher(["bogus"], self.tmp)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["action"], "error")
        self.assertEqual(p.stderr, "")


class TestTextAndCodeOptions(ForkBase):
    def test_text_and_code_files_are_wrapped_for_the_window_and_map_back(self):
        self.set_sure(40)
        files = []
        for name, body in (("title.txt", "Ship faster"), ("long.md", "One line.\n\nAnother paragraph here."), ("snip.py", "def f(x):\n    return x")):
            p = os.path.join(self.tmp, name)
            with open(p, "w") as f:
                f.write(body)
            files.append(p)
        w = FakeWindow(click_at(0, cards=3))
        out = self.ask(w, files=files, question="the headline")
        self.assertEqual(out["action"], "asked")
        kinds = sorted(dials_mod.kind_of(h) for h in w.shown[0])
        self.assertEqual(kinds, ["code", "text", "text"])
        self.assertTrue(all("<html>" in h for h in w.shown[0]))
        self.assertIn(out["chosen_path"], files)
        self.assertEqual(self.state.read_jsonl(fork.FORKS)[-1]["kinds"], ["text", "text", "code"])


if __name__ == "__main__":
    unittest.main()
