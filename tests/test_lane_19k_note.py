"""Lane 19k item 2: a loop-back "Not yet" with a note. The note decides which line breaks: a line breaks only if the note speaks against
it; otherwise no line breaks and the note is kept on the record as the thing to fix. Fake model: the note goes to the same learn call.
Evidence: record f20261213121126-3ed724 of the Alex v3 build (2026-12-13).
"""
import json, unittest
from unittest import mock

from tests import support
from tests.support import Base
from ghost import learn as learn_mod, memory


LOOPBACK = ['<!doctype html><html><head><meta charset="utf-8"><meta name="ghost-kind" content="card"><meta name="ghost-card" '
            'content="loopback"><title>%s</title></head><body style="margin:0;background:#fff;color:#111"><div style="padding:48px;'
            'font:600 44px/1.2 -apple-system,system-ui,sans-serif">%s</div></body></html>' % (t, t) for t in ("Not yet", "Looks good")]
PIE = "You want pie chart beside category cards, both columns ending level."
NOTE = ("boxes on the right dont look even with the layout seems to be extra paddig at the bottom of the pie chart due to the bottom "
        "card being th eonly one on that line")


class TestLoopBackNoteDecides(Base):
    """Record f20261213121126-3ed724: the "Not yet" broke the pie line, but his note was about uneven boxes."""

    def setUp(self):
        super().setUp()
        ln = memory.lean(self.state, "alex-finance")
        ln.add(PIE, "layout", "side by side", where="chart and category card screens")
        ln.save()
        self.lid = memory.lean(self.state, "alex-finance").lines[0]["id"]
        self.prompts = []

    def learn_with(self, reply, chosen=0, note=NOTE, options=LOOPBACK, pick_id="L1"):
        out = json.dumps(reply)

        def model(system, prompt, *a, **k):
            self.prompts.append(prompt)
            k["validate"](out)
            return out
        moment = {"pick_id": pick_id, "project": "alex-finance", "options": options, "question": "card:loopback Added a pie"}
        click = {"chosen": chosen, "ms_to_pick": 46221, "source": "click", "action": "ask"}
        if note:
            click["note"] = note
        pred = {"pick": 1, "sure": 40, "reason": "a guess", "line": getattr(self, "pred_line", "none")}
        with mock.patch.object(learn_mod.llm, "ask", model):
            learn_mod.learn(moment, pred, click, "alex-finance", self.state, descs=["Not yet", "Looks good"])
        return memory.lean(self.state, "alex-finance").get(self.lid), self.state.read_jsonl("record.jsonl")[-1]

    def test_a_note_about_something_else_breaks_no_line_and_is_kept_to_fix(self):
        line, rec = self.learn_with({"supports": [], "contradicts": [self.lid], "new": [], "rewrite": [], "note_against": []})
        self.assertEqual(line["broke"], 0.0)
        self.assertEqual(rec["to_fix"], NOTE)
        self.assertIn("note_against", self.prompts[-1])            # the note goes to the same learn call, no new call

    def test_the_line_the_guess_rested_on_is_judged_by_the_note_too(self):
        self.pred_line = self.lid
        line, rec = self.learn_with({"supports": [], "contradicts": [], "new": [], "rewrite": [], "note_against": []})
        self.assertEqual((line["broke"], line["held"]), (0.0, 0.0))
        self.assertEqual(rec["line"], self.lid)
        self.pred_line = self.lid
        line, _ = self.learn_with({"supports": [], "contradicts": [], "new": [], "rewrite": [], "note_against": [self.lid]}, pick_id="L2")
        self.assertGreater(line["broke"], 0)

    def test_a_note_that_speaks_against_the_line_breaks_it(self):
        line, rec = self.learn_with({"supports": [], "contradicts": [self.lid], "new": [], "rewrite": [], "note_against": [self.lid]})
        self.assertGreater(line["broke"], 0)

    def test_a_reply_without_note_against_breaks_nothing(self):
        line, _ = self.learn_with({"supports": [], "contradicts": [self.lid], "new": [], "rewrite": []})
        self.assertEqual(line["broke"], 0.0)

    def test_not_yet_without_a_note_is_unchanged(self):
        line, rec = self.learn_with({"supports": [], "contradicts": [self.lid], "new": [], "rewrite": []}, note=None)
        self.assertGreater(line["broke"], 0)
        self.assertNotIn("to_fix", rec)
        self.assertNotIn("note_against", self.prompts[-1])

    def test_a_noted_page_pick_is_unchanged(self):
        line, rec = self.learn_with({"supports": [], "contradicts": [self.lid], "new": [], "rewrite": []},
                                    chosen=1, options=[support.page(1), support.page(3)])
        self.assertGreater(line["broke"], 0)
        self.assertNotIn("to_fix", rec)

    def test_looks_good_with_a_note_is_unchanged(self):
        line, rec = self.learn_with({"supports": [], "contradicts": [self.lid], "new": [], "rewrite": []}, chosen=1)
        self.assertGreater(line["broke"], 0)
        self.assertNotIn("to_fix", rec)


if __name__ == "__main__":
    unittest.main()
