"""Lane 11, "kill the change loop" (the author's first customer-style build, 2026-12-11).

  - text choices are shown IN the page, framed on the part that differs, the changed words marked (ghost/focus.py)
  - options a person could not tell apart are refused before anything is shown (lane 20b: now a warning, they are shown whole)
  - the fork plan asks about every kind of choice in a build, skips what the intent page settles, groups to stay under a ceiling,
    and offers the person's usual as ONE option when the shared memory has one (ghost/builds.py)
  - after the build: "Satisfied with this?", then refine rounds on the current page until "This is it", then one finish line
Fake window and fake model only; the one browser check is skipped when no headless shell is installed.
"""
import html as html_mod, json, os, re, subprocess, unittest
from tests.support import patient

from tests import support
from tests.support import ForkBase, FakeWindow, PROJECT, click_at
from ghost import builds, focus, fork, memory, see

SHELL = see.headless_shell()     # looked up once, from the real home folder (the tests run with a temp HOME)

PAGE = ("<!doctype html><html><head><meta charset='utf-8'><title>Alex</title><style>body{font:16px system-ui;margin:0}"
        "main{padding:40px}section{margin:0 0 300px}</style></head><body><main><section><h1>%s</h1><p>Where your money went in March.</p>"
        "</section><section id='tx'><h2>Transactions</h2><p>%s</p></section></main></body></html>")


def page(head="Money this month", tx="All your spending, newest first."):
    return PAGE % (head, tx)


import contextlib, socket


@contextlib.contextmanager
def mock_urlopen_guard(outside):
    """Any connection to a host that is not this machine is recorded and refused."""
    real = socket.create_connection

    def guard(addr, *a, **k):
        if addr[0] not in ("127.0.0.1", "localhost", "::1"):
            outside.append(addr)
            raise OSError("test: an outside connection was attempted")
        return real(addr, *a, **k)
    socket.create_connection = guard
    try:
        yield
    finally:
        socket.create_connection = real


def done_answer(**extra):
    return dict(click_at(None, cards=2), none=False, done=True, **extra)


class TestInPage(support.HermeticCase):
    """Item 2: a wording fork is the real page with that wording in place, framed on the words that differ."""

    def test_wording_fork_marks_only_the_changed_words(self):
        a, b = page("Money this month"), page("Where it all went")
        p = focus.plan([a, b])
        self.assertEqual(p.verdict, "local")
        out = focus.prepare([a, b])
        self.assertIn('<mark class="ghost-diff">Money this month</mark>', out[0])
        self.assertIn('<mark class="ghost-diff">Where it all went</mark>', out[1])
        for o in out:
            self.assertEqual(o.count("ghost-diff\">"), 1)             # one run of marked words, nothing else on the page
            self.assertIn("Where your money went in March.", o)       # the rest of the page is untouched, in place
            self.assertIn("__ghostHover", o)                          # the window can ask for the full page
            self.assertTrue(o.index("<style>") < o.index("</head>"))

    def test_a_layout_change_flags_the_element_and_a_stylesheet_change_shows_the_whole_page(self):
        a = page()
        b = a.replace("<section id='tx'>", "<section id='tx' style='display:grid;grid-template-columns:1fr 1fr'>")
        self.assertIn("<section id='tx' style='display:grid;grid-template-columns:1fr 1fr' data-ghost-diff>", focus.prepare([a, b])[1])
        c = a.replace("font:16px system-ui", "font:16px Georgia")
        self.assertEqual(focus.plan([a, c]).verdict, "wide")
        self.assertNotIn("ghost-diff\"", focus.prepare([a, c])[1])

    def test_near_identical_options_are_refused_before_anything_is_shown(self):
        """Lane 20b: the plan still says "same"; the cards are drawn whole and the caller warns (never refuses)."""
        a = page()
        for b, why in ((a.replace("<main>", "<main>  \n "), "whitespace"), (a.replace("<main>", "<main><!-- v2 -->"), "a comment"),
                       (a.replace("<title>Alex</title>", "<title>Alex 2</title>"), "the tab title"), (a, "the same page")):
            with self.subTest(why):
                self.assertEqual(focus.plan([a, b]).verdict, "same")
                self.assertEqual(len(focus.prepare([a, b])), 2)
                warn = ([], [])
                if b != a:
                    fork._display([a, b], ["/x/a.html", "/x/b.html"], warn=warn)
                    self.assertTrue(warn[1], "said as a warning")
                else:
                    with self.assertRaises(fork.ForkError):                # byte for byte the same: still refused
                        fork._display([a, b], ["/x/a.html", "/x/b.html"])

    def test_a_refine_variant_is_marked_against_the_current_page(self):
        cur = page()
        add = cur.replace("<h2>Transactions</h2>", "<div class='banner'>Taxes due April 15</div><h2>Transactions</h2>")
        out = focus.prepare([add], ref=cur, labels=["Add: a due-date banner"])[0]
        self.assertIn("<div class='banner' data-ghost-diff>", out)
        self.assertIn("ghost-diff\">Taxes due April 15</mark>", out)
        self.assertNotIn("ghost-diff\">Money", out)                   # what did not change is not marked
        self.assertIn('"Add: a due-date banner"', out)
        rem = cur.replace("<p>Where your money went in March.</p>", "")
        self.assertIn("data-ghost-gap", focus.prepare([rem], ref=cur)[0])   # a removal marks the spot where it was
        self.assertEqual(len(focus.prepare([cur.replace("<main>", "<main> ")], ref=cur)), 1)   # lane 20b: drawn whole; the caller warns

    def test_a_big_page_is_framed_in_well_under_a_second(self):
        import time
        rows = "".join("<p>Item %d, groceries, $%d.00</p>" % (i, i) for i in range(2000))
        big = page().replace("</main>", rows + "</main>")
        opts = [big.replace("Money this month", h).replace("Item 1500,", "Item 1500 %s," % h) for h in ("A", "B b", "C c c", "D")]
        t = time.monotonic()
        out = focus.prepare(opts)
        self.assertLess(time.monotonic() - t, 2.0)                      # was 43 s before the common start and end were cut off
        self.assertEqual(out[1].count('ghost-diff">'), 2)

    def test_a_refine_round_refuses_two_variants_that_are_the_same_as_each_other(self):
        cur = page()
        v = cur.replace("Money this month", "March")
        self.assertEqual(focus.plan([v, v], ref=cur).verdict, "same")
        self.assertEqual(focus.plan([v, v.replace("<main>", "<main> <!-- b -->")], ref=cur).verdict, "same")   # same to the eye
        self.assertEqual(focus.plan([v, cur.replace("Money this month", "April")], ref=cur).verdict, "local")
        with self.assertRaises(fork.ForkError):
            fork._display([v, v], ["/x/a.html", "/x/b.html"], ref=cur)     # byte for byte the same: still refused (lane 20b)

    def test_a_label_cannot_break_out_of_its_script(self):
        out = focus.prepare([page(), page("B")], labels=["</script><b>x", None])[0]
        self.assertNotIn("</script><b>x", out)

    @unittest.skipUnless(SHELL, "no headless shell installed: the in-browser check needs one")
    def test_in_a_real_browser_the_card_is_zoomed_on_the_changed_words(self):
        """Lane 20b: no longer zoomed. The whole page is drawn, scaled to fit, the changed words outlined on it."""
        a, b = page("Money this month"), page("Where it all went")
        for i, o in enumerate(focus.prepare([a, b])):
            probe = o.replace("</body>", "<script>setTimeout(function(){document.title=JSON.stringify({s:window.__ghostState,"
                              "m:document.querySelector('mark.ghost-diff').getBoundingClientRect(),o:!!document.getElementById('ghost-outline')})},400)</script></body>")
            path = os.path.join(self.tmp, "p%d.html" % i)
            with open(path, "w") as f:
                f.write(probe)
            r = subprocess.run([SHELL, "--disable-gpu", "--hide-scrollbars", "--window-size=1280,800",
                                "--user-data-dir=" + os.path.join(self.tmp, "prof%d" % i), "--virtual-time-budget=2000", "--dump-dom",
                                "file://" + path], capture_output=True, text=True, timeout=patient(60))
            got = json.loads(html_mod.unescape(re.search(r"<title>(.*?)</title>", r.stdout, re.S).group(1)))
            self.assertFalse(got["s"]["focused"])
            self.assertTrue(got["s"]["whole"])
            self.assertLessEqual(got["s"]["zoom"], 1)                         # the whole page, never zoomed in
            self.assertTrue(got["o"], "the change is outlined")
            m = got["m"]
            self.assertTrue(0 <= m["left"] and m["right"] <= 1280 and 0 <= m["top"] and m["bottom"] <= 800, m)   # in view on the card


@unittest.skipUnless(SHELL and __import__("shutil").which("sips"), "drawing needs the headless shell and sips")
class TestDrawnAtCardSize(support.HermeticCase):
    """The check the HTML cannot do: options that differ in the code but look the same at card size. Lane 20b: a warning, never a
    refusal (the cards are drawn whole now, so a 1 px nudge on a page taller than the card is no longer reliably "the same")."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL

    def test_a_1px_nudge_and_a_color_one_step_off_are_refused_and_real_changes_pass(self):
        from ghost import cardcheck
        base = page()
        nudge = base.replace("main{padding:40px}", "main{padding:40px;padding-top:41px}")
        tint = base.replace("margin:0}", "margin:0;color:#010101}")
        for other, want_same in ((tint, True), (page("Where it all went"), False),
                                 (base.replace("font:16px system-ui", "font:16px Georgia"), False)):
            got = cardcheck.check(focus.prepare([base, other]))
            self.assertEqual(got is not None, want_same, other[:0] or got)

    def test_fork_ask_refuses_them_before_the_window(self):
        """Lane 20b: warned, and shown."""
        a = os.path.join(self.tmp, "a.html"); b = os.path.join(self.tmp, "b.html")
        open(a, "w").write(page()); open(b, "w").write(page().replace("margin:0}", "margin:0;color:#010101}"))
        warn = ([], [])
        self.assertEqual(len(fork._display([open(a).read(), open(b).read()], [a, b], warn=warn)), 2)
        self.assertIn("look nearly the same at card size", warn[1][0])

    def test_a_refine_variant_that_changes_nothing_visible_is_refused(self):
        cur = page()
        warn = ([], [])
        fork._display([cur.replace("margin:0}", "margin:0;color:#010101}")], ["/x/v.html"], ref=cur, warn=warn)   # lane 20b: warned
        self.assertIn("the current page", warn[1][0])
        self.assertTrue(fork._display([cur.replace("Money this month", "March")], ["/x/v.html"], ref=cur))
        self.assertTrue(fork._display([cur.replace("went in March.", "went in march.")], ["/x/v.html"], ref=cur))   # one letter shows
        low = cur.replace("</main>", "<p>Taxes due April 15</p></main>")         # below the first screen (the sections are 300 px apart)
        self.assertTrue(fork._display([low], ["/x/v.html"], ref=cur))

    def test_a_refine_round_draws_its_variants_against_each_other_too(self):
        from ghost import cardcheck
        cur = page()
        v = cur.replace("Money this month", "March")
        tint = v.replace("margin:0}", "margin:0;color:#010101}")           # the same as v to the eye
        framed = lambda vs: (focus.prepare(vs, ref=cur), [focus.prepare([cur], ref=x)[0] for x in vs])
        got = cardcheck.check(*framed([v, tint]))
        self.assertEqual(got[:2], (0, 1))
        self.assertIsNone(cardcheck.check(*framed([v, cur.replace("Money this month", "April")])))
        warn = ([], [])
        fork._display([v, tint], ["/x/a.html", "/x/b.html"], ref=cur, warn=warn)    # lane 20b: warned, shown
        self.assertIn([0, 1], warn[0])

    def test_a_change_low_on_a_long_page_is_seen(self):
        """Outside review: a footer change on a 25 x 200 px page was refused as 0 pixels, because whole pages were drawn only so far."""
        long_page = page().replace("</main>", "".join("<section style='height:200px'>Row %d</section>" % i for i in range(25)) +
                                   "<footer>Made by Alex</footer></main>")
        v = long_page.replace("Made by Alex", "Made by Alex Rivera, 2026")
        self.assertTrue(fork._display([v], ["/x/v.html"], ref=long_page))

    def test_off_switch(self):
        from ghost import cardcheck
        os.environ["GHOST_CARD_CHECK"] = "0"
        with self.assertRaises(cardcheck.Skip):
            cardcheck.check([page(), page("B")])


class TestForkUsesIt(ForkBase):
    def write(self, name, text):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as f:
            f.write(text)
        return p

    def test_the_window_gets_the_framed_cards_and_learning_keeps_the_options_as_given(self):
        files = [self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went"))]
        w = FakeWindow(lambda html: click_at(0, cards=2))
        self.ask(w, files=files)
        self.assertTrue(all("ghost-diff" in h for h in w.shown[0]))
        row = [r for r in self.state.read_jsonl(fork.FORKS) if r.get("event") == "fork"][-1]
        self.assertEqual(sorted(row["options"]), sorted([page("Money this month"), page("Where it all went")]))   # unmarked

    def test_a_fork_that_would_look_the_same_is_refused_and_nothing_is_saved(self):
        """Lane 20b: shown with a warning; only byte-identical options are refused, and then nothing is saved."""
        files = [self.write("a.html", page()), self.write("b.html", page().replace("<main>", "<main><!--b-->"))]
        w = FakeWindow(lambda html: click_at(0, cards=2))
        out = self.ask(w, files=files)
        self.assertIn("look the same", " ".join(out["warnings"]))
        self.assertEqual(w.calls, 1)
        twins = [self.write("c.html", page()), self.write("d.html", page())]
        before = len(self.state.read_jsonl(fork.FORKS))
        with self.assertRaises(fork.ForkError) as e:
            self.ask(FakeWindow(lambda html: click_at(0, cards=2)), files=twins)
        self.assertIn("byte for byte", str(e.exception))
        self.assertEqual(len(self.state.read_jsonl(fork.FORKS)), before)

    def test_your_usual_is_one_quietly_labelled_option_and_a_repeat_pick_is_recorded(self):
        files = [self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went")),
                 self.write("c.html", page("March, at a glance"))]
        for pick, again in ((1, True), (0, False)):
            w = FakeWindow(lambda html, pick=pick: click_at(html.index(next(h for h in html if fork.USUAL_LABEL in h)) if again
                                                             else next(i for i, h in enumerate(html) if fork.USUAL_LABEL not in h), cards=3))
            out = fork.ask(PROJECT, "the headline", files, self.state, runner=w, show={"usual": 1})
            self.assertEqual(sum(fork.USUAL_LABEL in h for h in w.shown[0]), 1)       # exactly ONE card says it is the usual
            self.assertEqual(out["usual_picked"], again)
            row = [r for r in self.state.read_jsonl(fork.FORKS) if r.get("event") == "fork"][-1]
            self.assertEqual(row["usual"], 1)
            self.assertEqual(self.learned[-1]["chosen"], out["chosen"])          # learned like any pick
        with self.assertRaises(fork.ForkError):
            fork.ask(PROJECT, "q", files, self.state, runner=w, show={"usual": 7})

    def test_your_usual_is_always_shown_even_when_the_gate_shows_a_subset(self):
        self.set_sure(99, evidence=8)                                        # a sharp call: the gate shows 2 of 4
        for usual in range(4):
            w = FakeWindow(lambda html: click_at(0, cards=2))
            out = fork.ask(PROJECT, "the headline", self.files, self.state, runner=w, show={"usual": usual})
            order = self.state.read_jsonl("shown.jsonl")[-1]["display_order"]
            self.assertLess(len(order), 4)                                   # a subset was shown (the gate may widen it as clicks come in)
            self.assertIn(usual, order)                                      # the favorite is never the one left out
            self.assertEqual(sum(fork.USUAL_LABEL in h for h in w.shown[0]), 1)
            self.assertEqual(out["usual_picked"], out["chosen"] == usual)

    def test_usual_picked_is_only_said_when_the_usual_was_shown(self):
        row, order = {"usual": 3}, [0, 1]
        self.assertNotIn("usual_picked", fork._usual_answer(row, order, 0))
        self.assertEqual(fork._usual_answer({"usual": 1}, order, 1), {"usual_picked": True})

    def test_your_usual_is_labelled_on_text_options_too(self):
        files = [self.write("a.txt", "Money this month"), self.write("b.txt", "Where it all went")]
        w = FakeWindow(lambda html: click_at(0, cards=2))
        fork.ask(PROJECT, "the headline", files, self.state, runner=w, show={"usual": 0})
        self.assertEqual(sum(fork.USUAL_LABEL in h for h in w.shown[0]), 1)


def line(i, text, held=4):
    l = memory.new_line("S%d" % i, "x", "other", "s%d" % i, 1)
    l.update(text=text, held=float(held), broke=0.0)
    return l


class TestPlan(support.HermeticCase):
    """Item 3: a fork for every kind of choice a person would otherwise send back."""

    def setUp(self):
        super().setUp()
        from ghost.state import State
        self.state = State(os.path.join(self.tmp, "ghost_state"))

    def put(self, rel, lines):
        self.state.write_json(rel, {"lines": lines, "next": len(lines) + 1, "pick_no": 5, "learned": []})

    def kinds(self, out):
        return [k for f in out["forks"] for k in f["kinds"]]

    def test_the_count_grows_with_the_sections(self):
        small = builds.plan(self.state, "alex", "b1", sections=["summary"])
        big = builds.plan(self.state, "alex", "b2", sections=["summary", "transactions table", "subscriptions", "taxes"])
        lay = lambda out: [f for f in out["forks"] if f.get("section")]
        self.assertEqual((len(lay(small)), len(lay(big))), (1, 4))             # one layout fork per major section
        self.assertIn("charts", self.kinds(big))                 # a data section brings the chart and data display choice
        self.assertNotIn("charts", self.kinds(small))
        self.assertIn("the overall look (brand color and type)", big["forks"][0]["question"])   # small related choices grouped

    def test_firm_project_lines_skip_their_fork_and_unsure_lines_do_not(self):
        # lane 33: a project line settles only when it answers the whole choice (builds.answers): his, in the right area, its `where`
        # the choice itself. These two do; a word of the kind alone ("Dark ... color") no longer settles anything.
        self.put("lean/alex.json", [dict(line(1, "Dark background, one blue accent color"), where="colors across the site", area="look",
                                         n_held=1),
                                    dict(line(2, "Transactions as a dense table, no cards"), where="the transactions section",
                                         area="layout", n_held=1),
                                    line(3, "Serif headings", held=0)])
        out = builds.plan(self.state, "alex", "b", sections=["summary", "transactions"])
        by = {d["kind"]: d["by"] for d in out["decided"]}
        self.assertEqual(by.get("brand-color"), "intent page")
        self.assertEqual(by.get("layout:transactions"), "intent page")
        self.assertIn("type", self.kinds(out))                   # "Serif headings" is unsure (never held): still asked
        self.assertNotIn("brand-color", self.kinds(out))

    def test_the_request_can_settle_a_kind_and_a_bad_kind_is_refused(self):
        out = builds.plan(self.state, "alex", "b", sections=["summary"], given=["headlines", "layout:summary"])
        self.assertEqual({d["kind"] for d in out["decided"]}, {"headlines", "layout:summary"})
        with self.assertRaises(ValueError):
            builds.plan(self.state, "alex", "b", given=["vibes"])

    def test_every_kind_is_recognised_in_an_intent_line(self):
        samples = {"brand-color": "Warm palette with a rust accent", "type": "Inter for body text, mono for numbers",
                   "motion": "No entrance animations, short hover transitions", "layout": "Two column grid with airy spacing",
                   "headlines": "Headlines in plain words, no jokes", "marketing": "Call to action says Start free",
                   "imagery": "Line icons, never emoji", "charts": "Bar charts over pie charts", "code": "Empty state explains the next step"}
        self.assertEqual(set(samples), set(builds.KINDS))
        for kind, text in samples.items():
            self.assertTrue(builds.about(text, kind), kind)

    def test_the_ceiling_holds_with_many_sections_and_every_kind(self):
        secs = ["s%d chart" % i for i in range(12)]
        out = builds.plan(self.state, "alex", "b", sections=secs, kinds=list(builds.KINDS))
        self.assertLessEqual(len(out["forks"]), builds.CEILING)
        covered = " ".join(f.get("section", "") for f in out["forks"])
        self.assertTrue(all(s in covered for s in secs))           # grouped, never dropped
        ch = builds.plan(self.state, "alex", "c", new=False, kinds=["headlines", "motion", "imagery", "code"], sections=["summary", "taxes"])
        self.assertLessEqual(len(ch["forks"]), builds.CEILING_CHANGE)
        self.assertIn("summary", json.dumps(ch["forks"]))           # merged to stay under the ceiling, never dropped
        self.assertIn("taxes", json.dumps(ch["forks"]))

    def test_a_change_gets_a_layout_fork_for_every_section_it_names(self):
        ch = builds.plan(self.state, "alex", "c", new=False, sections=["summary", "taxes"])
        self.assertEqual([f.get("section") for f in ch["forks"]], ["summary", "taxes"])

    def test_kinds_layout_without_sections_asks_about_the_page_layout(self):
        out = builds.plan(self.state, "alex", "c", new=False, kinds=["layout"])
        self.assertEqual([f["question"] for f in out["forks"]], ["how the page is laid out"])
        out = builds.plan(self.state, "alex", "d", new=False, kinds=["layout"], sections=["summary"])
        self.assertEqual([f.get("section") for f in out["forks"]], ["summary"])      # per section, not twice

    def test_unrelated_lines_never_settle_a_kind(self):
        """Bare substrings used to match: "sidebar" settled charts, "stable" tables, "prototype" type, "whitespace" white."""
        never = {"charts": ["Keep the sidebar narrow", "Ship only stable builds", "Barely any copy"],
                 "type": ["Prototype first, polish later", "Types are checked in CI"],
                 "brand-color": ["Generous whitespace between sections", "Colorful language is fine"],
                 "layout": ["Use the credit card name as the title", "A section about taxes"],
                 "code": ["Default currency is USD", "Sort code goes on the invoice", "Filter coffee for the team"],
                 "headlines": ["Copyright line in the footer"], "marketing": ["Offer letters go to HR"],
                 "imagery": ["Iconic is overused"], "motion": ["Emotional tone is warm"]}
        for kind, lines in never.items():
            for text in lines:
                self.assertFalse(builds.about(text, kind), (kind, text))
        self.put("lean/alex.json", [line(1, "Keep the sidebar narrow"), line(2, "Prototype first, polish later"),
                                    line(3, "Generous whitespace between sections")])
        out = builds.plan(self.state, "alex", "b", sections=["summary", "spending chart"])
        self.assertEqual(out["decided"], [])                       # nothing silently skipped
        self.assertTrue({"brand-color", "type", "charts"} <= set(self.kinds(out)))

    def test_a_favorite_shared_across_projects_is_offered_not_imposed(self):
        self.put("sheet.json", [line(1, "Inter font for everything")])          # the general layer: shared across projects
        out = builds.plan(self.state, "new-project", "b", sections=["hero"])
        look = next(f for f in out["forks"] if "type" in f["kinds"])
        self.assertEqual(look.get("usual"), "Inter font for everything")      # asked, with the usual as one option
        self.assertFalse(any(d["kind"] == "type" for d in out["decided"]))
        self.assertEqual(builds.usual(self.state, "new-project", "motion"), None)

    def test_two_writers_never_drop_a_round_or_a_check(self):
        import threading
        from ghost.state import State
        start = threading.Barrier(8)

        def writer(k):
            st = State(self.state.root)                      # its own State, like another process: only the file lock is shared
            start.wait()
            for i in range(15):
                (builds.record_round if k % 2 else builds.record_check)(st, "race", {"k": k, "i": i, "action": "none", "at": 1.0})
        ts = [threading.Thread(target=writer, args=(k,)) for k in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        rec = builds.load(self.state, "race")
        self.assertEqual((len(rec["rounds"]), len(rec["checks"])), (60, 60))

    def test_the_plan_is_saved_on_the_build(self):
        builds.plan(self.state, "alex", "Alex build #1", sections=["summary"])
        self.assertEqual(builds.load(self.state, "Alex build #1")["plan"]["sections"], ["summary"])


class TestAfterTheBuild(ForkBase):
    """Items 4 and 5: "Satisfied with this?", refine rounds on the current page until "This is it", one finish line."""

    def setUp(self):
        super().setUp()
        self.cur = os.path.join(self.tmp, "index.html")
        with open(self.cur, "w") as f:
            f.write(page())
        self.vars = []
        for i, (old, new) in enumerate((("<h2>Transactions</h2>", "<div>Taxes due April 15</div><h2>Transactions</h2>"),
                                        ("Money this month", "March, at a glance"),
                                        ("<p>Where your money went in March.</p>", ""))):
            p = os.path.join(self.tmp, "v%d.html" % i)
            with open(p, "w") as f:
                f.write(page().replace(old, new))
            self.vars.append(p)
        self.labels = ["Add: a due-date banner", "Wording: a shorter headline", "Remove: the intro line"]

    def test_satisfied_asks_one_plain_question_and_records_the_answer(self):
        seen = {}

        def window(path, timeout):
            seen.update(json.load(open(path)))
            return {"chosen": None, "none": False, "done": True}
        out = fork.satisfied(PROJECT, self.cur, self.state, "b", runner=window)
        self.assertEqual(out["action"], "done")
        self.assertEqual(seen["question"], "Satisfied with this?")
        self.assertEqual((seen["done_label"], seen["none_label"], len(seen["options"])), ("Looks good, ship it", "Keep refining", 1))
        out = fork.satisfied(PROJECT, self.cur, self.state, "b", runner=lambda p, t: {"chosen": 0, "none": False, "note": "more air"})
        self.assertEqual((out["action"], out["note"]), ("refine", "more air"))
        self.assertEqual([c["action"] for c in builds.load(self.state, "b")["checks"]], ["done", "refine"])
        self.assertEqual(self.learned, [])                              # one page is not a choice: nothing learned

    def test_a_bad_build_name_is_refused_before_the_window_opens(self):
        w = FakeWindow(lambda html: done_answer())
        for call in (lambda: fork.satisfied(PROJECT, self.cur, self.state, "###", runner=w),
                     lambda: fork.refine(PROJECT, self.cur, self.vars[:1], self.labels[:1], self.state, "!!!", runner=w)):
            with self.assertRaises(fork.ForkError):
                call()
        self.assertEqual(w.calls, 0)                                         # no click was taken and then lost

    def test_only_a_page_on_this_machine_can_be_shown(self):
        with self.assertRaises(fork.ForkError):
            fork.satisfied(PROJECT, "https://example.com/", self.state, "b", runner=lambda p, t: {})

    def test_refine_rounds_until_this_is_it_with_history_and_learning(self):
        moments = []

        def window(answer):
            def run(path, timeout):
                moments.append(json.load(open(path)))
                return answer(moments[-1])
            return run
        pick_banner = window(lambda m: click_at(next(i for i, o in enumerate(m["options"]) if "due-date" in o["html"]), cards=3))
        r1 = fork.refine(PROJECT, self.cur, self.vars, self.labels, self.state, "b", runner=pick_banner)
        self.assertEqual((r1["action"], r1["round"], r1["label"]), ("asked", 1, "Add: a due-date banner"))
        m1 = moments[-1]
        self.assertEqual(m1["done_label"], "This is it")
        self.assertNotIn("history", m1)                                 # nothing earlier yet
        self.assertTrue(all("ghost-diff" in o["html"] or "data-ghost-gap" in o["html"] for o in m1["options"]))   # change marked
        self.assertEqual(len(self.learned), 1)                          # learned like any fork
        with open(self.cur, "w") as f:                                   # the agent applies the pick: the next round starts from it
            f.write(open(self.vars[0]).read())
        r2 = fork.refine(PROJECT, self.cur, self.vars[1:], self.labels[1:], self.state, "b",
                         runner=window(lambda m: done_answer()))
        self.assertEqual((r2["action"], r2["round"], r2["chosen"]), ("done", 2, None))
        self.assertEqual(moments[-1]["history"], ["1 Add: a due-date banner"])
        self.assertEqual(len(self.learned), 2)                           # "This is it" is learned as none of these changes
        self.assertIsNone(self.learned[-1]["chosen"])
        fin = builds.finish(self.state, PROJECT, "b", self.state.read_jsonl(fork.FORKS))
        self.assertTrue(fin["passed"])
        self.assertEqual(fin["rounds"], 2)
        self.assertIn("review passed after 2 refine rounds", fin["line"])

    def test_an_away_refine_round_is_not_a_finished_round_and_this_is_it_later_finishes_the_build(self):
        # lane 12 outside review #5: "Decide later" on a refine round, then "This is it" when the person is back
        out = fork.refine(PROJECT, self.cur, self.vars[:2], self.labels[:2], self.state, "b",
                          runner=lambda p, t: {"chosen": None, "none": False, "later": True})
        self.assertEqual(out["action"], "away")
        rec = builds.load(self.state, "b")
        self.assertEqual(rec["rounds"], [])                              # no round slot burned, nothing in EARLIER
        self.assertEqual(builds.history(rec), [])
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=lambda p, t: done_answer()), "picked")
        res = fork.later_status(self.state, [out["fork_id"]])["picks"][0]
        self.assertEqual((res["action"], res["chosen"], res["change"]), ("done", None, False))
        self.assertIn("This is it", res["why"])
        self.assertNotIn("redo", res["why"])
        rounds = builds.load(self.state, "b")["rounds"]
        self.assertEqual([(r["round"], r["action"]) for r in rounds], [(1, "done")])
        fin = builds.finish(self.state, PROJECT, "b", self.state.read_jsonl(fork.FORKS))
        self.assertTrue(fin["passed"], fin)

    def test_a_late_refine_pick_is_recorded_as_its_round_with_its_label(self):
        out = fork.refine(PROJECT, self.cur, self.vars[:2], self.labels[:2], self.state, "b",
                          runner=lambda p, t: {"chosen": None, "none": False, "later": True})
        moment = {}

        def pick_banner(path, timeout):
            moment.update(json.load(open(path)))
            return click_at(next(i for i, o in enumerate(moment["options"]) if "due-date" in o["html"]), cards=2)
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=pick_banner), "picked")
        rounds = builds.load(self.state, "b")["rounds"]
        self.assertEqual([(r["round"], r["action"], r["picked_label"]) for r in rounds], [(1, "asked", "Add: a due-date banner")])

    def test_after_an_away_round_the_next_round_gets_the_next_number_and_a_late_answer_to_the_old_one_is_ignored(self):
        # commander check: the away round left no trace, so round 2 was numbered 1 again and a late This is it on the old
        # round passed finish
        away = fork.refine(PROJECT, self.cur, self.vars[:2], self.labels[:2], self.state, "b",
                           runner=lambda p, t: {"chosen": None, "none": False, "later": True})
        self.assertEqual((away["action"], away["round"]), ("away", 1))
        moments = []

        def none_of_these(path, timeout):
            moments.append(json.load(open(path)))
            return {"chosen": None, "none": True}
        r2 = fork.refine(PROJECT, self.cur, self.vars[1:], self.labels[1:], self.state, "b", runner=none_of_these)
        self.assertEqual(r2["round"], 2)                                 # the number moved on
        self.assertIn("Round 2", moments[-1]["question"])
        self.assertNotIn("history", moments[-1])                         # the unanswered round is still not in EARLIER
        self.assertEqual(fork.run_later(self.state, away["fork_id"], runner=lambda p, t: done_answer()), "picked")
        res = fork.later_status(self.state, [away["fork_id"]])["picks"][0]
        self.assertEqual((res["action"], res["change"]), ("superseded", False))
        self.assertIn("later refine round", res["why"])
        self.assertEqual([(r["round"], r["action"]) for r in builds.load(self.state, "b")["rounds"]], [(2, "none")])
        fin = builds.finish(self.state, PROJECT, "b", self.state.read_jsonl(fork.FORKS))
        self.assertFalse(fin["passed"], fin)                             # the old round's This is it does not pass the review
        self.assertEqual(builds.load(self.state, "b").get("pending") or [], [])

    def test_a_variant_needs_a_label_and_the_round_cap_holds(self):
        with self.assertRaises(fork.ForkError):
            fork.refine(PROJECT, self.cur, self.vars[:2], ["only one"], self.state, "b", runner=lambda p, t: done_answer())
        for i in range(builds.ROUND_CAP):
            builds.record_round(self.state, "b", {"round": i + 1, "action": "asked", "picked_label": "x"})
        w = FakeWindow(lambda html: done_answer())
        out = fork.refine(PROJECT, self.cur, self.vars[:1], self.labels[:1], self.state, "b", runner=w)
        self.assertEqual((out["action"], out["capped"], w.calls), ("done", True, 0))

    def test_the_finish_line_counts_what_really_happened(self):
        a = os.path.join(self.tmp, "a.html")
        with open(a, "w") as f:
            f.write(page("Money this month"))
        self.put_firm()
        builds.plan(self.state, PROJECT, "b", sections=["summary"])
        fork.ask(PROJECT, "the headline", [a, self.vars[1]], self.state, runner=FakeWindow(lambda h: click_at(0, cards=2)), build="b")
        fork.ask(PROJECT, "other build", [a, self.vars[1]], self.state, runner=FakeWindow(lambda h: click_at(0, cards=2)))
        fin = builds.finish(self.state, PROJECT, "b", self.state.read_jsonl(fork.FORKS))
        used = " Used from your memory: S1 (dark theme, signal blue accent color)."        # lane 22a: the line that settled the fork
        self.assertEqual(fin["line"], "Ghost Intel: build done. 1 choice asked, 1 decided from your intent page, review NOT done yet." + used)
        fork.satisfied(PROJECT, self.cur, self.state, "b", runner=lambda p, t: {"chosen": None, "done": True})
        fin = builds.finish(self.state, PROJECT, "b", self.state.read_jsonl(fork.FORKS))
        self.assertEqual(fin["line"], "Ghost Intel: build done. 1 choice asked, 1 decided from your intent page, review passed." + used)

    def test_the_last_answer_decides_the_review(self):
        say = lambda a: (lambda p, t: {"chosen": None, "done": a == "done", "none": a != "done"})
        fork.satisfied(PROJECT, self.cur, self.state, "b1", runner=say("done"))
        builds.record_round(self.state, "b1", {"round": 1, "action": "none", "at": 9e12})        # a later round that ended in none
        self.assertFalse(builds.finish(self.state, PROJECT, "b1", [])["passed"])
        builds.record_round(self.state, "b2", {"round": 1, "action": "none", "at": 1.0})
        fork.satisfied(PROJECT, self.cur, self.state, "b2", runner=say("done"))                   # then yes, done
        self.assertTrue(builds.finish(self.state, PROJECT, "b2", [])["passed"])
        builds.record_round(self.state, "b3", {"round": 1, "action": "done", "at": 1.0})
        fork.satisfied(PROJECT, self.cur, self.state, "b3", runner=lambda p, t: {"chosen": 0, "none": False})   # keep refining after
        self.assertFalse(builds.finish(self.state, PROJECT, "b3", [])["passed"])

    def test_the_final_review_can_pick_a_section_to_change_with_a_note(self):
        seen = {}

        def window(path, timeout):
            seen.update(json.load(open(path)))
            return {"chosen": 2, "none": False, "note": "show the tax as a percent too"}
        out = fork.satisfied(PROJECT, self.cur, self.state, "b", runner=window, sections=["Summary=main section:first-child", "Transactions=#tx"])
        self.assertEqual((out["action"], out["section"], out["note"]), ("refine", "Transactions", "show the tax as a percent too"))
        self.assertEqual(len(seen["options"]), 3)                                # the whole page, then each section
        self.assertIn('"Change: Transactions"', seen["options"][2]["html"])
        self.assertIn('"#tx"', seen["options"][2]["html"])
        self.assertEqual(seen["done_label"], "Looks good, ship it")
        self.assertEqual(builds.load(self.state, "b")["checks"][-1]["section"], "Transactions")
        with self.assertRaises(fork.ForkError):
            fork.satisfied(PROJECT, self.cur, self.state, "b", runner=window, sections=["no selector"])
        with self.assertRaises(fork.ForkError):
            fork.satisfied(PROJECT, self.cur, self.state, "b", runner=window, sections=["a=#a", "b=#b", "c=#c", "d=#d"])

    def test_a_localhost_page_that_redirects_off_the_machine_is_refused(self):
        import http.server, threading
        outside = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/away":
                    self.send_response(302); self.send_header("Location", "http://example.invalid/steal"); self.end_headers()
                elif self.path == "/here":
                    self.send_response(302); self.send_header("Location", "/page"); self.end_headers()
                else:
                    body = page().encode()
                    self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        base = "http://127.0.0.1:%d" % srv.server_port
        with mock_urlopen_guard(outside):
            with self.assertRaises(fork.ForkError) as e:
                fork.read_page(base + "/away")
            self.assertIn("example.invalid", str(e.exception))
            html, final = fork.read_page(base + "/here")              # a redirect that stays on this machine is fine
            self.assertIn("Money this month", html)
            self.assertTrue(final.endswith("/page"))
        self.assertEqual(outside, [])

    def test_this_is_it_is_a_plain_none_row_that_every_reader_already_handles(self):
        from ghost import recent, gate
        w = FakeWindow(lambda html: done_answer())
        out = fork.refine(PROJECT, self.cur, self.vars[:2], self.labels[:2], self.state, "b", runner=w)
        self.assertEqual(out["action"], "done")                                 # the agent hears "This is it"
        row = [r for r in self.state.read_jsonl(fork.FORKS) if r.get("event") == "fork"][-1]
        self.assertEqual((row["action"], row["done"], row["chosen"]), ("none", True, None))   # stored as none of these
        rec = [r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"]]
        self.assertEqual(len(rec), 1)                                            # the REAL learn ran (fake model) and wrote its record
        self.assertIsNone(rec[0]["chosen"])
        recent.block(self.state, PROJECT, "anything")                            # the recent-picks reader takes it
        self.assertIsInstance(fork.stats(PROJECT, self.state)["asked"], int)
        with self.assertRaises(fork.ForkError):
            fork.undo(out["fork_id"], None, self.state)                          # undo still refuses anything that was asked

    def test_build_names_match_however_they_are_typed(self):
        a = os.path.join(self.tmp, "a.html")
        with open(a, "w") as f:
            f.write(page("Money this month"))
        fork.ask(PROJECT, "the headline", [a, self.vars[1]], self.state, runner=FakeWindow(lambda h: click_at(0, cards=2)), build="Alex Build #1")
        self.assertEqual(builds.finish(self.state, PROJECT, "alex-build-1", self.state.read_jsonl(fork.FORKS))["asked"], 1)
        self.assertEqual(builds.finish(self.state, PROJECT, "ALEX build 1", self.state.read_jsonl(fork.FORKS))["asked"], 1)

    def test_a_base_address_off_this_machine_is_refused(self):
        with self.assertRaises(fork.ForkError):
            fork._display([page(), page("B")], ["/x/a.html", "/x/b.html"], base="https://cdn.example.com/")
        with self.assertRaises(fork.ForkError):
            fork.satisfied(PROJECT, self.cur, self.state, "b", runner=lambda p, t: {"done": True}, base="http://203.0.113.9/")
        self.assertTrue(fork._display([page(), page("B")], ["/x/a.html", "/x/b.html"], base="http://localhost:8000/"))

    def put_firm(self):
        """A firm line of this project that answers the whole brand color choice (lane 33: builds.answers), so the plan settles it."""
        firm = dict(line(1, "Dark theme, signal blue accent color"), where="colors across the site", area="look", n_held=1)
        self.state.write_json("lean/%s.json" % PROJECT, {"lines": [firm], "next": 2, "pick_no": 5, "learned": []})

    def test_the_command_line_runs_plan_and_finish(self):
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["plan", "--project", PROJECT, "--build", "b", "--sections", "summary", "tax table", "--state", self.state.root])
        self.assertEqual(code, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["action"], "plan")
        self.assertIn("charts", [k for f in out["forks"] for k in f["kinds"]])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fork.main(["finish", "--project", PROJECT, "--build", "b", "--state", self.state.root])
        self.assertTrue(json.loads(buf.getvalue())["line"].startswith("Ghost Intel: build done."))


if __name__ == "__main__":
    unittest.main()
