"""The general dials (ghost/dials.py): lessons that carry over to the next fork, and the review fixes around them. Fake model only."""
import hashlib, os, random, re, sys, time, unittest
from unittest import mock


from tests.support import Base, DialBase
from ghost import dials, gate as gate_mod, learn as learn_mod, links as links_mod, llm, memory, predict as predict_mod, seed as seed_mod, signals as sig_mod


class TestDialsCarryOver(DialBase):
    def test_quiet_color_learned_on_buttons_predicts_a_different_fork_with_no_model_call(self):
        # three forks about different things, where the color loudness differed; the user took the quieter one each time
        self.click("buttons", [{"color": 4}, {"color": 1}], 1)
        self.click("status", [{"color": 3, "decoration": 2}, {"color": 0, "decoration": 1}, {"color": 2, "decoration": 2}], 1)
        self.click("headers", [{"color": 1}, {"color": 3}, {"color": 4}], 0)
        n_predict = len([t for t in self.fake.calls if t.startswith("predict")])
        p = self.ask("nav", [{"color": 4, "amount": 2}, {"color": 1, "amount": 2}, {"color": 3, "amount": 2}])
        self.assertEqual((p["pick"], p["used"], p["dial"], p["line"]), (1, "dial", "color", "none"))
        self.assertIn("dials", p["reason"])
        self.assertEqual(len([t for t in self.fake.calls if t.startswith("predict")]), n_predict)   # the dials decided, no model call
        self.assertGreater(p["sure"], 50)                     # 3 picks, steady, far apart: sure is allowed past 50

    def test_the_middle_not_either_end_is_learnable(self):
        for i in range(4):
            self.click("m%d" % i, [{"amount": 0}, {"amount": 2}, {"amount": 4}], 1)
        p = self.ask("new", [{"amount": 4}, {"amount": 0}, {"amount": 2}])
        self.assertEqual(p["pick"], 2)

    def test_no_free_confidence_and_no_fixed_count_sure_moves_on_every_click(self):
        before = self.ask("c0", [{"color": 0}, {"color": 4}])
        self.assertEqual(before["used"], "guess")              # no evidence: the dials say nothing
        sures = []
        for i in range(6):
            self.click("k%d" % i, [{"color": 0}, {"color": 4}], 0)
            p = self.ask("c%d" % (i + 1), [{"color": 0}, {"color": 4}])
            self.assertEqual((p["pick"], p["used"]), (0, "dial"))
            sures.append(p["sure"])
        self.assertEqual(sures, sorted(sures))
        self.assertEqual(len(set(sures)), len(sures))           # every click moved it: no step at click 3 or any other count
        self.fresh_state("one-click")
        self.click("only", [{"color": 0}, {"color": 4}], 0)
        m = {"pick_id": "one", "project": "alpha", "options": self.opts("one", {"color": 0}, {"color": 4})}
        self.assertLess(gate_mod.gate(m, "alpha", self.state)["chance_low"], 40)   # one click: the safety bound stays low

    def test_a_mixed_history_is_less_sure_than_a_steady_one(self):
        def chance(tag):
            m = {"pick_id": tag, "project": "alpha", "options": self.opts(tag, {"roundness": 0}, {"roundness": 4})}
            return gate_mod.gate(m, "alpha", self.state)["chance"]
        for i in range(4):
            self.click("s%d" % i, [{"roundness": 0}, {"roundness": 4}], 0)
        steady = chance("s-next")
        self.fresh_state("mixed")              # a fresh state for the mixed history
        for i, c in enumerate((0, 1, 0, 1)):
            self.click("x%d" % i, [{"roundness": 0}, {"roundness": 4}], c)
        mixed = chance("x-next")
        self.assertGreater(steady, mixed)
        self.assertLessEqual(mixed, 60)        # a mixed history never earns a confident chance, whatever the model claims

    def test_options_far_apart_make_it_surer_than_options_close_together(self):
        for i in range(5):
            self.click("w%d" % i, [{"emphasis": 0}, {"emphasis": 4}], 0)
        far = self.ask("far", [{"emphasis": 0}, {"emphasis": 4}])["sure"]
        near = self.ask("near", [{"emphasis": 1}, {"emphasis": 2}])["sure"]
        self.assertGreater(far, near)

    def test_the_project_wins_over_other_projects(self):
        for i in range(5):
            self.click("o%d" % i, [{"lightness": 0}, {"lightness": 4}], 0, project="atlas")     # dark there
        for i in range(3):
            self.click("i%d" % i, [{"lightness": 0}, {"lightness": 4}], 1, project="shopfront")   # light here
        self.assertEqual(self.ask("i-next", [{"lightness": 0}, {"lightness": 4}], project="shopfront")["pick"], 1)
        self.assertEqual(self.ask("k-next", [{"lightness": 0}, {"lightness": 4}], project="atlas")["pick"], 0)
        self.assertEqual(self.ask("new-proj", [{"lightness": 0}, {"lightness": 4}], project="fresh")["pick"], 0)   # elsewhere: all of the user

    def test_only_shown_options_teach_and_none_of_these_teaches_nothing(self):
        _, out = self.click("sh", [{"color": 0}, {"color": 4}, {"color": 2}], 2, shown=[2, 1])
        rows = memory.sheet(self.state).dials["color"]
        self.assertEqual((rows[0]["v"], rows[0]["c"]), ([2, 4], 0))           # option 0 was never on the user's screen
        _, out = self.click("none", [{"amount": 0}, {"amount": 4}], None)     # no pick, and not marked "None of these": nothing
        self.assertEqual(out["dials"], [])
        self.assertNotIn("amount", memory.sheet(self.state).dials)
        # lane 19e: a click marked "None of these" is a signal. It is kept as a "none" row (c = -1) that moves the belief away from
        # the options and is never counted as a pick (tests/test_lane_19e.py TestNoneOfTheseTeaches, TestOnlyARealNoneTeaches)
        m = {"pick_id": "none2", "project": "alpha", "options": self.opts("none2", {"amount": 0}, {"amount": 4})}
        out = learn_mod.learn(m, predict_mod.predict(m, "alpha", self.state), {"chosen": None, "none": True, "ms_to_pick": 15000,
                                                                               "action": "ask"}, "alpha", self.state)
        self.assertEqual(out["dials"], ["amount"])
        (row,) = memory.sheet(self.state).dials["amount"]
        self.assertEqual((row["c"], row["none"]), (-1, True))

    def test_one_click_cannot_flip_a_steady_dial(self):
        for i in range(5):
            self.click("q%d" % i, [{"color": 0}, {"color": 4}], 0)
        self.click("flip", [{"color": 0}, {"color": 4}], 1)
        self.assertEqual(self.ask("after", [{"color": 0}, {"color": 4}])["pick"], 0)

    def test_dials_live_on_the_sheet_and_the_lean_and_a_failed_learn_writes_none(self):
        m = {"pick_id": "f1", "project": "alpha", "options": self.opts("f1", {"color": 0}, {"color": 4})}
        p = predict_mod.predict(m, "alpha", self.state)
        good = self.fake

        def down(*a, **k):
            if a[3].startswith("learn"):
                raise RuntimeError("model down")
            return good(*a, **k)
        llm.call = down
        with self.assertRaises(RuntimeError):
            learn_mod.learn(m, p, {"chosen": 0, "ms_to_pick": 15000, "action": "ask"}, "alpha", self.state)
        self.assertEqual(memory.sheet(self.state).dials, {})
        llm.call = good
        learn_mod.learn(m, p, {"chosen": 0, "ms_to_pick": 15000, "action": "ask"}, "alpha", self.state)
        self.assertEqual(len(memory.sheet(self.state).dials["color"]), 1)
        self.assertEqual(len(memory.lean(self.state, "alpha").dials["color"]), 1)
        self.assertEqual(memory.sheet(self.state).lines, [])                   # dials are not lines: the 12 line cap is untouched
        rec = self.state.read_jsonl("record.jsonl")[0]
        self.assertEqual(rec["dials_learned"], ["color"])


class TestDialsLearnOnlyFromAComparisonHeSaw(DialBase):
    def _learn(self, tag, click, shown=None):
        m = {"pick_id": tag, "project": "alpha", "options": self.opts(tag, {"color": 0}, {"color": 4})}
        p = predict_mod.predict(m, "alpha", self.state)
        return learn_mod.learn(m, p, click, "alpha", self.state, shown=shown)

    def test_an_accepted_act_teaches_the_dials_nothing(self):
        out = self._learn("acc", {"chosen": 0, "ms_to_pick": None, "source": "accepted", "action": "act"})
        self.assertEqual(out["dials"], [])
        self.assertEqual(memory.sheet(self.state).dials, {})
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)      # the record still counts it

    def test_an_act_with_shown_none_teaches_the_dials_nothing(self):
        out = self._learn("act", {"chosen": 0, "ms_to_pick": 15000, "action": "act"})
        self.assertEqual(out["dials"], [])

    def test_an_undo_with_a_correction_compares_the_two_he_saw(self):
        out = self._learn("ovr", {"chosen": 1, "ms_to_pick": None, "source": "override", "action": "act"}, shown=[0, 1])
        self.assertEqual(out["dials"], ["color"])


class TestLinesOverrideOnlyOnTheirTopic(DialBase):
    def setUp(self):
        super().setUp()
        for i in range(3):
            self.click("c%d" % i, [{"color": 0, "roundness": 2}, {"color": 4, "roundness": 2}], 0)
        ln = memory.lean(self.state, "alpha")
        ln.add("You go for airy pages on this project.", "corners", "square")
        ln.get("P1").update(held=5.0, n_held=5)          # a line with a record that earns it the right to override
        ln.save()

    def test_a_line_whose_topic_is_not_in_play_is_never_asked_about(self):
        n = len([t for t in self.fake.calls if t.startswith("predict")])
        p = self.ask("btn", [{"color": 4, "roundness": 2}, {"color": 0, "roundness": 2}])
        self.assertEqual((p["used"], p["pick"]), ("dial", 1))
        self.assertEqual(len([t for t in self.fake.calls if t.startswith("predict")]), n)

    def test_a_line_on_a_dial_in_play_overrides_the_dials(self):
        ln = memory.lean(self.state, "alpha")
        ln.add("You like empty states with a friendly heading.", "copy_length", "medium")    # not in play at a corners fork
        ln.save()
        for k in range(12):                                   # the line's OWN calls earned it (the override counts picks, not click weights)
            self.state.append_jsonl("record.jsonl", {"pick_id": "own%d" % k, "project": "alpha", "chosen": 0, "right": True, "line": "P1"})
        p = self.ask("corners", [{"color": 4, "roundness": 0}, {"color": 0, "roundness": 4}, {"color": 2, "roundness": 2}])
        prompt = [pr for t, pr in self.fake.prompts if t == "predict:corners"][0]
        self.assertIn("airy pages", prompt)
        self.assertNotIn("friendly heading", prompt)          # the model never sees a line whose topic is not in play
        self.assertEqual((p["used"], p["line"]), ("line", "P1"))


class TestReviewFindings(Base):
    def test_lucky_coin_flip_calls_on_record_never_stand_in_for_evidence(self):          # review 1
        for k_right, ev in ((3, 0.5), (4, 0.5), (4, 0.1), (5, 0.05)):
            self.fresh_state("coin-%d-%s" % (k_right, ev))
            for i in range(k_right):
                self.state.append_jsonl("record.jsonl", {"pick_id": "r%d" % i, "project": "p", "sure": 52, "claim": 52, "n": 2, "right": True})
            pred = {"pick": 0, "second": 1, "sure": 52, "used": "dial", "evidence": ev, "probs": [.52, .48], "pick_id": "q", "project": "p"}
            g = gate_mod.gate({"pick_id": "q", "options": ["a", "b"]}, "p", self.state, prediction=pred)
            self.assertEqual(g["action"], "ask", (k_right, ev))
            self.assertLessEqual(g["chance"], 52)                          # the record may only pull a claim down

    def test_near_chance_forks_show_the_most_options_not_two(self):                       # review 3
        for probs in ([.34, .26, .2, .2], [.30, .28, .21, .21], [.27, .25, .24, .24]):
            pred = {"pick": 0, "second": 1, "sure": int(probs[0] * 100), "used": "dial", "evidence": 1.0, "probs": probs, "pick_id": "x%s" % probs[0], "project": "p"}
            g = gate_mod.gate({"pick_id": pred["pick_id"], "options": ["a", "b", "c", "d"]}, "p", self.state, prediction=pred)
            self.assertEqual((g["action"], g["show_n"], g["torn_expected"]), ("ask", 4, False), probs)

    def test_a_batch_with_exactly_one_quote_is_read(self):                                # review 5
        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            out = '[{"i": 0, "about_look": true, "applies": "this", "dial": "color", "end": 0, "topic": "color", "stance": "quiet"}]'
            if validate:
                validate(out)
            return out
        llm.call = call
        got = seed_mod.read_quotes([{"quote": "make the colors much quieter please", "src": "/x/feedback-design.md", "date": "2026-12-01"}], "p", self.state)
        self.assertEqual(len(got), 1)

    def test_links_on_a_dial_he_ignores_rank_low_however_strong(self):                    # review 8
        loud = {"ctx": {}, "dial": "decoration", "set": "mid", "s": 13.5, "agree": 3.8, "against": 6.2}
        real = {"ctx": {}, "dial": "color", "set": "low", "s": 6.0, "agree": 6.0, "against": 0.0}
        t = [loud, real]
        links_mod._trim(t)
        self.assertIs(t[0], real)
        self.assertEqual(links_mod.tilt(t, {}, ["decoration"]), {})

    def test_links_merge_across_mixed_kinds_of_question(self):                            # review 8
        rng = random.Random(9)
        t, seen = [], []
        for i in range(150):
            q = rng.choice(("the empty list", "a delete button", "the pricing table", "the hero headline", "the nav menu"))
            ctx = links_mod.context(rng.choice(("a", "b")), q, [{"lightness": rng.choice((0, 4))}])
            vec = [{"color": 0}, {"color": rng.choice((2, 4))}]
            links_mod.update(t, seen, ctx, {"color": {"w": 1.0}}, vec, 0, "m%d" % i)
        best = max(t, key=links_mod.score)
        self.assertEqual((best["dial"], best["set"], best["ctx"]), ("color", "low", {}))    # merged up to "everywhere"


class TestLiveRun3Lines(DialBase):
    def _line(self, mem, text, topic, stance, held, broke, where=""):
        res = mem.add(text, topic, stance, where=where)
        lid = res.split(":")[-1].split("->")[-1]
        mem.get(lid).update(held=float(held), broke=float(broke), n_held=int(held), n_broke=int(broke))
        mem.save()
        return lid

    def test_a_line_that_broke_more_than_it_held_never_overrides_the_dials(self):
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        for i in range(5):
            self.click("air%d" % i, [{"roominess": 0}, {"roominess": 4}], 1)          # the dials: airy
        sh = memory.sheet(self.state)
        self._line(sh, "You go for compact, tight spacing.", "spacing", "tight", 0, 2)
        p = self.ask("next", [{"roominess": 0}, {"roominess": 4}])
        self.assertEqual((p["used"], p["pick"]), ("dial", 1))

    def test_a_line_only_overrides_where_its_where_fits(self):
        ln = memory.lean(self.state, "alpha")
        self._line(ln, "Headlines with a grey help line under them.", "contrast", "quiet", 4, 0, where="headlines")
        m = {"pick_id": "del", "project": "alpha", "question": "the delete button label", "options": self.opts("del", {"color": 0}, {"color": 4})}
        self.assertNotIn("P1", predict_mod.candidate_lines(memory.sheet(self.state), memory.lean(self.state, "alpha"), ["color"],
                                                          {"opinion": True}, m["question"]))
        self.assertIn("P1", predict_mod.candidate_lines(memory.sheet(self.state), memory.lean(self.state, "alpha"), ["color"],
                                                       {"opinion": True}, "the hero headline"))

    def test_when_a_line_and_the_dials_disagree_it_asks_and_goes_with_more_evidence(self):
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        for i in range(6):
            self.click("q%d" % i, [{"color": 0}, {"color": 4}], 1)                    # the dials: loud color, 6 picks
        ln = memory.lean(self.state, "alpha")
        lid = self._line(ln, "You go for muted color.", "color", "muted", 2, 1)
        self.fake.predict = lambda prompt: {"pick": re.findall(r"OPTION ([A-Z]): [^\n]*density 1", prompt)[0], "second": None,
                                            "line": lid, "reason": "You go for muted color (%s)." % lid, "sure": 90}
        m = {"pick_id": "cf", "project": "alpha", "options": self.opts("cf", {"color": 0}, {"color": 4})}
        g = gate_mod.gate(m, "alpha", self.state, prediction=predict_mod.predict(m, "alpha", self.state))
        self.assertIn("conflict", g["prediction"])
        self.assertEqual((g["action"], g["prediction"]["pick"], g["prediction"]["used"]), ("ask", 1, "dial"))
        self.assertIn("disagree", g["why"])

    def test_a_line_that_broke_twice_and_never_held_leaves_at_the_next_learn(self):
        sh = memory.sheet(self.state)
        self._line(sh, "You go for compact, tight spacing.", "spacing", "tight", 0, 2)
        self.click("any", [{"color": 0}, {"color": 4}], 0)
        self.assertEqual(memory.sheet(self.state).lines, [])
        self.assertTrue(any("broke more than it held" in r.get("reason", "") for r in self.state.read_jsonl("archive.jsonl")))


class TestNewLinesReachTheGuess(DialBase):
    """Lane 21g: every line the memory writes reaches the product's guess at once, honestly marked. A line no pick has checked yet is
    shown as untested, with its why and where, below the proven ones; a line that broke twice and never held stays out; a line whose
    where names another kind of work stays out. The bar to act alone (gate.NEED) is untouched."""

    def line(self, mem, text, topic, stance, held=0, broke=0, where="", why=None):
        res = mem.add(text, topic, stance, where=where)
        lid = res.split(":")[-1].split("->")[-1]
        mem.get(lid).update(held=float(held), broke=float(broke), n_held=int(held), n_broke=int(broke))
        memory.set_intent(mem.get(lid), why=why)
        mem.save()
        return lid

    def guess(self, tag, vectors, question, project="alpha"):
        m = {"pick_id": tag, "project": project, "question": question, "options": self.opts(tag, *vectors)}
        n = len(self.fake.prompts)
        p = predict_mod.predict(m, project, self.state)
        asked = [pr for t, pr in self.fake.prompts[n:] if t.startswith("predict")]
        return p, (asked[-1] if asked else "")

    def test_a_new_line_is_shown_untested_with_its_why_and_where_and_the_guess_rests_on_it(self):
        lid = self.line(memory.lean(self.state, "alpha"), "You always go for the densest option in stat panels.", "density", "dense",
                        where="stat panels", why="he reads many numbers at a glance")
        p, prompt = self.guess("g1", [{}, {}, {}], "How the stat panels are laid out")
        self.assertRegex(prompt, r"\[%s\] You always go for the densest option in stat panels\. \(untested[^\n]*" % lid)
        row = re.search(r"\[%s\][^\n]*" % lid, prompt).group(0)
        self.assertIn("he reads many numbers at a glance", row)
        self.assertIn("stat panels", row.split("densest option")[1])
        self.assertIn("untested", predict_mod.PREDICT_SYS + prompt)
        self.assertEqual((p["used"], p["line"], p["pick"]), ("line", lid, 2))

    def test_proven_lines_come_before_untested_ones_and_show_their_why_and_where(self):
        ln = memory.lean(self.state, "alpha")
        new = self.line(ln, "You go for dense tables.", "density", "dense", where="tables", why="fewer clicks to see a month")
        old = self.line(ln, "You go for compact rows in tables.", "spacing", "compact", held=3, where="table rows", why="he scans long lists")
        _, prompt = self.guess("g2", [{}, {}], "How the table rows are spaced")
        self.assertIn("[%s]" % new, prompt)
        self.assertLess(prompt.index("[%s]" % old), prompt.index("[%s]" % new), "proven first, untested below")
        row = re.search(r"\[%s\][^\n]*" % old, prompt).group(0)
        self.assertIn("he scans long lists", row)
        self.assertIn("held 3, broke 0", row)

    def test_a_line_that_broke_twice_and_never_held_stays_out(self):
        gone = self.line(memory.sheet(self.state), "You go for the densest option.", "density", "dense", broke=2)
        keep = self.line(memory.sheet(self.state), "You go for big bold numbers.", "type_size", "big", broke=1)
        _, prompt = self.guess("g3", [{}, {}], "How the numbers look")
        self.assertNotIn("[%s]" % gone, prompt)
        self.assertIn("[%s]" % keep, prompt, "one break is not two: it is still shown, marked not proven")

    def test_a_line_whose_where_names_another_kind_of_work_is_left_out(self):
        sh = memory.sheet(self.state)
        dash = self.line(sh, "Build dashboards dark, with charcoal page backgrounds.", "background", "dark", held=3,
                         where="page backgrounds on dashboards", why="he works on them at night")
        land = self.line(sh, "Landing page heroes sit on soft color glows with a dot grid.", "background", "glows", where="landing pages",
                         why="a quiet backdrop that still feels designed")
        q = "What overall look should the Tally page have (colors and type)?"
        _, prompt = self.guess("g4", [{}, {}], q, project="tally-landing")
        self.assertNotIn("[%s]" % dash, prompt, "a dashboard line never steers a landing page")
        self.assertIn("[%s]" % land, prompt)
        _, prompt = self.guess("g5", [{}, {}], "The overall look of the money dashboard", project="alex-finance")
        self.assertIn("[%s]" % dash, prompt)
        self.assertNotIn("[%s]" % land, prompt)

    def test_an_untested_line_never_lets_it_act_alone_and_the_bar_is_unchanged(self):
        self.assertEqual(gate_mod.NEED, 0.70)
        self.line(memory.lean(self.state, "alpha"), "You always go for the densest option.", "density", "dense")
        m = {"pick_id": "g6", "project": "alpha", "question": "How dense", "options": self.opts("g6", {}, {})}
        p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual((p["used"], p["evidence"]), ("line", 0.0))
        self.assertEqual(gate_mod.gate(m, "alpha", self.state, prediction=p)["action"], "ask")

    def test_an_untested_line_that_disagrees_with_the_dials_never_changes_the_guess_or_when_it_acts(self):
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        for i in range(4):
            self.click("loud%d" % i, [{"color": 0}, {"color": 4}], 1)                 # the dials: loud color, 4 picks
        m = {"pick_id": "g7", "project": "alpha", "question": "How loud", "options": self.opts("g7", {"color": 0}, {"color": 4})}
        keys = ("pick", "used", "sure", "evidence", "reason")
        before = predict_mod.predict(m, "alpha", self.state)
        g0 = gate_mod.gate(m, "alpha", self.state, prediction=before)
        lid = self.line(memory.lean(self.state, "alpha"), "You go for muted color.", "color", "muted")
        self.fake.predict = lambda prompt: {"pick": re.findall(r"OPTION ([A-Z]): [^\n]*density 1", prompt)[0], "second": None,
                                            "line": lid, "reason": "You go for muted color (%s)." % lid, "sure": 90}
        p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual(p["untested_disagrees"]["line"], lid, "the line was read and its disagreement kept")
        self.assertNotIn("conflict", p)
        self.assertEqual({k: p[k] for k in keys}, {k: before[k] for k in keys})
        g = gate_mod.gate(m, "alpha", self.state, prediction=p)
        self.assertEqual((g["action"], g["chance"], g["chance_low"]), (g0["action"], g0["chance"], g0["chance_low"]))


MEMORY_SYS_HASH = "925fd5df0990"  # lane 21h: the guesser prompt that reads a shown line as rule + why + where (GHOST_MEMORY_PROMPT=1)


class TestWhatMovesTheGuess(DialBase):
    """Lane 21h, an ablation: each change sits behind its own switch, and with every switch off the guess is exactly 21g's.
    A GHOST_KIND_MATCH   a line applies by its kind of work and whether its topic touches what the options differ on (not by a shared word)
    B GHOST_LINE_ASKS    where the dials would decide alone and an applicable line with a why exists, the model is asked with it (one call)
    C GHOST_MEMORY_PROMPT the guesser reads each shown line as rule + why + where and says which option the memory points to"""

    def line(self, mem, text, topic, stance, held=0, broke=0, where="", why=None):
        res = mem.add(text, topic, stance, where=where)
        lid = res.split(":")[-1].split("->")[-1]
        mem.get(lid).update(held=float(held), broke=float(broke), n_held=int(held), n_broke=int(broke))
        memory.set_intent(mem.get(lid), why=why)
        mem.save()
        return lid

    def switch(self, **on):
        names = {"kind_match": "GHOST_KIND_MATCH", "line_asks": "GHOST_LINE_ASKS", "memory_prompt": "GHOST_MEMORY_PROMPT"}
        return mock.patch.dict(os.environ, {names[k]: "1" if v else "0" for k, v in on.items()})

    def cands(self, project, play, question, descs=None, opinion=True):
        kind = predict_mod.current_kind(self.state, project, question)
        return predict_mod.candidate_lines(memory.sheet(self.state), memory.lean(self.state, project), play, {"opinion": opinion},
                                           question, kind, descs=descs)

    def systems(self):
        seen, inner = [], llm.call

        def spy(system, prompt, *a, **k):
            seen.append((system, prompt))
            return inner(system, prompt, *a, **k)
        llm.call = spy
        self.addCleanup(setattr, llm, "call", inner)
        return seen

    def test_the_switches_read_the_environment_and_are_recorded(self):
        self.assertEqual(predict_mod.settings(), {"kind_match": False, "line_asks": True, "memory_prompt": False},
                         "defaults set by the 21h ablation: only B helped without a loss")
        with self.switch(kind_match=True, line_asks=False, memory_prompt=True):
            self.assertEqual(predict_mod.settings(), {"kind_match": True, "line_asks": False, "memory_prompt": True})
        with self.switch(kind_match=False, line_asks=True, memory_prompt=False):
            self.assertEqual(predict_mod.settings(), {"kind_match": False, "line_asks": True, "memory_prompt": False})

    # ---- A: the kind-of-work match
    def test_a_kind_match_lets_in_a_line_of_this_kind_of_work_that_shares_no_word_with_the_question(self):
        lid = self.line(memory.lean(self.state, "tally-landing"), "Hero subheads stay short and punchy.", "copy_length", "short",
                        where="hero subheads", why="a visitor reads one line")
        with self.switch(kind_match=False):
            self.assertNotIn(lid, self.cands("tally-landing", ["length"], "Pick one"), "21g: no shared word, no line")
        with self.switch(kind_match=True):
            self.assertIn(lid, self.cands("tally-landing", ["length"], "Pick one"))

    def test_a_kind_match_still_keeps_a_line_of_another_kind_of_work_out(self):
        lid = self.line(memory.sheet(self.state), "Build dashboards dark, with charcoal page backgrounds.", "background", "dark", held=3,
                        where="dashboards", why="he works on them at night")
        with self.switch(kind_match=True):
            self.assertNotIn(lid, self.cands("tally-landing", ["lightness"], "Pick one"))
            self.assertIn(lid, self.cands("alex-finance-dashboard", ["lightness"], "Pick one"))

    def test_a_kind_match_needs_the_line_to_touch_what_the_options_differ_on(self):
        lid = self.line(memory.sheet(self.state), "You like rounded corners on buttons.", "corners", "rounded", why="soft feels friendly")
        same_shape = ["A page with rounded corners and blue buttons.", "A page with rounded corners and green buttons."]
        other_shape = ["A page with square corners and blue buttons.", "A page with rounded corners and blue buttons."]
        with self.switch(kind_match=True):
            self.assertNotIn(lid, self.cands("alpha", ["color"], "Pick one", descs=same_shape), "only the color differs")
            self.assertIn(lid, self.cands("alpha", ["color"], "Pick one", descs=other_shape), "the descriptions differ on its words")
            self.assertIn(lid, self.cands("alpha", ["roundness"], "Pick one", descs=same_shape), "its dial is in play")

    def test_a_kind_match_changes_nothing_on_the_act_alone_pre_check(self):
        from ghost import fork
        self.line(memory.lean(self.state, "tally-landing"), "Hero subheads stay short and punchy.", "copy_length", "short", held=6,
                  where="hero subheads", why="a visitor reads one line")
        m = {"pick_id": "pre", "project": "tally-landing", "question": "Pick one", "options": self.opts("pre", {"length": 0}, {"length": 4})}
        with self.switch(kind_match=False):
            before = fork.might_act(m, "tally-landing", self.state)
        with self.switch(kind_match=True):
            self.assertEqual(fork.might_act(m, "tally-landing", self.state), before)

    # ---- B: a line with a why is asked about where the dials would decide alone
    def dial_fork(self, tag="b1"):
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        for i in range(4):
            self.click("quiet%d" % i, [{"color": 0}, {"color": 4}], 0)                # the dials: quiet color, option 0 (density 1)
        return {"pick_id": tag, "project": "alpha", "question": "Pick one", "options": self.opts(tag, {"color": 0}, {"color": 4})}

    def predicts(self):
        return len([t for t in self.fake.calls if t.startswith("predict")])

    def test_line_asks_off_the_dials_decide_alone_with_no_model_call(self):
        m = self.dial_fork()
        self.line(memory.lean(self.state, "alpha"), "You go for the densest option.", "imagery", "dense", why="he wants the full picture")
        n = self.predicts()
        with self.switch(line_asks=False):
            p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual((p["used"], p["pick"], self.predicts() - n), ("dial", 0, 0))

    def test_line_asks_on_one_model_call_with_the_line_and_the_line_decides_but_never_acts_alone(self):
        m = self.dial_fork()
        lid = self.line(memory.lean(self.state, "alpha"), "You go for the densest option.", "imagery", "dense", why="he wants the full picture")
        n = self.predicts()
        with self.switch(line_asks=True):
            p = predict_mod.predict(m, "alpha", self.state)
            g = gate_mod.gate(m, "alpha", self.state, prediction=p)
        self.assertEqual(self.predicts() - n, 1, "at most one model call per pick")
        self.assertIn("[%s]" % lid, self.fake.prompts[-1][1])
        self.assertEqual((p["used"], p["line"], p["pick"], p["evidence"]), ("line", lid, 1, 0.0))
        self.assertEqual(p["dials_disagree"]["dial_pick"], 0)
        self.assertNotIn("conflict", p, "an untested line never makes it a conflict")
        self.assertEqual(gate_mod.NEED, 0.70)
        self.assertEqual(g["action"], "ask", "a line nothing has proven can never act alone")

    def test_line_asks_needs_a_why(self):
        m = self.dial_fork()
        self.line(memory.lean(self.state, "alpha"), "You go for the densest option.", "imagery", "dense")
        n = self.predicts()
        with self.switch(line_asks=True):
            p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual((p["used"], self.predicts() - n), ("dial", 0))

    def test_line_asks_when_the_model_says_none_the_dials_keep_the_guess(self):
        m = self.dial_fork()
        self.line(memory.lean(self.state, "alpha"), "You like photos of people.", "imagery", "photos", why="faces build trust")
        n = self.predicts()
        with self.switch(line_asks=True):
            p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual(self.predicts() - n, 1)
        self.assertEqual((p["used"], p["pick"]), ("dial", 0))

    def off_topic_line_gate(self, held, broke, line_asks):
        """A fresh state: the dials 4 picks on color, one lean line on imagery (not in play here) with a why, held/broke as given. The
        model rests on the line at sure 95, agreeing with the dials. -> (used, action) for the next color fork."""
        self.fresh_state("pin-%d-%d-%d" % (held, broke, line_asks))
        m = self.dial_fork("pin")
        lid = self.line(memory.lean(self.state, "alpha"), "You like photos of people.", "imagery", "photos", held=held, broke=broke,
                        why="faces build trust")
        self.fake.predict = lambda prompt: {"pick": re.findall(r"OPTION ([A-Z]): [^\n]*density 1", prompt)[0], "second": None,
                                            "line": lid, "reason": "You like photos of people (%s)." % lid, "sure": 95}
        with self.switch(line_asks=line_asks):
            p = predict_mod.predict(m, "alpha", self.state)
            g = gate_mod.gate(m, "alpha", self.state, prediction=p)
        return p["used"], g["action"]

    def test_line_asks_lets_a_proven_line_act_alone_off_its_topic_from_16_confirmations_and_never_an_unproven_one(self):
        """Review round 3, finding D, pinned as it is (not a fix). With B on, a line with a why is asked about on forks its topic does
        not touch, and the gate treats a proven line there like any line in play: once it has held about 16 times it can act alone.
        With B off the same line never reaches this fork. Moving any number here is a decision: change this test on purpose, and say why."""
        self.assertEqual(gate_mod.NEED, 0.70, "the one bar to act alone is unchanged")
        for held in (16, 100):
            self.assertEqual(self.off_topic_line_gate(held, 0, line_asks=False), ("dial", "ask"), "B off: the line never reaches it")
        self.assertEqual(self.off_topic_line_gate(15, 0, line_asks=True), ("line", "ask"))
        self.assertEqual(self.off_topic_line_gate(16, 0, line_asks=True), ("line", "act"), "B on: the first count that acts alone")
        for n in (0, 1, 5, 20, 40):
            self.assertEqual(self.off_topic_line_gate(n, n, line_asks=True)[1], "ask", "a line with no net proof never acts (held %d)" % n)

    # ---- C: the guesser reads each shown line as rule + why + where
    def test_memory_prompt_reads_each_line_as_rule_why_where_and_asks_where_the_memory_points(self):
        lid = self.line(memory.lean(self.state, "alpha"), "You go for the densest option in stat panels.", "density", "dense",
                        where="stat panels", why="he reads many numbers at a glance")
        seen = self.systems()
        with self.switch(memory_prompt=True):
            p = predict_mod.predict({"pick_id": "c1", "project": "alpha", "question": "The stat panels",
                                     "options": self.opts("c1", {}, {})}, "alpha", self.state)
        system, prompt = [s for s in seen if "WHAT EACH OPTION LOOKS LIKE" in s[1]][-1]
        self.assertTrue(system.startswith(predict_mod.MEMORY_SYS))
        row = re.search(r"\[%s\][^\n]*" % lid, prompt).group(0)
        for part in ("Rule: You go for the densest option in stat panels.", "Why: he reads many numbers at a glance", "Where: stat panels"):
            self.assertIn(part, row)
        self.assertIn("Which option does this person's memory point to, and why?", prompt)
        self.assertEqual((p["used"], p["line"]), ("line", lid))

    def test_memory_prompt_off_or_no_line_shown_is_the_old_prompt(self):
        self.line(memory.lean(self.state, "alpha"), "You go for the densest option.", "density", "dense", why="numbers at a glance")
        seen = self.systems()
        with self.switch(memory_prompt=False):
            predict_mod.predict({"pick_id": "c2", "project": "alpha", "question": "x", "options": self.opts("c2", {}, {})}, "alpha", self.state)
        self.assertTrue(seen[-1][0].startswith(predict_mod.PREDICT_SYS))
        self.assertNotIn("Rule:", seen[-1][1])
        self.fresh_state("empty")
        with self.switch(memory_prompt=True):
            predict_mod.predict({"pick_id": "c3", "project": "alpha", "question": "x", "options": self.opts("c3", {}, {})}, "alpha", self.state)
        self.assertTrue(seen[-1][0].startswith(predict_mod.PREDICT_SYS), "no line shown: nothing for the memory prompt to read")

    def test_the_memory_prompt_is_pinned(self):
        self.assertNotIn("—", predict_mod.MEMORY_SYS)
        self.assertEqual(hashlib.sha256(predict_mod.MEMORY_SYS.encode()).hexdigest()[:12], MEMORY_SYS_HASH,
                         "the memory prompt changed: bump MEMORY_SYS_HASH on purpose, and say why")


class TestClickFirst(DialBase):
    """Clicks come first: the dials are built from live picks only. History from the repo is plain context text (lane 10) and has no
    way into them."""

    def test_history_context_alone_gives_the_dials_no_opinion_however_much_of_it_there_is(self):
        lines = [seed_mod._ctx("git", "Tends to go square on corners: %d of %d UI changes in p%d went that way." % (n + 9, n + 10, n),
                               "git s%03d" % n, "p%d" % n, "2026-12-03", time.time()) for n in range(30)]
        seed_mod.apply("alpha", lines, self.state)
        m = {"pick_id": "h1", "project": "alpha", "options": self.opts("h1", {"roundness": 0, "color": 0}, {"roundness": 4, "color": 4})}
        g = gate_mod.gate(m, "alpha", self.state)
        self.assertEqual((g["prediction"]["used"], g["prediction"]["evidence"], g["action"]), ("guess", 0.0, "ask"))


if __name__ == "__main__":
    unittest.main()
