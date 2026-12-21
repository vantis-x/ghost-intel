"""Lane 20b: the card never holds the build, never crops, never refuses (the owner, 2026-12-13: "The limit cannot be the software").

  1. a card waits 20 s untouched by default (GHOST_WAIT_S; GHOST_AWAY still works), then the agent goes on with its guess; a mouse resting
     on the card or typing in its note keeps it waiting (card.html, CardWindow.swift)
  2. a card that timed out waits in a list: `ghost-fork waiting` lists it, `waiting --open` shows it again and the late answer goes the usual
     later path; it rests instead of popping straight back up, and a small "N waiting" pill says so (Pill.swift)
  3. every option is drawn whole, scaled to fit (no zoom to the difference); a small change is outlined; the loop-back uses the card's width
  4. Open (key O) on every page option opens its own file or URL; only those, never anything a page asks for
  5. look-alikes are a warning on ask, refine and loopback, as on show; blank pages and byte-identical options are still refused
  6. "Something else": a note sent with no option chosen is an answer (action "note", chosen null)
Fake window and fake model, temp folders, no network. The window tests build the real Swift program and draw OFFSCREEN only.
"""
import contextlib, io, json, os, re, shutil, subprocess, sys, tempfile, time, unittest
from tests.support import patient
from unittest import mock

from tests import support
from tests.support import PROJECT, click_at
from tests.test_lane_19p import ShowBase, Catch
from ghost import cards, focus, fork, window

REPO = support.REPO


def page(words="Money this month", extra=""):
    return ("<html><head><style>body{margin:0;font:16px system-ui}main{padding:40px}</style></head><body><main><h1>%s</h1>"
            "<p>Where it all went in March.</p>%s</main></body></html>" % (words, extra))


AWAY = {"chosen": None, "away": True, "signals": {}}


class TestWaitIsShort(support.HermeticCase):
    """Item 1 (the Python side)."""

    def test_the_default_wait_is_20_seconds_and_both_settings_work(self):
        self.assertEqual(window.away_limit(), 20.0)
        with mock.patch.dict(os.environ, {"GHOST_WAIT_S": "7"}):
            self.assertEqual(window.away_limit(), 7.0)
        with mock.patch.dict(os.environ, {"GHOST_AWAY": "45"}):
            self.assertEqual(window.away_limit(), 45.0)
        with mock.patch.dict(os.environ, {"GHOST_AWAY": "45", "GHOST_WAIT_S": "9"}):
            self.assertEqual(window.away_limit(), 9.0, "the new name wins")

    def test_the_card_page_pauses_while_the_mouse_rests_on_it_or_the_note_has_the_caret(self):
        with open(os.path.join(REPO, "window", "card.html")) as f:
            html = f.read()
        self.assertIn("(IN_WINDOW && over && t - lastInput < KEEP_MS) || t - lastMove < IDLE_MS || noteFocused()", html)
        with open(os.path.join(REPO, "window", "Sources", "App", "CardWindow.swift")) as f:
            sw = f.read()
        self.assertIn("else if inside && clock() - lastTouchAt > 2 && clock() - lastMoveAt < 600", sw, "a resting mouse keeps touching the wait file")


class Base(ShowBase):
    def ask(self, window, paths, **kw):
        return fork.ask(PROJECT, kw.pop("question", "which look"), paths, self.state, runner=window, **kw)


class TestAwayGoesOnAndWaits(Base):
    """Items 1 and 2."""

    def test_every_choosing_card_answers_away_at_once_and_waits_in_the_list(self):
        a, b = self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went"))
        cur = self.write("cur.html", page("Money"))
        t = time.monotonic()
        outs = {"ask": self.ask(Catch(AWAY), [a, b], later_spawner=lambda s, f: None),
                "refine": fork.refine(PROJECT, cur, [a, b], ["Add: words", "Add: more"], self.state, "b1", runner=Catch(AWAY)),
                "loopback": fork.loopback(PROJECT, "Made it bigger", self.state, after=self.write("r.png", support_png()), runner=Catch(AWAY)),
                "satisfied": fork.satisfied(PROJECT, cur, self.state, "b2", runner=Catch(AWAY))}
        self.assertLess(time.monotonic() - t, 30)
        for k, out in outs.items():
            with self.subTest(kind=k):
                self.assertEqual(out["action"], "away", out)
        rows = fork.waiting_list(self.state)
        self.assertEqual(len(rows), 3, "ask, refine and loopback wait in the list (satisfied is kept on its build, as before)")
        for r in rows:
            self.assertEqual(r["project"], PROJECT)
            self.assertTrue(r["question"])
            self.assertIn("ago", r["when"])
            self.assertIn("guess_used", r)
        job = self.state.read_json(fork._later_rel(outs["ask"]["fork_id"]), None)
        self.assertGreater(job["not_before"], time.time() + 60, "an away card rests instead of popping straight back up")

    def test_waiting_command_lists_and_open_answers_through_the_later_path(self):
        a, b = self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went"))
        out = self.ask(Catch(AWAY), [a, b], later_spawner=lambda s, f: None)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fork.main(["waiting", "--project", PROJECT, "--state", self.state.root]), 0)
        got = json.loads(buf.getvalue())
        self.assertEqual([r["fork_id"] for r in got["waiting"]], [out["fork_id"]])
        self.assertIn("waiting --open", got["line"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fork.main(["waiting", "--open", "--state", self.state.root], runner=Catch(click_at(1, cards=2))), 0)
        got = json.loads(buf.getvalue())
        self.assertEqual(got["opened"], [{"fork_id": out["fork_id"], "result": "picked"}])
        picks = fork.later_status(self.state, [out["fork_id"]])["picks"]
        self.assertEqual(len(picks), 1)
        self.assertEqual(fork.waiting_list(self.state), [])

    def test_the_pill_file_counts_what_waits_and_a_test_robot_never_puts_a_pill_up(self):
        a, b = self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went"))
        started = []
        with mock.patch.object(window, "start_pill", lambda: started.append(1)), \
                mock.patch.object(fork, "spawn_later", lambda s, f: None):
            fork.ask(PROJECT, "q", [a, b], self.state, runner=Catch(AWAY), later_spawner=fork.spawn_later)
            with open(window.waiting_file()) as f:
                w = json.load(f)
            self.assertEqual(w["count"], 1)
            self.assertEqual(w["open"][-4:], ["waiting", "--open", "--state", self.state.root])
            self.assertEqual(started, [1])
            os.environ["GHOST_SHOW_CMD"] = "robot"
            fork.ask(PROJECT, "q2", [a, b], self.state, runner=Catch(AWAY), later_spawner=fork.spawn_later)
            self.assertEqual(started, [1], "a test robot window: no pill")

    def test_start_pill_is_off_without_a_built_program_or_with_GHOST_PILL_0(self):
        with mock.patch.object(window, "find", lambda src=None: None):
            self.assertFalse(window.start_pill())
        os.environ["GHOST_PILL"] = "0"
        self.assertFalse(window.start_pill())


def support_png(color=(200, 30, 30)):
    from tests.test_lane_19p import png
    return png(color=color)


class TestWhole(Base):
    """Item 3 (the HTML the window gets)."""

    def test_cards_are_whole_and_a_plan_of_same_is_drawn_not_refused(self):
        same = focus.prepare([page(), page().replace("<main>", "<main><!--x-->")])
        self.assertEqual(len(same), 2)
        js = focus.prepare([page("A"), page("B")])[0]
        self.assertIn("lane 20b: never zoomed in on the change", js)
        self.assertIn("#ghost-outline", js)

    def test_loopback_pages_are_drawn_whole(self):
        with open(os.path.join(REPO, "ghost", "fork.py")) as f:
            src = f.read()
        self.assertIn("pictures=[focus_mod.whole(page)]", src)
        with open(os.path.join(REPO, "window", "card.html")) as f:
            html = f.read()
        self.assertIn("lane 20b: the WHOLE picture, never cropped, across the card's full width", html)


class TestWarnNeverRefuse(Base):
    """Item 5."""

    def test_ask_and_refine_warn_on_look_alikes_and_still_show_them(self):
        a = self.write("a.html", page())
        b = self.write("b.html", page().replace("<main>", "<main><!--only a comment-->"))
        w = Catch(click_at(0, cards=2))
        out = self.ask(w, [a, b])
        self.assertEqual(out["action"], "asked")
        self.assertTrue(out["warnings"])
        self.assertTrue(w.card["warnings"])
        cur = self.write("cur.html", page())
        v = self.write("v.html", page().replace("<main>", "<main><!--v-->"))
        w = Catch(click_at(0, cards=1))
        out = fork.refine(PROJECT, cur, [v], ["Change: nothing you can see"], self.state, "b1", runner=w)
        self.assertEqual(out["action"], "asked")
        self.assertTrue(out["warnings"])
        self.assertIn("current page", " ".join(w.card["warnings"]))

    def test_real_harm_is_still_refused_before_any_window(self):
        a = self.write("a.html", page())
        twin = self.write("twin.html", page())
        blank = self.write("blank.html", "<html><body> <div></div> </body></html>")
        for paths, why in (([a, twin], "byte for byte"), ([a, blank], "draw blank"), ([a, os.path.join(self.tmp, "nope.html")], "cannot read"),
                           ([a, self.write("e.html", " \n")], "empty")):
            with self.subTest(why=why):
                w = Catch(click_at(0, cards=2))
                with self.assertRaises(fork.ForkError) as e:
                    self.ask(w, paths)
                self.assertIn(why, str(e.exception))
                self.assertEqual(w.calls, 0)
        cur = self.write("cur.html", page())
        with self.assertRaises(fork.ForkError) as e:
            fork.refine(PROJECT, cur, [self.write("same.html", page())], ["Same"], self.state, "b1", runner=Catch(click_at(0, cards=1)))
        self.assertIn("current page byte for byte", str(e.exception))

    def test_loopback_warns_when_the_before_and_after_are_the_same(self):
        pic = self.write("r.png", support_png())
        w = Catch({"chosen": 1, "ms_to_pick": 100, "signals": {}})
        out = fork.loopback(PROJECT, "Made it bigger", self.state, after=pic, before=pic, runner=w)
        self.assertEqual(out["warnings"], ["the before and the after look the same"])
        self.assertEqual(w.card["warnings"], ["the before and the after look the same"])


class TestOpen(Base):
    """Item 4 (what each option may open)."""

    def test_page_options_carry_their_own_file_and_pictures_carry_none(self):
        a, b = self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went"))
        w = Catch(click_at(0, cards=2))
        self.ask(w, [a, b])
        self.assertEqual(sorted(c["open"] for c in w.card["choices"]), sorted([a, b]))
        w = Catch(click_at(0, cards=2))
        self.show(w, [self.write("p.png", support_png()), a])
        opens = [c.get("open") for c in w.card["choices"]]
        self.assertEqual(sorted(o for o in opens if o), [a])
        cur = self.write("cur.html", page())
        w = Catch({"chosen": None, "done": True, "signals": {}})
        fork.satisfied(PROJECT, cur, self.state, "b9", runner=w)
        self.assertEqual([c["open"] for c in w.card["choices"]], [cur])
        w = Catch({"chosen": 1, "ms_to_pick": 100, "signals": {}})
        with mock.patch.object(fork, "_as_picture", lambda where, tmp, name: self.write(name + ".png", support_png())):
            fork.loopback(PROJECT, "Bigger", self.state, after="http://localhost:3102/", before=cur, runner=w)
        self.assertEqual(w.card["details"]["open"], {"after": "http://localhost:3102/", "before": cur})


class TestSomethingElse(Base):
    """Item 6."""

    NOTE = {"chosen": None, "none": True, "note": "make the title much bigger", "ms_to_pick": 100, "signals": {"note_only": True}}

    def test_a_note_alone_is_an_answer_of_its_own(self):
        a, b = self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went"))
        out = self.ask(Catch(self.NOTE), [a, b])
        self.assertEqual((out["action"], out["chosen"], out["note"]), ("note", None, "make the title much bigger"))
        row = [r for r in self.state.read_jsonl(fork.FORKS) if r.get("event") == "fork"][-1]
        self.assertEqual(row["action"], "note")
        out = fork.loopback(PROJECT, "Bigger", self.state, after=self.write("r.png", support_png()), runner=Catch(self.NOTE))
        self.assertEqual((out["action"], out["closed"]), ("note", False))
        self.assertIn("apply the note", out["why"])
        plain_none = dict(self.NOTE, signals={})
        self.assertEqual(self.ask(Catch(plain_none), [a, b])["action"], "none", "a note on None of these is still none")

    def test_the_card_says_something_else(self):
        with open(os.path.join(REPO, "window", "card.html")) as f:
            html = f.read()
        self.assertIn("<span class=\"cap\">tab</span>Something else", html)
        self.assertNotIn("<span class=\"cap\">tab</span>Add a note", html)


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc to build the window")
class TestWindow(unittest.TestCase):
    """Items 2, 3, 4 and 6 in the real card page and window program, offscreen."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.bin = os.path.join(cls.dir, "ghost")
        subprocess.run(["bash", os.path.join(REPO, "window", "build.sh"), cls.bin], check=True, capture_output=True, timeout=patient(600))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_bin(self, *args):
        r = subprocess.run([self.bin] + list(args), capture_output=True, text=True, timeout=patient(90))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip().splitlines()[-1]

    def card_eval(self, spec, first, then):
        m = {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": spec}
        paths = []
        for name, text in (("m.json", json.dumps(m)), ("first.js", first), ("then.js", then)):
            paths.append(os.path.join(self.dir, name))
            with open(paths[-1], "w") as f:
                f.write(text)
        return json.loads(self.run_bin("card-eval", "--moment", paths[0], "--first", paths[1], "--then", paths[2]))

    def test_open_opens_only_what_the_card_was_built_with(self):
        self.assertEqual(self.run_bin("card-open-selfcheck"), "open ok")

    def test_a_page_card_has_open_and_something_else_and_o_posts_open_not_a_pick(self):
        card = cards.build("taste", "Which look", "shop", choices=["Calm", "Bold"])
        spec = cards.window_card(card, [0, 1], pages=[page("A"), page("B")], extra={"opens": ["/tmp/a.html", "/tmp/b.html"],
                                                                                   "alike": [[0, 1]]})
        out = self.card_eval(spec, "window.__posts=window.__ghostSpy=[];"
                             "var r=document.querySelector('[data-choice=\"1\"]').getBoundingClientRect(); window.GHOST.mouse(r.x+20,r.y+20,true);"
                             "window.__o = window.GHOST.press('o'); 0",
                             "JSON.stringify({o: window.__o, posts: window.__posts.filter(function(m){return m.type!=='touch'&&m.type!=='size'}),"
                             " opens: document.querySelectorAll('[data-open]').length, note: document.querySelector('[data-note-open]').textContent,"
                             " warn: !!document.querySelector('[data-warn]')})")
        self.assertTrue(out["o"])
        self.assertEqual(out["posts"], [{"type": "open", "url": "/tmp/b.html"}], "O opens the hovered card and answers nothing")
        self.assertEqual(out["opens"], 2)
        self.assertIn("Something else", out["note"])
        self.assertTrue(out["warn"], "a look-alike is a CHECK line on a taste card too")

    def test_a_note_sent_alone_answers_with_note_only(self):
        card = cards.build("taste", "Which look", "shop", choices=["Calm", "Bold"])
        spec = cards.window_card(card, [0, 1], pages=[page("A"), page("B")])
        out = self.card_eval(spec, "window.__posts=window.__ghostSpy=[];"
                             "window.GHOST.press('tab'); document.querySelector('[data-gnote-in]').value='bigger title';"
                             "document.querySelector('[data-note-send]').click(); 0",
                             "JSON.stringify(window.__posts.filter(function(m){return m.type==='answer'}))")
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["chosen"], out[0]["note"], out[0]["signals"].get("note_only")), (None, "bigger title", True))

    def test_the_loop_back_picture_is_whole_and_full_width(self):
        tall = support_png()
        import base64
        url = "data:image/png;base64," + base64.b64encode(tall).decode()
        card = cards.build("loopback", "Made the title bigger", "shop")
        card["details"].update(before=url, after=url)
        spec = cards.window_card(card, [0, 1])
        crop = self.card_eval(spec, "0", "document.querySelector('[data-compare]').dataset.crop")
        self.assertTrue(crop["whole"])
        self.assertGreater(crop["fw"], 1000, "the picture frame spans the card")

    def test_the_pill_draws_offscreen(self):
        out = os.path.join(self.dir, "pill.png")
        r = subprocess.run([self.bin, "pill-render", "--count", "3", "--out", out, "--size", "1440x900"], capture_output=True, text=True, timeout=patient(60))
        self.assertEqual(r.returncode, 0, r.stderr)
        m = re.search(r"pill (\d+) (\d+) (\d+) (\d+)", r.stderr)
        x, y, w, h = map(int, m.groups())
        self.assertGreater(x + w, 1440 - 40, "top right")
        self.assertLess(y, 80)
        self.assertTrue(os.path.getsize(out) > 1000)

    def test_a_pill_with_nothing_waiting_leaves_at_once(self):
        f = os.path.join(self.dir, "waiting.json")
        with open(f, "w") as fh:
            json.dump({"count": 0, "open": []}, fh)
        r = subprocess.run([self.bin, "pill", "--waiting", f], capture_output=True, text=True, timeout=patient(20))
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- review blockers (outside review, round 1)

FAKE_WIN = """#!/bin/sh
# a stand-in card window: records that it opened, then sits untouched (nobody moves the mouse) until it is stopped
echo "$$ $(date +%s)" >> "$GHOST_TEST_OPENS"
sleep 30
"""


class TestBlocker1NewAsksAlwaysShow(support.HermeticCase):
    """One timeout must never hide new cards: every new live ask opens its window and waits its full wait, whatever the away mark
    says and whatever rests in the queue; a project with a resting card does not touch another project."""

    def setUp(self):
        super().setUp()
        self.opens = os.path.join(self.tmp, "opens.txt")
        win = os.path.join(self.tmp, "win.sh")
        with open(win, "w") as f:
            f.write(FAKE_WIN)
        os.environ.update(GHOST_SHOW_CMD="sh %s" % win, GHOST_TEST_OPENS=self.opens, GHOST_WAIT_S="1", GHOST_PILL="0")

    def n_opens(self):
        return len(open(self.opens).read().splitlines()) if os.path.exists(self.opens) else 0

    def moment(self, project, fid):
        p = os.path.join(self.tmp, fid + ".json")
        with open(p, "w") as f:
            json.dump({"pick_id": fid, "project": project, "question": "q", "card": {"title": "q", "size": "large"}}, f)
        return p

    def rest_a_card(self, project):
        """A timed-out card resting in the queue (a later ticket far in the future), and the away mark set, as after a timeout."""
        import threading
        ready, stop = threading.Event(), threading.Event()

        def hold():
            try:
                with window.turn(project, "resting", kind="later", not_before=time.time() + 3600, wanted=lambda: not stop.is_set()):
                    pass
            except window.Cancelled:
                pass
        t = threading.Thread(target=hold, daemon=True)
        t.start()
        for _ in range(int(100 * support.patient_factor())):
            with window._queue_lock():
                if any(x.get("fork_id") == "resting" for x in window.tickets()):
                    break
            time.sleep(0.02)
        window.mark_away()
        self.addCleanup(lambda: (stop.set(), t.join(support.patient(5))))

    def test_after_a_timeout_the_next_three_live_asks_each_open_and_wait(self):
        self.rest_a_card("shop")
        for i in range(3):
            t = time.monotonic()
            win = fork.default_runner(self.moment("shop", "live%d" % i), 30)
            took = time.monotonic() - t
            self.assertTrue(win.get("away") and win.get("open"), win)          # its own window went untouched for the wait
            self.assertGreaterEqual(took, 0.9, "the ask skipped its window (returned in %.2f s)" % took)
            self.assertEqual(self.n_opens(), i + 1, "the window never opened")

    def test_a_resting_card_in_one_project_does_not_touch_another(self):
        self.rest_a_card("shop")
        t = time.monotonic()
        win = fork.default_runner(self.moment("blog", "b1"), 30)
        self.assertTrue(win.get("open"), win)
        self.assertGreaterEqual(time.monotonic() - t, 0.9)
        self.assertEqual(self.n_opens(), 1)


class TestBlocker2PillCountIsTrue(Base):
    """The pill's count is derived from the real list every time it changes: every path that closes a waiting card updates it."""

    def setUp(self):
        super().setUp()
        self.a, self.b = self.write("a.html", page("Money this month")), self.write("b.html", page("Where it all went"))

    def count(self):
        with open(window.waiting_file()) as f:
            return json.load(f)["count"]

    def away(self, build=None):
        out = fork.ask(PROJECT, "q", [self.a, self.b], self.state, runner=Catch(AWAY), later_spawner=lambda s, f: None, build=build)
        self.assertEqual(self.count(), len(fork.waiting_list(self.state)))
        return out

    def test_the_count_follows_an_away_answer(self):
        self.away()
        self.assertEqual(self.count(), 1)

    def test_a_finished_build_closes_its_cards_and_the_count(self):
        self.away(build="b1")
        fork.close_build_later(self.state, PROJECT, "b1")
        self.assertEqual(fork.waiting_list(self.state), [])
        self.assertEqual(self.count(), 0)

    def test_coming_back_too_often_closes_the_card_and_the_count(self):
        out = self.away()
        job = self.state.read_json(fork._later_rel(out["fork_id"]), None)
        job["reopens"] = fork.LATER_MAX_REOPENS - 1
        job["why"] = "later"                           # a Decide-later card that keeps coming back
        self.state.write_json(fork._later_rel(out["fork_id"]), job)
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=Catch({"chosen": None, "later": True, "signals": {}})), "gave-up")
        self.assertEqual(self.count(), 0)

    def test_an_expired_card_updates_the_count(self):
        out = self.away()
        job = self.state.read_json(fork._later_rel(out["fork_id"]), None)
        job["created"] = time.time() - fork.LATER_MAX_AGE - 10
        self.state.write_json(fork._later_rel(out["fork_id"]), job)
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=Catch(AWAY)), "expired")
        self.assertEqual(self.count(), 0)

    def test_a_build_that_ends_during_the_background_step_updates_the_count(self):
        out = self.away(build="b2")
        from ghost import builds
        rec = builds.load(self.state, "b2")
        rec["finished"] = True
        builds.save(self.state, "b2", rec)
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=Catch(AWAY)), "build-finished")
        self.assertEqual(self.count(), 0)

    def test_the_refresh_command_rewrites_the_true_count(self):
        self.away()
        window.set_waiting(5, ["x"])                     # a stale file
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fork.main(["waiting", "--refresh", "--state", self.state.root]), 0)
        self.assertEqual(json.loads(buf.getvalue())["count"], 1)
        self.assertEqual(self.count(), 1)
        with open(window.waiting_file()) as f:
            self.assertEqual(json.load(f)["refresh"][-3:], ["--refresh", "--state", self.state.root])

    def test_the_pill_asks_for_the_true_count_before_it_shows_and_on_a_click(self):
        with open(os.path.join(REPO, "window", "Sources", "App", "Pill.swift")) as f:
            sw = f.read()
        self.assertIn("let first = Pill.refresh(file)", sw)
        self.assertIn("let w = Pill.refresh(file)", sw)


class TestDecidedForYou(support.ForkBase):
    """Lane 20c's line, wired here: an ask answered alone from memory says what was decided and how to undo THAT fork."""

    def test_an_act_carries_its_decided_line_with_its_own_fork_id_and_the_undo_works(self):
        from tests.support import FakeWindow
        self.set_sure(99, evidence=20)
        self.seed_record(99, 8)
        out = self.ask(FakeWindow(click_at(0)))
        self.assertEqual(out["action"], "act")
        fid = out["fork_id"]
        self.assertTrue(out["decided"].startswith("Decided for you: "), out["decided"])
        self.assertTrue(out["decided"].endswith("Undo: ghost-fork undo --fork-id %s" % fid), out["decided"])
        self.assertIn(out["decided"], out["why"])
        argv = out["decided"].split("Undo: ghost-fork ", 1)[1].split()           # the command it names, run as named
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fork.main(argv + ["--state", self.state.root]), 0, buf.getvalue())
        got = json.loads(buf.getvalue())
        self.assertNotEqual(got.get("action"), "error", got)
        self.assertEqual(got.get("fork_id", fid), fid)
        self.assertTrue(any(r.get("event") == "undo" and r.get("fork_id") == fid for r in self.state.read_jsonl(fork.FORKS)),
                        "the undo it names did not undo this fork")
