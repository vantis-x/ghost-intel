"""The cheat sheet and per-project lean files (ghost/memory.py), lessons from one click (ghost/lessons.py), and the word filter. Fake model only."""
import os, re, sys, unittest


from tests.support import HermeticCase, Base, ANY_LINE, moment
from ghost import gate as gate_mod, learn as learn_mod, lessons, memory, predict as predict_mod
from ghost.state import State
import ghost.state


class TestLessons(HermeticCase):
    def test_one_click_on_four_gives_three_lessons(self):
        ls = lessons.lessons(4, 2, ms_to_pick=15000, signals={"dwell_ms": [100, 100, 3000, 100]})
        self.assertEqual(len(ls), 3)
        self.assertTrue(all(l["winner"] == 2 for l in ls))
        self.assertEqual(sorted(l["loser"] for l in ls), [0, 1, 3])

    def test_longest_look_without_picking_is_a_close_loss(self):
        ls = lessons.lessons(4, 0, ms_to_pick=15000, signals={"dwell_ms": [500, 4000, 1000, 800]})
        close = [l for l in ls if l["kind"] == "close"]
        self.assertEqual([l["loser"] for l in close], [1])
        plain = [l["weight"] for l in ls if l["kind"] == "beat"]
        self.assertGreater(close[0]["weight"], max(plain))

    def test_no_clear_second_look_means_no_runner_up(self):
        ls = lessons.lessons(4, 0, signals={"dwell_ms": [0, 1000, 1050, 900]})
        self.assertFalse([l for l in ls if l["kind"] == "close"])

    def test_fast_counts_more_slow_counts_less(self):
        fast = lessons.lessons(2, 0, ms_to_pick=3000)[0]["weight"]
        mid = lessons.lessons(2, 0, ms_to_pick=15000)[0]["weight"]
        slow = lessons.lessons(2, 0, ms_to_pick=60000)[0]["weight"]
        self.assertGreater(fast, mid)
        self.assertGreater(mid, slow)

    def test_none_of_these_means_every_option_lost(self):
        ls = lessons.lessons(4, None, ms_to_pick=12000)
        self.assertEqual(len(ls), 4)
        self.assertTrue(all(l["winner"] is None and l["kind"] == "all-lost" for l in ls))


class TestMemory(Base):
    def test_an_area_holds_at_most_AREA_MAX_lines_and_new_replaces_the_weakest(self):
        sh = memory.sheet(self.state)            # lane 20c: room per area, not one pool of 12
        for i in range(memory.AREA_MAX):
            self.assertTrue(sh.add("You like zq%d number %d." % (i, i), "other", "x%d" % i, area="look").startswith("added"))
        for l in sh.lines[1:]:                    # give every line but the first a good record
            for _ in range(4):
                sh.score(l["id"], held=True)
        sh.pick_no += 1
        res = sh.add("Brand new thing about nothing else.", "other", "y", area="look")
        self.assertEqual(len(sh.lines), memory.AREA_MAX)
        self.assertTrue(res.startswith("replaced:S1->"), res)
        arch = self.state.read_jsonl("archive.jsonl")
        self.assertTrue(any("pushed out" in a["reason"] and a["line"]["id"] == "S1" for a in arch))

    def test_a_new_line_weaker_than_the_weakest_does_not_get_in(self):
        sh = memory.sheet(self.state)
        for i in range(memory.AREA_MAX):
            sh.add("Line zq%d." % i, "other", "x%d" % i, area="look")
            for _ in range(5):
                sh.score(sh.lines[-1]["id"], held=True)
        res = sh.add("A weak newcomer.", "other", "z", area="look")
        self.assertEqual(res, "archived-new")
        self.assertEqual(len(sh.lines), memory.AREA_MAX)
        self.assertTrue(any("not stronger" in a["reason"] for a in self.state.read_jsonl("archive.jsonl")))

    def test_one_opposite_claim_is_a_break_and_never_a_flip(self):
        sh = memory.sheet(self.state)
        sh.add("You go for dark backgrounds.", "background", "dark")
        res = sh.add("You now go for light backgrounds.", "background", "light")
        self.assertEqual(res, "kept:S1")
        self.assertEqual(len(sh.lines), 1)
        self.assertIn("dark", sh.lines[0]["text"])
        self.assertEqual((sh.lines[0]["broke"], sh.lines[0]["n_broke"]), (1.0, 1))
        arch = self.state.read_jsonl("archive.jsonl")
        self.assertTrue(any("light" in a["line"]["text"] and a["reason"].startswith("held back") for a in arch))

    def test_a_line_is_replaced_only_after_two_breaks_and_more_breaks_than_holds(self):
        sh = memory.sheet(self.state)
        sh.add("You go for dark backgrounds.", "background", "dark")
        sh.score("S1", held=True)
        sh.score("S1", held=True)
        self.assertEqual(sh.add("You go for light backgrounds.", "background", "light"), "kept:S1")      # break 1, held 2
        self.assertEqual(sh.add("You go for light backgrounds.", "background", "light"), "kept:S1")      # break 2, held 2: not MORE breaks than holds
        res = sh.add("You go for light backgrounds.", "background", "light")                              # break 3 > held 2, and 3 >= 2
        self.assertEqual(res, "rewrote:S1")
        self.assertIn("light", sh.lines[0]["text"])
        self.assertEqual((sh.lines[0]["held"], sh.lines[0]["broke"], sh.lines[0]["n_broke"]), (0.0, 0.0, 0))
        self.assertTrue(any("dark" in a["line"]["text"] and "rewritten" in a["reason"] for a in self.state.read_jsonl("archive.jsonl")))
        self.assertEqual((memory.REPLACE_MIN_BREAKS, memory.SHEET_MIN_PICKS), (2, 2))

    def test_same_topic_with_a_different_where_is_a_narrowing_not_a_clash(self):
        sh = memory.sheet(self.state)
        sh.add("You go for airy lists.", "density", "airy", where="lists and empty states")
        self.assertEqual(sh.add("You go for compact stat cards.", "density", "compact", where="stat cards"), "added:S2")
        self.assertEqual(len(sh.lines), 2)
        self.assertEqual(sh.add("You go for compact stat cards.", "density", "compact", where="in stat cards"), "already-known:S2")
        self.assertEqual(sh.add("You go for tight tables.", "density", "compact"), "kept:S1")             # no where = everywhere = clashes with S1

    def test_a_narrowing_rewrite_keeps_the_held_and_broke_history(self):
        sh = memory.sheet(self.state)
        sh.add("You go for airy screens.", "density", "airy")
        sh.score("S1", held=True)
        sh.score("S1", held=False, weight=0.5)
        res = sh.propose_change("S1", "You go for airy lists and empty states.", "density", "airy", "lists and empty states")
        self.assertEqual(res, "narrowed:S1")
        l = sh.lines[0]
        self.assertEqual((l["text"], l["where"], l["held"], l["broke"], l["n_held"], l["n_broke"], l["rewrites"]),
                         ("You go for airy lists and empty states.", "lists and empty states", 1.0, 0.5, 1, 1, 0))
        self.assertTrue(any(a["reason"].startswith("narrowed") for a in self.state.read_jsonl("archive.jsonl")))

    def test_a_line_that_keeps_breaking_is_weakened_then_dropped_to_the_archive(self):
        sh = memory.sheet(self.state)
        sh.add("You like big headlines.", "type_size", "big")
        seen = [sh.score("S1", held=False) for _ in range(4)]
        self.assertEqual(seen[1], "shaky")
        self.assertEqual(seen[-1], "dropped")
        self.assertEqual(sh.lines, [])
        self.assertTrue(any("contradicted" in a["reason"] for a in self.state.read_jsonl("archive.jsonl")))

    def test_position_is_never_a_line(self):
        sh = memory.sheet(self.state)
        for bad in ("You pick the first option.", "You like the left card.", "You go for option 3.", "The user prefers slot 2.", "The user likes the first one.",
                    "The user takes whichever one is shown first.", "You pick the option on the left.", "You go for the top one.", "You like the leftmost."):
            self.assertEqual(sh.add(bad, "layout", "x"), "refused-position", bad)
        self.assertEqual(sh.lines, [])
        self.assertTrue(any("position" in a["reason"] for a in self.state.read_jsonl("archive.jsonl")))
        self.assertNotEqual(sh.add("You like a centered layout.", "layout", "centered")[:5], "refus")
        # ordinary words are not position: the real line the old filter wrongly refused
        ok = sh.add("You like one bright filled main button with a quiet outlined second one, plus a dim one-line explanation.", "other", "clear primary action")
        self.assertTrue(ok.startswith("added"), ok)

    def test_lean_holds_at_most_8(self):
        ln = memory.lean(self.state, "alpha")
        for i, t in enumerate([t for t in memory.TOPICS if t != "other"][:10]):
            ln.add("Line %d." % i, t, "x")
        self.assertEqual(len(ln.lines), 8)

    def test_memory_survives_save_and_reload(self):
        sh = memory.sheet(self.state)
        sh.add("You like airy spacing.", "spacing", "airy")
        sh.save()
        self.assertEqual(memory.sheet(self.state).lines[0]["text"], "You like airy spacing.")

    def test_state_refuses_frozen_data(self):
        with self.assertRaises(ValueError):
            State(os.path.join(ghost.state.DATA_TREES[0], "brain"))


class TestProjectLeanWins(Base):
    def test_project_lean_beats_the_sheet_on_the_same_topic(self):
        sh, ln = memory.sheet(self.state), memory.lean(self.state, "alpha")
        sh.add("You always go for the densest option.", "density", "dense")
        sh.add("You like dark backgrounds.", "background", "dark")
        ln.add("On this project you go for airy pages.", "density", "airy")
        sh.save(); ln.save()
        kept, lean_lines, overridden = memory.effective_lines(sh, ln)
        self.assertEqual([l["topic"] for l in kept], ["background"])
        self.assertEqual([l["stance"] for l in lean_lines], ["airy"])
        self.assertEqual(overridden[0][0]["stance"], "dense")

    @ANY_LINE    # tests another mechanic; a fresh line may override here (the earned-record rule has its own tests)
    def test_predictor_is_shown_the_lean_and_not_the_overridden_sheet_line(self):
        sh, ln = memory.sheet(self.state), memory.lean(self.state, "alpha")
        sh.add("You always go for the densest option.", "density", "dense")
        ln.add("On this project you go for airy pages.", "density", "airy")
        sh.save(); ln.save()
        m = moment(1, [3, 9, 1, 5])
        p = predict_mod.predict(m, "alpha", self.state)
        prompt = [pr for t, pr in self.fake.prompts if t.startswith("predict")][-1]
        self.assertIn("airy pages", prompt)
        self.assertNotIn("densest option", prompt)
        self.assertEqual(p["pick"], 2)           # the airiest option (1 box), not the densest
        # in a project with no lean the sheet line still rules
        p2 = predict_mod.predict(moment(2, [3, 9, 1, 5], "beta"), "beta", self.state)
        self.assertEqual(p2["pick"], 1)


class TestStaleFactsLeaveFirst(Base):
    def _full_lean(self):
        ln = memory.lean(self.state, "alpha")
        topics = [t for t in memory.TOPICS if t != "other"]
        for t in topics[:8]:
            ln.add("You like this %s." % t, t, "x")
        for lid in ("P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"):
            ln.score(lid, held=True, weight=3.0)                # all strong: the rank rule alone would refuse a fresh line
        ln.pick_no = 12
        for lid in ("P1", "P2", "P3", "P4", "P5", "P6", "P8"):
            ln.mark_used(lid)                                  # P7 was never used by a prediction
        return ln, topics

    def test_a_weak_lean_line_unused_for_10_picks_makes_room(self):
        ln, topics = self._full_lean()
        ln.get("P7")["held"], ln.get("P7")["broke"] = 1.0, 2.0  # weak: broke more than it held
        res = ln.add("You like this other thing.", topics[8], "y")
        self.assertEqual(res, "replaced:P7->P9")
        self.assertEqual(len(ln.lines), memory.LEAN_MAX)

    def test_a_strong_lean_line_is_never_evicted_just_for_being_unused(self):
        ln, topics = self._full_lean()                          # P7 unused for 12 picks, but held 3, broke 0
        res = ln.add("You like this other thing.", topics[8], "y")
        self.assertEqual(res, "archived-new")
        self.assertIsNotNone(ln.get("P7"))

    @ANY_LINE    # tests another mechanic; a fresh line may override here (the earned-record rule has its own tests)
    def test_learn_marks_the_line_a_prediction_used(self):
        sh = memory.sheet(self.state)
        sh.add("You always go for the densest option.", "density", "dense")
        sh.pick_no = 7
        sh.save()
        m = moment(1, [2, 9, 4, 1])
        p = predict_mod.predict(m, "alpha", self.state)
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 15000, "action": "ask"}, "alpha", self.state)
        self.assertEqual(memory.sheet(self.state).get("S1")["used"], 8)


class TestLessonsOnlyBetweenWhatWasShown(Base):
    def test_a_pick_makes_lessons_only_between_shown_options(self):
        ls = lessons.lessons(4, 0, ms_to_pick=9000, signals={"dwell_ms": [0, 0, 0, 0]}, shown=[2, 0])
        self.assertEqual([(l["winner"], l["loser"]) for l in ls], [(0, 2)])

    def test_none_of_these_rejects_only_what_was_shown(self):
        ls = lessons.lessons(4, None, ms_to_pick=9000, shown=[1, 3])
        self.assertEqual(sorted(l["loser"] for l in ls), [1, 3])

    def test_learn_with_a_subset_shown_never_mentions_the_unshown_options(self):
        m = moment(1, [2, 9, 4, 1])
        g = gate_mod.gate(m, "alpha", self.state, prediction={"pick": 0, "second": 1, "reason": "r", "sure": 80, "line": "none",
                                                              "pick_id": "M001", "project": "alpha", "descs": ["d%d density %d" % (i, d) for i, d in enumerate([2, 9, 4, 1])]})
        shown = [2, 3]
        learn_mod.learn(m, g["prediction"], {"chosen": 2, "ms_to_pick": 9000, "signals": {"dwell_ms": [0, 0, 0, 0]}, "action": "ask",
                                             "shown_order": shown}, "alpha", self.state, shown=shown)
        prompt = next(p for t, p in self.fake.prompts if t.startswith("learn"))
        self.assertEqual(len(re.findall(r" beat ", prompt)), 1)
        self.assertEqual(len(re.findall(r"OPTION [A-Z] beat OPTION [A-Z]", prompt)), 1)
        learn_mod.learn(moment(2, [2, 9, 4, 1]), dict(g["prediction"], pick_id="M002"), {"chosen": None, "ms_to_pick": 9000, "action": "ask", "shown_order": shown},
                        "alpha", self.state, shown=shown)
        prompt2 = [p for t, p in self.fake.prompts if t.startswith("learn")][-1]
        self.assertEqual(len(re.findall(r"The user rejected", prompt2)), 2)


class TestWordFilterOnlyRefusesShownOrder(Base):
    def test_real_taste_lines_that_use_the_words_slot_or_position_pass(self):
        for good in ("You like a sticky position header.", "You like a headline in a strong position.",
                     "You go for bold type in the top slot of the hero."):
            self.assertFalse(memory.about_position(good), good)
        sh = memory.sheet(self.state)
        self.assertTrue(sh.add("You like a sticky position header.", "layout", "sticky header").startswith("added"))

    def test_lines_about_the_shown_order_are_still_refused(self):
        for bad in ("You pick the first option.", "You go for option 2.", "You take the one on the left.", "You take whatever is shown first.",
                    "You like the left card.", "You go for slot 3.", "The user likes position 1.", "The user likes the first one."):
            self.assertTrue(memory.about_position(bad), bad)

    def test_ordinary_design_talk_with_card_or_column_words_passes(self):
        for good in ("You prefer the first card in a grid to be larger.", "You like the first card to stand out.",
                     "You like a top right card corner that is rounded.", "You like the left column narrower than the right one."):
            self.assertFalse(memory.about_position(good), good)
            self.assertTrue(memory.sheet(self.state).add(good, "layout", good[:20]).startswith("added"), good)
            memory.sheet(self.state).lines.clear()
        for bad in ("You pick the first option shown.", "You go for option 2.", "You take the one on the left.", "You pick the first card.",
                    "You like the right card.", "You take the first option in the grid."):
            self.assertTrue(memory.about_position(bad), bad)

    def test_a_predict_reason_with_the_word_position_keeps_its_sure(self):
        self.fake.predict = lambda prompt: {"pick": "K", "second": "R", "line": "none", "reason": "You like a headline in a strong position.", "sure": 35}
        p = predict_mod.predict(moment(1, [1, 2, 3, 4]), "alpha", self.state)
        self.assertEqual(p["reason"], "You like a headline in a strong position.")


if __name__ == "__main__":
    unittest.main()
