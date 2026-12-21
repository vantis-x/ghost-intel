"""Acting on a fork, undoing an act, and the stats (ghost/fork.py). Fake window and fake model only."""
import os, sys, threading, unittest
from tests.support import patient


from tests.support import ForkBase, FakeWindow, PROJECT, click_at
from ghost import fork, gate as gate_mod


class TestAct(ForkBase):
    def test_act_shows_no_window_and_saves_the_fork(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 8)
        w = FakeWindow(click_at(0))
        out = self.ask(w)
        self.assertEqual(w.calls, 0)
        self.assertEqual(out["action"], "act")
        self.assertIsNone(out["ms_to_pick"])
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        self.assertEqual(self.learned, [])                                     # nothing learned until the user reacts
        rows = self.state.read_jsonl(fork.FORKS)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["fork_id"], rows[0]["action"], rows[0]["chosen"]), (out["fork_id"], "act", out["chosen"]))
        self.assertEqual(rows[0]["prediction"]["pick"], out["chosen"])
        self.assertEqual(rows[0]["project"], PROJECT)

    def test_with_no_evidence_it_asks(self):
        self.set_sure(99, evidence=0)
        w = FakeWindow(click_at(0, cards=3))
        out = self.ask(w)
        self.assertEqual(w.calls, 1)
        self.assertEqual(out["action"], "asked")

    def act(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 8)
        return self.ask(FakeWindow(click_at(0)))


class TestUndo(TestAct):
    def test_undo_lowers_the_record_and_a_second_undo_changes_nothing(self):
        out = self.act()
        calls0, right0 = gate_mod.record_at(self.state, PROJECT, 99)
        low0 = gate_mod.wilson_lower(right0, calls0)
        u = fork.undo(out["fork_id"], None, self.state)
        calls1, right1 = gate_mod.record_at(self.state, PROJECT, 99)
        self.assertEqual((calls1, right1), (calls0 + 1, right0))
        self.assertLess(gate_mod.wilson_lower(right1, calls1), low0)
        self.assertFalse(u["already_undone"])
        before = (self.state.read_jsonl("record.jsonl"), self.state.read_jsonl(fork.FORKS))
        u2 = fork.undo(out["fork_id"], None, self.state)
        self.assertTrue(u2["already_undone"])
        self.assertEqual((self.state.read_jsonl("record.jsonl"), self.state.read_jsonl(fork.FORKS)), before)
        self.assertEqual(gate_mod.record_at(self.state, PROJECT, 99), (calls1, right1))
        self.assertEqual(self.learned, [])                                     # no correction given: nothing to learn from

    def test_undo_with_a_correction_learns_it_once(self):
        out = self.act()
        correct = (out["chosen"] + 1) % 4
        calls0, right0 = gate_mod.record_at(self.state, PROJECT, 99)
        fork.undo(out["fork_id"], correct, self.state)
        self.assertEqual(len(self.learned), 1)
        self.assertEqual((self.learned[0]["chosen"], self.learned[0]["source"]), (correct, "override"))
        self.assertEqual(gate_mod.record_at(self.state, PROJECT, 99), (calls0 + 1, right0))
        fork.undo(out["fork_id"], correct, self.state)
        self.assertEqual(len(self.learned), 1)
        self.assertEqual(gate_mod.record_at(self.state, PROJECT, 99), (calls0 + 1, right0))

    def test_undo_row_write_failing_then_retry_learns_once(self):
        out = self.act()
        correct = (out["chosen"] + 1) % 4
        real = self.state.append_jsonl

        def flaky(rel, obj):
            if rel == fork.FORKS and obj.get("event") == "undo":
                raise OSError("disk full")
            return real(rel, obj)
        self.state.append_jsonl = flaky
        with self.assertRaises(OSError):
            fork.undo(out["fork_id"], correct, self.state)
        self.state.append_jsonl = real
        rec = len(self.state.read_jsonl("record.jsonl"))
        u = fork.undo(out["fork_id"], correct, self.state)           # the retry
        self.assertFalse(u["already_undone"])
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), rec)
        self.assertEqual(len(self.learned), 1)
        self.assertTrue(fork.undo(out["fork_id"], correct, self.state)["already_undone"])
        self.assertEqual(len(self.learned), 1)

    def test_undo_refuses_what_it_cannot_undo(self):
        out = self.act()
        for args in (("nope", None), (out["fork_id"], 9), (out["fork_id"], out["chosen"])):
            with self.assertRaises(fork.ForkError):
                fork.undo(args[0], args[1], self.state)
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 8)
        self.set_sure(40)
        asked = self.ask(FakeWindow(click_at(0)))
        with self.assertRaises(fork.ForkError):
            fork.undo(asked["fork_id"], None, self.state)


class TestKeptActsCountAsRight(TestAct):
    def test_twenty_kept_acts_then_one_undo_does_not_send_the_brain_back_to_asking(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 5)
        acted = [self.ask(FakeWindow(click_at(0))) for _ in range(20)]
        self.assertTrue(all(a["action"] == "act" for a in acted))
        fork.undo(acted[0]["fork_id"], None, self.state)
        w = FakeWindow(click_at(0))
        nxt = self.ask(w)                                                       # this fork's start counts act number 20 as kept
        self.assertEqual(gate_mod.record_at(self.state, PROJECT, 99), (25, 24))
        self.assertEqual((nxt["action"], w.calls), ("act", 0))
        rows = self.state.read_jsonl("record.jsonl")
        self.assertEqual(len([r for r in rows if r.get("kept_for") == acted[0]["fork_id"]]), 0)   # the undone one is not also counted as right
        self.assertEqual(sum(1 for r in rows if r.get("pick_id") == acted[0]["fork_id"] and not r["right"]), 1)

    def test_a_kept_act_is_counted_once_however_many_forks_follow(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 5)
        for _ in range(6):
            self.ask(FakeWindow(click_at(0)))
        self.assertEqual(len([r for r in self.state.read_jsonl("record.jsonl") if r.get("source") == "kept"]), 5)

    def test_a_kept_act_with_a_correction_flips_to_one_wrong_row_and_learns_once(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 5)
        first = self.ask(FakeWindow(click_at(0)))
        self.ask(FakeWindow(click_at(0)))                                       # starts: the first act is now recorded as kept
        before = gate_mod.record_at(self.state, PROJECT, 99)
        fork.undo(first["fork_id"], (first["chosen"] + 1) % 4, self.state)
        self.assertEqual(gate_mod.record_at(self.state, PROJECT, 99), (before[0], before[1] - 1))
        self.assertEqual(len(self.learned), 1)

    def test_kept_acts_of_another_project_are_left_alone(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 5)
        self.ask(FakeWindow(click_at(0)))
        fork.ask("beta", "q", self.files, self.state, runner=FakeWindow(click_at(0)))
        self.assertEqual([r for r in self.state.read_jsonl("record.jsonl") if r.get("source") == "kept"], [])


class TestUndoTwiceAtOnce(TestAct):
    def test_two_undos_at_the_same_moment_write_one_wrong_row(self):
        out = self.act()
        before = len(self.state.read_jsonl("record.jsonl"))
        barrier = threading.Barrier(2, timeout=patient(0.6))
        seen = threading.local()
        real = self.state.read_jsonl

        def slow(rel):
            rows = real(rel)
            if rel == fork.FORKS and not getattr(seen, "done", False):
                seen.done = True
                try:
                    barrier.wait()                                              # both threads have looked, neither has written yet
                except threading.BrokenBarrierError:
                    pass
            return rows
        self.state.read_jsonl = slow
        results = []
        ts = [threading.Thread(target=lambda: results.append(fork.undo(out["fork_id"], None, self.state))) for _ in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.state.read_jsonl = real
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), before + 1)
        self.assertEqual(sorted(r["already_undone"] for r in results), [False, True])
        self.assertEqual(len([r for r in self.state.read_jsonl(fork.FORKS) if r.get("event") == "undo"]), 1)


class TestStats(ForkBase):
    def test_counts_and_asked_rate_over_the_last_10(self):
        self.set_sure(40)
        for _ in range(3):
            self.ask(FakeWindow(click_at(0)))
        self.ask(FakeWindow({"chosen": None, "none": True, "ms_to_pick": 10, "signals": {}}))
        self.set_sure(99, evidence=20)
        self.seed_record(99, 8)
        acted = [self.ask(FakeWindow(click_at(0))) for _ in range(2)]
        fork.undo(acted[0]["fork_id"], None, self.state)
        s = fork.stats(PROJECT, self.state)
        self.assertEqual((s["forks"], s["asked"], s["acted"], s["undone"]), (6, 4, 2, 1))
        self.assertEqual((s["last10_forks"], s["asked_rate_last10"]), (6, round(4 / 6, 3)))
        for _ in range(10):
            self.ask(FakeWindow(click_at(0)))
        s = fork.stats(PROJECT, self.state)
        self.assertEqual(s["last10_forks"], 10)
        self.assertLessEqual(s["asked_rate_last10"], 1.0)
        self.assertEqual(fork.stats("other", self.state)["asked_rate_last10"], None)

    def test_the_asked_rate_over_more_than_ten_forks_is_exact(self):
        self.seed_record(99, 8)
        plan = ["ask"] * 6 + ["act"] * 3 + ["ask"] * 2 + ["act"] * 3                  # 14 forks; the last 10 hold 4 asks
        for kind in plan:
            self.set_sure(*((40, 0) if kind == "ask" else (99, 20)))
            out = self.ask(FakeWindow(click_at(0)))
            self.assertEqual(out["action"], "asked" if kind == "ask" else "act")
        s = fork.stats(PROJECT, self.state)
        self.assertEqual((s["forks"], s["asked"], s["acted"], s["last10_forks"]), (14, 8, 6, 10))
        self.assertEqual(s["asked_rate_last10"], 0.4)


if __name__ == "__main__":
    unittest.main()
