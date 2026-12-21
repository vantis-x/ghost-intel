"""Lane 21d: memory written the way plain Claude writes it (rule, his words, why, where), with intent on every option, and a build-level
writer that sees the whole build. Fake model only; the real-model replay of Test C is in the lane report.

Test C (2026-12-13): the page an agent read had 12 lines of at most about 12 words, 11 of them "(unsure)", no why and none of his words;
the two lines he wanted ("clean backdrop with soft glow", "subtle backdrops that fade without visible seams") were held back to protect
an older vaguer line; and "No little profile pictures on people cards" sat on a landing page where he asked for faces.
"""
import gzip, json, os, subprocess, sys, threading, time, unittest
from unittest import mock

from tests import support
from tests.support import PROJECT, click_at
from tests.test_lane_19p import ShowBase
from tests.test_lane_21a import satisfied_row, QUOTES_NOTE, SEAMS_NOTE
from ghost import builds, fork, learn as learn_mod, llm, memory, page, reflect, see

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "refine_rounds_test_c_2026-12-13.json.gz")
WHY_LABELS = ["Bigger first quote: social proof lands before the price", "Monthly / Yearly switch: yearly billing is an easy upsell",
              "Three-step strip: shows how little work invoicing takes", "Blue closing panel: one last clear push to sign up"]


class Base(support.Base):
    def reply(self, j):
        self.fake.learn = lambda prompt: j

    def prompts(self, prefix="learn:"):
        return [p for tag, p in self.fake.prompts if tag.startswith(prefix)]

    def writer(self, actions):
        """The build writer's answer (tag reflect:...); every other call goes to the usual fake model."""
        base = self.fake
        seen = []

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, **kw):
            if tag.startswith("reflect:"):
                seen.append(prompt)
                out = json.dumps({"actions": actions})
                if validate:
                    validate(out)
                return out
            return base(system, prompt, cache_dir, tag, must_match, image_dir=image_dir, validate=validate)
        llm.call = call
        return seen


class TestItem1OptionsSayWhy(ShowBase):
    """Item 1: the agent's label says what AND why, the reading gets it, and the card shows it. A Test C refine-round card."""

    def test_a_refine_round_passes_the_agents_labels_to_the_reading_and_the_card_shows_them(self):
        with gzip.open(FIXTURE, "rt") as f:
            opts = json.load(f)["round1"]["options"]
        paths = [self.write("v%d.html" % i, h) for i, h in enumerate(opts)]
        cur = self.write("cur.html", opts[0].replace("<main", "<main data-cur=\"1\"", 1) if "<main" in opts[0] else opts[0] + "<!--cur-->")
        got, moments = [], []

        def reading(htmls, state, labels=None):
            got.append(labels)
            return ["a reading"] * len(htmls)

        class Window(support.FakeWindow):
            def __call__(self, moment_path, timeout):
                with open(moment_path) as f:
                    moments.append(f.read())
                return super().__call__(moment_path, timeout)
        with mock.patch.object(fork.see_mod, "describe_options", reading):
            out = fork.refine(PROJECT, cur, paths, WHY_LABELS, self.state, "b1", runner=Window(click_at(0, cards=4)))
        self.assertEqual(out["action"], "asked")
        self.assertIn(WHY_LABELS, got)                                    # the reading is told what each option is and why
        self.assertIn("yearly billing is an easy upsell", moments[0])     # the card shows the label, why included

    def test_only_a_refine_rounds_labels_are_the_agents_why(self):
        self.assertEqual(fork.agent_labels({"refine": 1, "labels": ["A: because"]}), ["A: because"])
        self.assertIsNone(fork.agent_labels({"labels": [fork.USUAL_LABEL, None]}))      # "Your usual" is not a why
        self.assertIsNone(fork.agent_labels(None))

    def test_the_skill_asks_for_what_and_why_in_a_few_words(self):
        with open(os.path.join(support.REPO, "skills", "ghost-intel", "SKILL.md")) as f:
            skill = f.read()
        self.assertIn("WHAT the change is and WHY you propose it", skill)
        self.assertIn("yearly billing is an easy upsell", skill)


class TestR1R2TheLearnPromptKeepsNotesAndTheWhy(Base):
    def test_a_note_is_never_filtered_by_what_the_options_differed_on(self):
        self.assertIn("a note is learned on its own merits, never filtered by what the options differed on", learn_mod.LEARN_SYS)
        self.assertNotIn("One line is at most about 12 words", learn_mod.LEARN_SYS)
        self.assertIn("SHARPER MEANS MORE EXACT, NOT FEWER WORDS", learn_mod.LEARN_SYS)
        for k in ('\\"why\\"', '\\"words\\"'):
            self.assertIn(k.replace("\\", ""), learn_mod.LEARN_SYS)

    def test_a_noted_line_keeps_the_rule_his_words_the_why_and_the_pick_behind_it(self):
        self.state.append_jsonl("record.jsonl", satisfied_row("f-seams", SEAMS_NOTE, section="Hero"))
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "background", "stance": "seamless sections", "area": "look", "where": "landing pages",
             "text": "Sections flow into each other with no visible seams or divider lines, on landing pages and long scrolling pages.",
             "why": "he reads a page as one continuous surface",
             "words": "there's a cut in that kind of fade that shouldn't be there"}]})
        learn_mod.learn_notes(self.state)
        l = memory.sheet(self.state).lines[0]
        self.assertGreater(len(l["text"]), 100)                            # longer than the old 12-word line, and kept whole
        self.assertEqual(l["why"], "he reads a page as one continuous surface")
        self.assertEqual(l["words"], "there's a cut in that kind of fade that shouldn't be there")
        self.assertEqual(l["evidence"], ["f-seams"])
        self.assertTrue(l["noted"])
        out = page.render(self.state, "tally-landing")
        self.assertIn('his words: "there\'s a cut in that kind of fade that shouldn\'t be there"', out)
        self.assertIn("why: he reads a page as one continuous surface", out)
        self.assertNotIn("(unsure)", out)                                  # item 4: his note behind it = firm

    def test_a_bare_click_writes_no_words_he_never_said(self):
        m = support.moment(4, [2, 9, 4])
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["a", "b", "c"], "order": [0, 1, 2]}
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "density", "stance": "dense", "area": "layout", "where": "tables", "text": "Dense tables.",
             "why": "scans many rows at once", "words": "invented words"}]})
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask"}, "alpha", self.state)
        l = memory.sheet(self.state).lines[0]
        self.assertNotIn("words", l)
        self.assertEqual(l["why"], "scans many rows at once")

    def test_the_page_never_squeezes_a_line_with_its_why_into_a_joined_line(self):
        self.assertGreater(page.MERGED_MAX_WORDS, 12)
        a = dict(memory.new_line("S1", "Buttons answer the pointer with a slight lift.", "other", "hover", 1, where="buttons"),
                 held=2.0, why="the page feels alive")
        b = dict(memory.new_line("S2", "Buttons have soft corners.", "corners", "soft", 1, where="buttons"), held=2.0)
        self.state.write_json("sheet.json", {"lines": [a, b], "next": 3, "pick_no": 2, "learned": []})
        out = page.render(self.state, "alpha")
        self.assertIn("- Buttons answer the pointer with a slight lift (why: the page feels alive).", out)


class TestItem4FirmWhenEarned(unittest.TestCase):
    def line(self, **kw):
        return dict(memory.new_line("S1", "x", "color", "c", 1), **kw)

    def test_firm_from_a_note_or_the_same_choice_twice_unsure_only_for_one_quiet_pick(self):
        self.assertFalse(memory.is_firm(self.line(unsure=True)))                       # one quiet pick, no note
        self.assertTrue(memory.is_firm(self.line(unsure=True, noted=True)))            # his note (even on a torn pick)
        self.assertTrue(memory.is_firm(self.line(unsure=True, n_held=1, held=1.0)))    # the same choice twice
        self.assertTrue(memory.is_firm(self.line(evidence=["a", "b"])))                # a rewrite citing two picks
        self.assertFalse(memory.is_firm(self.line(noted=True, held=1.0, broke=2.0, n_broke=2)))   # broke more than it held


class BuildC(Base):
    """A Test C-shaped build: three noted closing cards and a loop-back, and the old memory's lines about them."""

    def build_c(self):
        sh = memory.sheet(self.state)
        sh.add("You want a subtle, clean backdrop rather than flat plain white.", "background", "subtly textured", where="page backgrounds")
        sh.score("S1", held=True)
        sh.score("S1", held=False)
        sh.add("No little profile pictures on people cards.", "imagery", "no avatars", where="people cards", ctx=["app"])
        sh.add("You go for chatty full sentences to 'you' over clipped labels.", "copy_length", "chatty", where="headings")
        sh.save()
        for pid, note, sec in (("f-hero", "slight hover animations on the buttons", "Hero"), ("f-seams", SEAMS_NOTE, "Hero"),
                               ("f-quotes", QUOTES_NOTE, "Quotes")):
            row = satisfied_row(pid, note, section=sec)
            self.state.append_jsonl("record.jsonl", row)
            self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": pid, "project": "tally-landing", "card": "satisfied",
                                                    "build": "tally-landing-2026-12-13", "question": "card:satisfied Satisfied?",
                                                    "note": note})
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "f-loop", "project": "tally-landing", "card": "loopback",
                                                "build": "tally-landing-2026-12-13",
                                                "question": "card:loopback Removed the faint divider under the visual"})
        self.state.append_jsonl("record.jsonl", {"pick_id": "f-loop", "project": "tally-landing", "chosen": 1, "n": 2,
                                                 "card": "loopback", "build": "tally-landing-2026-12-13", "ms_to_pick": 5626})


class TestItem3TheBuildWriter(BuildC):
    """Item 3 + R4: one writer call sees the whole build and sharpens, narrows, adds and removes (Mem0's actions)."""

    def test_the_writer_sees_the_whole_build_and_the_memory(self):
        self.build_c()
        seen = self.writer([])
        out = reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        self.assertEqual(out["cards"], 4)
        p = seen[0]
        for want in ("THE MEMORY NOW", "[S1] You want a subtle", "slight hover animations", "fewer late payments", "WHAT THE PAGE BECAME",
                     "Removed the faint divider", "\"how\":"):
            self.assertIn(want, p)
        self.assertIn("plain words", reflect.REFLECT_SYS)
        self.assertIn("sharpen", reflect.REFLECT_SYS)

    def test_sharpen_in_place_narrow_into_two_contexts_add_firm_and_remove_with_evidence(self):
        self.build_c()
        self.writer([
            {"op": "sharpen", "id": "S1", "text": "Landing pages get a soft, clean backdrop with a gentle glow, one look through the whole "
             "page, never flat white; sections fade into each other with no visible seam.", "why": "he reads a page as one continuous "
             "surface", "words": "there's a cut in that kind of fade that shouldn't be there", "where": "landing page backgrounds",
             "evidence": ["f-seams"]},
            {"op": "narrow", "id": "S2", "text": "Inside software (people lists, dashboards), no little profile pictures on people cards.",
             "where": "app screens people cards", "evidence": ["f-quotes"],
             "split": {"topic": "imagery", "stance": "faces beside names", "area": "look", "where": "landing page testimonials",
                       "text": "Landing page testimonials show a small face beside each name.", "why": "real-looking people make the quotes "
                       "believable", "words": "Beside each name, there should be a little profile picture", "evidence": ["f-quotes"]}},
            {"op": "add", "scope": "sheet", "topic": "other", "stance": "hover motion", "area": "motion", "where": "buttons on any page",
             "text": "Buttons answer the pointer with a slight hover lift or slide, smooth, never flashy.", "why": "the page feels alive",
             "words": "slight hover animations", "evidence": ["f-hero"]},
            {"op": "remove", "id": "S3", "evidence": ["f-hero"]}])
        out = reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        sh = memory.sheet(self.state)
        s1 = sh.get("S1")
        self.assertIn("sharpened:S1", out["done"])
        self.assertIn("no visible seam", s1["text"])                           # R4: sharpened in place, never held back
        self.assertEqual((s1["n_held"], s1["n_broke"]), (1, 1))                # history kept
        self.assertTrue(s1["noted"])
        self.assertIn("Inside software", sh.get("S2")["text"])                 # narrowed, same id
        faces = [l for l in sh.lines if "face beside each name" in l["text"]]
        self.assertEqual(len(faces), 1)
        self.assertTrue(memory.is_firm(faces[0]))
        hover = [l for l in sh.lines if "hover" in l["text"]]
        self.assertTrue(hover and memory.is_firm(hover[0]) and hover[0]["words"] == "slight hover animations")
        self.assertIsNone(sh.get("S3"))
        self.assertTrue(any(r.get("reason", "").startswith("removed by the build writer") for r in self.state.read_jsonl("archive.jsonl")))
        out = page.render(self.state, "tally-landing")
        self.assertIn("face beside each name", out)
        self.assertIn('his words: "slight hover animations"', out)

    def test_a_remove_without_cards_and_a_narrow_into_another_thing_are_refused(self):
        self.build_c()
        self.writer([{"op": "remove", "id": "S3", "evidence": []},
                     {"op": "narrow", "id": "S2", "text": "x", "where": "apps", "evidence": ["f-quotes"],
                      "split": {"topic": "color", "text": "Headings use one blue accent word.", "where": "landing headings"}}])
        out = reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        self.assertIsNotNone(memory.sheet(self.state).get("S3"))
        self.assertEqual(memory.sheet(self.state).get("S2")["text"], "No little profile pictures on people cards.")
        self.assertTrue(any("another thing" in d for d in out["done"]))

    def test_it_runs_every_few_picks_in_the_background_learn_and_a_failure_never_repeats_on_every_pick(self):
        for i in range(3):
            self.state.append_jsonl("record.jsonl", dict(satisfied_row("f-n%d" % i, "note %d" % i), project="alpha"))
        self.assertEqual(reflect.weight_since(self.state, "alpha"), 3 * reflect.NOTE_WEIGHT)
        self.assertIsNone(reflect.maybe(self.state, "alpha"))                 # 9 < REFLECT_AT
        self.state.append_jsonl("record.jsonl", dict(satisfied_row("f-n3", "note 3"), project="alpha"))
        seen = self.writer([])
        self.assertEqual(reflect.maybe(self.state, "alpha")["done"], [])
        self.assertEqual(len(seen), 1)
        self.assertEqual(reflect.weight_since(self.state, "alpha"), 0)        # the cursor moved
        for i in range(4, 8):
            self.state.append_jsonl("record.jsonl", dict(satisfied_row("f-n%d" % i, "note"), project="alpha"))
        llm.call = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("model down"))
        self.assertIn("model down", reflect.maybe(self.state, "alpha")["failed"])
        self.assertEqual(reflect.weight_since(self.state, "alpha"), 0)        # not retried on every pick

    def test_ship_it_starts_the_writer_in_the_background(self):
        started = []
        with mock.patch.object(fork, "satisfied", lambda *a, **k: {"action": "done"}), \
                mock.patch.object(fork, "spawn_reflect", lambda state, p, b: started.append((p, b))), \
                mock.patch.object(subprocess, "Popen") as launch:
            fork.main(["satisfied", "--project", "tally-landing", "--build", "b1", "--current", "x.html", "--state", self.state.root])
        self.assertEqual(started, [("tally-landing", "b1")])
        self.assertFalse(launch.called, "Disable feedback in hermetic_env before a simulated build finishes: %s" %
                         [call.args[0][:3] for call in launch.call_args_list])

    def test_the_writer_uses_the_writer_model_when_one_is_set(self):
        self.build_c()
        got = {}

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, model=None):
            got["model"] = model
            return json.dumps({"actions": []})
        llm.call = call
        with mock.patch.object(reflect, "WRITER_MODEL", "claude-opus-5-6"):
            reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        self.assertEqual(got["model"], "claude-opus-5-6")


class TestWhatTheTestCReplayFound(BuildC):
    """Faults the real-model replay of Test C found in the writer's first run (lane report, DECISIONS)."""

    def full_look_area(self):
        sh = memory.sheet(self.state)
        for i in range(memory.AREA_MAX):
            sh.add("Dashboard look %d zq%d." % (i, i), "color", "tone %d" % i, where="dashboard x%d" % i, unsure=True, ctx=["app"],
                   area="look")
        sh.save()

    def test_a_line_the_writer_added_is_never_pushed_out_by_its_next_add(self):
        self.build_c()
        self.full_look_area()
        add = lambda t, ev: {"op": "add", "scope": "sheet", "topic": "depth", "stance": t, "area": "look", "where": "landing pages",
                             "text": "Landing pages %s zq." % t, "evidence": ev}
        self.writer([add("glow one", ["f-hero"]), add("glow two", ["f-seams"]), add("glow three", ["f-quotes"])])
        reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        texts = [l["text"] for l in memory.sheet(self.state).lines]
        for t in ("glow one", "glow two", "glow three"):
            self.assertIn("Landing pages %s zq." % t, texts)

    def test_a_firm_line_takes_the_place_of_a_one_quiet_pick_line_never_of_a_firm_one(self):
        self.full_look_area()
        sh = memory.sheet(self.state)
        for l in sh.lines:
            if l["text"].startswith("Dashboard look"):
                sh.score(l["id"], held=True)             # all firm now
        from tests.test_lane_21a import KEEP_WORDS
        for w in KEEP_WORDS[:memory.AREA_KEEP_MAX - memory.AREA_MAX]:
            # lane 22a: lines he taught stay past AREA_MAX, so the area is full at the keep limit
            sh.add("Dashboard look %s zq." % w, "other", "%s style" % w, where="dashboard %s" % w, ctx=["app"], area="look", noted=True)
        sh.save()
        self.build_c()
        self.writer([{"op": "add", "scope": "sheet", "topic": "depth", "stance": "glow", "area": "look", "where": "landing pages",
                      "text": "Landing pages glow zq.", "evidence": ["f-hero"]}])
        out = reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        self.assertTrue(out["done"][0].startswith("lean-fallback:"), out)     # no unsure line to replace: the firm ones stay
        sh = memory.sheet(self.state)
        weak = [l for l in sh.lines if l["text"].startswith("Dashboard look")][0]
        weak.update(held=0.0, n_held=0, unsure=True)
        sh.save()
        self.writer([{"op": "add", "scope": "sheet", "topic": "depth", "stance": "glow two", "area": "look", "where": "landing pages",
                      "text": "Landing pages glow more zq.", "evidence": ["f-seams"]}])
        out = reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        self.assertTrue(out["done"][0].startswith("made-room:%s;" % weak["id"]), out)

    def test_an_add_never_evicts_a_line_a_later_action_narrows(self):
        """Second Test C replay: 'made-room:S8' then 'narrow S8' (faces on testimonials) found nothing to narrow."""
        self.full_look_area()
        sh = memory.sheet(self.state)
        sh.lines = [l for l in sh.lines if not l["text"].startswith("Dashboard look 0")]
        sh.add("No little profile pictures on people cards.", "imagery", "no avatars", where="people cards", ctx=["app"], unsure=True,
               area="look")
        sh.lines[-1]["touched"] = -50                                      # the weakest one-pick line in the full look area
        sh.save()
        self.build_c()
        pid = next(l["id"] for l in memory.sheet(self.state).lines if "profile" in l["text"])
        self.writer([{"op": "add", "scope": "sheet", "topic": "depth", "stance": "glow", "area": "look", "where": "landing pages",
                      "text": "Landing pages glow zq.", "evidence": ["f-hero"]},
                     {"op": "narrow", "id": pid, "text": "Inside apps, no little profile pictures on people cards.", "where": "app people cards",
                      "evidence": ["f-quotes"], "split": {"topic": "imagery", "area": "look", "where": "landing page testimonials",
                                                          "text": "Landing page testimonials show a small face beside each name.",
                                                          "evidence": ["f-quotes"]}}])
        out = reflect.run(self.state, "tally-landing", "tally-landing-2026-12-13")
        self.assertEqual(out["done"][0], "narrowed:" + pid)
        texts = [l["text"] for l in memory.sheet(self.state).lines + memory.lean(self.state, "tally-landing").lines]
        self.assertIn("Inside apps, no little profile pictures on people cards.", texts)
        self.assertIn("Landing page testimonials show a small face beside each name.", texts)

    def test_a_project_line_hides_a_sheet_line_on_the_page_only_about_the_same_place(self):
        sh = memory.sheet(self.state)
        sh.add("The recommended plan glows softly.", "depth", "glow", where="recommended plan", noted=True)
        sh.add("Cards have a soft shadow.", "depth", "soft shadow", noted=True)
        sh.save()
        ln = memory.lean(self.state, "tally-landing")
        ln.add("A bluish shadow sits behind the hero visual.", "depth", "bluish shadow", where="hero visual", noted=True)
        ln.save()
        out = page.render(self.state, "tally-landing")
        self.assertIn("recommended plan glows", out)
        self.assertNotIn("Cards have a soft shadow", out)                   # no place: the project line still wins its topic
        kept, _, _ = memory.effective_lines(memory.sheet(self.state), memory.lean(self.state, "tally-landing"))
        self.assertEqual(kept, [])                                          # the brain's own read is unchanged


class TestF4NoChurn(unittest.TestCase):
    def test_a_line_is_replaced_only_by_a_clearer_or_better_backed_one(self):
        old = dict(memory.new_line("S1", "Soft backdrop.", "background", "soft", 1), evidence=["p1"], why="calm")
        self.assertFalse(memory.clearer(old, "A soft backdrop.", "calm", None, None, ["p1"]))       # same evidence, nothing new
        self.assertTrue(memory.clearer(old, "A soft backdrop.", None, None, None, ["p2"]))          # a new pick behind it
        self.assertTrue(memory.clearer(old, "A soft backdrop.", None, "plain white is cheap", None, []))   # his words

    def test_equally_unsure_lines_never_swap_and_a_noted_line_wins_a_tie(self):
        class S:
            def append_jsonl(self, *a):
                pass

            def read_json(self, rel, default):
                return {"lines": [], "next": 1, "pick_no": 0, "learned": []}
        m = memory.Memory(S(), "sheet.json", memory.SHEET_ROOM, "sheet")
        for i in range(memory.AREA_MAX):
            m.add("Look line %d zq%d." % (i, i), "color", "tone %d" % i, where="landing x%d" % i, unsure=True, ctx=["landing"])
        res = m.add("Another look zq9.", "color", "tone 9", where="landing x9", unsure=True, ctx=["landing"])
        self.assertEqual(res, "archived-new")                                   # a tie, not better backed: nothing swaps
        res = m.add("Noted look zq8.", "color", "tone 8", where="landing x8", unsure=True, ctx=["landing"], noted=True)
        self.assertTrue(res.startswith("replaced:"), res)


class TestF1F2NotesHaveOneOwnerAndGiveUp(Base):
    def test_a_note_that_keeps_failing_is_given_up_after_three_tries_and_shows(self):
        self.state.append_jsonl("record.jsonl", satisfied_row("f-bad", "make it glow"))
        self.fake.learn = lambda prompt: (_ for _ in ()).throw(RuntimeError("model down"))
        outs = [learn_mod.learn_notes(self.state) for _ in range(4)]
        self.assertEqual([o["gave_up"] for o in outs[:3]], [[], [], ["f-bad"]])
        self.assertEqual(outs[3], {"learned": [], "failed": {}, "gave_up": []})          # never tried again
        self.assertEqual(len(self.prompts("learn:note:")), 3)
        self.assertIn("model down", learn_mod.failed_notes(self.state)["f-bad"])

    def test_a_note_learned_while_its_click_thought_is_not_learned_twice(self):
        m = support.moment(5, [2, 9, 4])
        m["project"] = "tally-landing"
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": "tally-landing",
             "descs": ["a", "b", "c"], "order": [0, 1, 2]}
        new = [{"scope": "sheet", "topic": "other", "stance": "hover", "area": "motion", "where": "buttons", "text": "Buttons lift on hover."}]

        def learn_reply(prompt):          # while the click's model call runs, the same note is learned as a note card and committed
            if "learn:note:" not in [t for t, _ in self.fake.prompts][-1]:
                self.state.append_jsonl("record.jsonl", dict(satisfied_row(m["pick_id"], "lift the buttons on hover")))
                self.fake.learn = lambda pr: {"supports": [], "contradicts": [], "rewrite": [], "new": new}
                learn_mod.learn_notes(self.state, limit=1)
            return {"supports": [], "contradicts": [], "rewrite": [], "new": new}
        self.fake.learn = learn_reply
        learn_mod._learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask", "note": "lift the buttons on hover"}, "tally-landing",
                         self.state)
        self.assertEqual(learn_mod.note_owner(self.state, m["pick_id"]), "note")
        self.assertEqual(len([l for l in memory.sheet(self.state).lines if "hover" in l["text"]]), 1)

    def test_a_note_its_click_learned_is_never_read_again_even_after_the_learned_list_is_trimmed(self):
        m = support.moment(6, [2, 9, 4])
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["a", "b", "c"], "order": [0, 1, 2]}
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask", "note": "bigger type"}, "alpha", self.state)
        self.assertEqual(learn_mod.note_owner(self.state, m["pick_id"]), "click")
        d = self.state.read_json("sheet.json", {})
        d["learned"] = []                                                   # sheet.json keeps only the newest 500
        self.state.write_json("sheet.json", d)
        rows = self.state.read_jsonl("record.jsonl")
        for r in rows:
            r.pop("jid", None)
        os.remove(self.state.path("record.jsonl"))
        for r in rows:
            self.state.append_jsonl("record.jsonl", r)
        self.assertEqual(learn_mod.notes_waiting(self.state), [])


class TestF3ThePickNeverWaitsForTheLearn(support.ForkBase):
    def test_the_answer_comes_back_before_any_learn_call(self):
        self.set_sure(40)
        slow = threading.Event()
        self.fake.learn = lambda prompt: (time.sleep(2.0), slow.set(), {"supports": [], "contradicts": [], "new": [], "rewrite": []})[-1]
        started = []
        t = time.monotonic()
        out = fork.ask(PROJECT, "q", self.files, self.state, runner=support.FakeWindow(click_at(1, note="add hover")),
                       spawner=lambda state, fid: started.append(fid))
        took = time.monotonic() - t
        self.assertEqual(out["action"], "asked")
        self.assertEqual(started, [out["fork_id"]])                          # the learn is handed to the background step
        self.assertFalse([tag for tag in self.fake.calls if tag.startswith(("learn:", "reflect:"))])
        self.assertLess(took, support.patient(1.5))                          # a 2 s learn never sat inside the pick


class TestF5TheLearnBlockStaysBounded(Base):
    def test_a_full_memory_with_whys_fits_and_keeps_every_line(self):
        sh = memory.sheet(self.state)
        for i in range(memory.SHEET_ROOM):
            sh.lines.append(dict(memory.new_line("S%d" % (i + 1), "z" * memory.LINE_MAX_CHARS, "other", "s%d" % i, 1, where="w" * 40),
                                 why="y" * memory.WHY_MAX_CHARS))
        sh.save()
        ln = memory.lean(self.state, "alpha")
        for i in range(memory.LEAN_MAX):
            ln.lines.append(dict(memory.new_line("P%d" % (i + 1), "z" * memory.LINE_MAX_CHARS, "other", "p%d" % i, 1), why="y" * 200))
        ln.save()
        block = learn_mod.lines_block(self.state, "alpha")
        self.assertLessEqual(len(block), learn_mod.BLOCK_MAX_CHARS)
        for i in range(memory.SHEET_ROOM):
            self.assertIn("[S%d]" % (i + 1), block)


class TestF6NarrowOnlyTheSameThing(Base):
    def test_an_imagery_line_never_narrows_a_dashboard_colour_line(self):
        sh = memory.sheet(self.state)
        sh.add("You like a touch of color in status lines.", "color", "touch of color", where="status lines", ctx=["app"])
        sh.add("Landing testimonials show faces.", "imagery", "faces", where="landing testimonials", ctx=["landing"])
        out = learn_mod._narrow_contradicted([sh], {"S1"}, set(), [(sh, "S2")])
        self.assertEqual(out, [])
        self.assertEqual(sh.get("S1")["text"], "You like a touch of color in status lines.")
        self.assertFalse(learn_mod.same_thing({"topic": "other", "text": "Buttons lift on hover", "area": "motion"},
                                              {"topic": "other", "text": "Charts fade in", "area": "motion"}))
        self.assertTrue(learn_mod.same_thing({"topic": "other", "text": "Buttons lift on hover", "area": "motion"},
                                             {"topic": "other", "text": "Buttons glow on hover", "area": "motion", "where": "landing"}))


class TestR3TheClosingCardsNoteIsALessonItsClickIsADial(Base):
    def test_the_click_moves_only_its_dial_and_the_note_waits_for_the_learner(self):
        self.assertIn("The NOTE is a lesson", fork._record_satisfied.__doc__)
        self.assertNotIn("Never a taste lesson", fork._record_satisfied.__doc__)
        fork._record_satisfied(self.state, "tally-landing", "b1", "f-sat", "card:satisfied Satisfied?", {"ms_to_pick": 4000, "done": False},
                               "refine", "Quotes", "faces beside each name")
        self.assertEqual(memory.sheet(self.state).lines, [])                 # the click wrote no taste line
        self.assertEqual([r["pick_id"] for r in learn_mod.notes_waiting(self.state)], ["f-sat"])


WRITER_CHILD = r'''
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from ghost import llm, reflect
from ghost.state import State
root, name, what, log, nap, wait = sys.argv[2:8]


def note(**kw):
    with open(log, "a") as f:
        f.write(json.dumps(dict(kw, who=name, t=time.time())) + "\n")


def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, **kw):
    note(ev="start", tag=tag, saw_other="(A wording)" in prompt)
    time.sleep(float(nap))
    note(ev="end", tag=tag)
    return json.dumps({"actions": [{"op": "add", "scope": "sheet", "topic": "other", "stance": "hover lift", "area": "motion",
                                    "where": "buttons", "text": "Buttons lift on hover (%s wording)." % name, "evidence": ["f-n0"]}]})
llm.call = call
if wait == "wait":                   # start only once the other writer is inside its model call
    while not (os.path.exists(log) and '"start"' in open(log).read()):
        time.sleep(0.02)
state = State(root)
out = reflect.maybe(state, "alpha") if what == "maybe" else reflect.run(state, "alpha", "b1")
with open(log + "." + name, "w") as f:
    json.dump(out, f)
'''


class TestReviewFixOneWriterAtATime(Base):
    """Review REAL 1: two background learns finishing during one writer call each started a writer (2 model calls, the same line twice),
    and the ship-it writer ignored a running one. Two real processes on one state folder, a fake model that sleeps."""

    def noted_rows(self, n=4, build=None):
        for i in range(n):
            self.state.append_jsonl("record.jsonl", dict(satisfied_row("f-n%d" % i, "note %d" % i), project="alpha",
                                                         build=build or "b0"))

    def two(self, a, b):
        script = os.path.join(self.tmp, "writer_child.py")
        with open(script, "w") as f:
            f.write(WRITER_CHILD)
        log = os.path.join(self.tmp, "calls.log")
        nap = str(support.patient(2.0))
        procs = [subprocess.Popen([sys.executable, script, support.REPO, self.state.root, name, what, log, nap, wait], cwd=support.REPO,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                 for name, what, wait in (("A",) + a, ("B",) + b)]
        for p in procs:
            _, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err.decode())
        with open(log) as f:
            return [json.loads(x) for x in f if x.strip()]

    def test_two_background_writers_at_once_make_one_call_and_no_duplicate_line(self):
        self.noted_rows()
        self.assertGreaterEqual(reflect.weight_since(self.state, "alpha"), reflect.REFLECT_AT)
        calls = self.two(("maybe", "go"), ("maybe", "wait"))
        self.assertEqual([c["who"] for c in calls if c["ev"] == "start"], ["A"])            # exactly one writer call
        hover = [l["text"] for l in memory.sheet(self.state).lines if "Buttons lift on hover" in l["text"]]
        self.assertEqual(hover, ["Buttons lift on hover (A wording)."])
        self.assertEqual(reflect.weight_since(self.state, "alpha"), 0)

    def test_the_ship_it_writer_waits_for_a_running_writer_and_runs_right_after_it(self):
        self.noted_rows(build="b1")
        calls = self.two(("maybe", "go"), ("run", "wait"))
        starts = [c for c in calls if c["ev"] == "start"]
        self.assertEqual([c["who"] for c in starts], ["A", "B"])                            # never lost
        a_end = next(c["t"] for c in calls if c["ev"] == "end" and c["who"] == "A")
        self.assertGreaterEqual(starts[1]["t"], a_end)                                      # never at the same time
        self.assertTrue(starts[1]["saw_other"])                                             # it read what the first one wrote

    def test_the_marker_is_claimed_before_the_call_so_picks_during_it_count_toward_the_next(self):
        self.noted_rows()
        llm.call = lambda *a, **k: (_ for _ in ()).throw(llm.CallCapReached("cap"))
        with self.assertRaises(llm.CallCapReached):
            reflect.maybe(self.state, "alpha")
        self.assertEqual(reflect.weight_since(self.state, "alpha"), 4 * reflect.NOTE_WEIGHT)   # the cap is not a failure: claim given back
        seen = []

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, **kw):
            seen.append(((self.state.read_json(reflect.REFLECT_FILE, {}) or {}).get("alpha") or {}).get("rows"))
            self.state.append_jsonl("record.jsonl", dict(satisfied_row("f-late", "late note"), project="alpha"))
            return json.dumps({"actions": []})
        llm.call = call
        self.assertEqual(reflect.maybe(self.state, "alpha")["done"], [])
        self.assertEqual(seen, [4])                                                         # claimed before the model call
        self.assertEqual(reflect.weight_since(self.state, "alpha"), reflect.NOTE_WEIGHT)    # the late note waits for the next writer


class TestReviewTestGaps(Base):
    def test_a_background_learn_starts_the_writer_once_enough_piled_up(self):
        for i in range(4):
            self.state.append_jsonl("record.jsonl", dict(satisfied_row("f-n%d" % i, "note %d" % i), project="alpha"))
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": []})
        seen = self.writer([])
        m = support.moment(7, [2, 9, 4])
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["a", "b", "c"], "order": [0, 1, 2]}
        out = learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask"}, "alpha", self.state)
        self.assertEqual(len(seen), 1)
        self.assertEqual(out["reflect"]["done"], [])

    def test_a_line_with_its_why_is_never_joined_with_a_bare_line_about_the_same_place(self):
        a = dict(memory.new_line("S1", "Buttons answer the pointer with a slight lift.", "other", "hover", 1, where="buttons",
                                 area="motion"), held=3.0, why="the page feels alive")
        b = dict(memory.new_line("S2", "Buttons glow softly when pressed.", "other", "press glow", 1, where="buttons", area="motion"),
                 held=2.0)
        self.state.write_json("sheet.json", {"lines": [a, b], "next": 3, "pick_no": 2, "learned": []})
        out = page.render(self.state, "alpha")
        self.assertIn("- [motion] Buttons answer the pointer with a slight lift (why: the page feels alive).", out)
        self.assertIn("- [motion] Buttons glow softly when pressed.", out)
        self.assertNotIn("Buttons: ", out)                                                  # no joined line carrying one row's why


class TestStep6ClosestContext(Base):
    def test_an_unsure_line_from_another_kind_of_work_stays_off_a_landing_page(self):
        sh = memory.sheet(self.state)
        sh.add("You like casual greetings that call you by name.", "other", "casual greeting", where="dashboard greeting", unsure=True,
               ctx=["app"])
        sh.add("You pick thin line charts over chunky bars.", "other", "thin charts", where="trend charts", ctx=["app"])
        sh.score("S2", held=True)
        sh.add("Landing heroes use one centered column.", "layout", "centered", where="landing heroes", unsure=True)
        sh.save()
        out = page.render(self.state, "tally-landing")
        self.assertNotIn("casual greetings", out)
        self.assertIn("thin line charts", out)                                  # firm: kept, after the landing lines
        self.assertIn("one centered column", out)


if __name__ == "__main__":
    unittest.main()
