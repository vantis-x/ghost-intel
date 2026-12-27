"""An answered card is told by its saved options and chosen number; the model's guess is extra, never needed."""
import contextlib
import io
import json

from ghost import builds, decisions, fork, memory
from tests.support import Base, page

P = "Maple"
WHAT = "Show purchases with the newest order first"
WHY = "Customers can find their latest purchase quickly"
FIX = ("a click counts as answered when its chosen number names one of the options saved on its fork row, with or without a "
       "prediction: fix _shown, _picks, _moved or _card in ghost/decisions.py")


def row(fid, **changes):
    """One answered taste card with no guess, the way fork._ask_early saves it when the model is down."""
    r = dict(event="fork", fork_id=fid, project=P, card="taste", action="asked", chosen=0, options=[page(1), page(2)],
             prediction=None, question="How should purchases appear for %s?" % fid, build="orders", ts=1)
    r.update(changes)
    return {k: v for k, v in r.items() if v is not KeyError}


def cli(state, *argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fork.main(list(argv) + ["--state", state.root])
    return code, json.loads(out.getvalue())


class SavedOptions(Base):
    def listed(self):
        return {d["id"]: d for d in decisions.listing(self.state, P)[0]}

    def test_the_chosen_number_must_name_one_of_the_saved_options(self):
        bad = [{"chosen": 2}, {"chosen": 99}, {"chosen": 10 ** 9}, {"chosen": -1}, {"chosen": True}, {"chosen": 1.0},
               {"chosen": "1"}, {"chosen": [1]}, {"options": KeyError}, {"options": []}, {"options": None},
               {"options": "ab"}, {"options": {"0": page(1)}}, {"options": 2}]
        for i, changes in enumerate(bad):
            with self.subTest(changes=changes):
                fid = "f123-bad%d" % i
                self.state.append_jsonl("forks.jsonl", row(fid, **changes))
                code, out = cli(self.state, "decided", "--card", fid, "--what", WHAT, "--why", WHY)
                self.assertEqual((code, out["action"]), (1, "error"), out)
                self.assertIn("not an answered pick", out["error"])
        self.assertEqual(self.state.read_jsonl("decided.jsonl"), [], "a refused card must save no words: " + FIX)
        self.assertEqual(self.listed(), {}, "a click that names no saved option is no decision: " + FIX)
        good = [("f123-last", {"chosen": 1}), ("f123-many", {"chosen": 499, "options": [page(1)] * 500}),
                ("f123-old", {"options": KeyError, "prediction": {"descs": ["A table", "A grid"]}})]
        for fid, changes in good:
            with self.subTest(fid=fid):
                self.state.append_jsonl("forks.jsonl", row(fid, **changes))
                code, out = cli(self.state, "decided", "--card", fid, "--what", WHAT, "--why", WHY)
                self.assertEqual((code, out.get("id")), (0, fid), "%r. %s" % (out, FIX))
        self.assertEqual(sorted(self.listed()), ["f123-last", "f123-many", "f123-old"], FIX)

    def test_an_odd_or_short_guess_never_blocks_a_pick_or_hides_the_others(self):
        odd = [None, KeyError, [], "text", 5, {}, {"pick": 0}, {"descs": "one string"}, {"descs": ["Only one"]},
               {"descs": [None, 7]}, {"descs": ["A table", "A grid"], "option_dials": "x"}, {"option_dials": [{"amount": "two"}, 3]}]
        ids = []
        self.assertLessEqual(len(odd), decisions.CAP, "the list shows the newest CAP only: keep this test's cards within it")
        for i, pred in enumerate(odd):
            fid = "f123-odd%d" % i
            ids.append(fid)
            self.state.append_jsonl("forks.jsonl", row(fid, chosen=1, prediction=pred, ts=i + 1))
            got = decisions.said(self.state, P, WHAT, why=WHY, card=fid)
            self.assertEqual(got["id"], fid)
            self.state.append_jsonl("forks.jsonl", row(fid, chosen=1, prediction=pred, ts=i + 1))     # written twice: one card
        got = self.listed()
        self.assertEqual(sorted(got), sorted(ids), "every pick with saved options is listed, whatever its guess holds: " + FIX)
        for fid in ids:
            self.assertEqual((got[fid]["decided"], got[fid]["why"], got[fid].get("picture")), (WHAT, WHY, None), fid)
        self.assertEqual(decisions.listing(self.state, P)[1], len(odd))

    def test_a_pick_with_no_guess_and_no_words_waits_for_them_and_hides_nothing(self):
        self.state.append_jsonl("forks.jsonl", row("f123-quiet", ts=1))
        self.state.append_jsonl("forks.jsonl", row("f123-read", prediction={"descs": ["A table of orders.", "A grid."]}, ts=2))
        self.state.append_jsonl("forks.jsonl", row("f123-said", ts=3))
        decisions.said(self.state, P, WHAT, card="f123-said")
        self.assertEqual(sorted(self.listed()), ["f123-read", "f123-said"],
                         "a pick with no reading and no words has nothing to say yet, and never hides the others: " + FIX)
        self.state.append_jsonl("record.jsonl", {"pick_id": "f123-quiet", "project": P, "chosen": 0, "dials_learned": ["amount"]})
        ln = memory.lean(self.state, P)                    # the model came back: the learn step wrote a line from this pick
        born = memory.new_line("P1", "Orders read as one dense table. Short rows.", "layout", "x", 1, where="lists", area="layout")
        born.update(evidence=["f123-quiet"])
        ln.lines.append(born)
        ln.save()
        got = self.listed()
        self.assertEqual(sorted(got), ["f123-quiet", "f123-read", "f123-said"], FIX)
        self.assertEqual((got["f123-quiet"]["decided"], got["f123-quiet"].get("picture")), ("Orders read as one dense table", None))

    def test_a_refine_pick_with_no_guess_is_told_by_its_label_then_by_the_words_said(self):
        builds.plan(self.state, P, "orders", sections=["hero"])
        self.state.append_jsonl("forks.jsonl", row("f123-round", card="refine", refine=1, chosen=1,
                                                   question="Round 1: pick a change to make, or This is it"))
        builds.record_round(self.state, "orders", {"round": 1, "action": "asked", "chosen": 1, "fork_id": "f123-round",
                                                   "picked_label": "Totals move above the list: seen first"})
        got = self.listed()
        self.assertEqual(list(got), ["f123-round"], FIX)
        self.assertEqual((got["f123-round"]["decided"], got["f123-round"].get("picture")),
                         ("Totals move above the list: seen first", True))
        code, out = cli(self.state, "decided", "--card", "f123-round", "--what", WHAT, "--why", WHY)
        self.assertEqual((code, out.get("project")), (0, P), "%r. %s" % (out, FIX))
        got = self.listed()["f123-round"]
        self.assertEqual((got["decided"], got["why"], got.get("picture")), (WHAT, WHY, None))
