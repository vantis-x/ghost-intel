"""Lane 22e: a standing rule is a line from his own note that applies to every build, and it always reaches the page.

Test D (2026-12-14): he typed "start every build bold, creative and innovative" (S41); 23 taught lines already held on the Harbor page,
the page prints 15, and the new rule ranked 16th (no picks yet), so no build read it. A standing rule is: noted, general (the sheet's
kind), its whole `where` names no kind of page and no place (memory.names_no_place), and not gone against (broke more than held, or
shaky). It prints first on every project's page and a cap takes every other line before it. A line he narrowed to one kind of page or
one place ("buttons", "page backgrounds") is not standing: it is a rule about that, and it ranks as before.
"""
import gzip, hashlib, json, os, unittest

from tests import support
from ghost import memory, page
from ghost.state import State

END_FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "lane22a_end_states.json.gz")
PAGES = ("harbor-dashboard", "relay-landing", "fieldnote-app")
BOLD = "Start every build bold, creative and innovative"
# sha256 of the 9 end-state pages as 7cca9f0 printed them (a page with no standing rule must not change by one byte)
BASE = {
    "1:fieldnote-app": "08093c79156d10a14f8932b2d93e2d7034194612948911c88289e24e62f72376",
    "1:harbor-dashboard": "da65de5674c0f91d3553a13f4ce76c352cd9cf8ade82f44b9dea65fddfeb979e",
    "1:relay-landing": "0036ff156024779ded41d7861db8823d8d5360507eb315bb2179f8730a6f35fc",
    "2:fieldnote-app": "9cc399f0068e7295b6ed357526674e9467211017f09e050d2e1665d502514920",
    "2:harbor-dashboard": "9cc399f0068e7295b6ed357526674e9467211017f09e050d2e1665d502514920",
    "2:relay-landing": "8ae1f8dc8fc16c12ddd7735d9f847ca0e12c365ead6fb8dc234cbe31a279772e",
    "3:fieldnote-app": "3e8e2c80b1fee3763b9208865441511bf0ad324079035b688ed4240eed588427",
    "3:harbor-dashboard": "f8055211c5acfb2fff0ae0014013c361be493d681f811cef826c67ed7c5c6929",
    "3:relay-landing": "9c866741da18d78e8fbd24d47e5b05168103310d57a63d9387856c2cdde28676"
}


def line(i, text=None, where="", noted=True, general=True, held=0.0, broke=0.0, touched=0, why="", **kw):
    l = memory.new_line("S%d" % i, text or "Rule number %d holds zq%d." % (i, i), "t%d" % i, "s", touched, where=where, area="look",
                        general=general, noted=noted)
    l.update(held=held, broke=broke, **kw)
    if why:
        l["why"] = why
    return l


class Base(support.HermeticCase):
    def sheet_of(self, lines, pick_no=100, name="made"):
        st = State(os.path.join(self.tmp, name))
        sh = memory.sheet(st)
        sh.lines, sh.next_id, sh.pick_no = lines, len(lines) + 1, pick_no
        sh.save()
        return st

    def end_state(self, folder):
        with gzip.open(END_FIXTURE, "rt", encoding="utf-8") as f:
            fx = json.load(f)[folder]
        st = State(os.path.join(self.tmp, "end%s" % folder))
        st.write_json("sheet.json", fx["sheet"])
        for name, d in fx["leans"].items():
            st.write_json("lean/%s.json" % name, d)
        st.write_json("seeds/_migrated-lane10.json", {})
        st.write_json(memory.CARRY_MARKER, {})
        return st

    def old_firm(self, n, start=1, where=None):
        """n older, much-picked, noted lines about dashboards (they hold on the dashboard page and rank high)."""
        return [line(start + i, "Dashboard rule %d holds zq%d." % (start + i, start + i), where=where if where is not None else "dashboard panel %d" % (start + i), held=6.0, touched=90)
                for i in range(n)]


class TestTheRepro(Base):
    def add_bold(self, st, **kw):
        sh = memory.sheet(st)
        args = dict(where="", area="look", general=True, noted=True,
                    evidence=["his words 2026-12-14: I would rather say make it simpler than keep saying be more creative"])
        args.update(kw)
        r = sh.add(BOLD + ', drawn from his references; he pulls back with "make it simpler".', "other", "prefer", **args)
        sh.save()
        return r

    def test_the_new_rule_reaches_every_kind_of_page_on_every_end_state(self):
        for folder in "123":
            st = self.end_state(folder)
            self.add_bold(st)
            for p in PAGES:
                self.assertIn(BOLD, page.render(st, p), (folder, p))

    def test_it_is_the_first_line_of_the_page_body(self):
        st = self.end_state("1")
        self.add_bold(st)
        out = page.render(st, "harbor-dashboard")
        first = [l for l in out.splitlines() if l.startswith("- ")][0]
        self.assertIn(BOLD, first)

    def test_a_noted_line_added_through_memory_is_standing_and_a_quiet_pick_is_not(self):
        st = self.end_state("1")
        self.add_bold(st)
        self.assertTrue(any(memory.is_standing(l) for l in memory.sheet(st).lines if BOLD in l["text"]))
        st2 = self.end_state("1")
        self.add_bold(st2, noted=False, evidence=[])
        self.assertFalse(any(memory.is_standing(l) for l in memory.sheet(st2).lines if BOLD in l["text"]))

    def test_the_page_stays_inside_its_caps_with_it(self):
        st = self.end_state("1")
        self.add_bold(st)
        for p in PAGES:
            out = page.render(st, p)
            self.assertLessEqual(len(out.splitlines()), page.MAX_LINES)
            self.assertLessEqual(len(out), page.MAX_CHARS)


class TestWhatIsStanding(Base):
    def test_a_standing_rule_with_no_picks_beats_twenty_older_firm_lines_with_many_picks(self):
        st = self.sheet_of(self.old_firm(20) + [line(30, "Start bold zqnew.", touched=100)])
        out = page.render(st, "harbor-dashboard")
        self.assertIn("Start bold zqnew", out)
        self.assertEqual(out.count("Dashboard rule "), page.PAGE_SHEET_MAX - 1)         # it took one of the places
        self.assertLess(out.index("zqnew"), out.index("Dashboard rule "))

    def test_without_it_the_same_sheet_prints_the_same_other_lines(self):
        base = page.render(self.sheet_of(self.old_firm(20), name="a"), "harbor-dashboard")
        withit = page.render(self.sheet_of(self.old_firm(20) + [line(30, "Start bold zqnew.")], name="b"), "harbor-dashboard")
        kept = [l for l in withit.splitlines() if "Dashboard rule " in l]
        self.assertEqual(kept, [l for l in base.splitlines() if "Dashboard rule " in l][:len(kept)])      # a prefix: same order

    def test_a_noted_line_scoped_to_dashboards_is_not_standing_on_a_landing_page(self):
        scoped = line(30, "Start dashboards bold zqscoped.", where="dashboards")
        self.assertFalse(memory.is_standing(scoped))
        landing = [line(i, "Hero rule %d holds zqh%d." % (i, i), where="hero headlines %d" % i, held=6.0, touched=90) for i in range(1, 17)]
        st = self.sheet_of(landing + [scoped])
        self.assertNotIn("zqscoped", page.render(st, "relay-landing"))
        self.assertIn("zqscoped", page.render(st, "harbor-dashboard"))

    def test_a_line_narrowed_to_one_place_is_not_standing(self):
        for where in ("buttons", "page backgrounds", "hero headlines", "the people section"):
            self.assertFalse(memory.is_standing(line(1, where=where)), where)

    def test_a_narrowed_line_ranks_as_before_so_twenty_older_firm_lines_still_beat_it(self):
        st = self.sheet_of(self.old_firm(20, where="") + [line(30, "Buttons lift zqbuttons.", where="buttons", touched=0)])
        # the 20 older lines here are themselves standing (no place): all print, and the narrowed line ranks as it did, behind them
        self.assertNotIn("zqbuttons", page.render(st, "harbor-dashboard"))

    def test_where_that_says_every_page_is_still_standing(self):
        for where in ("", "every build", "everywhere", "any page", "all pages", "in every build"):
            self.assertTrue(memory.names_no_place(where), where)
            self.assertTrue(memory.is_standing(line(1, where=where)), where)

    def test_a_noted_every_page_line_without_the_general_flag_is_not_standing(self):
        # decision: general=False is the mark that the rule is about this project's content, so it stays on that project's lean
        l = line(1, general=False)
        self.assertFalse(memory.is_standing(l))
        st = self.sheet_of(self.old_firm(20) + [dict(l, text="Project only zqnogeneral.")])
        self.assertNotIn("zqnogeneral", page.render(st, "harbor-dashboard"))

    def test_an_inferred_every_page_line_is_not_standing(self):
        l = line(1, noted=False, held=2.0)
        self.assertFalse(memory.is_standing(l))
        st = self.sheet_of(self.old_firm(20) + [dict(l, text="Inferred only zqinferred.")])
        self.assertNotIn("zqinferred", page.render(st, "harbor-dashboard"))

    def test_a_standing_rule_he_broke_is_not_standing(self):
        l = line(1, held=1.0, broke=3.0, text="Broken rule zqbroke.")
        self.assertFalse(memory.is_standing(l))
        st = self.sheet_of(self.old_firm(20) + [l])
        self.assertNotIn("zqbroke", page.render(st, "harbor-dashboard"))

    def test_one_break_with_more_holds_stays_standing(self):
        self.assertTrue(memory.is_standing(line(1, held=3.0, broke=1.0)))

    def test_a_shaky_line_is_not_standing(self):
        self.assertFalse(memory.is_standing(line(1, held=0.0, broke=5.0)))

    def test_a_standing_rule_on_a_project_lean_is_not_standing(self):
        self.assertFalse(memory.is_standing(line(1, general=False)))

    def test_three_standing_rules_all_print_before_everything_else(self):
        st = self.sheet_of(self.old_firm(20) + [line(30 + i, "Standing rule zqs%d." % i, touched=i) for i in range(3)])
        body = [l for l in page.render(st, "harbor-dashboard").splitlines() if l.startswith("- ")]
        top = " ".join(body[:3])
        for i in range(3):
            self.assertIn("zqs%d" % i, top)

    def test_they_print_on_every_kind_of_page(self):
        st = self.sheet_of(self.old_firm(20) + [line(30, "Standing rule zqs.", touched=0)])
        for p in PAGES:
            self.assertIn("zqs", page.render(st, p), p)

    def test_more_standing_rules_than_places_all_print(self):
        n = page.PAGE_SHEET_MAX + 3
        out = page.render(self.sheet_of([line(i, "Standing rule zqs%d." % i) for i in range(n)]), "harbor-dashboard")
        for i in range(n):
            self.assertIn("zqs%d" % i, out)


class TestCapsStillHold(Base):
    long = "Long standing rule zq%d: " + ("keep it exact and plain " * 14)
    why = "because " + "the why runs on " * 12

    def test_caps_take_every_other_line_before_a_standing_one(self):
        std = [line(40 + i, self.long % i, why=self.why) for i in range(6)]
        out = page.render(self.sheet_of(self.old_firm(12) + std), "harbor-dashboard")
        self.assertLessEqual(len(out), page.MAX_CHARS)
        self.assertLessEqual(len(out.splitlines()), page.MAX_LINES)
        for i in range(6):
            self.assertIn("Long standing rule zq%d" % i, out)
        self.assertLess(out.count("Dashboard rule "), 12)                 # the cap really bit: older lines left

    def test_a_lean_line_leaves_before_a_standing_rule_when_the_page_is_full(self):
        st = self.sheet_of([line(40 + i, self.long % i, why=self.why) for i in range(7)])
        lean = memory.lean(st, "harbor-dashboard")
        for i in range(6):
            lean.add("Project line number %d holds zqlean%d." % (i, i), "p%d" % i, "s", where="", general=False, noted=True)
        lean.save()
        out = page.render(st, "harbor-dashboard")
        self.assertLessEqual(len(out), page.MAX_CHARS)
        for i in range(7):
            self.assertIn("Long standing rule zq%d" % i, out)

    def test_over_the_caps_with_only_standing_rules_the_page_still_holds(self):
        out = page.render(self.sheet_of([line(40 + i, self.long % i, why=self.why) for i in range(30)]), "harbor-dashboard")
        self.assertLessEqual(len(out), page.MAX_CHARS)
        self.assertLessEqual(len(out.splitlines()), page.MAX_LINES)


class TestPagesWithoutStandingRulesDoNotChange(Base):
    def test_the_nine_end_state_pages_are_byte_identical_to_7cca9f0(self):
        for folder in "123":
            st = self.end_state(folder)
            for p in PAGES:
                got = hashlib.sha256(page.render(st, p).encode()).hexdigest()
                self.assertEqual(got, BASE["%s:%s" % (folder, p)], (folder, p))

    def test_none_of_the_end_state_lines_is_standing(self):
        for folder in "123":
            sh = memory.sheet(self.end_state(folder))
            self.assertEqual([l["id"] for l in sh.lines if memory.is_standing(l)], [], folder)


if __name__ == "__main__":
    unittest.main()
