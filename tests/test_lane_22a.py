"""Lane 22a: memory the builder actually uses. In test D (2026-12-14, three builds at once) he repeated what memory already held.

Problem 1: the intent page for the dashboard and the app screen left out S29 "Buttons and action links ... slight hover animation"
(learned on a landing page), and he asked for hover in all three builds; the landing page left out S22 (page backgrounds).

The fixture is test D's real starting memory (the 21 sheet lines the learner built from his 5 past builds, and the leans' "how it
ended" lines), with T3's (Fieldnote, an app screen) learning events: the real model replies from T3's cache, oldest first. No model call.
"""
import gzip, json, os, unittest

from tests import support
from ghost import memory, page
from ghost.state import State

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "lane22a_replay_test_d.json.gz")
KINDS = {"harbor-dashboard": {"app"}, "relay-landing": {"landing"}, "fieldnote-app": {"app"}}     # test D's three projects
HOVER = "answer the pointer with a slight hover animation"                                       # S29
BACKGROUNDS = "Page backgrounds are creative and innovative"                                     # S22
SHARP = ("Page backgrounds are a solid ground with quiet, precise marks such as a grid or crosshairs, never flat-plain, wavy contour "
         "lines or anything that competes with the content.")                                   # T1 sharpened S22 to this


def fixture():
    with gzip.open(FIXTURE, "rt", encoding="utf-8") as f:
        return json.load(f)


def start_state(root, fx=None):
    """Test D's starting memory in a fresh state folder (the one-time moves already done, as in the real state)."""
    fx = fx or fixture()
    st = State(root)
    st.write_json("sheet.json", fx["sheet"])
    for name, d in fx["leans"].items():
        st.write_json("lean/%s.json" % name, d)
    st.write_json("seeds/_migrated-lane10.json", {})
    st.write_json(memory.CARRY_MARKER, {})
    return st


class Base(support.HermeticCase):
    def setUp(self):
        super().setUp()
        self.fx = fixture()
        self.state = start_state(os.path.join(self.tmp, "ghost_state"), self.fx)

    def pages(self):
        return {p: page.render(self.state, p) for p in KINDS}


class TestEveryPageLines(Base):
    def test_the_projects_are_the_three_kinds_of_work_of_test_d(self):
        self.assertEqual({p: memory.project_kind(self.state, p) for p in KINDS}, KINDS)

    def test_the_hover_rule_reaches_the_dashboard_the_landing_page_and_the_app_screen(self):
        for p, out in self.pages().items():
            self.assertIn(HOVER, out, p)

    def test_the_background_rule_reaches_every_kind_of_work(self):
        for p, out in self.pages().items():
            self.assertIn(BACKGROUNDS, out, p)

    def test_the_sharp_version_of_a_vague_line_is_what_every_page_carries(self):
        sh = memory.sheet(self.state)
        res = sh.sharpen("S22", SHARP, why="the ground should feel designed and calm, never plain", words="be more creative",
                         evidence=["f20261214182244-7fd411"], noted=True)
        self.assertEqual(res, "sharpened:S22")
        sh.save()
        for p, out in self.pages().items():
            self.assertIn("solid ground with quiet, precise marks such as a grid or crosshairs", out, p)
            self.assertNotIn(BACKGROUNDS, out, p)

    def test_a_line_that_names_one_kind_of_page_stays_off_another_kinds_full_page(self):
        out = self.pages()["harbor-dashboard"]
        self.assertNotIn("Hero headlines are a confident, punchy slogan", out)       # S25, 'hero headlines on marketing pages'
        self.assertIn("Build dashboard and overview pages dark", out)                 # S1, 'backgrounds on dashboards'

    def test_what_every_page_has_is_read_from_the_where(self):
        every = ["buttons and clickable calls to action", "page backgrounds", "page backgrounds, including dashboards",
                 "page width, especially phone app screens", "exploring open visual choices such as he",
                 "charts and data graphics on any page", "buttons, links and interactive cards, ro", "dropdowns and select menus",
                 "finished builds loading and interactions", "overall visual design, especially full-s",
                 "whole-page interface and interaction des", "buttons, calls to action and pricing car", "headline status lines and chart panels", ""]
        one_kind = {"page and card backgrounds on dashboards": {"app"}, "hero headlines on marketing pages": {"landing"},
                    "hero sections on landing pages": {"landing"}, "dashboard greetings and headline status ": {"app"},
                    "app screens with a sidebar and feed": {"app"}, "outside data-dense dashboards": {"landing"}}
        for w in every:
            self.assertTrue(memory.every_page(w), w)
            self.assertEqual(memory.page_context({"where": w, "ctx": ["landing"]}), set(), w)
        for w, kinds in one_kind.items():
            self.assertFalse(memory.every_page(w), w)
            self.assertEqual(memory.page_context({"where": w}), kinds, w)
        self.assertEqual(memory.page_context({"where": "", "ctx": ["app"]}), set())     # the kind it was learned on never scopes it

    def test_a_where_that_names_no_kind_of_page_holds_on_every_kind(self):
        # the reviewer's unseen wheres (review of 6f8fb17): 24 of 34 missed when only listed parts of a page held everywhere
        every = ["motion and transitions", "animations", "spacing between sections", "padding", "page titles", "icons", "form fields",
                 "navigation", "wording", "shadows", "corners", "images", "layout", "focus states", "empty states", "error messages",
                 "dark mode", "contrast", "footers", "the whole interface", "type of chart on each panel", "even spacing between cards",
                 "page width, especially phone app screens", "any page except nothing"]
        named = {"buttons in the sidebar": {"app"}, "even spacing on dashboards": {"app"}, "stat cards on the overview page": {"app"},
                 "tables in the admin": {"app"}, "hero copy": {"landing"}, "signup forms on marketing pages": {"landing"},
                 "everywhere outside dashboards": {"landing"}, "any page except landing pages": {"app"}, "not on landing pages": {"app"},
                 "dashboards and landing pages": {"app", "landing"}}
        for w in every:
            self.assertEqual(memory.scope_of(w), set(), w)
        for w, kinds in named.items():
            self.assertEqual(memory.scope_of(w), kinds, w)

    def inject(self, wheres, base="S29"):
        """The reviewer's repro (review22/.../inject.py): lines like S29 (taught on a landing page) with other wheres."""
        sh = memory.sheet(self.state)
        src = sh.get(base)
        for i, (w, text) in enumerate(wheres):
            sh.lines.append(dict(src, id="S9%d" % i, where=memory.norm_where(w), text=text))      # short wheres: no `place` needed
        sh.save()

    def test_a_rule_taught_on_a_landing_page_that_names_no_page_reaches_the_dashboard_and_the_app(self):
        rules = [("motion and transitions", "Every state change moves with a short eased transition zq."),
                 ("spacing between sections", "Sections get generous, even breathing room between them zq."),
                 ("focus states", "Every focusable control shows a clear focus ring zq.")]
        self.inject(rules)
        for p, out in self.pages().items():
            flat = " ".join(out.split())
            for _, text in rules:
                self.assertIn(text.rstrip("."), flat, p)                 # the page drops a rule's last period

    def test_a_kind_of_page_named_past_the_cut_still_scopes_the_line(self):
        where = "spacing and padding between the stacked sections on data dashboards"
        sh = memory.sheet(self.state)
        line = memory.new_line("S90", "Stacked sections breathe with even padding zq.", "spacing", "even", sh.pick_no, where=where,
                               area="layout", general=True, noted=True)
        sh.lines.append(line)
        self.assertEqual(len(line["where"]), memory.WHERE_MAX_CHARS)          # the stored where is cut before 'dashboards'
        self.assertEqual(line["place"], where)
        self.assertEqual(memory.page_context(line), {"app"})
        sh.save()
        pages = self.pages()
        self.assertIn("breathe with even padding", pages["harbor-dashboard"])
        self.assertNotIn("breathe with even padding", pages["relay-landing"])
        short = memory.new_line("S99", "x", "t", "s", 0, where="focus states")
        self.assertNotIn("place", short)                                      # a where that fits keeps no second copy

    def test_the_page_stays_inside_its_budget(self):
        self.assertLessEqual(page.MAX_CHARS, 6000 * 1.25)                # the budget before lane 22a: 6000 characters, 40 lines
        self.assertLessEqual(page.MAX_LINES, 40 * 1.25)
        for p, out in self.pages().items():
            self.assertLessEqual(len(out), page.MAX_CHARS, p)
            self.assertLessEqual(len(out.splitlines()), page.MAX_LINES, p)


END_FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "lane22a_end_states.json.gz")
# The same fixture rendered with main 04d180e's ghost/page.py (before lane 22a): characters, and whether "How the last ones ended" was on
BASE_END_PAGES = {"1:harbor-dashboard": (4494, True), "1:relay-landing": (4153, True), "1:fieldnote-app": (4273, True),
                  "2:harbor-dashboard": (4404, True), "2:relay-landing": (5793, False), "2:fieldnote-app": (4404, True),
                  "3:harbor-dashboard": (4072, True), "3:relay-landing": (4095, True), "3:fieldnote-app": (5976, True)}


class TestThePageStaysLean(support.HermeticCase):
    """Review of 6f8fb17: the pages grew up to 29.7% on test D's end states, and folder 3's app page lost its whole "How the last ones
    ended" section to the 6000-character cap. The brief allows 25% over main."""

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

    def test_test_d_end_pages_grow_at_most_25_percent_and_keep_how_the_last_ones_ended(self):
        for folder in "123":
            st = self.end_state(folder)
            for p in KINDS:
                out = page.render(st, p)
                size, had_ended = BASE_END_PAGES["%s:%s" % (folder, p)]
                self.assertLessEqual(len(out), size * 1.25, (folder, p, len(out), size))
                self.assertIn("## How the last ones ended", out, (folder, p))      # base kept it on 8 of the 9
                self.assertIn("hover animation", out, (folder, p))                  # base: on 4 of the 9

    def sheet_of(self, lines, pick_no=0):
        st = State(os.path.join(self.tmp, "made"))
        sh = memory.sheet(st)
        sh.lines, sh.next_id, sh.pick_no = lines, len(lines) + 1, pick_no
        sh.save()
        return st

    def taught(self, n, where="dashboards", start=0, **kw):
        return [dict(memory.new_line("S%d" % (start + i), "Dashboard rule %d holds zq%d." % (start + i, start + i), "t%d" % (start + i),
                                     "s", 0, where=where, area="look", general=True, noted=True), **kw) for i in range(n)]

    def test_every_rule_he_taught_for_this_kind_of_page_is_on_it_up_to_twelve_plus_a_quarter(self):
        st = self.sheet_of(self.taught(page.PAGE_SHEET_MAX))
        out = page.render(st, "harbor-dashboard")
        for i in range(page.PAGE_SHEET_MAX):
            self.assertIn("Dashboard rule %d holds" % i, out)                  # 15 > memory.SHEET_MAX (12): no cut to 12
        st = self.sheet_of(self.taught(page.PAGE_SHEET_MAX + 3))
        self.assertEqual(page.render(st, "harbor-dashboard").count("Dashboard rule "), page.PAGE_SHEET_MAX)

    def test_a_stronger_line_about_another_kind_of_page_leaves_before_one_for_this_kind(self):
        here = self.taught(page.PAGE_SHEET_MAX, noted=False, unsure=True)         # one quiet pick each, and old
        other = memory.new_line("S90", "Landing heroes are huge and loud zq.", "hero", "loud", 40, where="landing page heroes",
                                area="look", general=True, noted=True)
        other.update(held=3.0, n_held=3)                                         # firm, his note, fresh: the strongest line
        st = self.sheet_of(here + [other], pick_no=40)
        out = page.render(st, "harbor-dashboard")
        self.assertNotIn("Landing heroes are huge", out)
        self.assertEqual(out.count("Dashboard rule "), memory.SHEET_MAX)        # lines he did not teach fill only up to 12 (lane 20c)

    def test_over_the_character_cap_a_line_about_another_kind_leaves_first(self):
        long = " ".join(["with a long and careful explanation of the reason"] * 5)
        here = [dict(l, text=l["text"] + " " + long, why=long) for l in self.taught(page.PAGE_SHEET_MAX - 1)]
        other = memory.new_line("S90", "Landing heroes are huge and loud zq.", "hero", "loud", 0, where="landing page heroes", area="look",
                                general=True, noted=True)
        other.update(held=3.0, n_held=3)
        st = self.sheet_of(here + [other])
        out = page.render(st, "harbor-dashboard")
        self.assertLessEqual(len(out), page.MAX_CHARS)
        self.assertNotIn("Landing heroes are huge", out)                         # out first, though firm, noted and the strongest
        st2 = self.sheet_of(here)                                                 # the same page without it: the same rules fit
        self.assertEqual(out.count("Dashboard rule "), page.render(st2, "harbor-dashboard").count("Dashboard rule "))

    def test_over_the_character_cap_the_recent_builds_stay_and_a_line_about_another_kind_leaves(self):
        # review of 6f8fb17: folder 3's app page lost its whole "How the last ones ended" section to the cap before any intent line
        def rule(lid, text, where, **kw):
            l = memory.new_line(lid, text, lid.lower(), "s", 0, where=where, area="look", general=True, noted=True)
            l.update(kw)
            return memory.set_intent(l, why=" ".join(["a steady reason"] * 20), words=" ".join(["his words"] * 30))
        here = [rule("S%d" % i, "Dashboard rule %d holds zq%d." % (i, i), "dashboard panel %d" % i) for i in range(11)]
        other = rule("S90", "Landing heroes are huge and loud zq.", "landing page heroes", held=3.0, n_held=3)
        st = self.sheet_of(here + [other])
        st.write_json("lean/harbor-dashboard.json", {"lines": [], "next": 1, "pick_no": 0, "learned": [], "ended": [
            {"text": "Finished build %d zq: a dark stack of panels, every number in view, the totals bold up top" % i, "at": float(i + 1)}
            for i in range(3)]})
        out = page.render(st, "harbor-dashboard")
        self.assertLessEqual(len(out), page.MAX_CHARS)
        self.assertNotIn("Landing heroes are huge", out)                         # firm, his note: still the first to leave here
        self.assertEqual(out.count("Finished build "), 3)                         # every recent build stays
        self.assertEqual(out.count("Dashboard rule "), len(here))


NOT_YET = '<meta name="ghost-card" content="loopback"><title>Not yet</title>'


def replay_t3(state, fx):
    """T3's learning events, oldest first, through the real apply code (learn._apply for a click or a note, reflect.apply for the build
    writer) with the real replies from T3's cache. -> what each event did."""
    from ghost import learn, reflect
    project, done = fx["t3_project"], []
    for e in fx["t3_events"]:
        tag, j = e["tag"], e["reply"]
        if tag.startswith("reflect:"):
            done.append(reflect.apply(j, state, project, fx["t3_cards"]))
            continue
        pid, click = tag.split(":")[-1], dict(e["click"])
        with state.lock():
            sh, ln = memory.sheet(state), memory.lean(state, project)
            if tag.startswith("learn:note:"):
                click.update(chosen=None, source="click", action="ask")
                moment = {"pick_id": "note:" + pid, "project": project, "options": [], "question": "card:satisfied"}
                out = learn._apply(j, None, moment, None, click, project, state, sh, ln, shown=[], how=learn.how_he_picked(0, None, click),
                                   note_of=pid)
            else:
                opts = ["option %d" % i for i in range(e["n"])]
                if e["to_fix"]:
                    opts[click["chosen"]] = NOT_YET                # a loop-back answered Not yet with a note
                p = e["prediction"]
                pred = dict(p, pick=p["brain_pick"] if p["brain_pick"] is not None else p["predicted"])
                out = learn._apply(j, None, {"pick_id": pid, "project": project, "options": opts, "question": "q"}, pred, click, project,
                                   state, sh, ln)
        done.append(out["applied"])
    return done


class TestLastingLinesStay(Base):
    """Problem 2: in T3 (an app screen) S22 (his note) and four other lines were pushed out by new app lines, then the build writer
    pushed out S1 "Build dashboard and overview pages dark" (three picks behind it) "to make room for a firm line"."""

    def left_for_room(self):
        return [a["line"]["id"] for a in self.state.read_jsonl("archive.jsonl")
                if a.get("line", {}).get("id", "").startswith("S") and ("pushed out" in a["reason"] or "made room" in a["reason"])]

    def test_replaying_t3_keeps_S1_and_S22_and_S1_reaches_the_dashboard_page(self):
        replay_t3(self.state, self.fx)
        ids = {l["id"] for l in memory.sheet(self.state).lines}
        self.assertIn("S1", ids)
        self.assertIn("S22", ids)
        self.assertIn("dashboard and overview pages dark", page.render(self.state, "harbor-dashboard"))
        for lid in self.left_for_room():                                     # what still made room rested on one quiet pick
            line = next(a["line"] for a in self.state.read_jsonl("archive.jsonl") if a.get("line", {}).get("id") == lid)
            self.assertFalse(memory.lasting(line), lid)

    def test_the_replay_still_learns_his_new_rules(self):
        replay_t3(self.state, self.fx)
        mems = (memory.sheet(self.state), memory.lean(self.state, self.fx["t3_project"]))
        texts = " ".join(l["text"] for m in mems for l in m.lines)
        self.assertIn("triangle with an exclamation mark", texts)          # T3's hazard note: on the sheet, or on Fieldnote's lean
        self.assertIn("voice visibly moving live", texts)                    # (with a sheet candidate) when the sheet has no room
        out = page.render(self.state, self.fx["t3_project"])
        self.assertIn("triangle with an exclamation mark", out)              # either way, the next Fieldnote build reads it

    def add_full_area(self, sh, noted=True):
        for i in range(memory.AREA_MAX):
            res = sh.add("Dashboard look rule number %d zq%d." % (i, i), "other", "s%d" % i, where="dashboards", area="look", general=True,
                         noted=noted)
            self.assertTrue(res.startswith("added:"), res)

    def test_a_line_his_note_taught_is_never_pushed_out_for_room(self):
        sh = memory.sheet(self.state)
        sh.lines, sh.next_id = [], 1
        self.add_full_area(sh)
        sh.pick_no += 30                                                     # they are old now: a new line outranks every one
        res = sh.add("Dashboard cards glow softly on hover.", "other", "glow", where="dashboards", area="look", general=True, noted=True)
        self.assertEqual(res, "added:S%d" % (memory.AREA_MAX + 1))           # review of ebecb54: kept past the room, on the sheet
        self.assertEqual(len(sh.lines), memory.AREA_MAX + 1)
        self.assertEqual(self.left_for_room(), [])                           # and nothing he taught left for it

    def test_each_part_of_lasting_decides_alone(self):
        base = {"id": "S1", "text": "x", "held": 0.0, "broke": 0.0, "n_held": 0, "n_broke": 0}
        self.assertFalse(memory.lasting(base))
        self.assertFalse(memory.lasting(dict(base, evidence=["a"])))
        self.assertTrue(memory.lasting(dict(base, noted=True)))                # his note
        self.assertTrue(memory.lasting(dict(base, n_held=1)))                  # a second pick held it
        self.assertTrue(memory.lasting(dict(base, evidence=["a", "b"])))       # two picks behind it

    def test_the_keep_limits_are_the_ones_set_before_memory_ships(self):
        self.assertEqual((memory.AREA_KEEP_MAX, memory.SHEET_KEEP_MAX, memory.LEAN_KEEP_MAX), (30, 100, 24))
        self.assertEqual((memory.AREA_MAX, memory.SHEET_ROOM, memory.LEAN_MAX), (6, 30, 8))    # the room itself is unchanged

    def test_a_new_firm_rule_in_an_area_holding_29_lasting_lines_is_kept(self):
        from tests.test_lane_21a import KEEP_WORDS
        sh = memory.sheet(self.state)
        sh.lines, sh.next_id = [], 1
        for w in KEEP_WORDS[:memory.AREA_KEEP_MAX - 1]:
            self.assertTrue(sh.add("Dashboard %s rule zq." % w, "other", "%s style" % w, where="dashboard %s" % w, area="look",
                                   general=True, noted=True).startswith("added:"), w)
        self.assertEqual(len(sh.lines), 29)
        self.assertTrue(all(memory.lasting(l) for l in sh.lines))
        res = sh.add("Dashboard cards glow softly on hover.", "other", "glow", where="dashboards", area="look", general=True, noted=True)
        self.assertEqual(res, "added:S30")                                   # kept, not refused, and nothing left for it
        self.assertEqual(len(sh.lines), 30)
        self.assertEqual(self.left_for_room(), [])

    def test_past_the_keep_limit_room_is_judged_as_before(self):
        from tests.test_lane_21a import KEEP_WORDS
        sh = memory.sheet(self.state)
        sh.lines, sh.next_id = [], 1
        for w in KEEP_WORDS[:memory.AREA_KEEP_MAX]:
            self.assertTrue(sh.add("Dashboard %s rule zq." % w, "other", "%s style" % w, where="dashboard %s" % w, area="look",
                                   general=True, noted=True).startswith("added:"), w)
        res = sh.add("Dashboard cards glow softly on hover.", "other", "glow", where="dashboards", area="look", general=True, noted=True)
        self.assertEqual(res, "archived-new")                                # memory never grows without end
        self.assertEqual(len(sh.lines), memory.AREA_KEEP_MAX)

    def test_his_notes_in_a_dashboard_build_reach_the_next_app_build(self):
        # the reviewer's frozen.py: his real sheet already had look 6 of 6 lasting, so a new look rule went to Harbor's lean only
        from ghost import learn
        replay_t3(self.state, self.fx)
        note_ev = next(e for e in self.fx["t3_events"] if e["tag"].startswith("learn:note:"))
        rules = [("color", "one muted accent", "dashboard stat numbers and charts",
                  "Dashboard stat numbers and charts use one muted accent color, never a rainbow of hues."),
                 ("type_weight", "medium labels", "dashboard panel labels",
                  "Dashboard panel labels are medium weight small caps, never bold shouting labels.")]
        for i, (topic, stance, where, text) in enumerate(rules):
            j = {"supports": [], "contradicts": [], "new": [{"scope": "sheet", "topic": topic, "stance": stance, "area": "look",
                                                              "where": where, "text": text, "why": "his reason %d" % i,
                                                              "words": "his words %d" % i}]}
            click = dict(note_ev["click"], chosen=None, source="click", action="ask", note="his note %d: %s" % (i, text))
            with self.state.lock():
                sh, ln = memory.sheet(self.state), memory.lean(self.state, "harbor-dashboard")
                moment = {"pick_id": "note:probe-%d" % i, "project": "harbor-dashboard", "options": [], "question": "card:satisfied"}
                learn._apply(j, None, moment, None, click, "harbor-dashboard", self.state, sh, ln, shown=[],
                             how=learn.how_he_picked(0, None, click), note_of="probe-%d" % i)
        texts = [l["text"] for l in memory.sheet(self.state).lines]
        fieldnote = " ".join(page.render(self.state, "fieldnote-app").split())
        for _, _, _, text in rules:
            self.assertIn(text, texts)
            self.assertIn(text.rstrip("."), fieldnote)                       # the next app build reads it

    def test_the_t3_replay_loses_no_line_he_taught_for_room(self):
        # the reviewer's losses.py: at ebecb54 the turned-away lines filled Fieldnote's lean and pushed out seven of his notes
        replay_t3(self.state, self.fx)
        room = ("pushed out", "made room", "not used by a prediction")
        lost = [a["line"] for a in self.state.read_jsonl("archive.jsonl")
                if str(a.get("line", {}).get("id", ""))[:1] in "SP" and any(r in a["reason"] for r in room)]
        self.assertEqual([l["id"] for l in lost if l.get("noted")], [])
        self.assertEqual([l["id"] for l in lost if l["id"].startswith("S") and memory.lasting(l)], [])
        sh = memory.sheet(self.state)
        self.assertLessEqual(len(sh.lines), memory.SHEET_KEEP_MAX)
        for p in KINDS:
            self.assertLessEqual(len(page.render(self.state, p)), page.MAX_CHARS)

    def test_a_rule_a_second_pick_confirms_reaches_the_sheet_past_a_full_area(self):
        # review of ebecb54 (C): the promoted line had no evidence, so it was archived-new again while the area held only lasting lines
        from ghost import learn
        sh, ln = memory.sheet(self.state), memory.lean(self.state, "harbor-dashboard")
        sh.lines, sh.next_id = [], 1
        self.add_full_area(sh)
        res = ln.add("Totals sit in bold at the top of each panel zq.", "other", "bold totals", where="panel totals", area="look")
        lid = res.split(":")[-1]
        sh.note_candidate("p-first", "other", "bold totals", "panel totals", "Totals sit in bold at the top of each panel zq.")
        sh.link_candidate("other", "bold totals", "panel totals", "%s:%s" % (ln.rel, lid))
        sh.save()
        ln.save()
        click = {"chosen": 0, "source": "click", "action": "ask", "ms_to_pick": 4000, "signals": {}}
        with self.state.lock():
            sh, ln = memory.sheet(self.state), memory.lean(self.state, "harbor-dashboard")
            out = learn._apply({"supports": [lid], "contradicts": [], "new": []}, None,
                               {"pick_id": "p-second", "project": "harbor-dashboard", "options": ["a", "b"], "question": "q"}, None,
                               click, "harbor-dashboard", self.state, sh, ln)
        self.assertIn("promoted:added:S%d" % (memory.AREA_MAX + 1), out["applied"])
        line = memory.sheet(self.state).get("S%d" % (memory.AREA_MAX + 1))
        self.assertEqual(line["evidence"], ["p-first", "p-second"])
        self.assertTrue(memory.lasting(line))

    def test_a_project_lean_never_pushes_out_his_note_for_room(self):
        ln = memory.lean(self.state, "harbor-dashboard")
        ln.lines, ln.next_id = [], 1
        for i in range(memory.LEAN_MAX):
            ln.add("Harbor rule %d zq%d." % (i, i), "other", "s%d" % i, where="harbor part %d" % i, noted=True)
        ln.pick_no += 30
        res = ln.add("Harbor panels breathe zq.", "other", "breathe", where="harbor panels", noted=True)
        self.assertEqual(res, "added:P%d" % (memory.LEAN_MAX + 1))           # kept past LEAN_MAX
        res = ln.add("Harbor quiet line zq.", "other", "quiet", where="harbor footer")
        self.assertEqual(res, "archived-new")                                # one quiet pick never pushes out his note
        self.assertEqual(len(ln.lines), memory.LEAN_MAX + 1)

    def test_the_nightly_sleep_keeps_what_he_taught_past_the_room(self):
        from ghost import sleep
        from tests.support import sleep_line
        taught = [sleep_line("S%d" % i, topic="other", stance="s%d" % i, held=1, noted=True) for i in range(1, 10)]
        quiet = [sleep_line("S%d" % i, topic="other", stance="s%d" % i, held=0.5, n_held=0) for i in range(10, 13)]
        self.state.write_json("sheet.json", {"lines": taught + quiet, "next": 13, "pick_no": 1, "learned": []})
        lean = [sleep_line("P%d" % i, topic="other", stance="s%d" % i, held=1, noted=i <= 9) for i in range(1, 12)]
        self.state.write_json("lean/alpha.json", {"lines": lean, "next": 12, "pick_no": 1, "learned": []})
        sleep.run(self.state)
        self.assertEqual(sorted((l["id"] for l in self.state.read_json("sheet.json", {})["lines"]), key=lambda x: int(x[1:])),
                         ["S%d" % i for i in range(1, 10)])                  # the three quiet lines leave, every taught one stays
        self.assertEqual(sorted((l["id"] for l in self.state.read_json("lean/alpha.json", {})["lines"]), key=lambda x: int(x[1:])),
                         ["P%d" % i for i in range(1, 10)])                  # his notes stay past LEAN_MAX; the other two leave

    def test_a_line_one_quiet_pick_taught_still_makes_room(self):
        sh = memory.sheet(self.state)
        sh.lines, sh.next_id = [], 1
        self.add_full_area(sh)
        quiet = sh.lines[0]
        quiet.pop("noted")
        quiet["unsure"] = True
        sh.pick_no += 30
        res = sh.add("Dashboard cards glow softly on hover.", "other", "glow", where="dashboards", area="look", general=True, noted=True)
        self.assertEqual(res, "replaced:%s->S7" % quiet["id"])
        self.assertEqual(self.left_for_room(), [quiet["id"]])

    def test_he_still_retires_a_lasting_line_by_going_against_it(self):
        sh = memory.sheet(self.state)
        self.assertTrue(memory.lasting(sh.get("S1")))
        for _ in range(2):
            sh.score("S1", held=False)
        self.assertIn("S1", sh.retire_broken())                              # broke more than it held, twice or more: it leaves
        self.assertIsNone(sh.get("S1"))

    def test_the_build_writer_never_makes_room_with_a_line_two_picks_taught(self):
        from ghost import reflect
        sh = memory.sheet(self.state)
        s1 = sh.get("S1")
        s1.update(held=0.9, broke=1.0, n_held=1, n_broke=1)                  # S1 as T3 left it: one break, so not firm
        self.assertFalse(memory.is_firm(s1))
        for l in sh.lines:
            if l["id"] != "S1" and memory.area_of(l) == "look":
                l["noted"] = True
        self.assertIsNone(reflect._make_room(sh, "look", set()))
        self.assertIsNotNone(sh.get("S1"))


class TestPlanSettles(Base):
    """Problem 3: `ghost-fork plan` said "decided": [] and "0 already settled" in T1 and T2, and the finish line "0 decided from your
    intent page" in all three builds, so his rules were asked again and their use was invisible."""

    def plan(self, project, **kw):
        from ghost import builds
        return builds.plan(self.state, project, project + "-build", **kw)

    def asked(self, out):
        return [k for f in out["forks"] for k in f["kinds"]]

    def test_his_rule_that_answers_a_whole_fork_settles_it_with_the_line_id_and_why(self):
        out = self.plan("relay-landing", sections=["hero", "pricing"], kinds=["motion"])
        by = {d["kind"]: d for d in out["decided"]}
        self.assertEqual(list(by), ["layout:hero"])                   # S27 'hero sections on landing pages': the hero's layout
        self.assertEqual((by["layout:hero"]["id"], by["layout:hero"]["by"]), ("S27", "intent page"))
        self.assertTrue(by["layout:hero"]["why"])
        self.assertIn("1 already settled", out["why"])
        from ghost import builds
        self.assertEqual(builds.load(self.state, "relay-landing-build")["plan"]["decided"], out["decided"])

    def test_a_rule_about_one_part_of_a_fork_is_its_guess_and_the_fork_is_asked(self):
        # review of a23149a: S29 (button hover) settled ALL motion on Relay, while his notes in that build asked for a live demo loop
        out = self.plan("relay-landing", sections=["hero"], kinds=["motion"])
        motion = next(f for f in out["forks"] if f["kinds"] == ["motion"])
        self.assertEqual(motion["usual_id"], "S29")
        self.assertIn("responsive", motion["usual_why"])
        heads = next(f for f in out["forks"] if f["kinds"] == ["headlines"])
        self.assertEqual(heads["usual_id"], "S25")                    # 'hero headlines': part of the page's headlines and copy
        self.assertNotIn("motion", [d["kind"] for d in out["decided"]])

    def test_narrow_rules_settle_no_whole_fork_and_a_whole_one_does(self):
        # the reviewer's answers_probe.py: 5 of 6 narrow rules of his settled a whole fork
        narrow = [("motion", "other", "cards in a grid", "Cards in a grid lift slightly on hover."),
                  ("code", "other", "tables", "Tables sort newest first."),
                  ("words", "copy_length", "button labels", "Button labels are verbs, two words at most."),
                  ("look", "other", "icons", "Icons are outline style with a thin stroke."),
                  ("words", "other", "footer text on marketing pages", "Footer text on marketing pages stays to one line."),
                  ("look", "color", "error messages", "Error messages are red with an icon.")]
        whole = [("motion", "other", "motion and transitions", "Everything moves with short, eased transitions zq.")]
        sh = memory.sheet(self.state)
        for l in sh.lines:
            l.pop("noted", None)                                      # only the probe line may settle
        for i, (area, topic, where, text) in enumerate(narrow + whole):
            line = memory.new_line("S9%d" % i, text, topic, "x%d" % i, sh.pick_no, where=where, area=area, general=True, noted=True)
            line.update(held=1.0, n_held=1)
            sh.lines.append(memory.set_intent(line, why="his reason", words="his words", evidence=["a", "b"]))
        sh.save()
        kinds = ["motion", "code", "imagery", "marketing"]
        for p in ("relay-landing", "harbor-dashboard"):
            decided = {d["kind"]: d["id"] for d in self.plan(p, sections=["hero", "pricing"], kinds=kinds)["decided"]}
            self.assertEqual({k: v for k, v in decided.items() if v.startswith("S9")}, {"motion": "S9%d" % len(narrow)}, p)

    def only_this_line_may_settle(self, area, topic, where, text):
        """Test D's start sheet with every line unsure and no note, the leans empty, and one firm rule of his (noted, his words, held
        once) with this `where`. -> the forks it settles on Relay and Harbor, as 'relay:motion'."""
        from ghost import builds
        sheet = json.loads(json.dumps(self.fx["sheet"]))
        for l in sheet["lines"]:
            l.pop("noted", None)
            l.update(n_held=0, unsure=True)
        line = memory.new_line("S99", text, topic, "x", 1, where=where, area=area, general=True, noted=True)
        line.update(held=1.0, n_held=1)
        sheet["lines"].append(memory.set_intent(line, why="his reason", words="his words", evidence=["a", "b"]))
        self.state.write_json("sheet.json", sheet)
        for name, d in self.fx["leans"].items():
            self.state.write_json("lean/%s.json" % name, dict(d, lines=[]))
        got = set()
        for p in ("relay-landing", "harbor-dashboard"):
            out = builds.plan(self.state, p, "b-" + p, sections=["hero", "pricing"],
                              kinds=["motion", "code", "imagery", "marketing", "charts", "layout"])
            got |= {"%s:%s" % (p.split("-")[0], d["kind"]) for d in out["decided"] if d.get("id") == "S99"}
        return got

    def test_the_reviewers_held_out_rules_narrowed_by_a_tail_settle_nothing(self):
        # answers_probe2.py (review of c1e45f0): 9 of 10 settled a whole fork when the tail after 'on', 'of', 'in' was thrown away
        narrow = [("look", "color", "accent color on primary buttons", "The accent color goes on primary buttons only."),
                  ("look", "type_size", "type on phones", "Type on phones stays at 16 px or larger."),
                  ("motion", "other", "transitions on hover", "Transitions on hover take about 150 ms."),
                  ("words", "copy_length", "headlines in emails", "Headlines in emails stay under six words."),
                  ("look", "other", "photos of people", "Photos of people are candid and unposed."),
                  ("layout", "density", "layout of mobile menus", "Mobile menus open as a full-height sheet."),
                  ("look", "other", "charts in reports", "Charts in reports are flat and unshaded."),
                  ("look", "color", "colors of status badges", "Status badges use green, amber and red."),
                  ("words", "other", "copy for error states", "Error copy says what happened and what to do."),
                  ("motion", "other", "animation for loading", "Loading animates with a soft pulse.")]
        for rule in narrow:
            self.assertEqual(self.only_this_line_may_settle(*rule), set(), rule[2])
        self.assertEqual(self.only_this_line_may_settle("look", "color", "colors", "Colors stay to deep navy, white and one signal blue."),
                         {"relay:brand-color", "harbor:brand-color"})
        self.assertEqual(self.only_this_line_may_settle("motion", "other", "animation everywhere", "Animation is subtle and quick."),
                         {"relay:motion", "harbor:motion"})

    def test_unseen_rules_settle_only_when_they_cover_the_whole_fork(self):
        narrow = [("look", "color", "colors in dark mode", "Colors in dark mode drop to muted tones."),
                  ("look", "type_size", "fonts in data tables", "Fonts in data tables use tabular figures."),
                  ("motion", "other", "animation of page transitions", "Page transitions cross-fade in 200 ms."),
                  ("words", "other", "headlines for sales emails", "Sales email headlines name the reader's gain."),
                  ("look", "other", "images on the pricing table", "The pricing table carries no images."),
                  ("look", "other", "charts with fewer than five points", "Charts with few points become a plain number."),
                  ("words", "copy_length", "copy on buttons and tooltips", "Button and tooltip copy stays under four words."),
                  ("layout", "density", "layout when the sidebar is collapsed", "A collapsed sidebar leaves only icons."),
                  ("look", "color", "brand color for links", "Links take the brand color, never plain blue."),
                  ("motion", "other", "transitions between tabs", "Tabs slide, never jump."),
                  ("look", "type_weight", "typography of numbers", "Numbers set in a monospace face.")]
        whole = [(("look", "color", "color palette", "The palette is warm sand, ink and one coral accent."),
                  {"relay:brand-color", "harbor:brand-color"}),
                 (("motion", "other", "all motion on every page", "All motion stays under 200 ms."), {"relay:motion", "harbor:motion"}),
                 (("words", "other", "headlines and copy on landing pages", "Landing copy is plain, short and warm."), {"relay:headlines"}),
                 (("look", "other", "imagery throughout the product", "Imagery is real product shots, never stock."),
                  {"relay:imagery", "harbor:imagery"}),
                 (("look", "type_weight", "fonts in every app", "App fonts are one humanist sans."), {"harbor:type"})]
        for rule in narrow:
            self.assertEqual(self.only_this_line_may_settle(*rule), set(), rule[2])
        for rule, forks in whole:
            self.assertEqual(self.only_this_line_may_settle(*rule), forks, rule[2])

    def test_a_note_with_none_of_his_words_and_no_confirming_pick_does_not_settle(self):
        from ghost import builds
        line = memory.new_line("S99", "Animation is subtle and quick.", "other", "x", 1, where="animation", area="motion", noted=True)
        line.update(held=1.0)
        self.assertTrue(memory.is_firm(line))
        self.assertFalse(builds.settles(line))                         # review of c1e45f0: a note with no words of his
        self.assertTrue(builds.settles(memory.set_intent(dict(line), words="quick and subtle")))
        self.assertTrue(builds.settles(dict(line, n_held=1)))

    def test_a_rule_about_another_kind_of_work_is_never_its_guess(self):
        out = self.plan("harbor-dashboard", sections=["briefing"])
        heads = next(f for f in out["forks"] if f["kinds"] == ["headlines"])
        self.assertEqual(heads["usual_id"], "S13")                    # the dashboard greeting, never S25 (landing hero headlines)

    def test_a_line_that_only_mentions_a_kind_is_not_its_guess(self):
        out = self.plan("harbor-dashboard", sections=["weekly revenue chart"])
        charts = next(f for f in out["forks"] if f["kinds"] == ["charts"])
        self.assertEqual(charts["usual_id"], "S4")                    # chart beside its cards; not S24 'charts use the brand colors'
        self.assertIn("brand-color", self.asked(out))

    def test_only_a_firm_line_of_his_settles(self):
        sh = memory.sheet(self.state)
        s1 = sh.get("S1")
        s1["where"] = "dashboard colors"                              # S1 'Build dashboards dark': the dashboard's colors as a whole
        sh.save()
        by = lambda: {d["kind"]: d["id"] for d in self.plan("harbor-dashboard", sections=["briefing"])["decided"]}
        self.assertEqual(by().get("brand-color"), "S1")                # firm, and a pick confirmed it (held once)
        for change in ({"unsure": True}, {"text": "You lean toward dark dashboards zq."}, {"n_held": 0, "held": 0.0}):
            sh = memory.sheet(self.state)
            sh.get("S1").update(dict(s1, **change))
            sh.save()
            self.assertNotIn("brand-color", by(), change)              # unsure, a lean, or no pick and no words of his: asked

    def test_the_plan_and_the_page_read_one_rule_for_where_a_line_holds(self):
        # review heads-up: the plan must count a line where the page shows it (memory.page_context, the whole `where`)
        sh = memory.sheet(self.state)
        sh.lines.append(memory.new_line("S90", "Pricing tables set the plans side by side in one tidy row zq.", "pricing table", "one row",
                                        sh.pick_no, where="pricing tables", area="layout", general=True, ctx=["landing"], noted=True))
        sh.lines.append(memory.new_line("S91", "Activity feeds list the newest first in one tidy column zq.", "activity feed", "newest first",
                                        sh.pick_no, where="the activity feed and the section layout on the dashboards",
                                        area="layout", general=True, noted=True))
        for l in sh.lines[-2:]:
            memory.set_intent(l, why="his reason", words="his words")    # his own words: they may settle (builds.settles)
        sh.save()
        decided = lambda p, s: {d["kind"]: d["id"] for d in self.plan(p, sections=[s])["decided"]}
        self.assertEqual(decided("harbor-dashboard", "pricing tables").get("layout:pricing tables"), "S90")     # taught on a landing page
        self.assertIn("plans side by side in one tidy row", page.render(self.state, "harbor-dashboard"))
        self.assertEqual(decided("harbor-dashboard", "activity feed").get("layout:activity feed"), "S91")
        self.assertNotIn("layout:activity feed", decided("relay-landing", "activity feed"))     # 'dashboards' past the 40-char cut
        self.assertNotIn("newest first in one tidy column", page.render(self.state, "relay-landing"))

    def test_the_usual_is_a_line_for_this_kind_of_work(self):
        from ghost import builds
        self.assertIn("Dashboards open with a casual", builds.usual(self.state, "harbor-dashboard", "headlines"))
        self.assertIn("Hero headlines", builds.usual(self.state, "relay-landing", "headlines"))


class TestFinishNamesTheLines(Base):
    def rows(self, build, *preds, project="harbor-dashboard"):
        return [{"event": "fork", "build": build, "project": project, "action": a, "card": "taste", "chosen": ch, "ts": float(i),
                 "prediction": {"line": lid, "pick": pick}} for i, (lid, pick, ch, a) in enumerate(preds)]

    def test_the_finish_line_names_the_lines_the_plan_and_the_cards_used(self):
        from ghost import builds
        builds.plan(self.state, "relay-landing", "relay", sections=["hero"])          # settles the hero's layout with S27
        rows = self.rows("relay", ("S22", 1, 1, "asked"),          # the guess rested on S22 and he picked it
                         ("S15", 0, 2, "asked"),                   # a guess he went against: not used
                         ("none", 1, 1, "asked"), ("S10", 0, None, "act"), project="relay-landing")     # decided for him from S10
        fin = builds.finish(self.state, "relay-landing", "relay", rows)
        self.assertEqual([(u["id"], u["by"]) for u in fin["used"]], [("S27", "plan"), ("S22", "card"), ("S10", "card")])
        self.assertIn(" Used from your memory: S27 (landing page heroes include a visual below the headline area", fin["line"])
        self.assertIn("S22 (page backgrounds are creative and innovative, designed as part of the look...)", fin["line"])
        self.assertNotIn("S15", fin["line"])
        self.assertEqual(builds.load(self.state, "relay")["finished"]["used"], ["S27", "S22", "S10"])

    def test_a_line_he_picked_against_is_not_used_even_when_the_plan_settled_with_it(self):
        # the reviewer's used_probe.py: S25 and S29 were listed as used though his picks went against both
        from ghost import builds
        builds.plan(self.state, "relay-landing", "relay", sections=["hero"])
        rows = self.rows("relay", ("S27", 1, 0, "asked"), ("S25", 1, 0, "asked"), ("S29", 0, 2, "asked"), project="relay-landing")
        fin = builds.finish(self.state, "relay-landing", "relay", rows)
        self.assertEqual(fin["used"], [])
        self.assertNotIn("Used from your memory", fin["line"])

    def test_without_a_plan_the_cards_still_say_which_lines_were_used(self):
        from ghost import builds                                    # T3 never ran plan
        fin = builds.finish(self.state, "harbor-dashboard", "noplan", self.rows("noplan", ("S29", 0, 0, "asked")))
        self.assertTrue(fin["line"].endswith(" Used from your memory: S29 (buttons and action links, primary and secondary alike, answer the "
                                             "pointer with a...)."), fin["line"])          # cut at a word with '...', not at a comma

    def test_a_build_that_used_no_line_adds_nothing(self):
        from ghost import builds
        fin = builds.finish(self.state, "harbor-dashboard", "empty", self.rows("empty", ("none", 0, 0, "asked")))
        self.assertEqual(fin["used"], [])
        self.assertEqual(fin["line"], "Ghost Intel: build done. 1 choice asked, 0 decided from your intent page, review NOT done yet.")


if __name__ == "__main__":
    unittest.main()
