"""Reading the window's raw signals (ghost/signals.py) and links between options (ghost/links.py)."""
import os, random, sys, unittest


from tests.support import HermeticCase, DialBase, raw_signals
from ghost import learn as learn_mod, links as links_mod, memory, predict as predict_mod, signals as sig_mod


class TestSignalsReading(HermeticCase):
    def test_near_miss_never_looked_and_how(self):
        r = sig_mod.reading(4, 0, raw_signals(4, [3000, 2500, 0, 40], [3, 3, 0, 0], [1, 0, 1, 0, 1, 0], 1), 21000)
        self.assertEqual((r["near_miss"], r["never_looked"], r["how"]), (1, [2, 3], "torn"))
        self.assertGreater(r["pull"][1], r["pull"][3])
        d = sig_mod.reading(3, 2, raw_signals(3, [0, 100, 1800], [0, 1, 1], [2], 2), 2500)
        self.assertEqual((d["how"], d["near_miss"]), ("direct", None))
        self.assertEqual(sig_mod.reading(3, 1, None, 9000)["how"], "plain")     # no signals: speed only

    def test_which_loser_a_dial_separates_sets_how_much_it_teaches(self):
        vec = [{"color": 1, "roundness": 2}, {"color": 4, "roundness": 2}, {"color": 1, "roundness": 4}]
        r = {"winner": 0, "near_miss": 1, "never_looked": [2], "how": "plain"}
        w_near = sig_mod.dial_weight(r, vec, "color", 0, [0, 1, 2], 1.0)
        w_unseen = sig_mod.dial_weight(r, vec, "roundness", 0, [0, 1, 2], 1.0)
        self.assertEqual((w_near, w_unseen), (sig_mod.NEAR_MISS_W, sig_mod.LIVE_MIN))
        torn = dict(r, how="torn")
        self.assertLess(sig_mod.dial_weight(torn, vec, "color", 0, [0, 1, 2], 1.0), w_near)
        self.assertEqual(sig_mod.close_dial(torn, vec), "color")
        self.assertEqual(sig_mod.STRONGEST_CORRECTION, 2.0)
        self.assertTrue(sig_mod.strong_correction({"how": "direct"}, {"pick": 1, "sure": 30}, 0))
        self.assertFalse(sig_mod.strong_correction({"how": "torn"}, {"pick": 1, "sure": 30}, 0))


class TestRawSignalsAreKept(DialBase):
    def test_the_record_row_keeps_every_signal_and_the_reading(self):
        m = {"pick_id": "sig1", "project": "alpha", "options": self.opts("sig1", {"color": 0}, {"color": 4}, {"color": 2})}
        p = predict_mod.predict(m, "alpha", self.state)
        sig = raw_signals(3, [1500, 1200, 0], [2, 2, 0], [0, 1, 0, 1, 0], 1)
        sig.update(first_hover_ms=300, first_move_ms=120)
        learn_mod.learn(m, p, {"chosen": 0, "ms_to_pick": 14000, "signals": sig, "hover_order": sig["hover_order"], "action": "ask"},
                        "alpha", self.state)
        row = self.state.read_jsonl("record.jsonl")[-1]
        self.assertEqual(row["signals"], sig)
        self.assertEqual(row["hover_order"], [0, 1, 0, 1, 0])
        self.assertEqual((row["reading"]["near_miss"], row["reading"]["never_looked"], row["reading"]["how"]), (1, [2], "torn"))
        self.assertTrue(row["torn_real"])
        self.assertIn("torn_expected", row)
        obs = memory.sheet(self.state).dials["color"][-1]
        self.assertTrue(obs.get("close"))                                   # the dial that split the two finalists: a close call

    def test_the_learn_prompt_names_the_near_miss_and_what_differed(self):
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": [], "decided_by": "the quieter color"}
        m = {"pick_id": "nm1", "project": "alpha", "options": self.opts("nm1", {"color": 0, "roundness": 1}, {"color": 4, "roundness": 1})}
        p = predict_mod.predict(m, "alpha", self.state)
        learn_mod.learn(m, p, {"chosen": 0, "ms_to_pick": 9000, "signals": raw_signals(2, [1500, 1400], [2, 2], [0, 1, 0, 1]), "action": "ask"},
                        "alpha", self.state)
        prompt = [q for t, q in self.fake.prompts if t.startswith("learn")][-1]
        self.assertIn("NEAR MISS", prompt)
        self.assertIn("how loud the color is 0 vs 4", prompt)
        self.assertEqual(self.state.read_jsonl("record.jsonl")[-1]["decided_by"], "the quieter color")


class TestLinks(HermeticCase):
    def test_fire_together_wire_together_and_fade(self):
        t, seen = [], []
        ctx = {"project": "p", "thing": "button", "surface": "dark"}
        vec = [{"color": 0}, {"color": 4}]
        for i in range(3):
            links_mod.update(t, seen, ctx, {"color": {"w": 1.0}}, vec, 0, "a%d" % i)
        l = next(x for x in t if x["set"] == "low")
        self.assertGreater(l["s"], 2.5)
        before = l["s"]
        links_mod.update(t, seen, ctx, {"color": {"w": 1.0}}, vec, 1, "b0")      # one pick against it
        self.assertLess(l["s"], before)
        links_mod.update(t, seen, ctx, {"color": {"w": 1.0}}, vec, 1, "b0")      # the same pick again counts nothing
        self.assertEqual(len(seen), 4)
        s0 = l["s"]
        links_mod.update(t, seen, {"project": "q"}, {}, vec, None, "c0")         # an unrelated pick: it only fades
        self.assertLess(l["s"], s0)
        self.assertIn("button", links_mod.text(l))

    def test_200_picks_from_three_habits_end_as_a_handful_of_strong_links(self):
        rng = random.Random(5)
        habits = {"color": "low", "roundness": "high", "roominess": "mid"}
        val = {"low": 0, "mid": 2, "high": 4}
        t, seen = [], []
        for i in range(200):
            ctx = {"project": rng.choice(("a", "b")), "thing": rng.choice(("button", "table", "card", "headline")),
                   "surface": rng.choice(("light", "dark"))}
            d = rng.choice(sorted(habits))
            other = rng.choice([x for x in ("low", "mid", "high") if x != habits[d]])
            vec = [{d: val[habits[d]]}, {d: val[other]}]
            links_mod.update(t, seen, ctx, {d: {"w": 1.0}}, vec, 0, "p%d" % i)
        self.assertLessEqual(len(t), links_mod.LINKS_MAX)
        strong = [l for l in t if l["s"] >= links_mod.MERGE_MIN]
        self.assertLessEqual(len(strong), 6)                                  # a handful, not 200 weak ones
        self.assertEqual({(l["dial"], l["set"]) for l in strong}, set(habits.items()))
        self.assertTrue(all(len(l["ctx"]) <= 1 for l in strong))              # merged up to what the habits really depend on (nothing)

    def test_the_most_specific_matching_link_tilts_first(self):
        t = [{"ctx": {}, "dial": "color", "set": "high", "s": 3.0, "agree": 3.0, "against": 0.0},
             {"ctx": {"surface": "dark"}, "dial": "color", "set": "low", "s": 2.0, "agree": 2.0, "against": 0.0}]
        self.assertEqual(links_mod.tilt(t, {"surface": "dark", "project": "p"}, ["color"])["color"]["set"], "low")
        self.assertEqual(links_mod.tilt(t, {"surface": "light"}, ["color"])["color"]["set"], "high")


if __name__ == "__main__":
    unittest.main()
