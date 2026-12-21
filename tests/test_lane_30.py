"""Lane 30: the plan stops asking what the project already settled. Behind GHOST_INTENT_FILES; off, every plan is as on main. No model.

The rule, in one sentence: in a project whose page the person already passed ("Looks good, ship it" or "This is it"), a NEW page's
plan builds the finished page's look and type as the project file saved them instead of asking them, unless a pick made since the file was written bears on it, the person gave
it, or reopened it (a usual kind named with --kinds); a change asks what it changes; the file's still-unknown items that share words
with this page come out as at most two questions about intent; a project without a passed page, its own file or a page still in its
folder asks as on main.

Cases the brief does not name (written before the build): a page that is still in progress (review asked "Keep refining" only); a
file written before the page existed; a light project with other fonts beside a dark one in one state; another project's general
lines about looks; a look pick made since the file on a background question (reopens color, not type) and on a font question (type,
not color); a layout pick since the file (look stays settled); a look pick the writer already saw that went against the page (the
page stands); a file from before this lane with no stamp (its write time counts); project lines full of design words (they settle nothing);
a file with no lines left, or with values of the wrong type; a --change naming the look; --kinds naming a kind beyond the usual ones; unknowns in plural and singular, none that bear, four that bear; the plan run
twice; the finish line's count and names.
"""
import json, os, time, unittest
from unittest import mock

from tests import support
from ghost import builds, fork, intent, llm, memory

DARK = """<!doctype html><html><head><title>Harbor</title><style>
:root{--bg:#0b0f12;--surface:#12191e;--ink:#eef3f2;--accent:#5ee0c4;--display:"SF Pro Display",system-ui,sans-serif;--mono:"SF Mono",ui-monospace,monospace}
body{background:var(--bg);color:var(--ink);font-family:var(--display)} .card{border-radius:6px;transition:transform .18s ease}
</style></head><body><h1>Your day at a glance</h1><p>Every chair, every gap.</p></body></html>"""
LIGHT = """<!doctype html><html><head><title>Tally</title><style>
:root{--bg:#fbfaf7;--ink:#1d1d1b;--accent:#2f5bd3;--display:"Fraunces",serif;--body:"Inter",sans-serif}
body{background:var(--bg);color:var(--ink);font-family:var(--body)} h1{font-family:var(--display)}
</style></head><body><h1>Books that balance</h1><p>For people who hate spreadsheets.</p></body></html>"""
HEADLINES = "Copy stays short and plain so a barber reads it between clients"
SCHEDULE = "The schedule section is laid out as one row per chair, side by side"
UNKNOWN = ["Is it mainly used on a phone, a tablet at the chair, or a desktop?",
           "What should happen after a booking is added: a reminder or a client message?",
           "Which numbers matter most when he checks the top clients?"]
GOAL = "Barbers see which staff work which chairs today and who is free next"


def short(pid):
    return pid.rsplit("-", 1)[-1]


class Window:
    """A fake card window: answers every card it is shown with the same answer (the real fork code does the rest)."""

    def __init__(self, answer):
        self.answer = answer

    def __call__(self, moment_path, timeout):
        return dict(self.answer)


DONE, KEEP = Window({"chosen": None, "done": True, "none": False, "ms_to_pick": 900}), Window({"chosen": None, "none": True, "ms_to_pick": 900})
LATER = "f20991231000000-"            # an id after every card a test makes, whatever day the test runs on


class Base(support.Base):
    def setUp(self):
        super().setUp()
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(self.home, ".claude"))
        self.reply = None
        base = self.fake

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, **kw):
            if tag.startswith("intent:"):
                return json.dumps(self.reply)
            return base(system, prompt, cache_dir, tag, must_match, image_dir=image_dir, validate=validate)
        llm.call = call
        os.environ[intent.FLAG] = "1"
        self.n = 0

    def card(self, project, question, day="20261214", note=None, card="taste", **extra):
        self.n += 1
        pid = "f%s%06d-%s%03d" % (day, self.n, project[:3], self.n)
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": pid, "project": project, "question": question,
                                                "options": ["<p>a</p>", "<p>b</p>"], "card": card, "build": project + "-b",
                                                "action": "asked", "chosen": 1})                     # as a real answered card
        self.state.append_jsonl("record.jsonl", dict({"pick_id": pid, "project": project, "chosen": 1, "n": 2, "card": card,
                                                      "note": note, "build": project + "-b"}, **extra))
        return pid

    def project(self, name, html=DARK, passed=True, lines=None, unknown=UNKNOWN, page=True):
        """One finished project: its cards, its page in its own folder, the review he passed, and its file written by intent.write."""
        folder = os.path.join(self.tmp, name)
        os.makedirs(folder, exist_ok=True)
        if page:
            with open(os.path.join(folder, "index.html"), "w") as f:
                f.write(html)
        a = self.card(name, "Which overall look should %s take?" % name, note="it should feel calm")
        b = self.card(name, "how today is laid out")
        c = self.card(name, "what the top line says")
        cur = os.path.join(folder, "index.html") if page else os.path.join(self.tmp, name + "-draft.html")
        if not page:
            with open(cur, "w") as f:
                f.write(html)
        fork.satisfied(name, cur, self.state, name + "-b", runner=DONE if passed else KEEP)   # the real review card: his answer
        ev = [{"card": short(x), "words": None, "saw": "picked the calm one"} for x in (a, b, c)]
        lines = lines if lines is not None else ["Make the day readable in one look", HEADLINES, SCHEDULE]
        self.reply = {"project": {"goal": "a morning screen for a barber", "goal_words": None, "use": "lead with the day",
                                  "lines": [{"id": None, "what": w, "why": "a barber has seconds between clients", "why_words": None,
                                             "evidence": ev[:2]} for w in lines],
                                  "unknown": list(unknown), "vibe": "calm and sure", "serves": "the quiet ground keeps eyes on the day"},
                      "general": {"lines": [], "how": "", "not_general": []}}
        out = intent.write(self.state, name, folder=folder, home=self.home)
        self.assertNotIn("failed", out)
        return folder

    def refine(self, project, folder, sid, window, section=None, question=None):
        """A real refine round on this project's page, its fork id after every other card (LATER)."""
        v = os.path.join(self.tmp, "v-%s.html" % sid)
        with open(v, "w") as f:
            f.write(DARK.replace("Every chair", "Each chair"))
        with mock.patch.object(fork, "new_fork_id", return_value=LATER + sid):
            return fork.refine(project, os.path.join(folder, "index.html"), [v], ["One change"], self.state, project + "-b",
                               runner=window, section=section, question=question)

    def project_page(self, name, html=DARK):
        folder = os.path.join(self.tmp, name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "index.html"), "w") as f:
            f.write(html)
        return os.path.join(folder, "index.html")

    def remember(self, project, lid, text, area="look"):
        """A firm line of this project's memory (lean), as the real states hold (Relay's P6, Fieldnote's P4)."""
        ln = memory.lean(self.state, project)
        ln.lines.append(memory.new_line(lid, text, "other", "x", ln.pick_no, where="the page", area=area, noted=True))
        ln.save()

    def plan(self, project="harbor-dashboard", build="staff-page", **kw):
        kw.setdefault("sections", ["staff list", "chair schedule"])
        kw.setdefault("goal", GOAL)
        return builds.plan(self.state, project, build, **kw)

    def by_file(self, out):
        return {d["kind"]: d for d in out["decided"] if d.get("by") == "project file"}

    def asked(self, out):
        return {k for f in out["forks"] for k in f["kinds"]} | {"layout:" + f["section"] for f in out["forks"] if f.get("section")}

    def saved(self, project="harbor-dashboard"):
        return self.state.read_json("intent/%s.json" % project, {})

    def resave(self, project="harbor-dashboard", **change):
        f = self.saved(project)
        f.update(change)
        for k in [k for k, v in change.items() if v is None]:
            f.pop(k)
        self.state.write_json("intent/%s.json" % project, f)


class TestOff(Base):
    def test_off_every_plan_is_exactly_as_on_main(self):
        self.project("harbor-dashboard")
        calls = [dict(build="x"), dict(build="x", kinds=["brand-color"]), dict(build="x", kinds=["motion", "headlines"]),
                 dict(build="x", new=False, kinds=["brand-color"], sections=[]), dict(build="x", given=["type"])]
        os.environ.pop(intent.FLAG)
        offs = [self.plan(**c) for c in calls]
        os.rename(self.state.path("intent"), self.state.path("intent-gone"))
        os.environ[intent.FLAG] = "1"
        mains = [self.plan(**c) for c in calls]   # a brand new project (no project file): the flag changes nothing, this is main
        self.assertEqual(offs, mains)
        self.assertEqual(offs[0]["decided"], [])
        for off in offs:
            self.assertNotIn("intent_questions", off)
            self.assertEqual(self.by_file(off), {})
        self.assertIn(["brand-color", "type"], [f["kinds"] for f in offs[0]["forks"]])

    def test_another_projects_file_and_general_lines_never_settle_this_one(self):
        self.project("harbor-dashboard")
        self.card("shop-tracker", "Which overall look should shop-tracker take?")
        fork.satisfied("shop-tracker", os.path.join(self.project_page("shop-tracker")), self.state, "shop-b", runner=DONE)
        self.state.write_json("intent/general.json", {"lines": [{"id": "G1", "what": "Every page stays dark and calm", "why": "x",
                                                                 "evidence": []}], "how": "", "not_general": []})
        on = self.plan("shop-tracker", "shop-new", sections=["stock list"])
        os.environ.pop(intent.FLAG)
        self.assertEqual(on, self.plan("shop-tracker", "shop-new", sections=["stock list"]))
        self.assertEqual(self.by_file(on), {})


class TestTheLook(Base):
    def test_a_finished_dark_page_settles_look_and_type_in_plain_words_with_its_why(self):
        self.project("harbor-dashboard")
        out = self.plan()
        got = self.by_file(out)
        self.assertEqual(set(got) & {"brand-color", "type"}, {"brand-color", "type"})
        look, typ = got["brand-color"], got["type"]
        self.assertIn("dark", look["line"])
        self.assertIn("teal", look["line"])
        self.assertNotRegex(look["line"] + typ["line"], r"#[0-9a-fA-F]{3,8}\b")     # plain words, never a color code
        self.assertIn("SF Pro Display", typ["line"])
        self.assertEqual(look["why"], "the quiet ground keeps eyes on the day")
        self.assertTrue(look["id"] and typ["id"] and look["id"] != typ["id"])
        self.assertFalse({"brand-color", "type"} & self.asked(out))
        self.assertIn("already settled", out["why"])

    def test_a_light_project_next_to_a_dark_one_each_gets_its_own_look(self):
        self.project("harbor-dashboard")
        self.project("tally-landing", html=LIGHT)
        dark, light = self.by_file(self.plan()), self.by_file(self.plan("tally-landing", "pricing", sections=["plans"]))
        self.assertIn("light", light["brand-color"]["line"])
        self.assertIn("blue", light["brand-color"]["line"])
        self.assertNotIn("dark", light["brand-color"]["line"])
        self.assertIn("Fraunces", light["type"]["line"])
        self.assertNotIn("SF Pro", light["type"]["line"])
        self.assertNotIn("Fraunces", dark["type"]["line"])
        self.assertIn("dark", dark["brand-color"]["line"])

    def test_cards_but_no_finished_page_still_asks_the_look(self):
        self.project("harbor-dashboard", page=False)          # the file was written before any page existed
        out = self.plan()
        self.assertFalse({"brand-color", "type"} & set(self.by_file(out)))
        self.assertIn(["brand-color", "type"], [f["kinds"] for f in out["forks"]])

    def test_an_unfinished_build_asks_everything_as_on_main(self):
        self.project("harbor-dashboard", passed=False)        # he only ever said "Keep refining"
        on = self.plan()
        os.environ.pop(intent.FLAG)
        self.assertEqual(on, self.plan())

    def test_this_is_it_on_a_refine_round_is_a_finished_page_and_never_a_newer_pick(self):
        folder = self.project("harbor-dashboard", passed=False)     # the review only ever said "Keep refining"
        self.assertEqual(self.by_file(self.plan()), {})
        out = self.refine("harbor-dashboard", folder, "aaa001", DONE, section="chair schedule")
        self.assertEqual(out["action"], "done")
        self.assertIn("brand-color", self.by_file(self.plan(build="b2")))

    def test_a_refine_pick_since_the_file_on_a_section_asks_that_section_even_over_an_old_memory_line(self):
        folder = self.project("harbor-dashboard")
        ln = memory.lean(self.state, "harbor-dashboard")       # lane 33: a rule of his that answers this section's layout, so it settles
        p3 = memory.new_line("P3", "The chair schedule layout is a grid of rows", "other", "x", ln.pick_no,
                             where="the chair schedule section", area="layout", noted=True)
        ln.lines.append(memory.set_intent(dict(p3, n_held=1), why="his reason", words="his words"))
        ln.save()
        self.assertNotIn("layout:chair schedule", self.asked(self.plan(build="b0")))
        self.refine("harbor-dashboard", folder, "aaa002", Window({"chosen": 0, "ms_to_pick": 900}), section="chair schedule",
                    question="Round 1: how the chair schedule should change")
        out = self.plan()
        self.assertNotIn("layout:chair schedule", self.by_file(out))
        self.assertIn("layout:chair schedule", self.asked(out))

    def test_look_and_type_never_come_from_a_line_without_a_page(self):
        for name, page in (("no-page", False), ("page-gone", True)):
            folder = self.project(name, page=page, lines=["The brand feels calm and trustworthy", "Fonts stay quiet and readable"])
            if page:
                os.remove(os.path.join(folder, "index.html"))
            out = self.plan(name, "b-" + name)
            self.assertFalse({"brand-color", "type"} & set(self.by_file(out)), name)
            self.assertIn(["brand-color", "type"], [f["kinds"] for f in out["forks"]], name)

    def test_a_page_deleted_after_the_file_asks_the_look_again(self):
        folder = self.project("harbor-dashboard")
        os.remove(os.path.join(folder, "index.html"))
        out = self.plan()
        self.assertEqual(self.by_file(out), {})
        self.assertIn(["brand-color", "type"], [f["kinds"] for f in out["forks"]])


class TestOddFiles(Base):
    def test_a_hand_edited_file_never_breaks_the_plan(self):
        self.project("harbor-dashboard")
        good = self.saved()
        for bad in (dict(seen=123), dict(lines=123), dict(unknown=123), dict(unknown=[1, None]), dict(folder=["x"]), dict(serves=5)):
            self.state.write_json("intent/harbor-dashboard.json", dict(good, **bad))
            self.assertEqual("brand-color" in self.by_file(self.plan(build="b1")), "folder" not in bad, bad)
        self.resave(**dict(good, look="dark", fonts="SF Pro Display", vibe=None))
        self.assertNotIn("type", self.by_file(self.plan()))          # no page facts it can read: asked
        self.state.write_json("intent/harbor-dashboard.json", ["not", "a", "file"])
        self.assertEqual(self.by_file(self.plan(build="b2")), {})

    def test_a_file_or_page_it_cannot_read_plans_as_on_main(self):
        folder = self.project("harbor-dashboard")
        path, page = self.state.path("intent/harbor-dashboard.json"), os.path.join(folder, "index.html")
        good = self.saved()
        os.environ.pop(intent.FLAG)
        main = self.plan(build="b1")
        os.environ[intent.FLAG] = "1"
        for broken in (b"{broken json", b"", b"\xff\xfe\x00"):
            with open(path, "wb") as f:
                f.write(broken)
            self.assertEqual(self.plan(build="b1"), main, broken)
        self.state.write_json("intent/harbor-dashboard.json", good)
        os.chmod(page, 0)
        try:
            self.assertEqual(self.by_file(self.plan(build="b1")), {})
        finally:
            os.chmod(page, 0o644)
        self.assertIn("brand-color", self.by_file(self.plan(build="b1")))

    def test_odd_values_in_the_look_are_never_read_out_as_words(self):
        self.project("harbor-dashboard")
        good = self.saved()
        for look in (dict(theme=True, color=["teal"], font=123), dict(theme="  ", color=" ", font=" ")):
            self.resave(**dict(good, look=look, fonts=[5, " "]))
            self.assertEqual(self.by_file(self.plan()), {}, look)
            self.resave(**dict(good, look=look, fonts=[5, " "], vibe=None))
            self.assertEqual(self.by_file(self.plan()), {}, look)
        self.resave(**dict(good, look=dict(theme="dark", color=7, font="Inter")))
        self.assertTrue(self.by_file(self.plan())["brand-color"]["line"].startswith("A dark ground, as on the finished page"))

    def test_a_finished_page_settles_its_look_when_the_file_has_no_lines_left(self):
        self.project("harbor-dashboard")
        self.resave(lines=[])
        out = self.plan()
        self.assertEqual(set(self.by_file(out)), {"brand-color", "type"})
        self.assertIn("intent_questions", out)


class TestWhatTheyAsk(Base):
    def test_given_wins_over_the_file(self):
        self.project("harbor-dashboard")
        out = self.plan(given=["brand-color"])
        self.assertEqual(next(d for d in out["decided"] if d["kind"] == "brand-color")["by"], "your request")
        self.assertIn("type", self.by_file(out))

    def test_a_usual_kind_named_with_kinds_is_asked_again(self):
        self.project("harbor-dashboard")
        out = self.plan(kinds=["brand-color"])
        self.assertIn("brand-color", self.asked(out))
        self.assertIn("type", self.by_file(out))
        self.assertIn("headlines", self.asked(self.plan(build="b2", kinds=["headlines"])))

    def test_a_change_asks_what_it_changes(self):
        self.project("harbor-dashboard")
        out = self.plan(new=False, kinds=["brand-color", "type", "headlines"], sections=[])
        self.assertEqual(self.by_file(out), {})
        self.assertNotIn("intent_questions", out)


class TestOldMemoryLines(Base):
    """Review of 20ca724: Relay and Fieldnote hold firm project memory lines (P6, P4) that a loose match lets settle the look. A
    reopened kind must be asked, never handed to those lines."""

    def setUp(self):
        super().setUp()
        self.project("harbor-dashboard")
        self.remember("harbor-dashboard", "P6", "Keep chat bubbles floating behind the page on near-black, dimmed")
        self.remember("harbor-dashboard", "P2", "Set it in a wide geometric sans font")

    def test_with_the_flag_off_only_a_line_that_answers_the_choice_settles_it(self):
        os.environ.pop(intent.FLAG)
        # lane 33 (his yes 2026-12-16): with no file, memory lines decide by the strict rule: P6 (chat bubbles, one part of the look)
        # is the color guess, P2 (no words of his, never confirmed) settles nothing, and a rule of his that names the type settles it
        ln = memory.lean(self.state, "harbor-dashboard")
        p9 = memory.new_line("P9", "Typography is one wide geometric sans", "other", "x", ln.pick_no, where="typography", area="look",
                             noted=True)
        ln.lines.append(memory.set_intent(dict(p9, n_held=1), why="his reason", words="his words"))
        ln.save()
        out = self.plan()
        self.assertEqual({d["kind"]: d["id"] for d in out["decided"]}, {"type": "P9"})
        self.assertEqual(next(f for f in out["forks"] if f["kinds"] == ["brand-color"])["usual_id"], "P6")

    def test_a_change_to_the_look_asks_it(self):
        out = self.plan(new=False, kinds=["brand-color", "type"], sections=[])
        self.assertEqual(out["decided"], [])
        self.assertEqual([f["kinds"] for f in out["forks"]], [["brand-color", "type"]])

    def test_a_look_pick_since_the_file_asks_it(self):
        self.card("harbor-dashboard", "Which background should sit behind the dashboard?", day="20991231")
        out = self.plan()
        self.assertIn("brand-color", self.asked(out))
        self.assertEqual({d["kind"]: d["by"] for d in out["decided"]}.get("type"), "project file")

    def test_a_kind_named_again_asks_it(self):
        self.assertIn("brand-color", self.asked(self.plan(kinds=["brand-color"])))

    def test_otherwise_the_finished_page_wins_over_those_lines(self):
        got = {d["kind"]: d["by"] for d in self.plan()["decided"]}
        self.assertEqual((got["brand-color"], got["type"]), ("project file", "project file"))


class TestSince(Base):
    def test_a_background_pick_since_the_file_reopens_color_not_type(self):
        self.project("harbor-dashboard")
        self.card("harbor-dashboard", "Which background should sit behind the dashboard?", day="20991231")
        got = self.by_file(self.plan())
        self.assertNotIn("brand-color", got)
        self.assertIn("type", got)

    def test_a_font_pick_since_the_file_reopens_type_not_color(self):
        self.project("harbor-dashboard")
        self.card("harbor-dashboard", "Which font should the headings use?", day="20991231")
        got = self.by_file(self.plan())
        self.assertNotIn("type", got)
        self.assertIn("brand-color", got)

    def test_a_word_that_only_contains_look_or_style_reopens_nothing(self):
        self.project("harbor-dashboard")
        self.card("harbor-dashboard", "How should the staff lookup table work?", day="20991231")
        self.card("harbor-dashboard", "What should the weekly outlook say about lifestyle clients?", day="20991231")
        self.assertEqual(set(self.by_file(self.plan())), {"brand-color", "type"})

    def test_a_layout_pick_since_the_file_leaves_the_look_settled(self):
        self.project("harbor-dashboard")
        self.card("harbor-dashboard", "how the staff list is laid out", day="20991231")
        out = self.plan()
        self.assertIn("brand-color", self.by_file(out))
        self.assertIn("layout:staff list", self.asked(out))

    def test_a_pick_the_writer_saw_that_went_against_the_page_does_not_reopen_it(self):
        self.card("harbor-dashboard", "Which overall look should it take?", note="white paper, light and airy")
        self.project("harbor-dashboard")                      # the page ended dark anyway, and the file was written after
        self.assertIn("brand-color", self.by_file(self.plan()))

    def test_a_file_from_before_this_lane_counts_from_when_it_was_written(self):
        self.project("harbor-dashboard")
        self.resave(seen=None)
        self.assertIn("brand-color", self.by_file(self.plan()))
        later = time.strftime("%Y%m%d", time.localtime(time.time() + 2 * 86400))
        self.card("harbor-dashboard", "Which overall look should it take?", day=later)
        self.assertNotIn("brand-color", self.by_file(self.plan(build="b2")))


class TestLines(Base):
    def test_project_lines_never_settle_anything_whatever_their_words(self):
        """Two reviews found wrong answers in a rule that read these lines for design words ("Motion is still undecided" settled
        motion). They are aims; on the three real projects none ever answered a fork. So only the finished page settles."""
        self.project("harbor-dashboard", lines=[HEADLINES, SCHEDULE, "Motion stays smooth and subtle everywhere",
                                                "Charts are plain line charts with labelled axes", "Motion is still undecided",
                                                "Headlines tell visitors what the product does", "Imagery is real photos of the shop"])
        out = self.plan(kinds=["motion", "imagery", "charts"])
        self.assertEqual(set(self.by_file(out)), {"brand-color", "type"})
        self.assertTrue({"headlines", "motion", "imagery", "charts", "layout:chair schedule"} <= self.asked(out))


class TestUnknownsAndFinish(Base):
    def test_unknowns_that_bear_on_this_page_come_out_as_intent_questions_at_most_two(self):
        self.project("harbor-dashboard", unknown=UNKNOWN + ["Should staff see each other's clients?"])
        qs = self.plan()["intent_questions"]                  # "chair" in the first, "staff" in the last: plural or not
        self.assertEqual([q["question"] for q in qs], [UNKNOWN[0], "Should staff see each other's clients?"])
        self.assertTrue(all(q["about"] == "intent, not looks" for q in qs))
        out = self.plan(build="b2", sections=["clients table"], goal="Barbers book the next client from the list in two taps")
        self.assertEqual([q["question"] for q in out["intent_questions"]], UNKNOWN[1:3])   # three bear: the first two, in file order
        none = self.plan(build="b3", sections=["opening hours"], goal="Visitors learn when the shop opens on weekends")
        self.assertNotIn("intent_questions", none)

    def test_a_plan_run_twice_is_the_same_and_the_finish_line_counts_and_names_these(self):
        self.project("harbor-dashboard")
        one, two = self.plan(), self.plan()
        self.assertEqual(one, two)
        fin = builds.finish(self.state, "harbor-dashboard", "staff-page", [])
        n = len(one["decided"])
        self.assertEqual(n, 2)
        self.assertIn("%d decided from your intent page" % n, fin["line"])
        self.assertEqual({u["id"] for u in fin["used"]}, {"look", "type"})
        self.assertEqual(len(fin["used"]), len({u["id"] for u in fin["used"]}))


if __name__ == "__main__":
    unittest.main()
