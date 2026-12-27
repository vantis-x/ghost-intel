"""Lane 29: the building agent states the project's goal in one sentence of its own (`ghost-fork plan --goal`); nothing typed is
saved by us. Fake model only.

The rule, in one sentence: a build's stated goal is kept in that build's plan only when it passes a short guard (one line, at most
240 characters, nothing that looks like a login, key, link or number), the newest build of a project that stated one gives the
evidence for that project's goal, shown "(stated at the start)", and it never reaches the general file; with no goal, all is as on main.

Cases the brief does not name (written before the build): a pasted message with line breaks; exactly 240 and 241 characters; extra
spaces; an email, a link, a phone and a card number; secret words inside a name (dbPassword, access_token), in other cases and with
spaces (API Key); a key with no word next to it (AWS, GitHub, Anthropic, a JWT); a goal in Japanese and one with a small number that
stand; an empty goal; a re-plan of the same build without --goal (kept), with a new goal (replaced), with a bad goal (old one kept);
a build name reused by another project; a newer build of the project with no goal; build files whose names sort the other way from
their times; another project's goal; a build file edited by hand to hold a secret; the model copying the goal into every general
field; the model leaving the goal empty; the plan output never echoing the text. Plus GHOST_INTENT_AGENTS, from lane 28 as it was.

Coordinator's fixes after review (2026-12-15): the project's goal comes from the first build that stated one, and once the project
file holds a goal code keeps it word for word unless the writer cites a real card of this project, picked after it, that went
against it; a later build's goal goes to the writer as that page's own goal, never the goal line. A stated goal under 20 letters (a
wide letter counts three) is not kept, and the general file is checked against every goal ever stated. Cases: Harbor's file plus a
"staff schedules" plan; a first build with no goal and a second with one, with and without a write between; two builds on one day,
and the first planned again later; a card from another project, an old card, a made-up card, and a new goal that copies the page
goal; "AI" and "x"; exactly 20 letters; six and ten wide letters; an older goal and another project's goal copied into general lines.
"""
import contextlib, io, json, os, unittest
from unittest import mock

from tests import support
from tests import test_lane_25 as l25
from ghost import builds, fork, intent

GOAL = "Barbers see who is booked today, the gaps, and what to restock before opening"
OTHER = "Shop owners check what sold this week and what to reorder"


def rd(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def tree(root):
    """Every file under root with its bytes (links as their target): a before/after picture of a folder."""
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            p = os.path.join(d, n)
            out[os.path.relpath(p, root)] = os.readlink(p) if os.path.islink(p) else rd(p) if os.path.isfile(p) else "dir"
    return out


def flat(t):
    return "".join(c for c in t.lower() if c.isalnum())


class TestGuard(unittest.TestCase):
    def kept(self, g):
        return intent.stated(g)[0]

    def test_ordinary_goals_stand_trimmed_to_one_line(self):
        for g in (GOAL, "Members finish the 3 steps of sign up without help", "理容師が毎朝、予約と在庫を一目で確認できる画面",
                  "理容師がiPadで毎朝9時までに予約と在庫を一目で確認できる画面",
                  "A landing page that gets small shops to try the tool for a week"):
            self.assertEqual(self.kept(g), g, g)
        self.assertEqual(self.kept("  Barbers   see the whole day at once  "), "Barbers see the whole day at once")
        self.assertEqual(intent.stated(""), (None, None))
        self.assertEqual(intent.stated("   "), (None, None))
        self.assertEqual(intent.stated(None), (None, None))

    def test_length_and_lines(self):
        self.assertEqual(self.kept("a" * 3 + " " + "b" * 236), "a" * 3 + " " + "b" * 236)        # 240
        self.assertIsNone(self.kept("a" * 3 + " " + "b" * 237))                                    # 241
        for g in ("Barbers see the day\nhere is my message", "Barbers see the day\r\nmore", GOAL + "\n\nPS: thanks",
                  "Barbers see the day\u2028second line", "Barbers see the day\x85second line", "Barbers see the day\vmore"):
            said, why = intent.stated(g)
            self.assertIsNone(said)
            self.assertIn("line", why)

    def test_under_20_letters_is_not_a_goal(self):
        for g in ("AI", "x", "Barbers see the day", "A dashboard.", "理容師の画面", "Barbers see the day now"):     # 19 letters
            said, why = intent.stated(g)
            self.assertIsNone(said, g)
            self.assertIn("20", why)
        self.assertEqual(self.kept("Barbers see the day soon"), "Barbers see the day soon")      # exactly 20 letters
        self.assertEqual(self.kept("理容師が毎朝見る画面"), "理容師が毎朝見る画面")                     # ten wide letters = 30

    def test_anything_that_looks_private_drops_it_whole(self):
        for g in ("Barbers see the day, mail jane.doe@shop.co for access", "A page for https://shop.example/admin users",
                  "Owners at www.barber.shop see the day", "Call +1 (415) 555-0134 to book", "Pay with 4111 1111 1111 1111 at the desk",
                  "Login page, the password is hunter2", "Set dbPassword and see the day", "Use the API Key to load bookings",
                  "Uses the access_token from the old app", "my pwd is barber", "Add the bearer header", "Read the secret from env",
                  "Load AKIAIOSFODNN7EXAMPLE bookings", "Uses ghp_16C7e42F292c6912E7710c838347Ae178B4a for the repo",
                  "A tool calling sk-ant-api03-abcdefghijk123456 for summaries",
                  "Session eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0 stays", "Keep the credentials in the page",
                  "Type the passphrase to open the shop page"):
            said, why = intent.stated(g)
            self.assertIsNone(said, g)
            self.assertTrue(why, g)
            self.assertNotIn(g, why)


class Plan(support.Base):
    def plan(self, *extra, project="harbor-dashboard", build="harbor-1"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fork.main(["plan", "--state", self.state.root, "--project", project, "--build", build] + list(extra))
        self.assertEqual(code, 0)
        return json.loads(out.getvalue())

    def goal_of(self, build="harbor-1"):
        return (self.state.read_json("builds/%s.json" % build, {}) or {}).get("plan", {}).get("goal")


class TestPlanKeepsTheGoal(Plan):
    def test_the_goal_is_saved_in_the_build_plan_and_never_echoed(self):
        out = self.plan("--goal", GOAL, "--sections", "today")
        self.assertEqual(self.goal_of(), GOAL)
        self.assertIn("kept", out["goal"])
        self.assertNotIn(GOAL, json.dumps(out))
        self.assertTrue(out["forks"])                                          # the plan itself is as without a goal

    def test_without_goal_the_plan_and_its_record_are_as_on_main(self):
        out = self.plan("--sections", "today")
        self.assertNotIn("goal", out)
        self.assertNotIn("goal", self.state.read_json("builds/harbor-1.json", {})["plan"])
        out2 = self.plan("--sections", "today", build="harbor-2")
        out.pop("build"), out2.pop("build")
        self.assertEqual(out, out2)

    def test_a_dropped_goal_leaves_no_trace_and_the_plan_says_why(self):
        bad = "Barbers see the day\nmy password is hunter2 and the key AKIAIOSFODNN7EXAMPLE"
        out = self.plan("--goal", bad)
        self.assertIsNone(self.goal_of())
        self.assertIn("not kept", out["goal"])
        self.assertNotIn("hunter2", json.dumps(out))
        for rel, body in tree(self.state.root).items():
            self.assertNotIn("hunter2", body, rel)
            self.assertNotIn("AKIAIOSFODNN7EXAMPLE", body, rel)
        self.assertTrue(out["forks"])

    def test_a_re_plan_keeps_or_replaces_the_goal_never_loses_it(self):
        self.plan("--goal", GOAL)
        self.plan("--sections", "today")                                       # the same build again, no goal: the goal stays
        self.assertEqual(self.goal_of(), GOAL)
        self.plan("--goal", "Owners see the day and the takings at once")      # a new one replaces it
        self.assertEqual(self.goal_of(), "Owners see the day and the takings at once")
        self.plan("--goal", "Use token abc to log in")                         # a dropped one never removes the good one
        self.assertEqual(self.goal_of(), "Owners see the day and the takings at once")
        self.plan("--goal", GOAL)
        self.plan("--goal", GOAL)                                              # twice is the same as once
        self.assertEqual(self.goal_of(), GOAL)

    def test_a_build_name_reused_by_another_project_does_not_carry_the_goal(self):
        self.plan("--goal", GOAL)
        self.plan(project="relay-landing")
        self.assertIsNone(builds.load(self.state, "harbor-1", "relay-landing")["plan"].get("goal"))
        self.assertEqual(self.goal_of(), GOAL)                                 # and the first project's build keeps its own

    def test_a_change_build_can_state_its_own_goal(self):
        self.plan("--change", "--kinds", "motion", "--goal", "Members change their plan without calling the shop", build="settings")
        self.assertEqual(self.goal_of("settings"), "Members change their plan without calling the shop")


class Writer(l25.Base):
    def build(self, name, goal, made, project="harbor-dashboard"):
        with mock.patch.object(builds.time, "time", return_value=made):
            builds.plan(self.state, project, name, goal=goal)

    def goal_line(self):
        return next(l for l in self.project_text().splitlines() if l.startswith("Goal:"))


class TestWriterUsesIt(Writer):
    def test_the_first_stated_goal_is_the_goal_word_for_word_and_is_marked(self):
        self.harbor()
        self.build("harbor-1", GOAL, 100)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal="barbers see the day and what to restock"))
        self.assertIn(GOAL, self.calls[-1])
        self.assertEqual(self.goal_line(), "Goal: %s (stated at the start)" % GOAL)
        self.assertTrue(self.state.read_json("intent/harbor-dashboard.json", {})["stated"])

    def test_no_goal_is_inferred_and_the_call_is_as_on_main(self):
        self.harbor()
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))
        before, text = self.calls[-1], self.project_text()
        self.build("harbor-1", None, 100)                                      # a plan with no goal changes nothing
        self.build("relay-1", OTHER, 200, project="relay-landing")             # another project's goal is never used here
        os.remove(self.state.path("intent", "harbor-dashboard.json"))
        os.remove(self.state.path("intent", "general.json"))
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))
        self.assertEqual(self.calls[-1], before)
        self.assertEqual(self.project_text(), text)
        self.assertIn("(inferred)", self.goal_line())
        self.assertNotIn("stated", self.state.read_json("intent/harbor-dashboard.json", {}))

    def test_the_first_build_that_stated_one_by_time_not_by_name(self):
        self.harbor()
        self.build("b-zzz", "Barbers see the whole week at a glance", 100)
        self.build("a-aaa", GOAL, 200)
        self.build("c-later-change", None, 300)                                # a newer build with no goal changes nothing
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=GOAL))
        self.assertEqual(self.goal_line(), "Goal: Barbers see the whole week at a glance (stated at the start)")
        self.assertIn("OWN GOAL", self.calls[-1])                               # the later one reaches the writer as a page goal
        self.assertIn(GOAL, self.calls[-1])

    def test_an_empty_model_goal_falls_back_to_the_stated_sentence(self):
        self.harbor()
        self.build("harbor-1", GOAL, 100)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=""))
        self.assertEqual(self.goal_line(), "Goal: %s (stated at the start)" % GOAL)

    def test_a_build_file_edited_to_hold_a_secret_is_never_used(self):
        self.harbor()
        self.build("harbor-1", GOAL, 100)
        rec = self.state.read_json("builds/harbor-1.json", {})
        rec["plan"]["goal"] = "Barbers log in with password hunter2"
        self.state.write_json("builds/harbor-1.json", rec)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))
        self.assertNotIn("hunter2", self.calls[-1])
        self.assertIn("(inferred)", self.goal_line())

    def test_a_broken_or_odd_build_file_never_stops_the_writer(self):
        self.harbor()
        self.build("harbor-1", GOAL, 100)
        with open(self.state.path("builds", "half-written.json"), "w") as f:
            f.write('{"project": "harbor-dashboard", "plan": {"goal": "Barb')
        self.state.write_json("builds/odd.json", {"project": "harbor-dashboard", "plan": {"goal": "Owners see the takings", "made": "soon"}})
        self.state.write_json("builds/list.json", ["not", "a", "build"])
        self.state.write_json("builds/plan-list.json", {"project": "harbor-dashboard", "plan": ["no"]})
        res = self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))
        self.assertNotIn("failed", res)
        self.assertIn(GOAL, self.calls[-1])
        self.assertIn("(stated at the start)", self.goal_line())

    def test_the_goal_never_reaches_the_general_file(self):
        self.harbor()
        self.build("harbor-1", GOAL, 100)
        copy = "who is booked today, the gaps, and what to restock"
        bad = l25.gline("A single focus per screen so %s" % copy, "the page should read at once", [l25.ev("aaa001"), l25.ev("bbb001")])
        why = l25.gline("Make the day readable at once", "barbers see who is booked today, the gaps", [l25.ev("aaa002"), l25.ev("bbb002")])
        saw = l25.gline("A single focus per screen", "the page should read at once",
                        [l25.ev("aaa003", saw="restock before opening, who is booked"), l25.ev("bbb001", "dim the bubbles")])
        self.run_writer(l25.answer(l25.GOOD, [bad, why, saw], how="barbers see who is booked today first", not_general=(copy,)))
        g = flat(self.general_text())
        for i in range(len(flat(GOAL)) - 20 + 1):
            self.assertNotIn(flat(GOAL)[i:i + 20], g)
        self.assertIn("A single focus per screen", self.general_text())        # the clean line stands, without the copied saw
        self.assertNotIn(flat(GOAL)[-20:], flat(json.dumps(self.state.read_json("intent/general.json", {}))))

    def test_a_wide_letter_copy_is_caught_too(self):
        self.assertTrue(intent._copies("毎朝予約と在庫を確認", "理容師が毎朝、予約と在庫を一目で確認できる画面"))
        self.assertFalse(intent._copies("A single focus per screen", GOAL))
        self.assertFalse(intent._copies("anything", None))


STAFF = "Shop managers plan the staff schedule for the week so every chair is covered"


class TestTheProjectGoalHolds(Writer):
    def test_harbors_file_plus_a_staff_schedules_plan_keeps_its_goal_word_for_word(self):
        self.harbor()
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))                       # Harbor's file as it is: an inferred goal
        before = self.goal_line()
        self.build("staff-schedules", STAFF, 100)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=STAFF))           # the writer copies the page goal word for word
        self.assertEqual(self.goal_line(), before)
        self.assertIn("(inferred)", before)
        self.assertIn(STAFF, self.calls[-1])
        self.assertIn("OWN GOAL", self.calls[-1])

    def test_a_first_build_with_no_goal_then_one_that_states_it(self):
        self.harbor()
        self.build("harbor-1", None, 100)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))
        before = self.goal_line()
        self.build("harbor-2", GOAL, 200)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=GOAL))
        self.assertEqual(self.goal_line(), before)                              # the file already held a goal: it stands
        self.fresh_state("no-write-between")                                   # no write in between: the goal comes from it
        self.harbor()
        self.build("harbor-1", None, 100)
        self.build("harbor-2", GOAL, 200)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=STAFF))
        self.assertEqual(self.goal_line(), "Goal: %s (stated at the start)" % GOAL)

    def test_two_builds_on_one_day_and_the_first_planned_again_later(self):
        self.harbor()
        self.build("harbor-2026-12-15-b", GOAL, 1765800000)
        self.build("harbor-2026-12-15-a", STAFF, 1765803600)                   # an hour later, a name that sorts first
        self.build("harbor-2026-12-15-b", None, 1765807200)                    # the first build planned again: still the first
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=STAFF))
        self.assertEqual(self.goal_line(), "Goal: %s (stated at the start)" % GOAL)
        self.build("harbor-2026-12-15-c", OTHER + " in the shop", 1765810800)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=STAFF))
        self.assertEqual(self.goal_line(), "Goal: %s (stated at the start)" % GOAL)

    def test_only_a_real_later_card_of_this_project_that_went_against_it_changes_it(self):
        self.harbor()
        self.build("harbor-1", GOAL, 100)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))
        self.build("staff", STAFF, 200)
        self.card("harbor-dashboard", "f20261215000009-aaa009", "no, this is for the shop's clients, not the barbers")
        new = "Clients of the shop see the day and book an open chair"
        for against, goal in (("aaa001", new), ("bbb001", new), ("zzz999", new), (None, new), ("aaa009", STAFF)):
            reply = l25.answer(l25.GOOD, [l25.TWO], goal=goal)
            reply["project"]["goal_against"] = against
            self.run_writer(reply)
            self.assertEqual(self.goal_line(), "Goal: %s (stated at the start)" % GOAL, against)
        reply = l25.answer(l25.GOOD, [l25.TWO], goal=new)
        reply["project"]["goal_against"] = "aaa009"
        self.run_writer(reply)
        self.assertEqual(self.goal_line(), "Goal: %s (inferred)" % new)
        self.run_writer(l25.answer(l25.GOOD, [l25.TWO], goal=STAFF))           # and the new goal now holds the same way
        self.assertEqual(self.goal_line(), "Goal: %s (inferred)" % new)

    def test_every_goal_ever_stated_is_kept_out_of_the_general_file_and_short_ones_drop_nothing(self):
        self.harbor()
        self.build("harbor-1", GOAL, 100)
        self.build("staff", STAFF, 200)
        self.build("relay-1", OTHER, 300, project="relay-landing")
        self.state.write_json("builds/short.json", {"project": "harbor-dashboard", "plan": {"goal": "AI", "made": 400}})
        old = l25.gline("A single focus per screen so who is booked today, the gaps, and what to restock show", "it reads at once",
                        [l25.ev("aaa001"), l25.ev("bbb001")])
        page = l25.gline("Plan the staff schedule for the week first", "every chair is covered", [l25.ev("aaa002"), l25.ev("bbb002")])
        other = l25.gline("Check what sold this week and what to reorder", "owners act on it", [l25.ev("aaa003"), l25.ev("bbb001")])
        ai = l25.gline("AI generic parts never pass", "a generic part makes the product feel fake", [l25.ev("aaa002"), l25.ev("bbb001")])
        self.run_writer(l25.answer(l25.GOOD, [old, page, other, ai]))
        g = flat(self.general_text())
        for said in (GOAL, STAFF, OTHER):
            for i in range(len(flat(said)) - 20 + 1):
                self.assertNotIn(flat(said)[i:i + 20], g, said)
        self.assertIn("AI generic parts never pass", self.general_text())


class TestWhichAgents(l25.Base):
    def setUp(self):
        super().setUp()
        for d in (".codex", ".gemini", ".cursor"):
            os.makedirs(os.path.join(self.home, d))
        with open(os.path.join(self.folder, "AGENTS.md"), "w") as f:
            f.write("# codex notes\n<!-- ghost-intel:project-intent:start -->\nold block\n<!-- ghost-intel:project-intent:end -->\n")

    def write(self, allow):
        self.harbor()
        env = {} if allow is None else {intent.AGENTS_FLAG: allow}
        with mock.patch.dict(os.environ, env):
            if allow is None:
                os.environ.pop(intent.AGENTS_FLAG, None)
            return self.run_writer(l25.answer(l25.GOOD, [l25.TWO]))

    def others(self):
        return {d: tree(os.path.join(self.home, d)) for d in (".codex", ".gemini", ".cursor")}, rd(self.folder, "AGENTS.md")

    def test_claude_only_touches_nothing_else(self):
        before = self.others()
        self.write("claude")
        self.assertEqual(self.others(), before)
        self.assertIn("Make the day readable", self.project_text())
        self.assertIn("A single focus per screen", self.general_text())
        self.assertEqual(sorted(os.listdir(self.folder)), ["AGENTS.md", "CLAUDE.md"])

    def test_spaces_and_case_do_not_matter_and_unknown_names_are_ignored(self):
        self.write(" Codex , nope ")
        self.assertFalse(os.path.exists(os.path.join(self.folder, "CLAUDE.md")))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "CLAUDE.md")))
        self.assertIn("Make the day readable", rd(self.folder, "AGENTS.md"))
        self.assertIn("A single focus per screen", rd(self.home, ".codex", "AGENTS.md"))
        self.assertEqual(tree(os.path.join(self.home, ".gemini")), {})

    def test_no_known_name_writes_nothing_and_says_so(self):
        for allow in ("bogus, nope", ""):
            before = (self.others(), tree(os.path.join(self.home, ".claude")))
            res = self.write(allow)
            self.assertEqual((self.others(), tree(os.path.join(self.home, ".claude"))), before)
            self.assertFalse(os.path.exists(os.path.join(self.folder, "CLAUDE.md")))
            self.assertEqual((res["project"], res["general"]), ([], []))
            self.assertIn(intent.AGENTS_FLAG, res.get("agents", ""))

    def test_unset_is_as_today(self):
        self.write(None)
        for rel in ("CLAUDE.md", "AGENTS.md", "GEMINI.md", os.path.join(".cursor", "rules", "ghost-intel.mdc")):
            self.assertIn("Make the day readable", rd(self.folder, rel), rel)


if __name__ == "__main__":
    unittest.main()
