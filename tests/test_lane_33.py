"""Lane 33, part 2: one spot check in a blind test build. No model call.

The rule, in one sentence: with GHOST_BLIND on, the plan of a NEW page turns exactly one of the choices it settled from memory (never
one the person gave) back into an asked fork marked spot_check, with the settling line as its usual, taking turns so every settled
kind of a project gets checked over its builds and the same build always gets the same one; the pick on that card is marked
spot_check with whether he picked the settled option, in the fork row and the record row. Off, nothing changes.

Cases the brief does not name (written before the build): a whole kind settled by a shared rule of his; a section's layout settled
by one; a kind that is usually grouped with another (it stays one fork of its own); its place among the forks; many sections over
the ceiling; a change (never checked); a plan where only his request settled things; nothing settled; three builds in a row (each
kind once, then round again); another project's checks (they do not count here); the same build planned again after others; an
unreadable build record; the card: picked the settled option, picked another, none of these, an answer that came late; the flag
--spot-check without --usual, and with the flag off.
"""
import contextlib, io, json, os
from unittest import mock

from ghost import builds, fork, memory
from ghost.state import State
from tests import support
from tests.support import click_at
from tests.test_cards import CardBase

LANDING = "relay-landing"          # a landing project: 'hero sections on landing pages' holds here


def rule(state, lid, text, where, area, topic):
    """A firm rule of his on the shared layer that answers a whole fork (noted, his words, held once): it settles that fork."""
    sh = memory.sheet(state)
    line = memory.new_line(lid, text, topic, "x", sh.pick_no, where=where, area=area, general=True, noted=True)
    line.update(held=1.0, n_held=1)
    sh.lines.append(memory.set_intent(line, why="his reason for " + lid, words="his words"))
    sh.save()


def three_rules(state):
    rule(state, "S81", "Colors stay to neutrals plus one accent.", "colors across the site", "look", "color")
    rule(state, "S82", "Typography is one quiet grotesk.", "typography", "look", "type")
    rule(state, "S83", "Hero sections are one big claim and one product shot.", "hero sections on landing pages", "layout", "hero")


class Plan(support.Base):
    def setUp(self):
        super().setUp()
        three_rules(self.state)

    def plan(self, build="b1", project=LANDING, spot=True, **kw):
        kw.setdefault("sections", ["hero", "pricing"])
        return builds.plan(self.state, project, build, spot_check=spot, **kw)

    def spot(self, out):
        got = [f for f in out["forks"] if f.get("spot_check")]
        self.assertLessEqual(len(got), 1)
        return got[0] if got else None

    def tag(self, f):
        return "layout:%s" % f["section"] if f.get("section") else f["kinds"][0]

    def test_one_settled_choice_comes_back_as_a_card_with_its_line_as_the_usual(self):
        off, on = self.plan("b0", spot=False), self.plan()
        self.assertEqual({d["kind"] for d in off["decided"]}, {"brand-color", "type", "layout:hero"})
        f = self.spot(on)
        settled = {d["kind"]: d for d in off["decided"]}[self.tag(f)]
        self.assertEqual((f["usual"], f["usual_id"], f["usual_why"]), (settled["line"], settled["id"], settled["why"]))
        self.assertNotIn(self.tag(f), [d["kind"] for d in on["decided"]])
        self.assertEqual(len(on["decided"]), len(off["decided"]) - 1)
        self.assertIn("--usual", f["how"])
        self.assertIn("--spot-check", f["how"])
        self.assertEqual(builds.load(self.state, "b1")["plan"]["spot_check"], self.tag(f))

    def test_off_a_change_or_nothing_settled_is_as_before(self):
        self.assertIsNone(self.spot(self.plan("b0", spot=False)))
        self.assertNotIn("spot_check", builds.load(self.state, "b0")["plan"])
        self.assertIsNone(self.spot(self.plan("c1", new=False, kinds=["brand-color", "type"])))
        bare = State(os.path.join(self.tmp, "bare", "ghost_state"))           # nothing settled: nothing to check
        out = builds.plan(bare, LANDING, "b9", sections=["hero"], spot_check=True)
        self.assertEqual((out["decided"], self.spot(out)), ([], None))
        self.assertEqual(out, builds.plan(bare, LANDING, "b9", sections=["hero"]))

    def test_never_a_choice_he_gave(self):
        out = self.plan(given=["brand-color", "type", "layout:hero"])
        self.assertIsNone(self.spot(out))
        self.assertEqual({d["by"] for d in out["decided"]}, {"your request"})
        out = self.plan("b2", given=["brand-color", "type"])
        self.assertEqual(self.tag(self.spot(out)), "layout:hero")             # the one he did not give

    def test_each_settled_kind_takes_its_turn_and_then_it_starts_again(self):
        got = [self.tag(self.spot(self.plan("b%d" % i))) for i in range(4)]
        self.assertEqual(set(got[:3]), {"brand-color", "type", "layout:hero"})
        self.assertIn(got[3], got[:3])

    def test_the_same_build_planned_again_keeps_its_check(self):
        first = self.tag(self.spot(self.plan("b1")))
        for i in range(3):
            self.plan("other-%d" % i)                                          # other builds take their turns in between
        self.assertEqual(self.tag(self.spot(self.plan("b1"))), first)

    def test_another_projects_checks_do_not_take_this_projects_turn(self):
        alone = State(os.path.join(self.tmp, "alone", "ghost_state"))
        three_rules(alone)
        want = builds.plan(alone, LANDING, "b1", sections=["hero", "pricing"], spot_check=True)    # this project, no other builds
        for i in range(3):                                                     # Harbor checks color, type, color: not Relay's turns
            builds.plan(self.state, "harbor-dashboard", "h%d" % i, sections=["clients"], spot_check=True)
        self.assertEqual(self.tag(self.spot(self.plan("b1"))), self.tag(self.spot(want)))

    def test_a_kind_usually_grouped_with_an_open_one_stays_a_card_of_its_own(self):
        sh = memory.sheet(self.state)
        sh.lines = [l for l in sh.lines if l["id"] != "S81"]                    # brand color is asked; type is settled
        sh.save()
        for i in range(2):
            out = self.plan("g%d" % i)
            if self.spot(out)["kinds"] == ["type"]:
                break
        kinds = [x["kinds"] for x in out["forks"]]
        self.assertIn(["type"], kinds)
        self.assertIn(["brand-color"], kinds)                                   # never 'the overall look (brand color and type)'
        order = [self.tag(x) for x in out["forks"]]
        self.assertEqual(order.index("type"), order.index("brand-color") + 1)   # in its own place: after color, before wording

    def test_a_kind_that_is_usually_grouped_is_its_own_card_in_its_own_place(self):
        seen = set()
        for i in range(3):
            out = self.plan("b%d" % i)
            f = self.spot(out)
            seen.add(self.tag(f))
            self.assertEqual(len(f["kinds"]), 1)
            order = [self.tag(x) for x in out["forks"]]
            if f["kinds"] == ["type"]:                                          # alone: never 'the overall look (brand color and type)'
                self.assertNotIn("brand", f["question"])
            if f.get("section") == "hero":
                self.assertLess(order.index("layout:hero"), order.index("layout:pricing"))   # the hero comes before pricing, as named
            if f["kinds"] == ["brand-color"]:
                self.assertLess(order.index("brand-color"), order.index("headlines"))        # the look before the wording, as always
        self.assertEqual(seen, {"brand-color", "type", "layout:hero"})

    def test_the_ceiling_holds_and_the_check_is_never_paired_with_another_section(self):
        secs = ["hero"] + ["s%d chart" % i for i in range(12)]
        for i in range(3):
            out = self.plan("big%d" % i, sections=secs, kinds=list(builds.KINDS))
            self.assertLessEqual(len(out["forks"]), builds.CEILING)
            f = self.spot(out)
            self.assertIsNotNone(f)
            if f.get("section"):
                self.assertEqual(f["section"], "hero")
            covered = " ".join(x.get("section", "") for x in out["forks"])
            self.assertTrue(all(s in covered for s in secs[1:]))                # grouped, never dropped

    def test_an_unreadable_build_record_never_breaks_the_plan(self):
        os.makedirs(self.state.path("builds"), exist_ok=True)
        with open(self.state.path("builds", "broken.json"), "w") as f:
            f.write("{not json")
        with open(self.state.path("builds", "list.json"), "w") as f:
            f.write("[1, 2]")
        self.assertIsNotNone(self.spot(self.plan()))

    def test_the_command_line_plan_carries_it_only_when_blind(self):
        def run(env):
            buf = io.StringIO()
            with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(buf):
                fork.main(["plan", "--state", self.state.root, "--project", LANDING, "--build", "cli", "--sections", "hero", "pricing"])
            return json.loads(buf.getvalue().splitlines()[-1])
        off = run({"GHOST_BLIND": "0"})
        self.assertFalse(any(f.get("spot_check") for f in off["forks"]))
        on = run({"GHOST_BLIND": "1"})
        self.assertEqual(sum(1 for f in on["forks"] if f.get("spot_check")), 1)
        self.assertEqual(len(on["decided"]), len(off["decided"]) - 1)


class Card(CardBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(fork, "EARLY_WINDOW", False)
        p.start()
        self.addCleanup(p.stop)

    def blind(self, value="1"):
        p = mock.patch.dict(os.environ, {"GHOST_BLIND": value})
        p.start()
        self.addCleanup(p.stop)

    def ask(self, *extra, answer=None):
        answer = answer or (lambda m: click_at(len(m["options"]) - 1, cards=len(m["options"])))
        code, out, win = self.run_cli("--card", "taste", "--project", "shop", "--question", "What brand and color should be?",
                                      "--options", *self.pages, *extra, answer=answer)
        row = ([r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"] or [None])[-1]
        rec = (self.state.read_jsonl("record.jsonl") or [None])[-1]
        return code, out, row, rec

    def test_the_pick_says_whether_he_kept_the_settled_option(self):
        self.blind()
        for usual in ("0", "1", "2"):
            code, out, row, rec = self.ask("--usual", usual, "--spot-check")
            self.assertEqual(code, 0, out)
            kept = out["chosen"] == int(usual)
            self.assertEqual((row["spot_check"], row["settled_picked"]), (True, kept))
            self.assertEqual((rec["spot_check"], rec["settled_picked"]), (True, kept))
            self.assertEqual(rec["blind"], True)

    def test_none_of_these_is_not_the_settled_option(self):
        self.blind()
        _, out, row, rec = self.ask("--usual", "0", "--spot-check", answer=lambda m: {"chosen": None, "none": True, "ms_to_pick": 900})
        self.assertEqual((row["spot_check"], row["settled_picked"]), (True, False))

    def test_without_usual_it_is_refused_before_anything_is_shown(self):
        self.blind()
        code, out, _ = self.run_cli("--card", "taste", "--project", "shop", "--question", "Q?", "--options", *self.pages, "--spot-check",
                                    answer=lambda m: self.fail("the window must not open"))
        self.assertEqual((code, out["action"]), (1, "error"))
        self.assertIn("--usual", out["error"])
        self.assertEqual(self.state.read_jsonl("forks.jsonl"), [])

    def test_off_the_flag_changes_nothing_and_a_late_answer_is_never_scored(self):
        for value in (None, "0"):
            if value is not None:
                self.blind(value)
            code, out, row, rec = self.ask("--usual", "1", "--spot-check")
            self.assertEqual(code, 0, out)
            self.assertNotIn("spot_check", row)
            self.assertNotIn("spot_check", rec)
            self.assertNotIn("settled_picked", row)
        self.blind()
        _, out, _, _ = self.ask("--usual", "1", "--spot-check", answer=lambda m: {"chosen": None, "none": True, "timed_out": True})
        self.assertEqual(out["action"], "away")
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=lambda p, t: click_at(0, cards=3)), "picked")
        late = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertNotIn("spot_check", late)


from tests import test_lane_30 as lane30


class AfterTheCheck(lane30.Base):
    """Report item 5 (the coordinator, 2026-12-16): a spot-check pick is a pick made since the project file (lane 30), so the next
    plan used to ask the file's look again even when he had picked the file's own look. Only a pick that went against it may."""

    def answer(self, keep):
        folder = self.project("harbor-dashboard")
        out = builds.plan(self.state, "harbor-dashboard", "s1", sections=["staff list"], spot_check=True)
        f = next(x for x in out["forks"] if x.get("spot_check"))
        self.assertEqual((f["kinds"], f["usual_id"]), (["brand-color"], "look"))
        pages = []
        for name in ("settled", "other"):
            pages.append(os.path.join(folder, name + ".html"))
            with open(pages[-1], "w") as fh:
                fh.write(lane30.DARK.replace("Every chair", "Every chair zq%s" % name))

        def window(moment_path, timeout):
            with open(moment_path) as fh:
                shown = [o["html"] for o in json.load(fh)["options"]]
            return {"chosen": next(i for i, h in enumerate(shown) if ("zqsettled" in h) == keep), "ms_to_pick": 900}
        with mock.patch.dict(os.environ, {"GHOST_BLIND": "1"}), mock.patch.object(fork, "new_fork_id", return_value=lane30.LATER + "s01"):
            fork.ask("harbor-dashboard", f["question"], pages, self.state, runner=window, build="s1", show={"usual": 0, "spot_check": True})
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertEqual((row["spot_check"], row["settled_picked"]), (True, keep))
        return {d["kind"]: d["by"] for d in builds.plan(self.state, "harbor-dashboard", "s2", sections=["staff list"])["decided"]}

    def test_he_kept_the_settled_look_so_the_file_still_settles_it(self):
        self.assertEqual(self.answer(keep=True).get("brand-color"), "project file")

    def test_he_picked_another_look_so_the_next_plan_asks_it(self):
        self.assertNotIn("brand-color", self.answer(keep=False))
