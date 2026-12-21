"""Lane 19r: what Ghost Intel learns about the person carries to the next project, for any kind of work. Fake model only."""
import json, os, shutil, unittest

from tests.support import Base, moment
from ghost import learn as learn_mod, lessons, memory, predict as predict_mod, signals as sig_mod, sleep as sleep_mod
from ghost.state import State

# The real state after two builds and 29 answered cards (the sheet and both leans, copied as they were on 2026-12-13).
REAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "lane19r_state")


def reply(*new, supports=(), contradicts=()):
    return {"supports": list(supports), "contradicts": list(contradicts), "rewrite": [], "new": list(new)}


def general(text, topic="background", stance="dark", area="look", where=""):
    return {"scope": "sheet", "topic": topic, "stance": stance, "area": area, "where": where, "text": text}


class _Learn(Base):
    def _learn(self, i, rep, project="alpha", chosen=1, ms=15000, signals=None, note=None, pred_line="none", pick=0):
        m = moment(i, [2, 9, 4, 1], project=project)
        self.fake.learn = lambda prompt: rep
        p = {"pick": pick, "second": None, "reason": "r", "sure": 40, "line": pred_line, "pick_id": m["pick_id"], "project": project,
             "descs": ["a"] * 4, "order": [0, 1, 2, 3]}
        click = {"chosen": chosen, "ms_to_pick": ms, "action": "ask"}
        if signals is not None:
            click["signals"] = signals
        if note:
            click["note"] = note
        return learn_mod.learn(m, p, click, project, self.state)


class TestItem1GeneralLinesReachTheSheetOnTheFirstPick(_Learn):
    def test_a_general_line_is_written_to_the_sheet_on_its_first_pick_as_unsure(self):
        out = self._learn(1, reply(general("You go for dark charcoal pages.")))
        sh = memory.sheet(self.state)
        self.assertEqual([l["text"] for l in sh.lines], ["You go for dark charcoal pages."])
        self.assertTrue(sh.lines[0]["unsure"])
        self.assertTrue(sh.lines[0]["general"])
        self.assertEqual(memory.lean(self.state, "alpha").lines, [])
        self.assertEqual(out["applied"], ["added:S1"])

    def test_a_later_pick_in_another_project_that_agrees_makes_it_firmer(self):
        self._learn(1, reply(general("You go for dark charcoal pages.")))
        self._learn(2, reply(general("You go for dark pages.")), project="beta")      # the same fact, said again in another project
        l = memory.sheet(self.state).lines
        self.assertEqual(len(l), 1)
        self.assertEqual(l[0]["n_held"], 1)
        self.assertFalse(l[0]["unsure"])
        self._learn(3, reply(supports=["S1"]), project="gamma")
        self.assertEqual(memory.sheet(self.state).get("S1")["n_held"], 2)

    def test_a_line_about_this_projects_content_stays_on_the_lean(self):
        self._learn(1, reply({"scope": "project", "topic": "imagery", "stance": "pie chart", "area": "layout",
                              "where": "spending overview", "text": "You want a pie chart beside the category cards."}))
        self.assertEqual(memory.sheet(self.state).lines, [])
        ln = memory.lean(self.state, "alpha").lines
        self.assertEqual(len(ln), 1)
        self.assertFalse(ln[0]["general"])

    def test_the_prompt_asks_the_same_call_for_general_or_project_and_an_area(self):
        self._learn(1, reply())
        self.assertIn('"area"', learn_mod.LEARN_SYS)
        self.assertIn("look, layout, words, motion, code, structure, other", learn_mod.LEARN_SYS)
        self.assertEqual(sum(1 for t, _ in self.fake.prompts if t.startswith("learn")), 1)     # no extra call

    def test_migration_offers_general_looking_lean_lines_to_the_sheet_once(self):
        ln = memory.Memory(self.state, "lean/shop.json", memory.LEAN_MAX, "lean:shop")
        ln.lines = [memory.new_line("P1", "You go for dark charcoal pages over cream.", "background", "dark", 3, where="shop dashboards"),
                    memory.new_line("P2", "You want the regulars list to look richer.", "other", "rich", 3, where="regulars list"),
                    memory.new_line("P3", "Cards all match in size; text never wraps to stretch one.", "layout", "uniform cards", 3, where="people cards")]
        for l in ln.lines:
            del l["general"], l["area"]                 # an old save: no tags at all
        ln.next_id = 4
        ln.save()
        sh = memory.sheet(self.state)
        texts = sorted(l["text"] for l in sh.lines)
        self.assertEqual(texts, ["Cards all match in size; text never wraps to stretch one.", "You go for dark charcoal pages over cream."])
        self.assertTrue(all(l["unsure"] for l in sh.lines))
        self.assertEqual([l["where"] for l in sorted(sh.lines, key=lambda l: l["text"])], ["people cards", "dashboards"])   # 'shop' named the project
        self.assertEqual(len(memory.lean(self.state, "shop").lines), 3)                 # the lean keeps its lines
        self.assertEqual(len(memory.sheet(self.state).lines), 2)                        # once only


class TestItem2AreaTag(_Learn):
    def test_every_new_line_carries_an_area_from_the_same_call(self):
        self._learn(1, reply(general("Functions stay short and named in plain words.", topic="other", stance="small functions", area="code")))
        self.assertEqual(memory.sheet(self.state).lines[0]["area"], "code")

    def test_a_bad_or_missing_area_falls_back_by_a_simple_rule_and_old_lines_read(self):
        self.assertEqual(memory.norm_area("CODE", "other"), "code")
        self.assertEqual(memory.norm_area("nonsense", "background"), "look")
        self.assertEqual(memory.norm_area(None, "other"), "other")
        self.assertEqual(memory.area_of({"topic": "color"}), "look")
        self.assertEqual(memory.area_of({"topic": "other"}), "other")
        self.assertEqual(memory.area_of({"topic": "copy_length"}), "words")


class TestItem3SharperNotLonger(_Learn):
    def test_40_picks_never_make_more_than_12_sheet_lines_and_what_leaves_is_archived(self):
        topics = [t for t in memory.TOPICS if t != "other"]
        for i in range(40):
            self._learn(i, reply(general("Distinct taste number %d about %s things." % (i, "zq%dx" % i), topic=topics[i % len(topics)],
                                         stance="s%d" % i, where="w%d" % i)), project="p%d" % (i % 5))
            self.assertLessEqual(len(memory.sheet(self.state).lines), memory.SHEET_MAX)
        arch = self.state.read_jsonl("archive.jsonl")
        self.assertTrue(any(a.get("scope") == "sheet" for a in arch))

    def test_two_lines_saying_the_same_thing_become_one(self):
        self._learn(1, reply(general("You like a touch of color and life in status lines.", topic="color", stance="lively accents", where="status lines")))
        self._learn(2, reply(general("You like a touch of color and life in your status lines.", topic="color", stance="lively accents",
                                     where="status line")), project="beta")                # same topic and stance, other where, same words
        self.assertEqual(len(memory.sheet(self.state).lines), 1)

    def test_sleep_merges_two_sheet_lines_that_say_the_same_thing(self):
        sh = memory.sheet(self.state)
        sh.lines = [memory.new_line("S1", "Cards all match in size; text never wraps to stretch one.", "layout", "uniform", 1, where="people cards"),
                    memory.new_line("S2", "Cards all match in size, text never wraps to stretch one.", "layout", "uniform", 1, where="cards")]
        sh.next_id = 3
        sh.save()
        sleep_mod.run(self.state)
        self.assertEqual(len(memory.sheet(self.state).lines), 1)
        self.assertTrue(any(a["reason"].startswith("nightly sleep: merged") for a in self.state.read_jsonl("archive.jsonl")))


class TestOppositeLinesAreNeverTheSameLine(_Learn):
    """Review blocker: word overlap without the negation words read opposite lines as one line."""
    PAIRS = [("You never use drop shadows on cards.", "depth", "no shadows", "You use drop shadows on cards.", "depth", "shadows"),
             ("Headings big and bold on landing pages.", "type_size", "big", "Headings small and bold on landing pages.", "type_size", "small"),
             ("You want no borders on cards.", "depth", "no borders", "You want thick borders on cards.", "depth", "thick borders")]

    def test_the_word_check_never_calls_opposites_the_same(self):
        for a, ta, sa, b, tb, sb in self.PAIRS:
            with self.subTest(a=a):
                self.assertFalse(memory.same_line({"text": a, "topic": ta, "stance": sa}, {"text": b, "topic": tb, "stance": sb}))
        self.assertFalse(memory.similar_text("You never use drop shadows on cards.", "You use drop shadows on cards."))

    def test_a_a_pick_against_the_line_never_makes_it_firm(self):
        self._learn(1, reply(general("You use drop shadows on cards.", topic="depth", stance="shadows")))
        out = self._learn(2, reply(general("You never use drop shadows on cards.", topic="depth", stance="no shadows")), project="beta",
                         note="never drop shadows on cards")                  # lane 20c: a "never X" line needs his words or a loser with X
        l = memory.sheet(self.state).get("S1")
        self.assertEqual((l["n_held"], l["unsure"]), (0, True))
        self.assertNotIn("already-known:S1", out["applied"])
        self.assertEqual(l["n_broke"], 1)                                      # the opposite claim is a break, as on main

    def test_b_a_listed_contradiction_keeps_the_lesson_in_the_archive(self):
        self._learn(1, reply(general("You use drop shadows on cards.", topic="depth", stance="shadows")))
        out = self._learn(2, reply(general("You never use drop shadows on cards.", topic="depth", stance="no shadows"), contradicts=["S1"]),
                          project="beta", note="never drop shadows on cards")
        self.assertEqual(out["applied"], ["kept:S1"])
        arch = self.state.read_jsonl("archive.jsonl")
        self.assertTrue(any((a.get("line") or {}).get("text") == "You never use drop shadows on cards." for a in arch), arch)

    def test_c_sleep_never_merges_opposite_lines(self):
        for a, ta, sa, b, tb, sb in self.PAIRS:
            with self.subTest(a=a):
                st = self.fresh_state("c" + ta + sa.replace(" ", ""))
                sh = memory.sheet(st)
                sh.lines = [memory.new_line("S1", a, ta, sa, 1, where="cards"), memory.new_line("S2", b, tb, sb, 1, where="landing")]
                sh.next_id = 3
                sh.save()
                sleep_mod.run(st)
                self.assertEqual(len(memory.sheet(st).lines), 2)


class TestItem4SignalsWeighEveryKindOfContent(_Learn):
    def test_the_weight_follows_the_signals(self):
        direct = sig_mod.reading(4, 1, {"dwell_ms": [0, 900, 0, 0]}, 3000)
        torn = sig_mod.reading(4, 1, {"dwell_ms": [0, 4000, 3800, 0], "hover_order": [1, 2, 1, 2, 1]}, 25000)
        base = lessons.pick_weight(15000)
        self.assertGreater(lessons.line_weight(base, direct), lessons.line_weight(base, torn))
        self.assertGreater(lessons.line_weight(base, None, note=True), base)

    def test_a_text_or_code_card_with_no_page_traits_still_learns_a_line_with_the_signal_weight(self):
        m = {"pick_id": "T1", "project": "alpha", "question": "Which name reads better?",
             "options": ["<pre>def total(rows): ...</pre>", "<pre>def calc_sum_of_rows(r): ...</pre>"]}
        self.fake.learn = lambda prompt: reply(general("You go for short, plain function names.", topic="other", stance="short names", area="code"))
        torn = {"dwell_ms": [4000, 3800], "hover_order": [0, 1, 0, 1, 0]}
        out = learn_mod.learn(m, None, {"chosen": 0, "ms_to_pick": 25000, "action": "ask", "signals": torn}, "alpha", self.state,
                              descs=["code: a function named total", "code: a function named calc_sum_of_rows"])
        sh = memory.sheet(self.state)
        self.assertEqual([l["area"] for l in sh.lines], ["code"])
        self.fake.learn = lambda prompt: reply(supports=["S1"])
        m2 = dict(m, pick_id="T2")
        learn_mod.learn(m2, None, {"chosen": 0, "ms_to_pick": 25000, "action": "ask", "signals": torn}, "alpha", self.state,
                        descs=["code: total", "code: calc"])
        self.assertLess(memory.sheet(self.state).get("S1")["held"], lessons.pick_weight(25000))   # torn: counts less than a plain pick

    def test_a_note_counts_more_and_a_near_miss_loss_breaks_less(self):
        self._learn(1, reply(general("You go for dark pages.")))
        self._learn(2, reply(supports=["S1"]), note="yes, dark always")
        self.assertGreater(memory.sheet(self.state).get("S1")["held"], lessons.pick_weight(15000))
        self.assertLess(lessons.line_weight(1.0, None, near_miss_loss=True), 1.0)


class TestItem5RealState(Base):
    def test_after_the_migration_the_sheet_has_general_lines_and_a_new_project_reads_them(self):
        dst = os.path.join(self.tmp, "real")
        shutil.copytree(REAL, dst)
        self.state = State(dst)
        sh = memory.sheet(self.state)
        texts = [l["text"] for l in sh.lines]
        self.assertGreaterEqual(len(texts), 4, texts)
        self.assertLessEqual(len(texts), memory.SHEET_MAX)
        self.assertIn("You go for dark charcoal pages over cream or light grey.", texts)
        self.assertIn("Cards all match in size; text never wraps to stretch one.", texts)
        self.assertIn("You like a touch of color and life in status lines.", texts)
        self.assertNotIn("You want a pie chart side by side with category cards.", texts)
        self.assertTrue(all(l["n_broke"] == 0 and l["broke"] == 0 for l in sh.lines))    # the carry never weakens a line
        block, used = predict_mod.lines_block(self.state, "brand-new-project", background=False)
        self.assertIn("dark charcoal pages", block)
        self.assertEqual(len(used["sheet"]), len(texts))
        self.assertEqual(used["lean"], [])


if __name__ == "__main__":
    unittest.main()
