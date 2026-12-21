"""Learning after the answer (ghost/fork.py): the click is saved first, the learn runs after, every click moves the brain before the next fork."""
import os, signal, sys, threading, time, unittest
from tests.support import patient


from tests.support import DialBase, ForkBase, FakeWindow, Spawner, FailOnceWrite, PROJECT, page, click_at, memory_sheet_learned
from ghost import fork, memory as memory_mod


def alive(pid):
    """True while that exact process id still runs (a reaped child is gone)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class TestLearnAfterTheAnswer(ForkBase):
    """The answer comes back as soon as the click is saved; the learn finishes in a background step and counts once."""

    def setUp(self):
        super().setUp()
        self.set_sure(40)
        self.sp = Spawner(self.state)

    def bg(self, window=None, **kw):
        return fork.ask(PROJECT, "q", self.files, self.state, runner=window or FakeWindow(click_at(1)), spawner=self.sp, **kw)

    def test_ask_returns_with_the_click_saved_and_the_learn_not_done_yet(self):
        out = self.bg()
        self.assertEqual(out["action"], "asked")
        self.assertEqual(self.learned, [])                                                       # nothing learned inside ask
        self.assertEqual(self.state.read_jsonl("record.jsonl"), [])
        self.assertEqual(fork._pending_ids(self.state), [out["fork_id"]])                        # the click is saved
        saved = self.state.read_json("pending/%s.json" % out["fork_id"], None)
        self.assertEqual(saved["click"]["chosen"], out["chosen"])
        self.assertEqual(self.sp.ids, [out["fork_id"]])                                          # and the background step was started
        self.assertEqual(len(self.state.read_jsonl(fork.FORKS)), 1)

    def test_the_background_step_learns_once_and_cleans_up(self):
        out = self.bg()
        self.assertEqual(self.sp.run(), "learned")
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)
        self.assertEqual(fork._pending_ids(self.state), [])
        self.assertEqual(self.learned_shown[-1], self.state.read_jsonl("shown.jsonl")[-1]["display_order"])
        self.assertEqual(self.sp.run(), "gone")                                                  # a second start finds nothing to do
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)
        self.assertIsInstance(self.state.read_jsonl(fork.FORKS)[0]["ms"]["learn"], int)          # the learn time lands on the fork row afterwards
        self.assertEqual(out["chosen"], self.state.read_jsonl(fork.FORKS)[0]["chosen"])

    def test_two_background_steps_for_the_same_click_count_it_once(self):
        out = self.bg()
        gate_ = threading.Event()
        real_learn = self.fake.learn
        self.fake.learn = lambda prompt: (gate_.wait(patient(5)), real_learn(prompt))[1]                  # both steps are inside the model call at the same time
        a, b = self.sp.run_in_thread(), self.sp.run_in_thread()
        time.sleep(patient(0.2))
        gate_.set()
        a.join(patient(10))
        b.join(patient(10))
        self.assertEqual(len([r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"]]), 1)
        self.assertEqual(memory_sheet_learned(self.state).count(out["fork_id"]), 1)
        self.assertEqual(fork._pending_ids(self.state), [])

    def test_the_next_ask_does_not_wait_for_a_learn_that_is_still_running(self):
        first = self.bg()
        release = threading.Event()
        inside = threading.Event()
        real_learn = self.fake.learn

        def slow(prompt):
            inside.set()
            release.wait(patient(10))
            return real_learn(prompt)
        self.fake.learn = slow
        t = self.sp.run_in_thread()
        self.assertTrue(inside.wait(patient(5)))                                                          # the first pick's learn is stuck in the model
        second = self.bg(FakeWindow(click_at(2)))                                                # the next fork goes all the way to its answer
        self.assertFalse(release.is_set())                                                       # ...while the first learn is still stuck
        self.assertEqual(second["action"], "asked")
        self.assertEqual(self.state.read_jsonl("record.jsonl"), [])                              # still nothing learned: it ran on what it had
        release.set()
        t.join(patient(10))
        self.fake.learn = real_learn
        self.sp.run(second["fork_id"])
        done = sorted(r["pick_id"] for r in self.state.read_jsonl("record.jsonl"))
        self.assertEqual(done, sorted([first["fork_id"], second["fork_id"]]))                    # each counted exactly once
        self.assertEqual(fork._pending_ids(self.state), [])

    def test_a_learn_that_dies_mid_way_is_started_again_by_the_next_ask_and_counts_once(self):
        first = self.bg()
        cut = FailOnceWrite(self.state, "record.jsonl")                                          # the step dies after its commit, before the record row
        with self.assertRaises(OSError):
            fork.learn_pending(self.state, first["fork_id"])
        cut.off()
        self.assertEqual(fork._pending_ids(self.state), [first["fork_id"]])                      # the click is still saved
        self.sp.ids.clear()
        self.bg(FakeWindow(click_at(0)))                                                          # the next ask finds the orphan and restarts it
        self.assertIn(first["fork_id"], self.sp.ids)
        self.sp.run(first["fork_id"])
        rows = [r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == first["fork_id"]]
        self.assertEqual(len(rows), 1)
        self.assertEqual(memory_sheet_learned(self.state).count(first["fork_id"]), 1)
        self.assertNotIn(first["fork_id"], fork._pending_ids(self.state))                         # the first click is done; only the newer one waits

    def test_a_learn_that_is_running_is_not_started_a_second_time(self):
        first = self.bg()
        fd = fork._run_lock(self.state, first["fork_id"])                                        # a live step holds the lock
        self.assertIsNotNone(fd)
        self.sp.ids.clear()
        self.bg(FakeWindow(click_at(0)))
        self.assertNotIn(first["fork_id"], self.sp.ids)
        os.close(fd)
        self.sp.ids.clear()
        self.bg(FakeWindow(click_at(0)))
        self.assertIn(first["fork_id"], self.sp.ids)                                              # once it is gone, it is picked up

    def test_the_background_step_stops_at_its_time_limit_and_leaves_the_click_saved(self):
        out = self.bg()
        self.fake.learn = lambda prompt: (time.sleep(30), {})[1]
        saved = os.environ.get("GHOST_LEARN_LIMIT")
        os.environ["GHOST_LEARN_LIMIT"] = "1"
        t0 = time.monotonic()
        try:
            with self.assertRaises(SystemExit):
                fork.learn_pending(self.state, out["fork_id"])
        finally:
            signal.alarm(0)
            if saved is None:
                os.environ.pop("GHOST_LEARN_LIMIT", None)
            else:
                os.environ["GHOST_LEARN_LIMIT"] = saved
        self.assertLess(time.monotonic() - t0, 8)
        self.assertEqual(fork._pending_ids(self.state), [out["fork_id"]])
        self.assertEqual(self.state.read_json("pending/%s.json" % out["fork_id"], {})["tries"], 1)
        self.assertIsNotNone(fork._run_lock(self.state, out["fork_id"]))                         # and its lock is free again

    def test_a_click_whose_learn_keeps_dying_is_set_aside_after_three_starts(self):
        out = self.bg()
        self.fake.learn = lambda prompt: (_ for _ in ()).throw(RuntimeError("model down"))
        from ghost import llm as llm_mod
        real_sleep, llm_mod._sleep = llm_mod._sleep, lambda s: None
        try:
            for _ in range(fork.LEARN_TRIES):
                with self.assertRaises(RuntimeError):
                    fork.learn_pending(self.state, out["fork_id"])
            self.assertEqual(fork.learn_pending(self.state, out["fork_id"]), "failed")
        finally:
            llm_mod._sleep = real_sleep
        self.assertEqual(fork._pending_ids(self.state), [])
        self.assertTrue(os.path.exists(self.state.path("pending", "failed", out["fork_id"] + ".json")))
        self.assertEqual(fork.stats(PROJECT, self.state)["learns_failed"], 1)

    def test_every_stage_is_timed_on_the_fork_row_and_stats_gives_medians(self):
        for pos in (0, 1, 2):
            self.bg(FakeWindow(click_at(pos)))
            self.sp.run()
        rows = self.state.read_jsonl(fork.FORKS)
        for r in rows:
            for k in ("see", "predict", "window", "learn", "gate", "before_window"):
                self.assertIsInstance(r["ms"][k], int, k)
        med = fork.stats(PROJECT, self.state)["median_ms"]
        for k in ("see", "predict", "window", "learn"):
            self.assertIsInstance(med[k], int)
        self.assertEqual(fork.stats(PROJECT, self.state)["learns_pending"], 0)
        self.assertEqual(set(fork.stats("other", self.state)["median_ms"].values()), {None})

    def test_an_act_is_timed_too_but_has_no_window_or_learn(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 8)
        self.ask(FakeWindow(click_at(0)))
        ms = self.state.read_jsonl(fork.FORKS)[0]["ms"]
        self.assertEqual(set(ms), {"estimate", "see", "predict", "gate"})

    def test_the_answer_no_longer_waits_for_the_learn(self):
        """No clock: count the model calls that happened before the answer. Inline (the old way) the learn call is one of them; in the background it is not."""
        self.fork_with = lambda files, **kw: fork.ask(PROJECT, "q", files, self.state, runner=FakeWindow(click_at(1)), **kw)
        self.fork_with(self.files)                                                                  # old way
        self.assertIn("learn", {t.split(":")[0] for t in self.fake.calls})
        self.fake.calls.clear()
        other = []
        for i, divs in enumerate((5, 6, 7, 8)):
            f = os.path.join(self.tmp, "other%d.html" % i)
            with open(f, "w") as fh:
                fh.write(page(divs))
            other.append(f)
        self.fork_with(other, spawner=self.sp)                                                      # new way
        self.assertNotIn("learn", {t.split(":")[0] for t in self.fake.calls})
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)                              # only the inline one is learned so far

    def test_a_learn_that_finishes_before_its_fork_row_is_written_keeps_its_timing(self):
        out = self.bg()
        rows = [r for r in self.state.read_jsonl(fork.FORKS) if r.get("event") == "fork"]
        _rewrite = fork._rewrite_without
        _rewrite(self.state, fork.FORKS, lambda r: r.get("event") == "fork")                         # the row is not there yet
        self.sp.run()
        with self.state.lock():
            for r in rows:
                self.state.append_jsonl(fork.FORKS, r)                                                # now the row arrives
        self.assertIsInstance(fork.stats(PROJECT, self.state)["median_ms"]["learn"], int)
        self.assertEqual(out["action"], "asked")

    def test_a_set_aside_click_is_reported_and_queued_again_later(self):
        out = self.bg()
        self.fake.learn = lambda prompt: (_ for _ in ()).throw(RuntimeError("model down"))
        from ghost import llm as llm_mod
        real_sleep, llm_mod._sleep = llm_mod._sleep, lambda s: None
        try:
            for _ in range(fork.LEARN_TRIES):
                with self.assertRaises(RuntimeError):
                    fork.learn_pending(self.state, out["fork_id"])
            self.assertEqual(fork.learn_pending(self.state, out["fork_id"]), "failed")
        finally:
            llm_mod._sleep = real_sleep
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        nxt = self.bg(FakeWindow(click_at(0)))                                                      # the next fork says it, in plain words
        self.assertIn("could not be learned yet", nxt["why"])
        self.assertNotIn(out["fork_id"], fork._pending_ids(self.state))                             # too soon: still waiting
        saved = fork.LEARN_RETRY_AFTER
        fork.LEARN_RETRY_AFTER = 0
        try:
            self.sp.ids.clear()
            self.bg(FakeWindow(click_at(0)))
        finally:
            fork.LEARN_RETRY_AFTER = saved
        self.assertIn(out["fork_id"], self.sp.ids)                                                  # queued again and started
        self.assertEqual(self.state.read_json("pending/%s.json" % out["fork_id"], {})["tries"], 0)
        self.sp.run(out["fork_id"])
        self.assertEqual(len([r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"]]), 1)   # learned once in the end

    def test_the_time_limit_leaves_no_model_process_behind(self):
        """The model call is a real subprocess here (a long `sleep`). The alarm's SystemExit must take it down with it."""
        from ghost import llm as llm_mod
        out = self.bg()
        orig_run = llm_mod._run
        pid_file = os.path.join(self.tmp, "model-stand-in.pid")
        stand_in = [sys.executable, "-c", "import os, sys, time\nwith open(sys.argv[1], 'w') as f:\n    f.write(str(os.getpid()))\ntime.sleep(47)",
                    pid_file]                                    # never the model command it was handed: this one only writes its id and waits
        llm_mod.call = llm_mod.real_call
        llm_mod._run = lambda cmd, prompt, cwd, env: orig_run(stand_in, prompt, cwd, env)
        os.environ["GHOST_LEARN_LIMIT"] = "1"
        try:
            with self.assertRaises(SystemExit):
                fork.learn_pending(self.state, out["fork_id"])
        finally:
            signal.alarm(0)
            os.environ.pop("GHOST_LEARN_LIMIT", None)
            llm_mod._run = orig_run
        with open(pid_file) as f:                                # the stand-in really ran (so the swap held)
            pid = int(f.read())
        deadline = time.monotonic() + patient(5)
        while time.monotonic() < deadline and alive(pid):
            time.sleep(0.05)
        self.assertFalse(alive(pid), "the model stand-in (pid %d) outlived the time limit" % pid)


class TestEveryClickMovesBeforeTheNextFork(DialBase):
    def _files(self, tag, *vectors):
        out = []
        for j, h in enumerate(self.opts(tag, *vectors)):
            p = os.path.join(self.tmp, "%s-%d.html" % (tag, j))
            with open(p, "w") as f:
                f.write(h)
            out.append(p)
        return out

    def test_dial_counts_move_at_click_time_while_the_model_learn_has_not_run(self):
        sp = []
        files = self._files("q1", {"color": 0}, {"color": 4})
        out = fork.ask("alpha", "a button", files, self.state, runner=FakeWindow(click_at(0, cards=2)), spawner=lambda st, fid: sp.append(fid))
        self.assertEqual(self.state.read_jsonl("record.jsonl"), [])             # the model part has not run
        self.assertEqual(len(sp), 1)
        self.assertEqual(len(memory_mod.sheet(self.state).dials["color"]), 1)    # but the dial already knows
        self.assertEqual(len(memory_mod.lean(self.state, "alpha").dials["color"]), 1)
        self.assertTrue(memory_mod.sheet(self.state).links)
        fork.run_pending(self.state, sp[0])                                      # the full learn: counted once, not twice
        self.assertEqual(len(memory_mod.sheet(self.state).dials["color"]), 1)
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)

    def test_the_chance_moves_on_every_click_and_stats_shows_the_trend(self):
        seen = []
        for i in range(8):
            files = self._files("t%d" % i, {"color": 0}, {"color": 4})
            win = FakeWindow(lambda html: click_at(next(k for k, h in enumerate(html) if '"color": 0' in h), cards=2))
            out = fork.ask("alpha", "a button", files, self.state, runner=win)
            seen.append(out["chance"])
            self.assertIn("wanted_n", out)
        self.assertEqual(len(set(seen)), len(seen))                             # a new number every fork, no step at any count
        self.assertEqual(seen, sorted(seen))
        st = fork.stats("alpha", self.state)
        self.assertEqual([t["chance"] for t in st["trend"]], seen)
        self.assertTrue(all(t["did"] in ("asked", "acted") for t in st["trend"]))
        self.assertGreater(st["reads_chars"], 0)
        self.assertIn("expected_and_torn", st["torn"])


if __name__ == "__main__":
    unittest.main()
