"""Tests for ghost/k1.py and its OFF-by-default wiring. Made-up rows only. The model is the fake from tests/support.py."""
import json, os, sys, unittest
from unittest import mock


from tests.support import Base, HermeticCase, page            # the shared fake model and fake picture-drawer

from ghost import gate as gate_mod, k1, predict as predict_mod
from ghost.state import State

LOUD = {"loud/quiet": "loud", "round/square": "mid"}
QUIET = {"loud/quiet": "quiet", "round/square": "mid"}
DESCS = ["A page with density 1.", "A page with density 5."]
QUESTION = "which button"


def flag(value):
    env = {k: v for k, v in os.environ.items() if k != "GHOST_K1"}
    if value is not None:
        env["GHOST_K1"] = value
    return mock.patch.dict(os.environ, env, clear=True)


def moment(pick_id="NOW", question=QUESTION):
    return {"pick_id": pick_id, "project": "alpha", "options": [page(1), page(5)], "question": question}


def add_pick(state, i, chosen, htmls=None, tags=(QUIET, LOUD), question=QUESTION, **extra):
    """One finished fork the way the live path leaves it: a fork row, a record row and (unless tags is None) its tags."""
    htmls = htmls or [page(10 + 2 * i), page(11 + 2 * i)]
    if tags is not None:
        k1.save_tags(state, htmls, list(tags))
    state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "F%d" % i, "question": question, "options": htmls})
    state.append_jsonl("record.jsonl", dict({"pick_id": "F%d" % i, "project": "alpha", "chosen": chosen}, **extra))


class TestModel(HermeticCase):
    def test_a_pair_that_reads_the_same_everywhere_is_left_out(self):
        X = k1.features([LOUD, QUIET], "button")
        self.assertEqual(X, [{"m:loud/quiet": 1.0, "k:button:loud/quiet": 1.0},
                             {"m:loud/quiet": -1.0, "k:button:loud/quiet": -1.0}])

    def test_missing_tags_give_no_features(self):
        for bad in ([LOUD, None], [LOUD, {}], [LOUD, {"notes": ["x"]}], [], None):
            self.assertIsNone(k1.features(bad, "button"), bad)

    def test_nothing_learned_is_even_odds(self):
        X = k1.features([LOUD, QUIET], "button")
        self.assertEqual(k1.fit([]), {})
        self.assertEqual(k1.predict(k1.fit([]), X), ([0, 1], [0.5, 0.5]))
        self.assertEqual(k1.tied(k1.fit([]), X), [0, 1])

    def test_it_learns_a_preference_and_is_deterministic(self):
        rows = [(k1.features([QUIET, LOUD], "button"), 1)] * 5
        w = k1.fit(rows)
        self.assertEqual(w, k1.fit(rows))
        ranked, probs = k1.predict(w, k1.features([LOUD, QUIET], "button"))
        self.assertEqual(ranked, [0, 1])
        self.assertGreater(probs[0], 0.9)
        self.assertAlmostEqual(sum(probs), 1.0)
        self.assertGreater(w["m:loud/quiet"], w["k:button:loud/quiet"])      # per-kind is held back harder

    def test_the_module_needs_no_numpy(self):
        with open(k1.__file__) as f:
            self.assertNotIn("import numpy", f.read())


class TestHistory(Base):
    def test_click_order_and_only_real_picks(self):
        add_pick(self.state, 0, 1)
        add_pick(self.state, 1, None)                                  # none of these
        add_pick(self.state, 2, 0, tags=None)                          # never tagged
        add_pick(self.state, 3, 0, action="act", source="accepted")    # an act the user never compared
        add_pick(self.state, 4, 0, action="act", source="override", shown_order=[1])
        add_pick(self.state, 5, 0, question="which table")
        rows = k1.history(self.state)
        self.assertEqual([y for _, y in rows], [1, 0, 0])
        self.assertIn("k:button:loud/quiet", rows[0][0][0])
        self.assertIn("k:table:loud/quiet", rows[2][0][0])
        self.assertEqual(len(k1.history(self.state, exclude="F0")), 2)

    def test_options_he_never_saw_are_not_in_the_row(self):
        htmls = [page(40), page(41), page(42)]
        add_pick(self.state, 0, 2, htmls=htmls, tags=(QUIET, QUIET, LOUD), shown_order=[2, 0])
        (X, y), = k1.history(self.state)
        self.assertEqual((len(X), y), (2, 1))

    def test_tags_belong_to_the_set_of_options(self):
        k1.save_tags(self.state, [page(1), page(5)], [LOUD, QUIET])
        store = self.state.read_json(k1.TAGS_FILE, {})
        self.assertEqual(k1._tags_for(store, [page(5), page(1)]), [QUIET, LOUD])
        self.assertEqual(k1._tags_for(store, [page(1), page(9)]), [None, None])
        with self.assertRaises(ValueError):
            k1.save_tags(self.state, [page(1), page(5)], [LOUD])


class TestLive(Base):
    def learn_five_loud(self):
        for i in range(5):
            add_pick(self.state, i, 1)
        k1.save_tags(self.state, moment()["options"], [QUIET, LOUD])

    def test_an_opinion(self):
        self.learn_five_loud()
        out = k1.live(moment(), self.state)
        self.assertEqual((out["k1_top"], out["k1_n"]), (1, 5))
        self.assertGreater(out["k1_p"], 0.9)

    def test_no_tags_no_picks_or_a_tie_is_no_opinion(self):
        none = lambda n: {"k1_top": None, "k1_p": None, "k1_n": n}
        self.assertEqual(k1.live(moment(), self.state), none(0))                 # empty state
        k1.save_tags(self.state, moment()["options"], [QUIET, LOUD])
        self.assertEqual(k1.live(moment(), self.state), none(0))                 # tags, nothing learned
        add_pick(self.state, 0, 1)
        k1.save_tags(self.state, moment()["options"], [LOUD, LOUD])
        self.assertEqual(k1.live(moment(), self.state), none(1))                 # nothing differs: a tie
        os.remove(self.state.path(k1.TAGS_FILE))
        self.assertEqual(k1.live(moment(), self.state), none(0))                 # no tags anywhere

    def test_a_current_fork_without_tags_is_no_opinion_even_with_history(self):
        add_pick(self.state, 0, 1)
        self.assertEqual(k1.live(moment(), self.state), {"k1_top": None, "k1_p": None, "k1_n": 1})

    def test_a_broken_file_never_breaks_the_fork(self):
        with open(self.state.path(k1.TAGS_FILE), "w") as f:
            f.write("{not json")
        self.assertEqual(k1.live(moment(), self.state), {"k1_top": None, "k1_p": None, "k1_n": 0})
        kept = [n for n in os.listdir(self.state.root) if n.startswith(k1.TAGS_FILE + ".damaged-")]   # lane 35: set aside, bytes kept
        self.assertEqual(open(self.state.path(kept[0])).read(), "{not json")


class TestWiring(Base):
    def fresh(self, name):
        state = State(os.path.join(self.tmp, name, "ghost_state"))
        for i in range(5):
            add_pick(state, i, 1)
        k1.save_tags(state, moment()["options"], [QUIET, LOUD])
        return state

    def test_flag_off_the_prediction_is_byte_identical(self):
        today = json.dumps(predict_mod._brain(moment(), "alpha", self.fresh("a"), DESCS))
        for name, value in (("b", None), ("c", "0"), ("d", "true")):
            with flag(value):
                state = self.fresh(name)
                self.assertEqual(json.dumps(predict_mod.predict(moment(), "alpha", state, DESCS)), today, value)
                self.assertFalse(os.path.exists(state.path(k1.LOG_FILE)))
        self.assertNotIn("k1_", today)

    def test_flag_on_adds_three_fields_and_changes_nothing_else(self):
        with flag(None):
            off = predict_mod.predict(moment(), "alpha", self.fresh("a"), DESCS)
        with flag("1"):
            on = predict_mod.predict(moment(), "alpha", self.fresh("b"), DESCS)
        self.assertEqual(sorted(set(on) - set(off)), ["k1_n", "k1_p", "k1_top"])
        self.assertEqual({k: on[k] for k in off}, off)
        self.assertEqual((on["k1_top"], on["k1_n"]), (1, 5))

    def test_k1_would_act(self):
        self.assertTrue(gate_mod.k1_would_act(0.9, 1))
        self.assertTrue(gate_mod.k1_would_act(0.99, 40))
        for p, n in ((0.8999, 40), (None, 40), (0.99, 0), (0.99, None)):
            self.assertFalse(gate_mod.k1_would_act(p, n), (p, n))

    def test_the_gate_decides_the_same_and_only_logs_when_on(self):
        results = []
        for name, value in (("a", None), ("b", "1")):
            with flag(value):
                state = self.fresh(name)
                pred = predict_mod.predict(moment(), "alpha", state, DESCS)
                results.append((gate_mod.gate(moment(), "alpha", state, prediction=pred), state))
        (off, off_state), (on, on_state) = results
        for k in ("action", "show_n", "show", "display_order", "sure", "chance", "chance_low", "why"):
            self.assertEqual(on[k], off[k], k)
        self.assertFalse(os.path.exists(off_state.path(k1.LOG_FILE)))
        row, = on_state.read_jsonl(k1.LOG_FILE)
        self.assertEqual((row["action"], row["k1_would_act"], row["agree"], row["k1_n"]), ("ask", True, False, 5))
        self.assertEqual(on["action"], "ask")                     # K1 is sure here and the gate still asks


if __name__ == "__main__":
    unittest.main()
