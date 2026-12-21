"""Learning from a click (ghost/learn.py): all or nothing, gentle, never flipped or erased by one reply. Fake model only."""
import os, random, sys, unittest


from tests.support import Base, FailOnce, ANY_LINE, moment
from ghost import gate as gate_mod, learn as learn_mod, lessons, llm, memory, predict as predict_mod
from ghost.state import State


class TestLearn(Base):
    @ANY_LINE    # tests another mechanic; a fresh line may override here (the earned-record rule has its own tests)
    def test_click_learns_from_losers_scores_the_reason_and_writes_the_record(self):
        sh = memory.sheet(self.state)
        sh.add("You always go for the densest option.", "density", "dense")
        sh.save()
        m = moment(1, [2, 9, 4, 1])
        p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual(p["pick"], 1)
        out = learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 5000, "signals": {"dwell_ms": [100, 900, 3000, 50]}, "action": "ask"}, "alpha", self.state)
        self.assertEqual((out["reason_line"], out["reason_result"]), ("S1", "confirmed"))
        self.assertEqual(memory.sheet(self.state).lines[0]["held"], 1.5)   # counted once (reason confirmed, not double-counted as "supports"), weighed 1.5 for a fast pick
        rec = self.state.read_jsonl("record.jsonl")
        self.assertEqual((rec[0]["right"], rec[0]["sure"], rec[0]["project"]), (True, 90, "alpha"))
        learn_prompt = [pr for t, pr in self.fake.prompts if t.startswith("learn")][0]
        self.assertEqual(learn_prompt.count("beat OPTION"), 3)       # 3 lessons from 1 click on 4
        self.assertIn("close", learn_prompt)

    @ANY_LINE    # tests another mechanic; a fresh line may override here (the earned-record rule has its own tests)
    def test_wrong_call_contradicts_the_reason_line(self):
        sh = memory.sheet(self.state)
        sh.add("You always go for the densest option.", "density", "dense")
        sh.save()
        m = moment(1, [2, 9, 4, 1])
        p = predict_mod.predict(m, "alpha", self.state)
        out = learn_mod.learn(m, p, {"chosen": 3, "ms_to_pick": 15000, "action": "act"}, "alpha", self.state)
        self.assertEqual(out["reason_result"], "contradicted")
        rec = self.state.read_jsonl("record.jsonl")[0]
        self.assertEqual((rec["right"], rec["overrode"]), (False, True))

    def test_none_of_these_is_a_miss_and_every_option_is_a_loser(self):
        m = moment(1, [2, 9, 4, 1])
        p = predict_mod.predict(m, "alpha", self.state)
        learn_mod.learn(m, p, {"chosen": None, "ms_to_pick": 12000, "action": "ask"}, "alpha", self.state)
        self.assertFalse(self.state.read_jsonl("record.jsonl")[0]["right"])
        lp = [pr for t, pr in self.fake.prompts if t.startswith("learn")][0]
        self.assertEqual(lp.count("The user rejected OPTION"), 4)


class TestMadeUpUser(Base):
    """A made-up user with a known rule: always picks the densest option.

    HONEST LIMIT: this only proves the plumbing (picture, memory, gate and record all connect, and the gate moves from ask to act
    once the record is good). The fake model WRITES THE RULE ITSELF when it sees the winner is denser, so it does not show that a real
    model would find a rule. Only real use can show that."""

    def test_after_40_picks_the_sheet_holds_the_rule_in_words_and_the_gate_moves_from_ask_to_act(self):
        rng = random.Random(7)
        actions, rights = [], []
        for i in range(40):                              # the 95 percent bound needs more than 20 picks behind one line
            divs = rng.sample(range(1, 30), 4)
            m = moment(i, divs)
            g = gate_mod.gate(m, "alpha", self.state)
            actions.append(g["action"])
            truth = max(range(4), key=lambda j: divs[j])
            click = {"chosen": truth, "ms_to_pick": 9000, "signals": {"dwell_ms": [500] * 4}, "action": g["action"], "shown_order": g["display_order"]}
            out = learn_mod.learn(m, g["prediction"], click, "alpha", self.state)
            rights.append(out["right"])
        self.assertEqual(actions[0], "ask")
        self.assertEqual(actions[-1], "act")
        self.assertIn("act", actions)
        self.assertEqual(actions.index("act") > 0, True)
        sheet_text = " ".join(l["text"].lower() for l in memory.sheet(self.state).lines)
        self.assertIn("densest", sheet_text)
        self.assertLessEqual(len(memory.sheet(self.state).lines), 12)
        self.assertTrue(all(rights[3:]))                 # once the rule is on the sheet it is right every time
        rec = self.state.read_jsonl("record.jsonl")                 # the record agrees with what the gate did
        self.assertEqual(len(rec), 40)
        self.assertEqual(sum(1 for r in rec if r.get("action") == "act"), actions.count("act"))
        self.assertFalse(any(r.get("overrode") for r in rec))


class TestLearnIsSafe(Base):
    def _setup(self):
        sh = memory.sheet(self.state)
        sh.add("You always go for the densest option.", "density", "dense")
        sh.save()
        m = moment(1, [2, 9, 4, 1])
        return m, predict_mod.predict(m, "alpha", self.state)

    def test_a_failed_model_call_changes_nothing_and_the_retry_works(self):
        m, p = self._setup()
        good = self.fake
        with open(self.state.path("sheet.json")) as fh:
            before = fh.read()

        def down(*a, **k):
            if a[3].startswith("learn"):
                raise RuntimeError("model down")
            return good(*a, **k)
        llm.call = down
        click = {"chosen": 1, "ms_to_pick": 15000, "action": "ask"}
        with self.assertRaises(RuntimeError):
            learn_mod.learn(m, p, click, "alpha", self.state)
        with open(self.state.path("sheet.json")) as fh:
            self.assertEqual(fh.read(), before)
        self.assertEqual(self.state.read_jsonl("record.jsonl"), [])
        self.assertEqual(self.state.read_jsonl("archive.jsonl"), [])
        llm.call = good
        learn_mod.learn(m, p, click, "alpha", self.state)
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)
        self.assertEqual(memory.sheet(self.state).lines[0]["held"], 1.0)

    def test_learning_the_same_pick_twice_counts_once(self):
        m, p = self._setup()
        click = {"chosen": 1, "ms_to_pick": 15000, "action": "ask"}
        learn_mod.learn(m, p, click, "alpha", self.state)
        again = learn_mod.learn(m, p, click, "alpha", self.state)
        self.assertIn("skipped", again)
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)
        self.assertEqual(memory.sheet(self.state).lines[0]["held"], 1.0)


class TestChangesAreGentle(Base):
    def _strong(self):
        sh = memory.sheet(self.state)
        sh.add("You go for dark backgrounds.", "background", "dark")
        for _ in range(5):
            sh.score("S1", held=True)
        return sh

    def test_a_rewrite_with_no_text_does_not_blank_the_line(self):
        sh = self._strong()
        self.assertFalse(sh.rewrite("S1", "   "))
        self.assertFalse(sh.rewrite("S1", None))
        self.assertEqual((sh.lines[0]["text"], sh.lines[0]["held"]), ("You go for dark backgrounds.", 5.0))

    def test_learn_ignores_a_rewrite_that_has_no_text(self):
        sh = self._strong()
        sh.save()
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": [{"id": "S1"}]}
        m = moment(1, [2, 9, 4, 1])
        p = {"pick": 1, "second": None, "reason": "r", "sure": 50, "line": "none", "pick_id": m["pick_id"], "project": "alpha", "descs": ["a"] * 4}
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 15000}, "alpha", self.state)
        line = memory.sheet(self.state).lines[0]
        self.assertEqual((line["text"], line["held"]), ("You go for dark backgrounds.", 5.0))

    def test_one_contradicting_click_weakens_a_strong_line_and_does_not_erase_it(self):
        sh = self._strong()
        res = sh.add("You go for light backgrounds.", "background", "light")
        self.assertEqual(res, "kept:S1")
        self.assertEqual((sh.lines[0]["text"], sh.lines[0]["held"], sh.lines[0]["broke"]), ("You go for dark backgrounds.", 5.0, 1.0))
        res = sh.add("You go for light backgrounds.", "background", "light")      # the same push again: a second break, but 2 breaks do not beat 5 holds
        self.assertEqual(res, "kept:S1")
        self.assertIn("dark", sh.lines[0]["text"])
        self.assertEqual(sh.lines[0]["broke"], 2.0)


class TestPickWeightsChangeWhatIsLearned(Base):
    def _run(self, name, wrong_clicks):
        st = State(os.path.join(self.tmp, name, "ghost_state"))
        sh = memory.sheet(st)
        sh.add("You always go for the densest option.", "density", "dense")
        sh.score("S1", held=True)
        sh.save()
        for i, (ms, sig) in enumerate(wrong_clicks):
            m = moment(i, [2, 9, 4, 1])
            p = predict_mod.predict(m, "alpha", st)
            learn_mod.learn(m, p, {"chosen": 3, "ms_to_pick": ms, "signals": sig, "action": "ask"}, "alpha", st)
        return memory.sheet(st)

    @ANY_LINE    # tests another mechanic; a fresh line may override here (the earned-record rule has its own tests)
    def test_a_fast_low_wander_pick_breaks_a_wrong_line_sooner_than_a_slow_one(self):
        fast = self._run("fast", [(2000, {"mouse_px": 800})])
        slow = self._run("slow", [(60000, None)])
        self.assertGreater(fast.lines[0]["broke"], slow.lines[0]["broke"])  # one fast clear miss breaks it harder than a slow one
        self.assertEqual(self._run("fast2", [(2000, {"mouse_px": 800})] * 2).lines, [])
        self.assertEqual(self._run("slow2", [(60000, None)] * 2).lines, [])  # broke 2 clicks, held none: it leaves either way (live run 3)

    def test_calling_the_runner_up_breaks_the_line_less_than_a_clear_loss(self):
        close = self._run("close", [(15000, {"dwell_ms": [100, 5000, 100, 100]})])      # predicted option 1 was looked at longest
        clear = self._run("clear", [(15000, {"dwell_ms": [5000, 100, 100, 100]})])
        self.assertEqual(close.lines[0]["broke"], 0.5)
        self.assertEqual(clear.lines[0]["broke"], 1.0)

    def test_the_numbers_live_in_one_place(self):
        self.assertGreater(lessons.pick_weight(2000, {"mouse_px": 800}), lessons.pick_weight(15000, None))
        self.assertGreater(lessons.pick_weight(15000, None), lessons.pick_weight(60000, {"mouse_px": 9000}))
        self.assertLess(lessons.CLOSE_LOSS_BREAK, 1.0)


class TestLearnIsAllOrNothing(Base):
    def _set(self):
        sh = memory.sheet(self.state)
        sh.add("You always go for the densest option.", "density", "dense")
        sh.save()
        ln = memory.lean(self.state, "alpha")
        ln.add("You go for lots of boxes here.", "layout", "dense")
        ln.save()
        m = moment(1, [2, 9, 4, 1])
        p = {"pick": 1, "second": None, "reason": "r", "sure": 70, "line": "P1", "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["density 2", "density 9", "density 4", "density 1"], "order": [0, 1, 2, 3]}
        return m, p

    def test_cut_off_at_each_write_then_retry_gives_one_count_and_one_record_row(self):
        for kind, rel in (("write_json", "lean/alpha.json"), ("write_json", "sheet.json"), ("append_jsonl", "record.jsonl"),
                          ("append_jsonl", "archive.jsonl"), ("write_json", "journal.json")):
            with self.subTest(write=rel):
                self.state = State(os.path.join(self.tmp, rel.replace("/", "_"), "ghost_state"))
                m, p = self._set()
                # the reply narrows the young line S1 (same stance, a where), so this click also writes an archive row
                self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [],
                                                  "rewrite": [{"id": "S1", "topic": "density", "stance": "dense", "where": "sparse pages", "text": "You go for sparse pages."}]}
                cut = FailOnce(self.state, kind, rel)
                click = {"chosen": 1, "ms_to_pick": 15000, "action": "ask", "shown_order": [0, 1, 2, 3]}
                with self.assertRaises(OSError):
                    learn_mod.learn(m, p, click, "alpha", self.state)
                self.assertFalse(cut.armed, "the write that should fail never happened")
                cut.off()
                learn_mod.learn(m, p, click, "alpha", self.state)             # the retry
                learn_mod.learn(m, p, click, "alpha", self.state)             # and a third call must still do nothing
                rows = [r for r in self.state.read_jsonl("record.jsonl") if r["pick_id"] == m["pick_id"]]
                self.assertEqual(len(rows), 1)
                self.assertEqual(memory.lean(self.state, "alpha").get("P1")["held"], 1.0)
                self.assertEqual(memory.sheet(self.state).learned.count(m["pick_id"]), 1)
                self.assertEqual(memory.sheet(self.state).get("S1")["text"], "You go for sparse pages.")
                self.assertFalse(os.path.exists(self.state.path("journal.json")))
                arch = [r for r in self.state.read_jsonl("archive.jsonl") if r["reason"].startswith("narrowed")]
                self.assertEqual(len(arch), 1)

    def test_the_gate_sees_a_cut_off_learn_as_finished(self):
        m, p = self._set()
        cut = FailOnce(self.state, "append_jsonl", "record.jsonl")
        with self.assertRaises(OSError):
            learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask"}, "alpha", self.state)
        cut.off()
        gate_mod.gate(moment(2, [2, 9, 4, 1]), "alpha", self.state, prediction=dict(p, pick_id="M002"))
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)


class TestOneReplyCannotEraseALine(Base):
    def _strong(self):
        sh = memory.sheet(self.state)
        sh.add("You go for dark backgrounds.", "background", "dark")
        for _ in range(5):
            sh.score("S1", held=True)
        sh.save()
        return moment(1, [2, 9, 4, 1])

    def _learn(self, m, reply):
        self.fake.learn = lambda prompt: reply
        p = {"pick": 1, "second": None, "reason": "r", "sure": 50, "line": "none", "pick_id": m["pick_id"], "project": "alpha", "descs": ["a"] * 4}
        return learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 15000}, "alpha", self.state)

    def _line(self):
        l = memory.sheet(self.state).lines[0]
        return l["text"], l["held"], l["broke"]

    def test_naming_the_same_line_twice_in_rewrite_changes_it_once(self):
        m = self._strong()
        rw = {"id": "S1", "topic": "background", "stance": "light", "text": "You go for light backgrounds."}
        out = self._learn(m, {"supports": [], "contradicts": [], "new": [], "rewrite": [rw, dict(rw)]})
        self.assertEqual(out["applied"], ["kept:S1"])
        self.assertEqual(self._line(), ("You go for dark backgrounds.", 5.0, 1.0))          # the flip proposal IS the click going against S1: one break, once

    def test_a_rewrite_plus_a_same_topic_new_in_one_reply_changes_it_once(self):
        m = self._strong()
        out = self._learn(m, {"supports": [], "contradicts": [], "rewrite": [{"id": "S1", "topic": "background", "stance": "light", "text": "You go for light backgrounds."}],
                              "new": [{"scope": "sheet", "topic": "background", "stance": "light", "text": "You go for light backgrounds."}]})
        self.assertEqual(out["applied"][0], "kept:S1")
        self.assertEqual(self._line(), ("You go for dark backgrounds.", 5.0, 1.0))

    def test_text_that_is_not_text_is_refused_and_does_not_crash(self):
        m = self._strong()
        self._learn(m, {"supports": [], "contradicts": [], "rewrite": [{"id": "S1", "text": 5}],
                        "new": [{"scope": "sheet", "topic": 7, "stance": ["x"], "text": 5}, {"scope": "sheet", "topic": "color", "stance": "warm", "text": {"a": 1}}]})
        self.assertEqual(self._line(), ("You go for dark backgrounds.", 5.0, 0.0))
        self.assertEqual(len(memory.sheet(self.state).lines), 1)
        sh = memory.sheet(self.state)
        self.assertFalse(sh.rewrite("S1", 5))
        self.assertEqual(sh.add(5, "color", "warm"), "empty")


    def test_a_rewrite_with_an_id_that_is_not_text_is_skipped_and_does_not_crash(self):
        m = self._strong()
        out = self._learn(m, {"supports": [], "contradicts": [], "new": [],
                              "rewrite": [{"id": 5, "text": "You go for light backgrounds."}, {"id": ["S1"], "text": "You go for light backgrounds."},
                                          {"id": None, "text": "You go for light backgrounds."}]})
        self.assertEqual(out["applied"], [])
        self.assertEqual(self._line(), ("You go for dark backgrounds.", 5.0, 0.0))

    def test_a_rewrite_about_shown_position_does_not_weaken_a_strong_line(self):
        m = self._strong()
        out = self._learn(m, {"supports": [], "contradicts": [], "new": [],
                              "rewrite": [{"id": "S1", "topic": "background", "stance": "light", "text": "You pick the first option shown."}]})
        self.assertEqual(out["applied"], ["refused-position"])
        self.assertEqual(self._line(), ("You go for dark backgrounds.", 5.0, 0.0))
        self.assertIsNone(memory.sheet(self.state).lines[0]["challenger"])
        sh = memory.sheet(self.state)
        self.assertEqual(sh.propose_change("S1", "You go for option 2.", "background", "light"), "refused-position")
        self.assertEqual(sh.add("You go for option 2.", "background", "light"), "refused-position")
        self.assertEqual(sh.lines[0]["broke"], 0.0)


class TestOneClickNeverFlipsALine(Base):
    """The first live practice run: one click rewrote the general line S1 into its opposite, twice, and each rewrite wiped its record."""

    def _line(self, text="You go for airy, spacious screens.", topic="density", stance="airy", held=1, where=None):
        sh = memory.sheet(self.state)
        sh.add(text, topic, stance, where=where)
        for _ in range(held):
            sh.score("S1", held=True)
        sh.save()

    def _learn(self, i, reply, chosen=1, predicted_line="none"):
        m = moment(i, [2, 9, 4, 1])
        self.fake.learn = lambda prompt: reply
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": predicted_line, "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["a"] * 4, "order": [0, 1, 2, 3]}
        return learn_mod.learn(m, p, {"chosen": chosen, "ms_to_pick": 15000, "action": "ask"}, "alpha", self.state)

    def _sheet(self):
        return memory.sheet(self.state)

    def _compact(self, scope="sheet", **extra):
        return dict({"scope": scope, "topic": "density", "stance": "compact", "text": "You go for compact stat cards."}, **extra)

    def test_a_click_against_a_line_counts_a_break_and_does_not_rewrite_it_into_its_opposite(self):
        self._line()
        out = self._learn(1, {"supports": [], "contradicts": ["S1"], "rewrite": [], "new": [self._compact()]})
        l = self._sheet().get("S1")
        self.assertEqual((l["text"], l["stance"], l["rewrites"]), ("You go for airy, spacious screens.", "airy", 0))
        self.assertEqual((l["n_broke"], l["held"]), (1, 1.0))
        self.assertGreater(l["broke"], 0)
        self.assertEqual(out["applied"], ["kept:S1"])                         # lane 19r: the general opposite line goes to the sheet, and one click never flips S1

    def test_a_flip_written_as_a_rewrite_is_held_back_the_same_way(self):
        self._line()
        out = self._learn(1, {"supports": [], "contradicts": ["S1"], "new": [],
                              "rewrite": [{"id": "S1", "topic": "density", "stance": "compact", "text": "You go for compact screens."}]})
        l = self._sheet().get("S1")
        self.assertEqual((out["applied"], l["text"], l["n_broke"], l["held"]), (["kept:S1"], "You go for airy, spacious screens.", 1, 1.0))
        self.assertTrue(any(a["reason"].startswith("held back") for a in self.state.read_jsonl("archive.jsonl")))

    def test_a_different_wording_of_the_same_stance_is_never_a_break_or_a_clash(self):
        self._line(text="You go for very sparse, airy screens.", stance="sparse")
        out = self._learn(1, {"supports": ["S1"], "contradicts": [], "rewrite": [],
                              "new": [{"scope": "project", "topic": "density", "stance": "sparse, airy rows", "text": "You like airy table rows."}]})
        l = self._sheet().get("S1")
        self.assertEqual((l["n_broke"], l["n_held"], l["text"]), (0, 2, "You go for very sparse, airy screens."))
        self.assertEqual(out["applied"], ["added:P1"])                                 # a different where on the lean: its own line
        self.assertTrue(memory.same_stance("sparse", "sparse, not dense"))
        self.assertTrue(memory.same_stance("tight, compact", "compact"))
        self.assertFalse(memory.same_stance("dense", "not dense"))
        self.assertFalse(memory.same_stance("low-contrast", "high-contrast"))
        self.assertFalse(memory.same_stance("airy", "tight, compact"))

    def test_a_flip_written_as_a_rewrite_without_contradicts_still_leaves_a_break(self):
        self._line(held=0)
        flip = {"supports": [], "contradicts": [], "new": [],
                "rewrite": [{"id": "S1", "topic": "density", "stance": "compact", "text": "You go for compact screens."}]}
        self.assertEqual(self._learn(1, flip)["applied"], ["kept:S1"])
        self.assertEqual(self._sheet().get("S1")["n_broke"], 1)
        self.assertEqual(self._learn(2, flip)["applied"], ["rewrote:S1"])             # the evidence builds up even if `contradicts` is forgotten

    def test_an_opposite_new_line_on_the_same_memory_is_a_break_too(self):
        self._line(held=0)
        out = self._learn(1, {"supports": [], "contradicts": [], "rewrite": [], "new": [self._compact(scope="sheet", where="")]})
        self.assertEqual(out["applied"], ["kept:S1"])                                # lane 19r: a general line goes to the sheet at once: a break there
        self.assertEqual(self._sheet().get("S1")["n_broke"], 1)
        sh = self._sheet()
        self.assertEqual(sh.add("You go for compact screens.", "density", "compact"), "rewrote:S1")   # the second break, never held: replaced

    def test_a_proposal_the_click_did_not_go_against_never_breaks_the_line(self):
        self._line()
        out = self._learn(1, {"supports": [], "contradicts": [], "rewrite": [], "new": [self._compact(scope="project")]})
        l = self._sheet().get("S1")
        self.assertEqual((l["n_broke"], l["broke"], l["text"]), (0, 0, "You go for airy, spacious screens."))
        self.assertEqual(out["applied"], ["added:P1"])                                 # the lean is a different memory: no clash with the sheet line

    def test_the_same_click_cannot_both_support_a_line_and_break_it(self):
        self._line()
        out = self._learn(1, {"supports": ["S1"], "contradicts": [], "new": [],
                              "rewrite": [{"id": "S1", "topic": "density", "stance": "compact", "text": "You go for compact screens."}]})
        l = self._sheet().get("S1")
        self.assertEqual((out["applied"], l["n_broke"], l["n_held"], l["text"]), (["kept:S1"], 0, 2, "You go for airy, spacious screens."))

    def test_conflicting_evidence_narrows_the_old_line_keeps_its_record_and_adds_a_second_line(self):
        self._line()
        out = self._learn(1, {"supports": [], "contradicts": ["S1"],
                              "rewrite": [{"id": "S1", "topic": "density", "stance": "airy", "where": "lists and empty states",
                                           "text": "You go for airy lists and empty states."}],
                              "new": [self._compact(scope="project", where="stat cards")]})
        l = self._sheet().get("S1")
        self.assertEqual((l["text"], l["where"], l["rewrites"], l["n_held"], l["n_broke"]), ("You go for airy lists and empty states.", "lists and empty states", 0, 1, 1))
        self.assertEqual(l["held"], 1.0)                                          # history kept: the line that was right keeps its credit
        self.assertEqual(out["applied"], ["narrowed:S1", "added:P1"])
        lean = memory.lean(self.state, "alpha").lines
        self.assertEqual([(x["stance"], x["where"]) for x in lean], [("compact", "stat cards")])

    def test_a_line_is_replaced_by_the_second_break_when_it_never_held_and_not_before(self):
        self._line(held=0)
        flip = {"supports": [], "contradicts": ["S1"], "new": [],
                "rewrite": [{"id": "S1", "topic": "density", "stance": "compact", "text": "You go for compact screens."}]}
        self.assertEqual(self._learn(1, flip)["applied"], ["kept:S1"])
        self.assertEqual(self._sheet().get("S1")["stance"], "airy")
        self.assertEqual(self._learn(2, flip)["applied"], ["rewrote:S1"])
        l = self._sheet().get("S1")
        self.assertEqual((l["stance"], l["held"], l["broke"], l["n_broke"], l["rewrites"]), ("compact", 0.0, 0.0, 0, 1))

    def test_a_line_that_held_more_than_it_broke_survives_two_breaks(self):
        self._line(held=3)
        flip = {"supports": [], "contradicts": ["S1"], "new": [],
                "rewrite": [{"id": "S1", "topic": "density", "stance": "compact", "text": "You go for compact screens."}]}
        for i in (1, 2):
            self.assertEqual(self._learn(i, flip)["applied"], ["kept:S1"])
        self.assertEqual(self._sheet().get("S1")["stance"], "airy")
        self.assertEqual(self._learn(3, flip)["applied"], ["kept:S1"])             # 3 breaks, 3 holds: still not MORE breaks than holds
        self.assertEqual(self._learn(4, flip)["applied"], ["rewrote:S1"])

    def test_one_pick_makes_an_unsure_sheet_line_not_a_lean_line(self):
        out = self._learn(1, {"supports": [], "contradicts": [], "rewrite": [],
                              "new": [{"scope": "sheet", "topic": "color", "stance": "warm", "text": "You go for warm colors."}]})
        self.assertEqual([(l["text"], l["unsure"]) for l in self._sheet().lines], [("You go for warm colors.", True)])   # lane 19r
        self.assertEqual(memory.lean(self.state, "alpha").lines, [])
        self.assertEqual(out["applied"], ["added:S1"])

    def test_a_second_pick_that_says_the_same_makes_it_a_sheet_line(self):
        said = {"supports": [], "contradicts": [], "rewrite": [],
                "new": [{"scope": "sheet", "topic": "color", "stance": "warm", "text": "You go for warm colors."}]}
        self._learn(1, said)
        self._learn(1, said)                                                     # the SAME pick again does not count twice
        self.assertEqual([(l["n_held"], l["unsure"]) for l in self._sheet().lines], [(0, True)])
        out = self._learn(2, said)
        self.assertEqual([(l["text"], l["n_held"], l["unsure"]) for l in self._sheet().lines], [("You go for warm colors.", 1, False)])
        self.assertEqual(out["applied"], ["already-known:S1"])                   # lane 19r: the second pick firms the line, never a second line

    def test_a_second_pick_that_supports_the_project_line_also_makes_the_sheet_line(self):
        self._learn(1, {"supports": [], "contradicts": [], "rewrite": [],
                        "new": [{"scope": "sheet", "topic": "color", "stance": "warm", "text": "You go for warm colors."}]})
        out = self._learn(2, {"supports": ["S1"], "contradicts": [], "new": [], "rewrite": []})   # lane 19r: it is on the sheet from pick 1
        self.assertEqual(out["applied"], [])
        self.assertEqual([(l["text"], l["unsure"]) for l in self._sheet().lines], [("You go for warm colors.", False)])
        self.assertEqual(memory.lean(self.state, "alpha").lines, [])

    def test_the_caps_still_hold_and_what_leaves_goes_to_the_archive(self):
        sh = memory.sheet(self.state)
        topics = [t for t in memory.TOPICS if t != "other"]
        for i in range(12):                    # lane 20c: room per area (AREA_MAX each), SHEET_ROOM in all
            sh.add("Sheet fact %d." % i, topics[i % len(topics)], "s%d" % i, where="w%d" % i)
        for i in range(40):
            sh.add("More sheet fact %d." % i, topics[i % len(topics)], "t%d" % i, where="x%d" % i)
        self.assertLessEqual(len(sh.lines), memory.SHEET_ROOM)
        self.assertLessEqual(max(sum(1 for l in sh.lines if memory.area_of(l) == a) for a in memory.AREAS), memory.AREA_MAX)
        ln = memory.lean(self.state, "alpha")
        for i in range(20):
            ln.add("Lean fact %d." % i, topics[i % len(topics)], "s%d" % i, where="w%d" % i)
        self.assertLessEqual(len(ln.lines), 8)
        self.assertTrue(any(a["reason"].startswith(("pushed out", "not stronger")) for a in self.state.read_jsonl("archive.jsonl")))


if __name__ == "__main__":
    unittest.main()
