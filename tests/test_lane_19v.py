"""Lane 19v: three fixes to `ghost-fork show` on the Later path, from the outside review (plus one small one).

  1. a late answer to a show card carries what a live one does: action picked | none | more | further (never ask's "asked"), chosen,
     note, and a why line that says what the person did; `ghost-fork later` hands it to the agent
  2. Later (or away, or None of these) on a show card never invents a pick: chosen null, no chosen_path, no "go on with option 0"
  3. each picture is in the window file once, and options over 40 MB together are refused in one line before any window opens
  4. two byte-identical options never write a learned line ("picked X over X")
Fake window and fake model, temp folders, no network.
"""
import base64, json, os, unittest

from tests.support import PROJECT, click_at
from tests.test_lane_19p import ShowBase, Catch, png
from ghost import fork, memory

LATER = {"chosen": None, "later": True, "signals": {}}
AWAY = {"chosen": None, "away": True, "signals": {}}


class Sized(Catch):
    """A fake window that also keeps the moment file's text and size."""

    def __call__(self, moment_path, timeout):
        with open(moment_path) as f:
            self.text = f.read()
        self.size = os.path.getsize(moment_path)
        return super().__call__(moment_path, timeout)


class TestLateAnswer(ShowBase):
    """Item 1."""

    def later_then(self, answer, n=6):
        paths = [self.write("p%d.png" % i, png(color=(i * 40, 10, 10))) for i in range(n)]
        out = self.show(Catch(LATER), paths, later_spawner=lambda s, f: None)
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=Catch(answer), spawner=None), "picked")
        got = fork.later_status(self.state, [out["fork_id"]])
        self.assertEqual(len(got["picks"]), 1, got)
        return got["picks"][0], paths

    def test_more_and_further_after_later_reach_the_agent(self):
        for act, word in (("more", "more like"), ("further", "further")):
            with self.subTest(act=act):
                res, paths = self.later_then(click_at(2, cards=6, show_action=act, note="but warmer"))
                self.assertEqual(res["action"], act)
                self.assertIsInstance(res["chosen"], int)
                self.assertEqual(res["chosen_path"], paths[res["chosen"]])
                self.assertTrue(res["change"], "new options are wanted: there is something to do")
                self.assertIn(word, res["why"])
                self.assertNotIn("kept your guess", res["why"])
                self.assertEqual(res["note"], "but warmer")

    def test_a_plain_late_pick_is_picked_and_none_is_none(self):
        res, paths = self.later_then(click_at(1, cards=6))
        self.assertEqual(res["action"], "picked")
        self.assertEqual(res["chosen_path"], paths[res["chosen"]])
        self.assertTrue(res["change"])
        self.assertIn("picked option %d" % res["chosen"], res["why"])
        res, _ = self.later_then({"chosen": None, "none": True, "ms_to_pick": 100, "signals": {}})
        self.assertEqual((res["action"], res["chosen"], res.get("chosen_path")), ("none", None, None))
        self.assertTrue(res["change"])
        self.assertIn("none of these", res["why"])


class TestNoInventedPick(ShowBase):
    """Item 2."""

    def test_later_away_and_none_on_a_show_card_choose_nothing(self):
        paths = [self.write("p%d.png" % i, png(color=(i * 40, 10, 10))) for i in range(3)]
        for answer in (LATER, AWAY):
            with self.subTest(answer=answer):
                out = self.show(Catch(answer), paths, later_spawner=lambda s, f: None)
                self.assertEqual(out["action"], "later")
                self.assertIsNone(out["chosen"])
                self.assertIsNone(out.get("chosen_path"))
                self.assertIsNone(out.get("pick"))
                self.assertNotIn("unsure", out)
                self.assertNotIn("option 0", out["why"])
                self.assertIn("without a choice", out["why"])
                self.assertIn("ghost-fork later --fork-id %s" % out["fork_id"], out["why"])
        out = self.show(Catch({"chosen": None, "none": True, "ms_to_pick": 100, "signals": {}}), paths)
        self.assertEqual((out["action"], out["chosen"], out.get("chosen_path")), ("none", None, None))

    def test_a_show_card_closed_unanswered_says_nobody_picked(self):
        paths = [self.write("p%d.png" % i, png(color=(i * 40, 10, 10))) for i in range(2)]
        out = self.show(Catch(LATER), paths, later_spawner=lambda s, f: None)
        job = self.state.read_json(fork._later_rel(out["fork_id"]), None)
        res = fork._close_unanswered(self.state, job, "the build finished before the person answered")
        self.assertEqual((res["action"], res["chosen"], res["guess"], res["change"]), ("unanswered", None, None, False))
        self.assertNotIn("guess stood", res["why"])


class TestPictureSize(ShowBase):
    """Item 3."""

    def test_each_picture_is_in_the_window_file_once(self):
        blobs = [b"GIF89a" + os.urandom(300 * 1024) for _ in range(3)]
        paths = [self.write("g%d.gif" % i, b) for i, b in enumerate(blobs)]
        w = Sized(click_at(0, cards=3))
        self.assertEqual(self.show(w, paths)["action"], "picked")
        for b in blobs:
            self.assertEqual(w.text.count(base64.b64encode(b).decode()[:400]), 1)
        self.assertLess(w.size, 1.5 * sum(len(base64.b64encode(b)) for b in blobs))

    def test_options_over_forty_mb_together_are_refused_before_any_window(self):
        blob = b"GIF89a" + os.urandom(4_700_000)
        paths = [self.write("g%d.gif" % i, blob[:len(blob) - i - 1]) for i in range(9)]
        w = Catch(click_at(0, cards=9))
        with self.assertRaises(fork.ForkError) as e:
            self.show(w, paths)
        self.assertEqual(w.calls, 0)
        msg = str(e.exception)
        self.assertNotIn("\n", msg)
        self.assertRegex(msg, r"^the options are 4\d\.\d MB together; the picker takes up to 40 MB: use smaller files or fewer options")


class TestIdenticalOptions(ShowBase):
    """Item 4."""

    def test_byte_identical_options_write_no_learned_line(self):
        page = "<html><body><h1>Hello there friend</h1><p>Some copy about the product.</p></body></html>"
        paths = [self.write("a.html", page), self.write("b.html", page)]
        out = self.show(Catch(click_at(0, cards=2)), paths)
        self.assertEqual(out["action"], "picked")
        rec = next(r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"])
        self.assertFalse(rec.get("plain_line"), rec.get("plain_line"))
        self.assertFalse([l for l in memory.lean(self.state, PROJECT).lines if " over " in l["text"]])


if __name__ == "__main__":
    unittest.main()
