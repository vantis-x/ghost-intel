"""The final review's answer reaches the agent whatever the save does: put off, a folder that is truly read only, a save that
fails once and then works, and a log that fails after the build was written. Each answer says what was lost and how to keep the next."""
import contextlib
import errno
import io
import json
import os
import stat
import unittest
from unittest.mock import patch

from ghost import builds, fork
from tests.support import FailOnceWrite, FakeWindow, ForkBase

FIX = ("fork.satisfied must hand the window's answer back with saved False when a save raises OSError: keep the save inside "
       "fork._kept, so the error becomes a `trouble` line and never main's action error.")
FULL = OSError(errno.ENOSPC, "No space left on device")


class TestSatisfiedUnsavedEdges(ForkBase):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {"GHOST_CARD_CHECK": "0"})
        env.start()
        self.addCleanup(env.stop)

    def run_cli(self, build, window, *more):
        out = io.StringIO()
        args = ["satisfied", "--project", "Shop", "--build", build, "--state", self.state.root, "--current", self.files[0]] + list(more)
        with contextlib.redirect_stdout(out):
            status = fork.main(args, runner=window)
        return status, json.loads(out.getvalue())

    def test_a_put_off_review_still_answers_away_when_the_build_cannot_note_it(self):
        for reply in ({"later": True}, {"away": True}, {"timed_out": True}, {"later": True, "note": "Back after lunch."}):
            with self.subTest(reply=reply):
                window = FakeWindow(dict(reply, chosen=None))
                with patch.object(builds, "record_put_off", side_effect=FULL) as save:
                    status, answer = self.run_cli("later", window)
                self.assertTrue(save.called)
                self.assertEqual(window.calls, 1)
                self.assertEqual(answer.get("action"), "away", FIX)
                self.assertEqual(status, 0, FIX)
                self.assertIs(answer.get("saved"), False, FIX)
                self.assertTrue(answer.get("check_id"))
                self.assertEqual(answer.get("build"), "later")
                self.assertIn("free some disk space", answer.get("trouble") or "", "the trouble line must say how to keep the next answer")
                self.assertNotIn("put_off", builds.load(self.state, "later"))

    @unittest.skipIf(os.geteuid() == 0, "root writes to a read only folder, so this fault cannot be made: run the tests as a normal user")
    def test_a_folder_that_is_really_read_only_keeps_the_section_and_note(self):
        with open(self.files[0], "w", encoding="utf-8") as f:
            f.write('<html><body><header>Shop</header><section id="prices">Prices</section></body></html>')
        builds.save(self.state, "pricing", {"build": "pricing", "project": "Shop", "checks": [], "rounds": []})
        folders = [self.state.root] + [os.path.join(d, n) for d, names, _ in os.walk(self.state.root) for n in names]
        for d in folders:
            self.addCleanup(os.chmod, d, stat.S_IRWXU)
            os.chmod(d, stat.S_IRUSR | stat.S_IXUSR)
        window = FakeWindow({"chosen": 1, "note": "Put the yearly price first."})
        status, answer = self.run_cli("pricing", window, "--section", "Prices=#prices")
        self.assertEqual(window.calls, 1)
        self.assertEqual(answer.get("action"), "refine", FIX)
        self.assertEqual(status, 0, FIX)
        self.assertEqual(answer.get("section"), "Prices")
        self.assertEqual(answer.get("section_selector"), "#prices")
        self.assertEqual(answer.get("note"), "Put the yearly price first.")
        self.assertIs(answer.get("saved"), False, FIX)
        self.assertIn("make the memory folder writable", answer.get("trouble") or "")
        self.assertEqual(builds.load(self.state, "pricing")["checks"], [])

    def test_a_save_that_fails_once_then_works_leaves_only_the_saved_answer_behind(self):
        real, calls = builds.record_check, []

        def once(state, build, entry):
            calls.append(entry["check_id"])
            if len(calls) == 1:
                raise FULL
            return real(state, build, entry)

        with patch.object(builds, "record_check", side_effect=once):
            first = fork.satisfied("Shop", self.files[0], self.state, "home", runner=FakeWindow({"chosen": 0, "note": "Move the search box."}))
            second = fork.satisfied("Shop", self.files[0], self.state, "home", runner=FakeWindow({"chosen": None, "done": True, "note": "Good now."}))
        self.assertEqual((first.get("action"), first.get("note"), first.get("saved")), ("refine", "Move the search box.", False), FIX)
        self.assertEqual((second.get("action"), second.get("note")), ("done", "Good now."))
        self.assertNotIn("saved", second, "an answer that was saved carries no `saved` key: set it only when a save failed")
        self.assertNotEqual(first["check_id"], second["check_id"])
        self.assertEqual([c["check_id"] for c in builds.load(self.state, "home")["checks"]], [second["check_id"]])
        for log in ("record.jsonl", "forks.jsonl"):
            ids = [r.get("pick_id") or r.get("fork_id") for r in self.state.read_jsonl(log)]
            self.assertEqual(ids, [second["check_id"]], "an answer whose build save failed must leave no row in %s: stop at the first "
                                                         "failed save in fork.satisfied" % log)

    def test_a_save_stopped_by_anything_else_still_hands_the_answer_back(self):
        shapes = ({"build": "odd", "checks": "abc"}, {"build": "odd", "checks": None}, {"build": "odd", "checks": {"0": 1}})
        for shape in shapes:
            with self.subTest(build_file=shape):
                self.fresh_state("shape%d" % shapes.index(shape))
                self.state.write_json("builds/odd.json", shape)
                window = FakeWindow({"chosen": 0, "note": "Bigger heading."})
                status, answer = self.run_cli("odd", window)
                self.assertEqual(window.calls, 1)
                self.assertEqual((status, answer.get("action"), answer.get("note"), answer.get("saved")), (0, "refine", "Bigger heading.", False),
                                 FIX + " That holds for every error a save can raise, not only OSError.")
                self.assertIn("send this line to whoever looks after it", answer.get("trouble") or "",
                              "a save stopped by something other than the disk must not tell the person to free disk space")
                self.assertEqual(self.state.read_json("builds/odd.json", None), shape, "the odd build file must be left as it was")
        with patch.object(builds, "record_put_off", side_effect=RuntimeError("boom")):
            status, answer = self.run_cli("later", FakeWindow({"chosen": None, "later": True}))
        self.assertEqual((status, answer.get("action"), answer.get("saved")), (0, "away", False), FIX)

    def test_the_trouble_line_says_what_was_lost_and_the_finish_line_agrees(self):
        with patch.object(builds, "record_check", side_effect=FULL):
            status, lost = self.run_cli("gone", FakeWindow({"chosen": None, "done": True}))
        self.assertEqual((status, lost.get("action"), lost.get("saved")), (0, "done", False), FIX)
        self.assertIn("the finish line will not count it", lost.get("trouble") or "")
        self.assertFalse(builds.finish(self.state, "Shop", "gone", self.state.read_jsonl("forks.jsonl"))["passed"])

        fault = FailOnceWrite(self.state, "record.jsonl")
        self.addCleanup(fault.off)
        said = len(self.state.notes)
        kept = fork.satisfied("Shop", self.files[0], self.state, "kept", runner=FakeWindow({"chosen": None, "done": True}))
        self.assertFalse(fault.armed, "the review's record row must have been tried")
        self.assertEqual((kept.get("action"), kept.get("saved")), ("done", False), FIX)
        trouble = " ".join(self.state.notes[said:])
        self.assertIn("is on the build", trouble)
        self.assertNotIn("will not count it", trouble, "a review that IS on the build must not be reported as missing from it")
        self.assertTrue(builds.finish(self.state, "Shop", "kept", self.state.read_jsonl("forks.jsonl"))["passed"])
