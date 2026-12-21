"""Lane 33, part 1: a line of this project's memory settles a choice only when it answers it. No model call.

The rule, in one sentence: a firm line of THIS project settles a fork only by the same strict test a shared line passes (his: settles;
holds on this kind of work: here; its whole `where` is the fork's subject: answers); a line about one part of the fork is the fork's
usual (the guess, one option), never the decision. On the real states a loose word match settled Fieldnote's headlines with a labels
rule, Harbor's charts with a Gantt rule and Relay's headlines with a line-break rule.

Cases the brief does not name (written before the build): status badge colors, prices in a mono face, error message wording, buttons
in one section (each about one part: asked, with that line as the usual); colors across the site, typography, the pricing section
(each the whole fork: settled); a whole-fork line that is not his (no words of his, never confirmed), a 'You lean toward' line and an
unsure one (asked, as the usual); a line in the wrong area; a project line and a shared line both whole (the project's wins); a
project line about one part beside a shared whole rule (the shared one settles); the project's one-part line is the guess before a
shared one; the same plans with the project files flag off and on; the finish line's count.
"""
import os

from ghost import builds, intent, memory
from tests import support

P = "acme-landing"


def put(state, lid, text, where, area, topic="other", project=P, words="his words", n_held=1, **extra):
    """One line of this project's memory (or, with project=None, of the shared layer), firm unless extra says otherwise."""
    mem = memory.lean(state, project) if project else memory.sheet(state)
    line = memory.new_line(lid, text, topic, "x", mem.pick_no, where=where, area=area, noted=bool(words), general=not project)
    line.update({"held": 1.0, "n_held": n_held}, **extra)
    if words:
        line = memory.set_intent(line, why="his reason for " + lid, words=words)
    mem.lines.append(line)
    mem.save()


class Rule(support.Base):
    def setUp(self):
        super().setUp()
        os.environ.pop(intent.FLAG, None)

    def plan(self, build="b1", **kw):
        kw.setdefault("sections", ["hero", "pricing"])
        return builds.plan(self.state, P, build, **kw)

    def decided(self, out):
        return {d["kind"]: d["id"] for d in out["decided"]}

    def guess(self, out, kind, section=None):
        f = next(f for f in out["forks"] if kind in f["kinds"] and f.get("section") == section)
        return f.get("usual_id")

    def test_a_line_about_one_part_is_the_guess_never_the_decision(self):
        put(self.state, "P1", "Status badge colors are green, amber and red.", "status badges", "look")
        put(self.state, "P2", "Prices are set in a tabular mono face.", "prices in tables", "look", "type_size")
        put(self.state, "P3", "Error messages say what to do next in plain words.", "error messages", "words")
        put(self.state, "P4", "Buttons in the pricing section stack in one column.", "buttons in the pricing section", "layout")
        out = self.plan()
        self.assertEqual(out["decided"], [])
        self.assertIn(self.guess(out, "brand-color"), ("P1", "P2"))
        self.assertEqual(self.guess(out, "headlines"), "P3")
        self.assertEqual(self.guess(out, "layout", "pricing"), "P4")

    def test_a_line_that_answers_the_whole_choice_settles_it_with_its_id(self):
        put(self.state, "P1", "Colors stay neutral with one warm accent.", "colors across the site", "look", "color")
        put(self.state, "P2", "Typography is one quiet grotesk.", "typography", "look", "type")
        put(self.state, "P3", "Pricing shows three plans side by side.", "the pricing section", "layout")
        out = self.plan()
        self.assertEqual(self.decided(out), {"brand-color": "P1", "type": "P2", "layout:pricing": "P3"})
        self.assertEqual({d["by"] for d in out["decided"]}, {"intent page"})

    def test_a_whole_line_that_is_not_his_or_not_sure_is_only_the_guess(self):
        for i, extra in enumerate(({"words": None, "n_held": 0, "held": 2.0}, {"unsure": True},
                                   {"text": "You lean toward warm colors with one accent."})):
            st = self.fresh_state("s%d" % i)
            text = extra.pop("text", "Colors stay warm with one accent.")
            put(st, "P1", text, "colors across the site", "look", "color", **extra)
            out = builds.plan(st, P, "b", sections=["hero"])
            self.assertNotIn("brand-color", self.decided(out), extra)
            if memory.is_firm(memory.lean(st, P).lines[0]):
                self.assertEqual(self.guess(out, "brand-color"), "P1", extra)

    def test_a_line_in_another_area_never_settles(self):
        put(self.state, "P1", "Colors are named in plain words in the legend.", "colors across the site", "words", "color")
        self.assertNotIn("brand-color", self.decided(self.plan()))

    def test_the_projects_whole_line_wins_over_a_shared_one_and_a_shared_whole_rule_still_settles(self):
        put(self.state, "S1", "Colors stay cool and calm everywhere.", "colors across the site", "look", "color", project=None)
        put(self.state, "P1", "Colors stay neutral with one warm accent.", "colors across the site", "look", "color")
        self.assertEqual(self.decided(self.plan())["brand-color"], "P1")
        st = self.fresh_state("shared")
        put(st, "S1", "Colors stay cool and calm everywhere.", "colors across the site", "look", "color", project=None)
        put(st, "P1", "Status badge colors are green, amber and red.", "status badges", "look")
        self.assertEqual(self.decided(builds.plan(st, P, "b", sections=["hero"]))["brand-color"], "S1")

    def test_the_projects_one_part_line_is_the_guess_before_a_shared_one(self):
        put(self.state, "S1", "Primary buttons carry the accent color.", "primary buttons", "look", project=None)
        put(self.state, "P1", "Status badge colors are green, amber and red.", "status badges", "look")
        self.assertEqual(self.guess(self.plan(), "brand-color"), "P1")

    def test_the_flag_does_not_change_the_rule(self):
        put(self.state, "P1", "Status badge colors are green, amber and red.", "status badges", "look")
        put(self.state, "P2", "Typography is one quiet grotesk.", "typography", "look", "type")
        off = self.decided(self.plan("off"))
        os.environ[intent.FLAG] = "1"
        self.assertEqual((off, self.decided(self.plan("on"))), ({"type": "P2"}, {"type": "P2"}))

    def test_the_finish_line_counts_only_what_was_settled(self):
        put(self.state, "P1", "Status badge colors are green, amber and red.", "status badges", "look")
        put(self.state, "P2", "Error messages say what to do next in plain words.", "error messages", "words")
        self.plan("fin")
        self.assertIn("0 decided from your intent page", builds.finish(self.state, P, "fin", [])["line"])
