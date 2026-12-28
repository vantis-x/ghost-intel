"""Lane 19b: the problems the outside review found in lane 19, one class per problem (numbered as in the review). The keyboard tests
(problem 1) and the rewritten row 6 / row 7 tests (problem 7) are in tests/test_smooth_windows.py, next to the rows they are about.
Fake model, fake window (Capture): nothing is ever put on screen."""
import os, shlex, unittest
from unittest import mock

from tests.support import click_at, rated_taste_options
from tests.test_cards import Capture
from tests.test_wire_every_popup import SHELL, WireBase
from ghost import builds, fork, page as page_mod, tour

LATER = {"chosen": None, "later": True}


class TestP2LoopBackKeepsItsBuild(WireBase):
    """Problem 2: the loop-back command the agent is handed names the build, and a deferred card with no build still stops."""

    def noted_pick(self, *build):
        _, out, _ = self.run_cli("--project", "shop", *build, "--question", "Which hero?", "--options", *self.pages[:2],
                                 answer=lambda m: click_at(0, cards=2, note="make wider"))
        return out["loop_back"]

    def test_the_loop_back_command_names_the_build_it_belongs_to(self):
        self.assertIn(" --build b99 ", self.noted_pick("--build", "b99"))
        self.assertNotIn("--build", self.noted_pick(), "an ask with no build must not invent one")

    def test_the_command_as_handed_over_is_collected_by_finish(self):
        """The whole story: run the command exactly as it was handed over, press Decide later, finish the build. It is collected."""
        cmd = self.noted_pick("--build", "b99")
        said = shlex.split(cmd.split("ghost-fork ", 1)[1])
        build = said[said.index("--build") + 1] if "--build" in said else None
        out = fork.loopback("shop", "Made it wider", self.state, self.png, build=build, runner=Capture(LATER))
        self.assertEqual([c["fork_id"] for c in fork.close_build_later(self.state, "shop", "b99")], [out["fork_id"]])

    def test_a_deferred_card_with_no_build_stops_coming_back(self):
        out = fork.loopback("shop", "Made it wider", self.state, self.png, runner=Capture(LATER))
        fid, win = out["fork_id"], Capture(LATER)
        got = [fork.run_later(self.state, fid, runner=win) for _ in range(fork.LATER_MAX_REOPENS + 2)]
        self.assertEqual(got, ["rested"] * (fork.LATER_MAX_REOPENS - 1) + ["gave-up", "gone", "gone"])
        self.assertEqual(len(win.moments), fork.LATER_MAX_REOPENS, "it came back more often than the cap")
        status = fork.later_status(self.state, [fid])
        self.assertEqual((status["waiting"], status["picks"][0]["action"]), ([], "unanswered"))

    def test_a_card_nobody_answers_stops_coming_back_too(self):
        out = fork.loopback("shop", "Made it wider", self.state, self.png, runner=Capture(LATER))
        win = Capture({"timed_out": True})
        got = [fork.run_later(self.state, out["fork_id"], runner=win) for _ in range(fork.LATER_MAX_REOPENS + 1)]
        self.assertEqual(got, ["waiting"] * (fork.LATER_MAX_REOPENS - 1) + ["gave-up", "gone"])

    def test_decide_later_never_brings_back_a_job_finish_already_collected(self):
        out = fork.loopback("shop", "Made it wider", self.state, self.png, build="b22", runner=Capture(LATER))
        fid = out["fork_id"]

        def collected_then_later(m):                     # `finish` collects it while its window is open; then he presses Decide later
            self.assertEqual([c["fork_id"] for c in fork.close_build_later(self.state, "shop", "b22")], [fid])
            return LATER
        fork.run_later(self.state, fid, runner=Capture(collected_then_later))
        self.assertFalse(os.path.exists(self.state.path(fork._later_rel(fid))), "the deleted job file was written again")
        self.assertEqual(fork.run_later(self.state, fid, runner=Capture(LATER)), "gone")


class TestP3MergeKeepsEveryRule(unittest.TestCase):
    """Problem 3: a merged line keeps every rule, only joins rules about the same place, keeps a firm rule firm, and escapes once."""

    def row(self, text, where, firm=False, k=0):
        return {"text": page_mod.clean(text), "where": where, "stance": "", "firm": firm, "lean": False, "order": (True, k, k),
                "keep": (firm, k, k)}

    def test_rules_that_do_not_fit_one_line_are_split_never_dropped(self):
        rows = [self.row("You go for a single compact row with title left and filters right.", "dashboard headers", k=2),
                self.row("You go for dark slate backgrounds with crisp white numbers.", "dashboard headers", k=1)]
        out = page_mod.merge(rows)
        text = " | ".join(r["text"] for r in out)
        self.assertIn("single compact row with title left and filters right", text)
        self.assertIn("dark slate backgrounds with crisp white numbers", text, "the second rule was dropped")

    def test_four_rules_about_one_place_become_short_lines_that_hold_all_four(self):
        gists = ["dark flat surfaces", "muted grey links", "one bold price", "thin hairline borders"]
        rows = [self.row("You go for %s." % g, "pricing cards", k=9 - i) for i, g in enumerate(gists)]
        out = page_mod.merge(rows)
        self.assertLess(len(out), 4, "nothing was merged")
        for g in gists:
            self.assertEqual(sum(g in r["text"] for r in out), 1, "%r must be on the page once" % g)
        for r in out:                                    # a joined line names the place; a rule left on its own is word for word as it was
            self.assertLessEqual(len(r["text"].split()), page_mod.MERGED_MAX_WORDS)
            self.assertTrue(r["text"].startswith("Pricing cards: ") if r.get("merged") else r["text"] in [x["text"] for x in rows], r["text"])

    def test_rules_about_different_places_are_never_joined(self):
        rows = [self.row("You go for dark flat surfaces.", "pricing cards", k=2), self.row("You go for muted grey links.", "pricing footers", k=1)]
        self.assertEqual([r["text"] for r in page_mod.merge(rows)], [r["text"] for r in rows])
        nowhere = [self.row("You go for dark flat surfaces.", "", k=2), self.row("You go for dark flat buttons.", "", k=1)]
        self.assertEqual([r["text"] for r in page_mod.merge(nowhere)], [r["text"] for r in nowhere])

    def test_a_firm_rule_stays_firm(self):
        rows = [self.row("You go for dark flat surfaces.", "pricing cards", firm=True, k=2),
                self.row("You go for muted grey links.", "pricing cards", firm=False, k=1)]
        out = page_mod.merge(rows)
        firm = [r for r in out if r["firm"]]
        self.assertEqual(len(firm), 1, "the firm rule left the Firm section")
        self.assertIn("dark flat surfaces", firm[0]["text"])
        self.assertNotIn("muted grey links", firm[0]["text"], "a leaning rule was promoted to firm")

    def test_a_merged_line_is_escaped_once(self):
        rows = [self.row("You go for [bold] totals.", "pricing <cards>", k=2), self.row("You go for `mono` prices.", "pricing <cards>", k=1)]
        out = page_mod.merge(rows)
        self.assertEqual([r["text"] for r in out], ["Pricing \\<cards>: \\[bold\\] totals; \\`mono\\` prices."])


class TestP5SatisfiedIsOnTheRecord(WireBase):
    """Problem 5: the closing card's answer is a record row like any other pick, with its signals, and it never hides the option the
    person picked with a note from the loop-back."""

    SIG = {"dwell_ms": [100, 900], "visits": [1, 3], "first_hover": 1, "first_move_ms": 250, "first_hover_ms": 700,
           "path": [[0, 0, 0], [100, 300, 400]]}

    def done_page(self):
        return self.file("page.html", "<html><body><h1 id='top'>Done</h1></body></html>")

    def record(self, fid):
        return [r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == fid]

    def test_looks_good_ship_it_is_a_record_row_with_its_signals(self):
        out = fork.satisfied("shop", self.done_page(), self.state, "b1", sections=["Top=#top"],
                             runner=Capture({"chosen": None, "done": True, "ms_to_pick": 700, "signals": self.SIG, "hover_order": [1, 0],
                                             "shown_at": "2026-12-12T10:00:00.000Z"}))
        rec = self.record(out["check_id"])
        self.assertEqual(len(rec), 1, "the answer never reached record.jsonl")
        r = rec[0]
        self.assertEqual((r["project"], r["chosen"], r["n"], r["card"], r["satisfied"], r["ms_to_pick"], r["source"], r["action"]),
                         ("shop", 1, 2, "satisfied", "done", 700, "click", "ask"))
        # the timing and the mouse path are true of the pick; the per-card numbers are about the page and its sections (what the window
        # showed), NOT about "Keep refining" / "Looks good, ship it", so they are kept apart and never read as per-choice signals
        self.assertEqual({k: r["signals"].get(k) for k in ("first_move_ms", "first_hover_ms", "path")},
                         {k: self.SIG[k] for k in ("first_move_ms", "first_hover_ms", "path")})
        self.assertEqual(r["shown_signals"], {"dwell_ms": [100, 900], "visits": [1, 3], "first_hover": 1, "hover_order": [1, 0], "cards": 2})
        self.assertFalse({"dwell_ms", "visits", "first_hover", "hover_order"} & set(r["signals"]))
        self.assertIn("verdict_satisfied", r["dials_learned"])

    def test_keep_refining_with_a_note_is_a_record_row_too(self):
        out = fork.satisfied("shop", self.done_page(), self.state, "b1",
                             runner=Capture({"chosen": 0, "none": False, "ms_to_pick": 900, "note": "tweak the footer"}))
        r = self.record(out["check_id"])[0]
        self.assertEqual((r["chosen"], r["satisfied"], r["note"]), (0, "refine", "tweak the footer"))

    def test_an_answer_that_was_not_given_writes_no_record_row(self):
        out = fork.satisfied("shop", self.done_page(), self.state, "b1", runner=Capture({"chosen": None, "later": True}))
        self.assertEqual(self.record(out["check_id"]), [])

    def test_a_noted_satisfied_answer_does_not_hide_the_picked_option(self):
        _, out, _ = self.run_cli("--project", "shop", "--build", "b1", "--question", "Which hero?", "--options", *self.pages[:2],
                                 answer=lambda m: click_at(0, cards=2, note="a bit wider"))
        picked = out["chosen_path"]
        self.assertEqual(fork._picked_before(self.state, "shop", "b1"), picked)
        fork.satisfied("shop", self.done_page(), self.state, "b1", runner=Capture({"chosen": 0, "none": False, "note": "tweak footer"}))
        self.assertEqual(fork._picked_before(self.state, "shop", "b1"), picked, "the satisfied row was read as the picked page")


class TestP6TheTourTellsTheTruth(WireBase):
    """Problem 6: a Later on the closing card is saved, and "learned: yes" means a dial really moved for that click."""

    def run_tour(self, answer, **patches):
        def window(m):
            return answer((m.get("card") or {}).get("kind"), m)
        root = os.path.join(self.tmp, "tour-state")
        with mock.patch("sys.stdout") as so:
            code = fork.main(["tour", "--state", root], runner=Capture(window), **patches)
        text = "".join(c.args[0] for c in so.write.call_args_list)
        return code, {l.split()[0]: l for l in text.splitlines() if "saved:" in l}, root

    @staticmethod
    def click(kind, m):
        return click_at(len(m["options"]) - 1, cards=len(m["options"]))

    def test_later_on_the_satisfied_card_is_saved(self):
        code, lines, root = self.run_tour(lambda k, m: LATER if k == "satisfied" else self.click(k, m))
        self.assertIn("saved: yes", lines["satisfied"], lines["satisfied"])
        self.assertIn("learned: no", lines["satisfied"], "nothing is learned from a card that was put off")
        self.assertEqual(code, 0, "every answer was saved, so the tour passes")
        from ghost.state import State
        put_off = builds.load(State(root), tour.BUILD).get("put_off") or []
        self.assertEqual([p["why"] for p in put_off], ["later"])

    def test_a_put_off_review_never_counts_as_an_answer(self):
        page = self.file("page.html", "<html><body><h1>Done</h1></body></html>")
        fork.satisfied("shop", page, self.state, "b6", runner=Capture({"chosen": None, "done": True, "ms_to_pick": 800}))
        fork.satisfied("shop", page, self.state, "b6", runner=Capture(LATER))
        self.assertTrue(builds.finish(self.state, "shop", "b6", fork._events(self.state))["passed"], "Later after Looks good undid the pass")

    def test_learned_yes_only_when_a_dial_moved_for_that_click(self):
        """The live tour hands the slow part of a learn to a background step it never waits for. When the quick part moves no dial
        (here: it learns nothing at all), the line must say learned: no. A click saved for a later learn is not a learned click."""
        with mock.patch.object(fork.learn_mod, "quick", return_value=[]):
            code, lines, _ = self.run_tour(self.click, spawner=lambda st, fid: None)
        self.assertIn("saved: yes", lines["taste"])
        self.assertIn("learned: no", lines["taste"], "the taste line said learned with no dial moved")
        self.assertIn("learned: no", lines["ship"])

    def test_learned_yes_when_the_dials_did_move(self):
        """The three sample builds read as three places on the roominess dial, so the taste pick moves that dial right at the click,
        with the slow learn left to a background step as on a live tour."""
        with rated_taste_options(3):
            code, lines, _ = self.run_tour(self.click, spawner=lambda st, fid: None)
        for kind in ("taste", "loopback", "ship", "rename", "approve", "compare"):
            self.assertIn("learned: yes", lines[kind], lines[kind])
        # lane 19e: review is now the real step-through run card (`ghost-fork review`), which moves no dial: an approval has nothing to learn
        self.assertIn("learned: n/a", lines["review"], lines["review"])


SUBS = {"table": "<table style=\"width:100%\"><tr><td>Netflix</td><td>$15</td></tr></table>",
        "cards": "<div style=\"display:grid;grid-template-columns:1fr 1fr;gap:20px;background:#1f6feb;color:#fff;height:400px\">"
                 "<div>Netflix</div><div>$15</div></div>"}


def long_page(layout, sid="subs", delay=0, shell=False):
    """The same top for 1500 px, then a subscriptions section drawn by a script (so two layouts differ only below the fold).
    delay = the section is only added that many ms after the page loaded. shell = the page scrolls inside <main>, not the document."""
    fill = "var s=document.createElement('section');s.id='%s';s.innerHTML='%s';document.getElementById('m').appendChild(s);" % (sid, SUBS[layout])
    css = "html,body{height:100%;overflow:hidden}main{height:100vh;overflow-y:auto}" if shell else ""
    return ("<!doctype html><html><head><style>body{margin:0;font:40px system-ui}%s</style></head><body><main id='m'>"
            "<div style='height:1500px;background:#eee'>Top</div></main><script>%s</script></body></html>"
            % (css, "setTimeout(function(){%s},%d);" % (fill, delay) if delay else fill))


@unittest.skipUnless(SHELL, "needs the headless shell to draw the pictures")
class TestP4ASectionThatIsNotThereIsSaidSo(WireBase):
    """Problem 4: `ask --section` never draws the top of the page in silence. A selector that is not on every option is an error the
    agent reads; a section that appears a moment late, or sits in a page that scrolls inside a shell, is found and framed."""

    def ask_section(self, a, b, selector, **kw):
        os.environ["GHOST_SHELL"] = SHELL
        return self.run_cli("--project", "shop", "--question", "Subscriptions layout?", "--options", self.file("a.html", a),
                            self.file("b.html", b), "--section", selector, answer=lambda m: click_at(0, cards=2), **kw)

    def assert_refused(self, got, *words):
        code, out, win = got
        self.assertEqual((code, out["action"], win.moments), (1, "error", []), out)
        for w in words:
            self.assertIn(w, out["error"])

    def test_a_selector_missing_on_one_option_is_an_error_naming_it(self):
        self.assert_refused(self.ask_section(long_page("table"), long_page("cards", sid="subscriptions"), "#subs"),
                            '--section "#subs"', "option 2", "b.html")

    def test_a_selector_on_no_option_is_an_error(self):
        self.assert_refused(self.ask_section(long_page("table"), long_page("cards"), "#typo"), '--section "#typo"', "option 1", "option 2")

    def test_a_selector_that_is_not_css_is_an_error(self):
        self.assert_refused(self.ask_section(long_page("table"), long_page("cards"), "#subs !! 9"), "not a valid CSS selector")
        # the browser closes an open bracket by itself, so this one is read as [invalid-css]: valid, and on no option
        self.assert_refused(self.ask_section(long_page("table"), long_page("cards"), "[invalid-css"), '--section "[invalid-css"', "option 1")

    def assert_framed(self, got):
        code, out, win = got
        self.assertEqual((code, out["action"]), (0, "asked"), out)
        shots = win.moments[-1]["card"]["shots"]
        self.assertNotEqual(shots[0], shots[1], "both pictures show the same top of the page")

    def test_a_section_added_after_the_page_loaded_is_waited_for(self):
        self.assert_framed(self.ask_section(long_page("table", delay=400), long_page("cards", delay=400), "#subs"))

    def test_a_section_inside_a_scrolling_shell_is_framed(self):
        self.assert_framed(self.ask_section(long_page("table", shell=True), long_page("cards", shell=True), "#subs"))


if __name__ == "__main__":
    unittest.main()
