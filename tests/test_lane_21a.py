"""Lane 21a: learn from every note and from HOW he picked. Fake model only; the real-model replay of Test C is in the lane report.

Test C (2026-12-13): he typed 9 long notes and the sheet gained 3 lines. Four of the notes were on the closing "Satisfied?" card and
never reached the model at all; a reworded backdrop line was thrown away as an 'opposite'; the signals never reached the written memory.
"""
import json, unittest

from tests import support
from ghost import learn as learn_mod, memory

# A real Test C answer (record.jsonl, pick f20261213202656-5db372, a loop-back card), trimmed to what the learn reads.
SEAMS_NOTE = ("Okay, it looks perfect now. Right below the header visual, you can see how there's a cut in that kind of fade that "
              "shouldn't be there. It looks like there's a divider that's almost invisible, but it looks like it's cut across the screen.")
TORN_CLICK = {   # f20261213202018-7a8d81: the refine round where he went back and forth before picking the backdrop change
    "chosen": 2, "ms_to_pick": 25936, "source": "click", "action": "ask", "shown_order": [2, 0, 3, 1],
    "signals": {"dwell_ms": [5210, 260, 16021, 2133], "visits": [3, 1, 4, 1], "first_hover": 0, "hover_order": [0, 2, 0, 2, 0, 2, 3, 2],
                "first_hover_ms": 1203, "first_move_ms": 640, "mouse_px": 5400},
    "note": "I want to add a subtle but clean background instead of just having a plain white background."}
FAST_CLICK = {   # f20261213202627-aed6fd shape: straight to the answer, typed a correction
    "chosen": 0, "ms_to_pick": 5200, "source": "click", "action": "ask", "shown_order": [0, 1],
    "signals": {"dwell_ms": [3100, 0], "visits": [1, 0], "first_hover": 0, "hover_order": [0], "first_hover_ms": 300, "first_move_ms": 120},
    "note": "The headline is a bit too big. I like how it's on two lines, it's just too big in size.", "ms_to_note": 14000}
QUOTES_NOTE = ("The quotes section looks really good. I just want \"fewer awkward emails\" and \"fewer late payments\" on one line, and "
               "\"fewer\" should be blue on both of them, matching the blue design of the website. Beside each name, there should be a "
               "little profile picture with a fake person.")
# lane 22a: distinct words for setup lines that fill an area past AREA_MAX up to memory.AREA_KEEP_MAX (lines he taught stay past the room)
KEEP_WORDS = ("amber", "birch", "cedar", "delta", "ember", "fjord", "grove", "harbor", "indigo", "juniper", "kelp", "lumen", "maple",
              "nectar", "olive", "pebble", "quartz", "russet", "sable", "tundra", "umber", "velvet", "willow", "yarrow", "zinnia",
              "acorn", "basalt", "cobalt", "dune", "estuary", "fennel", "garnet", "heather", "iris", "jasper", "lichen")
assert len(KEEP_WORDS) >= memory.AREA_KEEP_MAX + 2, "KEEP_WORDS must reach the keep limit, or the tests that use it check less"


def satisfied_row(pick_id, note, section="Quotes", project="tally-landing", chosen=0):
    """A record row exactly as fork._record_satisfied writes it (Test C shape)."""
    return {"pick_id": pick_id, "project": project, "chosen": chosen, "action": "ask", "source": "click", "n": 2, "card": "satisfied",
            "satisfied": "refine", "build": "tally-landing-2026-12-13", "ms_to_pick": 30445,
            "signals": {"first_hover_ms": 400, "first_move_ms": 300, "mouse_px": 2100},
            "shown_signals": {"dwell_ms": [67, 619, 579, 26690], "visits": [1, 2, 4, 3], "first_hover": 0,
                              "hover_order": [0, 1, 2, 3, 2, 1, 2, 3, 2, 3], "cards": 4},
            "shown_order": [0, 1], "dials_learned": ["verdict_satisfied"], "section": section, "note": note}


class Base(support.Base):
    def reply(self, j):
        self.fake.learn = lambda prompt: j

    def prompts(self, prefix="learn:"):
        return [p for tag, p in self.fake.prompts if tag.startswith(prefix)]


class TestEveryNoteIsLearned(Base):
    """Item 1: a note on ANY card reaches the model and lands as a line."""

    def test_a_note_on_the_satisfied_card_is_learned(self):
        self.state.append_jsonl("record.jsonl", satisfied_row("f-quotes", QUOTES_NOTE))
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "color", "stance": "one accent word", "area": "look", "where": "headings",
             "text": "In a heading, you color one key word in the brand color."}]})
        out = learn_mod.learn_notes(self.state)
        self.assertEqual(out["learned"], ["f-quotes"])
        p = self.prompts("learn:note:")[0]
        self.assertIn("fewer late payments", p)
        self.assertIn("Quotes", p)                                    # the part of the page he was working on
        self.assertIn("HOW THE USER PICKED", p)
        sh = memory.sheet(self.state)
        self.assertEqual([l["text"] for l in sh.lines], ["In a heading, you color one key word in the brand color."])
        self.assertEqual(learn_mod.learn_notes(self.state)["learned"], [])          # a note is learned once
        self.assertEqual(len(self.prompts("learn:note:")), 1)

    def test_the_next_learn_picks_up_a_note_left_waiting(self):
        self.state.append_jsonl("record.jsonl", satisfied_row("f-pricing", "The pro plan should glow a little and move slightly."))
        m = support.moment(1, [2, 9, 4])
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["a", "b", "c"], "order": [0, 1, 2]}
        out = learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask"}, "alpha", self.state)
        self.assertEqual(out["notes"]["learned"], ["f-pricing"])
        self.assertTrue(any("glow a little" in x for x in self.prompts("learn:note:")))

    def test_a_note_the_fork_learn_already_read_is_not_read_again(self):
        m = support.moment(2, [2, 9, 4])
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["a", "b", "c"], "order": [0, 1, 2]}
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask", "note": "bigger type"}, "alpha", self.state)
        self.assertEqual(learn_mod.learn_notes(self.state)["learned"], [])
        self.assertEqual(self.prompts("learn:note:"), [])

    def test_his_seams_note_backs_a_no_dividers_line(self):
        """Replay of Test C: 'no visible seams or divider lines' was refused as 'a request is not a dislike' although his note says the
        almost invisible divider shouldn't be there."""
        self.assertTrue(learn_mod.absence_backed("Sections flow together with no visible seams or divider lines.", "section transitions",
                                                 None, None, None, SEAMS_NOTE))

    def test_the_note_prompt_asks_for_the_taste_behind_each_ask(self):
        self.assertEqual(learn_mod.MAX_NEW_NOTED, 4)
        for words in ("lasting preference", "where it applies", "hover", "motion"):
            self.assertIn(words, learn_mod.NOTE_BLOCK)
        self.assertNotIn("A one-off tweak that only fits this screen makes no line", learn_mod.NOTE_BLOCK)

    def test_the_model_sees_where_each_line_holds(self):
        sh = memory.sheet(self.state)
        sh.add("No little profile pictures on people cards.", "imagery", "no avatars", where="people cards")
        sh.save()
        self.state.append_jsonl("record.jsonl", satisfied_row("f-q", QUOTES_NOTE))
        learn_mod.learn_notes(self.state)
        self.assertIn("[S1] No little profile pictures on people cards. (where: people cards", self.prompts("learn:note:")[0])

    def test_a_note_with_four_lasting_asks_keeps_four(self):
        self.state.append_jsonl("record.jsonl", satisfied_row("f-hero", "hero note", section="Hero"))
        new = [{"scope": "sheet", "topic": t, "stance": s, "area": a, "where": w, "text": x} for t, s, a, w, x in (
            ("other", "hover lift", "motion", "buttons", "Buttons lift slightly when the pointer is over them."),
            ("depth", "soft glow", "look", "hero visuals", "A soft, faintly blue glow sits behind the main visual."),
            ("other", "alive visuals", "motion", "product visuals", "Product visuals play, showing the thing at work."),
            ("copy_length", "short punchy", "words", "sublines", "Sublines are short and punchy."))]
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": new})
        learn_mod.learn_notes(self.state)
        self.assertEqual(len(memory.sheet(self.state).lines), 4)


class TestNarrowNeverKeepNeverErase(Base):
    """Item 2: his own case. Faces beside names are right on a landing page testimonial section, wrong inside software and demos."""

    def _s8(self):
        sh = memory.sheet(self.state)
        sh.add("No little profile pictures on people cards.", "imagery", "no avatars", where="people cards", ctx=["app"])
        sh.save()
        self.state.append_jsonl("record.jsonl", satisfied_row("f-quotes", QUOTES_NOTE + " Inside software it just looks really sloppy "
                                                              "unless they are real photos."))
        return sh.lines[0]["id"]

    FACE = {"scope": "sheet", "topic": "imagery", "stance": "faces beside names", "area": "look", "where": "landing page testimonials",
            "text": "On landing page testimonials: a face beside each name."}

    def test_the_model_narrows_the_line_and_the_new_context_gets_its_own(self):
        lid = self._s8()
        self.reply({"supports": [], "contradicts": [lid], "new": [self.FACE], "rewrite": [
            {"id": lid, "topic": "imagery", "stance": "no avatars unless real photos", "area": "look", "where": "software and demos",
             "text": "Inside software and demos: no profile pictures unless real photos exist."}]})
        learn_mod.learn_notes(self.state)
        sh = memory.sheet(self.state)
        texts = sorted(l["text"] for l in sh.lines)
        self.assertEqual(texts, ["Inside software and demos: no profile pictures unless real photos exist.",
                                 "On landing page testimonials: a face beside each name."])
        old = sh.get(lid)
        self.assertEqual((old["where"], old["n_broke"]), ("software and demos", 1))     # same line, narrowed, history kept
        self.assertTrue(any(a["reason"].startswith("narrowed") for a in self.state.read_jsonl("archive.jsonl")))

    def test_a_contradicted_line_the_model_did_not_narrow_is_narrowed_anyway(self):
        lid = self._s8()
        self.reply({"supports": [], "contradicts": [lid], "new": [self.FACE], "rewrite": []})
        learn_mod.learn_notes(self.state)
        sh = memory.sheet(self.state)
        old = sh.get(lid)
        self.assertIsNotNone(old)                                                     # never erased
        self.assertEqual(old["text"], "Outside landing page testimonials: no little profile pictures on people cards.")
        self.assertFalse(memory._overlap(old["where"], memory.norm_where("landing page testimonials")))
        self.assertIn("On landing page testimonials: a face beside each name.", [l["text"] for l in sh.lines])

    def test_a_contradicted_line_on_the_same_kind_of_work_is_not_narrowed_by_guess(self):
        """Replay of Test C: 'crisp white pages' (landing pages) went against 'a subtle backdrop rather than flat white' (page backgrounds,
        learned on a landing page). Same kind of work: 'Outside page backgrounds: ...' would be nonsense, so the line is left to the
        replace rule."""
        sh = memory.sheet(self.state)
        sh.add("You go for crisp white pages with bold colour accents.", "background", "white", where="landing pages", ctx=["landing"])
        sh.save()
        self.state.append_jsonl("record.jsonl", satisfied_row("f-bg", "add a subtle background instead of plain white"))
        self.reply({"supports": [], "contradicts": ["S1"], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "background", "stance": "subtle backdrop", "where": "page backgrounds",
             "text": "You want a subtle, clean backdrop rather than flat white."}]})
        learn_mod.learn_notes(self.state, "tally-landing")
        self.assertEqual(memory.sheet(self.state).get("S1")["text"], "You go for crisp white pages with bold colour accents.")

    def test_the_charcoal_narrowing_still_works(self):
        sh = memory.sheet(self.state)
        sh.add("You go for dark charcoal pages over cream or light grey.", "background", "dark", where="dashboards", ctx=["app"])
        sh.save()
        m = support.moment(3, [2, 9, 4])
        p = {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": "alpha",
             "descs": ["a", "b", "c"], "order": [0, 1, 2]}
        self.reply({"supports": [], "contradicts": ["S1"], "rewrite": [
            {"id": "S1", "topic": "background", "stance": "dark", "where": "screens other than landing pages",
             "text": "Outside landing pages, you go for dark charcoal over cream or grey."}],
            "new": [{"scope": "sheet", "topic": "background", "stance": "white", "where": "landing pages",
                     "text": "You go for crisp white pages with bold colour accents."}]})
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask"}, "alpha", self.state)
        sh = memory.sheet(self.state)
        self.assertEqual(sh.get("S1")["text"], "Outside landing pages, you go for dark charcoal over cream or grey.")
        self.assertEqual(len(sh.lines), 2)


class TestRoomForANote(Base):
    def test_a_noted_line_gets_in_when_its_area_is_full_of_equally_unsure_lines(self):
        """Replay of Test C: the look area held 6 unsure lines; 'a face beside each name' tied the weakest and was archived."""
        sh = memory.sheet(self.state)
        for i, w in enumerate(("hero", "pricing", "footer", "nav", "faq", "logos")):
            sh.add("Line about %s %d." % (w, i), "color", "tone %d" % i, where="landing %s" % w, unsure=True, ctx=["landing"])
        sh.pick_no += 3
        sh.save()
        self.state.append_jsonl("record.jsonl", satisfied_row("f-face", QUOTES_NOTE))
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "imagery", "stance": "faces beside names", "area": "look", "where": "testimonial quotes",
             "text": "You want a small face photo beside each quoted name."},
            {"scope": "sheet", "topic": "color", "stance": "accent word", "area": "look", "where": "headings",
             "text": "One key word in a heading takes the brand color."}]})
        learn_mod.learn_notes(self.state)
        texts = [l["text"] for l in memory.sheet(self.state).lines]
        self.assertIn("You want a small face photo beside each quoted name.", texts)
        self.assertIn("One key word in a heading takes the brand color.", texts)    # the note's two asks did not evict each other


    def test_no_room_on_the_sheet_lands_on_the_project_lean(self):
        """Replay of Test C: the look area was full of app-screen lines (which a landing line may not push out) and a stronger landing
        line, so 'a face beside each name' was archived. It now lands on the project lean, with a sheet candidate pointing at it."""
        sh = memory.sheet(self.state)
        for i, w in enumerate(("hero", "pricing", "footer", "nav", "faq", "logos")):
            sh.add("Line about %s %d." % (w, i), "color", "tone %d" % i, where="landing %s" % w, ctx=["landing"])
            for _ in range(4):
                sh.score(sh.lines[-1]["id"], held=True)
        for w in KEEP_WORDS[:memory.AREA_KEEP_MAX - memory.AREA_MAX]:   # lane 22a: lines he taught stay past AREA_MAX: full = the keep limit
            sh.add("Landing %s rule zq." % w, "other", "%s style" % w, where="landing %s" % w, ctx=["landing"], area="look", noted=True)
        sh.save()
        self.state.append_jsonl("record.jsonl", satisfied_row("f-face2", QUOTES_NOTE))
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "imagery", "stance": "faces beside names", "area": "look", "where": "testimonial quotes",
             "text": "You want a small face photo beside each quoted name."}]})
        learn_mod.learn_notes(self.state)
        ln = memory.lean(self.state, "tally-landing")
        self.assertEqual([l["text"] for l in ln.lines], ["You want a small face photo beside each quoted name."])
        self.assertTrue(memory.sheet(self.state).candidate_for("%s:%s" % (ln.rel, ln.lines[0]["id"])))


class TestARewordIsNotAFlip(Base):
    def test_subtle_backdrop_reworded_with_seams_is_kept(self):
        """Test C pick f20261213202656: the seams note became a rewrite of S13 with stance 'subtle backdrop' (S13 said 'subtly textured').
        It was thrown away as the opposite fact ('held back')."""
        sh = memory.sheet(self.state)
        sh.add("You want a subtle, clean backdrop rather than flat plain white.", "background", "subtly textured", where="page backgrounds")
        sh.save()
        res = sh.propose_change("S1", "You want subtle backdrops, not flat white, that fade without visible seams.", "background",
                                "subtle backdrop", "page backgrounds and section transitions")
        self.assertEqual(res, "narrowed:S1")

    def test_a_real_flip_is_still_held_back(self):
        sh = memory.sheet(self.state)
        sh.add("You go for big bold headlines.", "type_size", "big headline")
        for a, b in (("big headline", "small headline"), ("dark", "light"), ("airy", "compact"), ("dense", "airy")):
            self.assertFalse(memory.rewords(a, b), (a, b))
        self.assertTrue(memory.rewords("subtle backdrop", "subtly textured"))
        self.assertTrue(memory.rewords("no avatars unless real photos", "no avatars"))
        self.assertEqual(sh.propose_change("S1", "You go for small quiet headlines.", "type_size", "small headline"), "kept:S1")


class TestHowHePicked(Base):
    """Item 3: the learn prompt gets a plain reading of the signals, and that reading sets how firm a new line is."""

    def _learn(self, click, n=4, new=None, pid="P1"):
        m = support.moment(int(pid[1:]), [2, 9, 4, 1][:n])
        m["project"] = "alpha"
        p = {"pick": 1 if click["chosen"] != 1 else 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"],
             "project": "alpha", "descs": ["a page"] * n, "order": list(range(n))}
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": new or []})
        return learn_mod.learn(m, p, dict(click), "alpha", self.state, shown=click["shown_order"])

    def test_a_real_torn_answer_names_the_two_and_the_note(self):
        self._learn(TORN_CLICK)
        p = self.prompts()[-1]
        self.assertIn("HOW THE USER PICKED", p)
        self.assertRegex(p, r"torn between OPTION [A-Z] and OPTION [A-Z]")
        self.assertIn("wrote a note", p)
        self.assertIn("a new ask", p)

    def test_reading_names_fast_sure_and_the_note_time(self):
        r = learn_mod.how_he_picked(2, 0, FAST_CLICK, [0, 1], [0, 1])
        self.assertEqual(r["firm"], "firm")
        self.assertIn("fast and sure", r["text"])
        self.assertIn("a correction", r["text"])
        self.assertIn("14 s", r["text"])

    def test_fast_sure_pick_with_a_note_writes_a_firm_line(self):
        new = [{"scope": "sheet", "topic": "type_size", "stance": "restrained headline", "area": "look", "where": "landing headlines",
                "text": "Landing headlines stay big but restrained in size."}]
        self._learn(FAST_CLICK, n=2, new=new)
        l = memory.sheet(self.state).lines[0]
        self.assertFalse(l.get("unsure"))
        self.assertIn("fast and sure", l["how"])

    def test_a_torn_pick_writes_an_unsure_line_that_says_which_two(self):
        new = [{"scope": "sheet", "topic": "background", "stance": "subtle backdrop", "area": "look", "where": "page backgrounds",
                "text": "You want a subtle, clean backdrop rather than flat white."}]
        self._learn(TORN_CLICK, new=new, pid="P2")
        l = memory.sheet(self.state).lines[0]
        self.assertTrue(l.get("unsure"))
        self.assertRegex(l["how"], r"torn between")

    def test_record_keeps_the_reading(self):
        self._learn(TORN_CLICK, pid="P3")
        row = self.state.read_jsonl("record.jsonl")[-1]
        self.assertIn("torn between", row["how_picked"])


class TestSleepCountsWaitingNotes(Base):
    def test_the_nightly_report_counts_notes_no_model_has_read(self):
        from ghost import sleep
        self.state.append_jsonl("record.jsonl", satisfied_row("f-wait", "make the pro plan glow"))
        self.assertEqual(sleep.run(self.state)["notes_waiting"], 1)
        self.assertEqual(self.fake.calls, [])                          # the sleep itself never calls the model


class TestReviewFixes(Base):
    """Lane 21a review: four holes the reviewer found."""

    def test_every_signal_said_to_reach_the_written_memory_is_read(self):
        click = dict(FAST_CLICK, note_opens=3, signals=dict(FAST_CLICK["signals"], first_hover_ms=4200, mouse_px=9000))
        t = learn_mod.how_he_picked(2, 0, click, [0, 1])["text"]
        self.assertIn("4 s before pointing at any option", t)        # first_hover_ms
        self.assertIn("opened the note line 3 times", t)              # note_opens
        self.assertIn("roamed a lot with the mouse", t)              # path -> mouse_px
        calm = dict(FAST_CLICK, signals=dict(FAST_CLICK["signals"], mouse_px=600))
        self.assertIn("barely moved the mouse", learn_mod.how_he_picked(2, 0, calm, [0, 1])["text"])

    def test_a_contradicted_everywhere_line_is_narrowed_and_the_new_line_is_kept(self):
        sh = memory.sheet(self.state)
        sh.add("No little profile pictures.", "imagery", "no avatars", ctx=["app"])      # no 'where': holds everywhere
        sh.save()
        self.state.append_jsonl("record.jsonl", satisfied_row("f-everywhere", QUOTES_NOTE))
        self.reply({"supports": [], "contradicts": ["S1"], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "imagery", "stance": "faces beside names", "area": "look", "where": "landing page testimonials",
             "text": "On landing page testimonials: a face beside each name."}]})
        learn_mod.learn_notes(self.state)
        sh = memory.sheet(self.state)
        self.assertEqual(sh.get("S1")["text"], "Outside landing page testimonials: no little profile pictures.")
        self.assertIn("On landing page testimonials: a face beside each name.", [l["text"] for l in sh.lines])
        self.assertNotEqual(memory.line_context(sh.get("S1")), {"landing"})                 # 'outside landing ...' is not landing work

    def test_outside_a_place_is_not_that_kind_of_work(self):
        self.assertEqual(memory.context_of("outside landing page testimonials"), set())
        self.assertEqual(memory.context_of("screens other than landing pages"), {"app"})
        self.assertEqual(memory.context_of("app screens, not landing pages"), {"app"})

    def test_a_note_s_two_asks_never_evict_each_other(self):
        sh = memory.sheet(self.state)
        for t, st, x in (("color", "muted", "Muted greys on dashboard panels."), ("depth", "flat", "Flat dashboard cards, no shadows."),
                         ("corners", "rounded", "Rounded corners on app cards."), ("contrast", "high", "High contrast in app tables."),
                         ("imagery", "icons", "Small line icons in app menus.")):
            sh.add(x, t, st, where="dashboards", ctx=["app"])
        self.assertEqual(len(sh.lines), memory.AREA_MAX - 1)
        for w in KEEP_WORDS[:memory.AREA_KEEP_MAX - memory.AREA_MAX]:   # lane 22a: lines he taught stay past AREA_MAX: room for one
            sh.add("Landing %s rule zq." % w, "other", "%s style" % w, where="landing %s" % w, ctx=["landing"], area="look", noted=True)
        sh.save()
        self.state.append_jsonl("record.jsonl", satisfied_row("f-two", QUOTES_NOTE))
        self.reply({"supports": [], "contradicts": [], "rewrite": [], "new": [
            {"scope": "sheet", "topic": "imagery", "stance": "faces beside names", "area": "look", "where": "testimonial quotes",
             "text": "You want a small face photo beside each quoted name."},
            {"scope": "sheet", "topic": "color", "stance": "accent word", "area": "look", "where": "landing headings",
             "text": "One key word in a landing heading takes the brand color."}]})
        learn_mod.learn_notes(self.state)
        self.assertIn("You want a small face photo beside each quoted name.", [l["text"] for l in memory.sheet(self.state).lines])
        self.assertEqual([l["text"] for l in memory.lean(self.state, "tally-landing").lines],
                         ["One key word in a landing heading takes the brand color."])

    def test_opposite_stances_with_plural_or_stem_variants_are_not_rewordings(self):
        self.assertFalse(memory.rewords("no avatars, clean", "avatar, clean"))
        self.assertFalse(memory.rewords("no subtle shadows", "subtly shadowed"))
        self.assertTrue(memory.rewords("subtle backdrop", "subtly textured"))


class TestRewordsIsStrict(Base):
    """Review 2: sharing one word is not the same stance. Opposites that are on no hand-written list must never narrow a line."""

    PAIRS = (("thin borders", "thick borders"), ("subtle animation", "bold animation"), ("slow fade", "fast fade"),
             ("light borders", "heavy borders"), ("minimal hover motion", "strong hover motion"), ("warm tones", "neutral tones"),
             ("soft glow", "harsh glow"))

    def test_unlisted_opposites_sharing_a_word_are_not_rewordings(self):
        for a, b in self.PAIRS:
            self.assertFalse(memory.rewords(a, b), (a, b))
            self.assertFalse(memory.rewords(b, a), (b, a))

    def test_a_reversed_rewrite_is_held_back_not_narrowed(self):
        for a, b in self.PAIRS:
            st = self.fresh_state("p-" + a.replace(" ", "-"))
            sh = memory.sheet(st)
            sh.add("You like %s." % a, "other", a)
            for _ in range(3):
                sh.score("S1", held=True)
            res = sh.propose_change("S1", "You like %s." % b, "other", b)
            self.assertEqual((res, sh.get("S1")["text"]), ("kept:S1", "You like %s." % a), (a, b))

    def test_real_rewordings_still_narrow(self):
        for a, b in (("subtle backdrop", "subtly textured"), ("no avatars unless real photos", "no avatars"),
                     ("slight hover motion", "slight hover"), ("airy", "airy, spacious")):
            self.assertTrue(memory.rewords(a, b), (a, b))


class TestSignalMap(unittest.TestCase):
    def test_every_recorded_signal_has_a_place(self):
        """Item 4: every signal the window records says where it is used."""
        names = {s["signal"] for s in learn_mod.SIGNALS}
        for k in ("dwell_ms", "visits", "first_hover", "hover_order", "first_hover_ms", "first_move_ms", "path", "ms_to_pick",
                  "shown_order", "shown_at", "note", "ms_to_note", "note_opens", "note_cancels"):
            self.assertIn(k, names)
        for s in learn_mod.SIGNALS:
            self.assertIn(s["reaches"], ("both", "written memory", "number side", "neither"))
            if s["reaches"] == "neither":
                self.assertTrue(s.get("why_not"))


if __name__ == "__main__":
    unittest.main()
