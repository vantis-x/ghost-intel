"""Audit fixes B: predict (agreement never lowers the sure), signals (a clear pick never counts less than a torn one), links (whole words).
No model calls: the one predict model call is replaced."""
import os, sys, types, unittest
from unittest import mock


from tests.support import HermeticCase
from ghost import dials as D, gate as G, lessons as Ls, links, predict as P, signals as S


class Empty:
    def read_jsonl(self, *a):
        return []

    def read_json(self, rel, default=None):
        return default


def vec(**kw):
    return {n: kw.get(n) for n in D.NAMES}


class AgreeingLineNeverLowersSure(HermeticCase):
    def run_predict(self, held, line_pick=1):
        line = {"id": "L1", "held": float(held), "broke": 0.0, "n_held": held, "n_broke": 0, "topic": "t"}
        dv = {"opinion": True, "pick": 1, "probs": [0.01, 0.99], "sure": 99, "raw_sure": 99, "evidence": 8.58, "live_evidence": 8.58,
              "dial": "color", "dials": ["color"], "link": None}
        reply = {"pick": P.blind.LABELS[line_pick], "second": None, "sure": 90, "reason": "The user keeps choosing the quiet muted color.", "line": "L1"}
        sheet = types.SimpleNamespace(links=[], dials={}, lines=[line])
        lean = types.SimpleNamespace(dials={}, seed=None, lines=[])
        moment = {"pick_id": "p", "project": "x", "options": ["a", "b"], "question": "how the main button looks"}
        with mock.patch.object(P.memory, "sheet", return_value=sheet), mock.patch.object(P.memory, "lean", return_value=lean), \
                mock.patch.object(P.dials_mod, "view", return_value=dv), mock.patch.object(P.dials_mod, "in_play", return_value=["color"]), \
                mock.patch.object(P.dials_mod, "reason", return_value="dial reason"), \
                mock.patch.object(P.blind, "order_for", return_value=[0, 1]), \
                mock.patch.object(P.recent_mod, "block", return_value=("", {"same": 0, "n": 0})), \
                mock.patch.object(P, "candidate_lines", return_value={"L1"}), \
                mock.patch.object(P, "_ask_lines", return_value=(reply, {"L1"})):
            return self._call(moment)

    def _call(self, moment):
        with mock.patch.object(P.see, "option_dials", return_value=[vec(color=1), vec(color=3)]):
            return P.predict(moment, "x", object(), descs=["a", "b"])

    def test_agreeing_line_keeps_the_dial_evidence(self):
        for held in (2, 3, 5, 8):
            pred = self.run_predict(held)
            self.assertEqual(pred["used"], "dial", held)
            self.assertAlmostEqual(pred["evidence"], 8.58)
            self.assertEqual(pred["agrees_with_line"], "L1")

    def test_adding_an_agreeing_line_never_lowers_the_gate_low_bound(self):
        dial_alone = {"pick": 1, "second": 0, "sure": 99, "used": "dial", "evidence": 8.58, "probs": [0.01, 0.99], "live_evidence": 8.58}
        low0 = G.estimate(dial_alone, 2, Empty(), "x")["low"]
        for held in (2, 3, 5, 8):
            low1 = G.estimate(self.run_predict(held), 2, Empty(), "x")["low"]
            self.assertGreaterEqual(low1, low0 - 1e-9, "line held %d" % held)

    def test_a_disagreeing_line_is_untouched(self):
        pred = self.run_predict(8, line_pick=0)
        self.assertNotIn("agrees_with_line", pred)


class ClearPickNeverWeighsLessThanTorn(HermeticCase):
    vs = [vec(color=4), vec(color=0), vec(color=0), vec(color=0)]
    fast = {"dwell_ms": [1800, 0, 0, 0], "visits": [1, 0, 0, 0], "first_hover": 0, "hover_order": [0], "mouse_px": 600}
    torn = {"dwell_ms": [5000, 4000, 300, 200], "visits": [3, 3, 1, 1], "first_hover": 1, "hover_order": [1, 0, 1, 0, 2, 3, 0], "mouse_px": 3000}

    def w(self, sig, ms):
        r = S.reading(4, 0, sig, ms)
        base = Ls.pick_weight(ms, sig, "click")
        return r, D.observations(self.vs, None, 0, base, "x", "id", reading=r)["color"]["w"]

    def test_fast_direct_pick_does_not_discount_unseen_losers(self):
        r, w_fast = self.w(self.fast, 2500)
        self.assertEqual(r["how"], "direct")
        self.assertEqual(r["never_looked"], [1, 2, 3])
        self.assertGreater(w_fast, 1.0)

    def test_clear_pick_weighs_at_least_a_torn_one(self):
        _, w_fast = self.w(self.fast, 2500)
        r, w_torn = self.w(self.torn, 15000)
        self.assertEqual(r["how"], "torn")
        self.assertGreaterEqual(w_fast, w_torn)

    def test_unseen_discount_still_applies_when_not_direct(self):
        r = {"how": "plain", "near_miss": None, "never_looked": [1, 2, 3]}
        w = S.dial_weight(r, self.vs, "color", 0, [0, 1, 2, 3], 1.0)
        self.assertEqual(w, S.UNSEEN_W if S.UNSEEN_W >= S.LIVE_MIN else S.LIVE_MIN)


class ThingsAreWholeWords(HermeticCase):
    def test_substrings_do_not_file_a_kind(self):
        self.assertEqual(links.thing_of("performance chart colors"), "chart")
        self.assertIsNone(links.thing_of("information panel spacing"))
        self.assertNotEqual(links.thing_of("which arrows for the pager"), "table")
        self.assertNotEqual(links.thing_of("stable header layout"), "table")

    def test_plurals_and_phrases_still_match(self):
        self.assertEqual(links.thing_of("the rows in the list"), "table")
        self.assertEqual(links.thing_of("which buttons look right"), "button")
        self.assertEqual(links.thing_of("how the sign up works"), "form")

    def test_where_fits_charts_line_for_chart_question(self):
        self.assertTrue(P.where_fits({"where": "charts"}, "performance chart colors"))

    def test_empty_state_questions(self):
        for q in ("what the Leads list shows before any lead is added", "what the empty Leads list looks like in the CRM",
                  "what Team settings shows before anyone is invited", "what the Payments list shows before any payment is recorded"):
            self.assertEqual(links.thing_of(q), "empty state", q)

    def test_fallback_kind_for_a_page_question(self):
        self.assertEqual(links.thing_of("how one lead's page is laid out"), "page")
        self.assertEqual(links.thing_of("how each lead looks in the Leads list"), "list")


if __name__ == "__main__":
    unittest.main()
