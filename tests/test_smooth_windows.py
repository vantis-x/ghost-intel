"""Lane 19: the owner's findings from the Alex finance build (2026-12-12 18:02), one short test per finding, plus the popup tour.
The row numbers are the rows of the findings list (handoffs in the workspace, ghost-intel-findings-2026-12-12.md).
Fake model, fake window (Capture) and the card page loaded offscreen: nothing is ever put on screen."""
import base64, json, os, re, shlex, sys, threading, time, unittest
from tests.support import patient_factor
from unittest import mock

from tests.support import REPO, click_at, rated_taste_options
from tests.test_cards import Capture, action_click
from tests.test_card_window import WindowCase, card_moment
from tests.test_wire_every_popup import SHELL, WireBase
from ghost import builds, cards, fork, page as page_mod, tour, window as window_mod


def data_url(path):
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()


def loop_moment(before=None, after=None):
    card = cards.build("loopback", "Widened the subscriptions card", "shop")
    card["details"] = {k: v for k, v in (("before", before), ("after", after)) if v}
    spec = cards.window_card(card, [0, 1])
    return {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": spec}


KEY = "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true}));"


class TestRow6KeysWithoutAClick(WindowCase):
    """Row 6, as lane 19b left it: hover + key works with no click, and the person never answers a card by typing somewhere else.
    The card has the keyboard only while the mouse is on it (and it moved there after the last key press anywhere); it gives the
    keyboard back when the mouse leaves; the page drops every key until the window has told it the keyboard is its own."""

    def test_the_live_window_takes_and_gives_back_the_keyboard_by_where_the_mouse_is(self):
        """The REAL CardLive (its appear(), tick() and click handling), with a panel that records instead of touching the keyboard
        and is never put on screen. Each scene is what the window did, in order. Take the keyboard step out of tick() and this fails."""
        got = json.loads(self.run_bin("card-focus-selfcheck"))
        self.assertEqual((got["can_take_keys_without_a_click"], got["first_click_reaches_page"], got["quiet_s"]), (True, True, 1.0))
        take, give = ["take", "page:focus"], ["page:blur", "give"]
        self.assertEqual(got["scenes"], {
            "not_on_screen_yet_mouse_moves_on_it": [],
            "shown_mouse_elsewhere": [],                         # on show it does NOT take the keyboard
            "shown_under_a_resting_mouse": [],                   # not even when it appears under the mouse
            "mouse_moves_onto_it": take,                         # hover = its keys work, no click
            "mouse_keeps_moving_on_it": [],                      # taken once, not again and again
            "mouse_leaves": give,                                # the keyboard goes back
            "brushed_across_and_out": take + give,
            "typing_elsewhere_mouse_brushes_onto_it": [],        # he is typing: never taken mid-word
            "he_types_on_mouse_resting_on_it": [],               # nor however long he goes on, with pauses
            "typing_stopped_mouse_still_resting": [],            # nor when he stops: the mouse has not moved since his last key
            "then_he_moves_the_mouse_on_it": take,               # a move on the card after the last key = he means the card
            "moved_onto_it_right_after_typing": [],              # under a second since the last key: not yet
            "a_second_after_the_last_key": take,                 # ...then it is his
            "a_click_on_it_while_typing": take,                  # a click is always meant
            "note_line_open_mouse_leaves": [],                   # mid-note the keyboard stays, or the note would spill into another app
            "note_line_closed_mouse_outside": give,
            "he_clicked_into_another_app": ["page:blur"],        # the keyboard was taken away: the page stops listening at once
            "note_line_open_he_clicked_into_another_app": ["page:blur"],   # lane 19c: the note line lets go with the card...
            "then_brushed_across_and_out": take + give,          # ...so a brush across and out gives the keyboard back
        })

    def ship(self, bridge=True):
        m = card_moment("ship", "small", lambda w: w, keys={"1": 0, "2": 1, "return": 1})      # Enter = "Ship it", as on the live card
        if not bridge:
            return m
        m["card"]["draft_file"] = os.path.join(self.dir, "unused-draft.json")      # gives the page its window bridge, as in the live window
        m["card"]["html"] = cards.page(m["card"])
        return m

    def keys(self, first, then="JSON.stringify(window.__got)"):
        return self.card_eval(self.ship(), "window.__got = {};" + first + " 0", then)

    def test_the_page_drops_every_key_until_the_window_says_the_keyboard_is_its_own(self):
        """No race with the window: it takes the keyboard first and tells the page a moment later, so a key in between is dropped."""
        for key in ("Enter", "2", " ", "Escape"):
            with self.subTest(key=key):
                out = self.keys("window.GHOST.mouse(20, 20, true);" + KEY % key + "window.__got.before = done;")
                self.assertEqual(out, {"before": False}, "a key answered before the page knew it had the keyboard")

    def test_hover_and_a_key_answers_with_no_click(self):
        out = self.keys("window.GHOST.mouse(20, 20, true); window.GHOST.focus();" + KEY % "Enter" + "window.__got.now = done;")
        self.assertEqual(out, {"now": True})
        # a click on a card that appeared under a resting mouse: the window takes the keyboard with no mouse movement to report
        out = self.keys("window.GHOST.focus();" + KEY % "Enter" + "window.__got.clicked = done;")
        self.assertEqual(out, {"clicked": True})

    def test_no_key_answers_once_the_keyboard_went_back(self):
        out = self.keys("window.GHOST.mouse(20, 20, true); window.GHOST.focus(); window.GHOST.blur();" + KEY % "Enter" + "window.__got.blurred = done;")
        self.assertEqual(out, {"blurred": False})
        out = self.keys("window.GHOST.mouse(20, 20, true); window.GHOST.focus(); window.GHOST.mouse(900, 900, false);" + KEY % "Enter"
                        + "window.__got.left = done;")
        self.assertEqual(out, {"left": False}, "the mouse left the card: a key must not answer even before the window says so")

    def test_a_note_line_never_answers_and_lets_go_when_it_closes_with_the_mouse_away(self):
        card = cards.window_card(cards.build("loopback", "Made the title bigger", "shop"), [0, 1])
        card["draft_file"] = os.path.join(self.dir, "unused-draft.json")
        card["html"] = cards.page(card)
        m = {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": card}
        typed = ("var i = document.querySelector('input[data-gnote-in]');"
                 "i.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true}));")
        out = self.card_eval(m, "window.__got = {}; window.GHOST.mouse(20, 20, true); window.GHOST.focus(); window.GHOST.press('tab');"
                             "window.__got.said_open = noteSaid;" + typed % "2" + "window.__got.typing = done;"
                             "window.GHOST.mouse(900, 900, false);" + typed % "2" + "window.__got.typing_mouse_away = done;"
                             + typed % "Enter" + "window.__got.said_closed = noteSaid; window.__got.armed = armed;"
                             + KEY % "Enter" + "window.__got.after = done; 0", "JSON.stringify(window.__got)")
        self.assertEqual(out, {"said_open": True, "typing": False, "typing_mouse_away": False, "said_closed": False, "armed": False,
                               "after": False})

    def test_an_open_note_line_lets_go_of_the_keyboard_when_the_card_loses_it(self):
        """Lane 19c (Neon's lane 19b blocker): a note line open, then he clicks into another app. GHOST.blur() must take the caret out
        of the line and tell the window the line is closed, or the window keeps the keyboard on the next brush of the mouse and his
        typing goes into the note. What he already typed stays in the box, and Enter afterwards sends nothing."""
        card = cards.window_card(cards.build("loopback", "Made the title bigger", "shop"), [0, 1])
        card["draft_file"] = os.path.join(self.dir, "unused-draft.json")
        card["html"] = cards.page(card)
        m = {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": card}
        out = self.card_eval(m, "window.__got = {}; window.GHOST.mouse(20, 20, true); window.GHOST.focus(); window.GHOST.press('tab');"
                             "var i = document.querySelector('input[data-gnote-in]'); i.value = 'make it blue';"
                             "window.__got.open = document.activeElement === i && noteSaid;"
                             "window.GHOST.blur();"
                             "window.__got.caret_in_line = document.activeElement === i; window.__got.said_open = noteSaid;"
                             "window.__got.kept = i.value; window.__got.armed = armed;"
                             + KEY % "Enter" + "window.__got.sent = done; 0", "JSON.stringify(window.__got)")
        self.assertEqual(out, {"open": True, "caret_in_line": False, "said_open": False, "kept": "make it blue", "armed": False,
                               "sent": False})

    def test_a_page_with_no_window_around_keeps_its_keys(self):
        """A test page in a browser (no window bridge) has nobody to tell it about the keyboard: its keys work as before."""
        out = self.card_eval(self.ship(bridge=False), KEY % "Enter" + "window.__now = done; 0", "JSON.stringify(window.__now)")
        self.assertTrue(out)


def in_queue():
    """The asks waiting in the one queue every terminal shares, as the queue itself reads them."""
    with window_mod._queue_lock():
        return window_mod.tickets()


class TestRow7DecideLaterAfterTheBuild(WireBase):
    """Row 7: a Decide later loop-back is collected when the build finishes, the agent gets an answer, and it never pops up again."""

    def test_finish_collects_a_waiting_loop_back_and_it_never_pops_again(self):
        out = fork.loopback("shop", "Widened the card", self.state, self.png, item="width", build="b19",
                            runner=Capture({"chosen": None, "later": True}))
        fid = out["fork_id"]
        self.assertEqual(fork.later_status(self.state, [fid])["waiting"], [fid])
        with mock.patch("sys.stdout") as so:
            fork.main(["finish", "--state", self.state.root, "--project", "shop", "--build", "b19"])
        fin = json.loads("".join(c.args[0] for c in so.write.call_args_list))
        self.assertEqual([u["fork_id"] for u in fin["unanswered"]], [fid])
        self.assertIn("not answered", fin["line"])
        pick = fork.later_status(self.state, [fid])["picks"][0]
        self.assertEqual((pick["action"], pick["change"]), ("unanswered", False))
        self.assertIn(pick["guess_pick"], ("Not yet", "Looks good"))       # the guess that stood, named for the agent
        win = Capture({"chosen": 1, "none": False})
        self.assertEqual(fork.run_later(self.state, fid, runner=win), "gone")
        self.assertEqual(win.moments, [], "the card popped up again after the build ended")
        self.assertTrue(builds.load(self.state, "b19")["loops"][-1]["unanswered"])

    def test_a_click_on_a_card_open_when_finish_ran_is_kept_not_overwritten(self):
        """Review round 1: the card is on screen, the agent runs finish (which collects it as unanswered), THEN the person clicks.
        The click is the answer (marked after_build), it is learned, and the build keeps one loop entry: the real one."""
        out = fork.loopback("shop", "Widened the card", self.state, self.png, item="width", build="b21",
                            runner=Capture({"chosen": None, "later": True}))
        fid = out["fork_id"]

        def finish_then_click(m):
            closed = fork.close_build_later(self.state, "shop", "b21")          # what `finish` does, while this window is open
            builds.finish(self.state, "shop", "b21", fork._events(self.state))
            self.assertEqual([c["fork_id"] for c in closed], [fid])
            self.assertEqual(fork.later_status(self.state, [fid])["picks"][0]["action"], "unanswered")   # the agent read it meanwhile
            return click_at(0, cards=2, note="still too narrow")
        self.assertEqual(fork.run_later(self.state, fid, runner=Capture(finish_then_click)), "picked")
        pick = fork.later_status(self.state, [fid])["picks"][0]
        self.assertEqual((pick["action"], pick["pick"], pick["after_build"], pick["note"]), ("asked", "Not yet", True, "still too narrow"))
        self.assertNotIn("again", pick, "the real answer must reach the agent as new, not as the old unanswered one read again")
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("fork_id") == fid][-1]
        self.assertEqual((row["chosen"], row["late"], row["after_build"]), (0, True, True))
        mine = [l for l in builds.load(self.state, "b21")["loops"] if l.get("fork_id") == fid]
        self.assertEqual([(l["pick"], bool(l.get("unanswered"))) for l in mine], [("Not yet", False)])

    def test_a_later_step_started_after_the_build_ended_never_shows_it(self):
        out = fork.loopback("shop", "Widened the card", self.state, self.png, item="width", build="b20",
                            runner=Capture({"chosen": None, "later": True}))
        builds.finish(self.state, "shop", "b20", [])
        win = Capture({"chosen": 1, "none": False})
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=win), "build-finished")
        self.assertEqual(win.moments, [])
        self.assertEqual(fork.later_status(self.state, [out["fork_id"]])["picks"][0]["action"], "unanswered")

    def test_a_later_step_waiting_in_the_queue_when_the_build_ends_leaves_it_and_never_shows_the_card(self):
        """Lane 19b (review #7): the REAL background step, with the real runner and the real queue (ghost/window.py turn), is resting
        in the queue after Decide later when `finish` runs. It must leave the queue at once and never start the window program.
        The window program here is a stand-in that only leaves a mark; nothing is put on screen. Take the `wanted` check out of
        window.turn, or the Cancelled handling out of fork.default_runner, and this fails (proved: see the lane 19b handoff)."""
        mark = os.path.join(self.tmp, "window-was-started")
        fake = self.file("fakewin.py", "import json, os, sys\nopen(os.environ['FAKE_WINDOW_MARK'], 'w').close()\n"
                                       "print(json.dumps({'pick_id': 'x', 'chosen': 1, 'none': False, 'ms_to_pick': 500}))\n")
        f = patient_factor()                                 # the rest and the joins below stretch together: 1.5 s stays half the rest
        env = {"GHOST_LATER_REST": "%g" % (3 * f), "GHOST_SHOW_CMD": "%s %s show" % (sys.executable, fake), "FAKE_WINDOW_MARK": mark}
        with mock.patch.dict(os.environ, env):
            out = fork.loopback("shop", "Widened the card", self.state, self.png, item="width", build="b23",
                                runner=Capture({"chosen": None, "later": True}))
            fid, got = out["fork_id"], []
            step = threading.Thread(target=lambda: got.append(fork.run_later(self.state, fid)), daemon=True)
            step.start()
            self.addCleanup(step.join, 15 * f)                   # a step that was NOT cancelled still ends by itself (rest 3 s, then the stand-in)
            deadline = time.time() + 5 * f
            while time.time() < deadline and not in_queue():
                time.sleep(0.02)
            self.assertEqual([t["fork_id"] for t in in_queue()], [fid], "the later step never joined the queue")
            with mock.patch("sys.stdout") as so:
                fork.main(["finish", "--state", self.state.root, "--project", "shop", "--build", "b23"])
            fin = json.loads("".join(c.args[0] for c in so.write.call_args_list))
            self.assertEqual([u["fork_id"] for u in fin["unanswered"]], [fid])
            step.join(1.5 * f)                               # far under the 3 s rest: it left because it was cancelled, not because it was shown
            self.assertFalse(step.is_alive(), "the later step is still waiting in the queue after the build finished")
            self.assertEqual(got, ["gone"])
            self.assertEqual(in_queue(), [], "its ticket is still in the queue")
            self.assertFalse(os.path.exists(mark), "the window program was started for a card whose build had finished")
            self.assertEqual(fork.later_status(self.state, [fid])["picks"][0]["action"], "unanswered")

    def test_an_unanswered_later_card_rests_before_it_comes_back(self):
        out = fork.loopback("shop", "Widened the card", self.state, self.png, item="width", runner=Capture({"chosen": None, "later": True}))
        with mock.patch.dict(os.environ, {"GHOST_LATER_REST": "600"}):
            self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=Capture({"away": True})), "waiting")
        job = self.state.read_json(fork._later_rel(out["fork_id"]), None)
        self.assertGreater(job["not_before"], __import__("time").time() + 500, "it would reopen at once, over and over")


def section_page(layout):
    """A long page: the same top for 1500 px, then a subscriptions section drawn by its script from a setting (so the HTML differs only
    in a script: the old framing showed only the identical top)."""
    return ("<!doctype html><html><body style='margin:0;font:40px system-ui'><div style='height:1500px;background:#eee'>Top</div>"
            "<section id='subs'></section><script>var s=document.getElementById('subs');var L='%s';"
            "s.innerHTML=L==='table'?'<table style=\"width:100%%\"><tr><td>Netflix</td><td>$15</td></tr></table>'"
            ":'<div style=\"display:grid;grid-template-columns:1fr 1fr;gap:20px;background:#1f6feb;color:#fff;height:400px\"><div>Netflix</div><div>$15</div></div>';"
            "</script></body></html>" % layout)


@unittest.skipUnless(SHELL, "needs the headless shell to draw the pictures")
class TestRow8NamedSection(WireBase):
    """Row 8: a choice about a section below the fold is drawn framed on that section, not refused as the same top of the page."""

    def test_a_section_below_the_fold_is_drawn_and_compared_there(self):
        os.environ["GHOST_SHELL"] = SHELL
        a, b = self.file("table.html", section_page("table")), self.file("cards.html", section_page("cards"))
        code, out, win = self.run_cli("--project", "shop", "--question", "Subscriptions layout?", "--options", a, b,
                                      answer=lambda m: click_at(0, cards=2))
        self.assertEqual((code, out["action"]), (0, "asked"), "lane 20b: without --section each page is drawn whole (never refused)")
        code, out, win = self.run_cli("--project", "shop", "--question", "Subscriptions layout?", "--options", a, b,
                                      "--section", "#subs", answer=lambda m: click_at(0, cards=2))
        self.assertEqual((code, out["action"]), (0, "asked"), out)
        shots = win.moments[-1]["card"]["shots"]
        self.assertNotEqual(shots[0], shots[1])


class TestRow9LoopBackBefore(WireBase):
    """Row 9: no --before = the picture of the option he picked with the note; none at all = only the result, no slider."""

    @unittest.skipUnless(SHELL, "needs the headless shell to draw the picked page")
    def test_the_picked_option_is_the_before(self):
        os.environ["GHOST_SHELL"] = SHELL
        _, out, _ = self.run_cli("--project", "shop", "--build", "b9", "--question", "Which hero?", "--options", *self.pages[:2],
                                 answer=lambda m: click_at(0, cards=2, note="a bit wider"))
        self.assertIn(" --before %s " % shlex.quote(out["chosen_path"]), out["loop_back"])
        win = Capture(action_click)
        fork.loopback("shop", "Made it wider", self.state, self.png, item="hero", build="b9", runner=win)
        self.assertTrue(win.moments[-1]["card"]["details"]["before"].startswith("data:image/"))

    def test_with_no_pick_there_is_no_before(self):
        win = Capture(action_click)
        fork.loopback("shop", "Made it wider", self.state, self.png, item="hero", build="b10", runner=win)
        self.assertNotIn("before", win.moments[-1]["card"]["details"])


class TestRows9To11ThePicture(WindowCase):
    """Row 9 (no slider without a before), row 10 (countdown paused while he moves), row 11 (zoom to the change, fill the frame)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        grey, blue = (210, 210, 205), (55, 131, 240)
        head = (0, 0, 1280, 90, (30, 30, 34))
        cls.before = data_url(tour.png(os.path.join(cls.dir, "b.png"), 1280, 2400, [head, (64, 1900, 360, 220, grey)]))
        cls.after = data_url(tour.png(os.path.join(cls.dir, "a.png"), 1280, 2400, [head, (64, 1900, 760, 220, blue)]))

    def test_row9_one_picture_shows_the_result_with_no_slider(self):
        out = self.card_eval(loop_moment(after=self.after), "0",
                             "JSON.stringify({knob: !!document.querySelector('[data-knob]'), after: !!document.querySelector('[data-after]'),"
                             "tag: document.querySelector('.tag').textContent})")
        self.assertEqual(out, {"knob": False, "after": False, "tag": "RESULT"})

    def test_row10_the_countdown_is_paused_while_he_moves_and_runs_once_he_stops(self):
        out = self.card_eval(card_moment("ship", "small", lambda w: w),
                             "window.GHOST.mouse(20, 20, true); paintCount(); window.__moving = {paused: document.querySelector('.count').classList.contains('paused'),"
                             "el: document.querySelector('[data-el]').textContent}; 0",
                             "lastMove = performance.now() - 5000; since = lastMove; paintCount(); JSON.stringify({moving: window.__moving,"
                             "stopped: document.querySelector('.count').classList.contains('paused'), el: document.querySelector('[data-el]').textContent,"
                             "words: document.querySelector('[data-paused]').textContent})")
        self.assertEqual(out["moving"], {"paused": True, "el": "0:00"})
        self.assertEqual((out["stopped"], out["el"], out["words"]), (False, "0:05", "paused while you're here"))

    def test_row11_before_and_after_zoom_to_the_change_and_fill_the_frame(self):
        out = self.card_eval(loop_moment(before=self.before, after=self.after), "0",
                             "document.querySelector('[data-compare]').dataset.crop || 'null'")
        self.assertTrue(out["changed"])
        self.assertGreaterEqual(out["fw"], 600, "the picture is still a thin strip")
        self.assertGreater(out["y"] + out["h"], 1900 / 1280, "the frame does not show the changed part")
        self.assertLess(out["y"], 2120 / 1280)


class TestRow12SatisfiedIsAPick(WireBase):
    """Row 12: "Looks good, ship it" is counted as a pick and teaches its own dial."""

    def test_looks_good_ship_it_is_a_fork_row_and_moves_its_dial(self):
        page = self.file("page.html", "<html><body><h1>Done</h1></body></html>")
        out = fork.satisfied("shop", page, self.state, "b12", runner=Capture({"chosen": None, "done": True, "ms_to_pick": 800}))
        self.assertEqual(out["action"], "done")
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("fork_id") == out["check_id"]][-1]
        self.assertEqual((row["card"], row["action"], row["chosen"], row["build"], row["learned"]), ("satisfied", "asked", 1, "b12", True))
        self.assertIn("verdict_satisfied", self.state.read_json("sheet.json", {}).get("dials") or {})
        self.assertEqual(sum(cards.meter(fork._events(self.state))["days"]), 1)          # on the asks-per-day meter like any pick
        fin = builds.finish(self.state, "shop", "b12", fork._events(self.state))
        self.assertEqual((fin["asked"], fin["passed"]), (0, True))      # the finish line says it as "review passed", not a design choice


class TestRow13SharperPage(unittest.TestCase):
    """Row 13: intent lines about the same place become one short line; the page gets sharper, not longer.
    Lane 19b: "the same place" is the same `where`, not a shared word (see tests/test_neon_19b.py TestP3MergeKeepsEveryRule)."""

    def row(self, text, where, stance, k):
        return {"text": text, "where": where, "stance": stance, "firm": False, "lean": True, "order": (True, k, k), "keep": (False, k, k)}

    def test_overlapping_lines_merge_into_one_line_of_about_12_words(self):
        rows = [self.row("You go for a one-column list with hairlines, names left and prices right, over tiles.", "subscription lists",
                         "single-column list", 3),
                self.row("You go for a wide progress bar under a huge amount, showing what's left.", "goal and target cards", "progress bar", 2),
                self.row("You go for one very large bold monthly total, in a pale blue band above the list.", "subscription lists",
                         "big headline", 1),
                self.row("You want a card that sits on its own row to be wider, not a narrow column.", "cards alone on a row", "fill the row", 0)]
        out = page_mod.merge(rows)
        self.assertEqual(len(out), 3, "a generic word like 'cards' must not merge two different places")
        merged = out[0]["text"]
        self.assertLessEqual(len(merged.split()), page_mod.MERGED_MAX_WORDS)
        self.assertIn("one-column list", merged)
        self.assertIn("monthly total", merged)
        self.assertEqual([r["text"] for r in out[1:]], [rows[1]["text"], rows[3]["text"]])


class TestRow14Tour(WireBase):
    """Row 14: `ghost-fork tour` opens every kind once (offscreen here), each answer saved, Up Next with 2 waiting from 2 projects."""

    def test_the_tour_opens_every_kind_and_reports_saved_and_learned(self):
        def answer(m):
            k = (m.get("card") or {}).get("kind")
            if k == "satisfied":
                return {"chosen": None, "done": True, "ms_to_pick": 900}
            return click_at(len(m["options"]) - 1, cards=len(m["options"]))
        win = Capture(answer)
        tour_state = os.path.join(self.tmp, "tour-state")
        with mock.patch("sys.stdout") as so, rated_taste_options(3):     # lane 19b: "learned" is read from the sheet, so a dial must move
            code = fork.main(["tour", "--state", tour_state], runner=win)
        text = "".join(c.args[0] for c in so.write.call_args_list)
        self.assertEqual(code, 0, text)
        self.assertEqual([m["card"]["kind"] for m in win.moments], list(tour.KINDS))
        for m in win.moments:
            q = m["sample_queue"]
            self.assertGreaterEqual(q["waiting"], 2)
            self.assertEqual(len({i["project"] for i in q["items"]}), 2)
        lines = [l for l in text.splitlines() if "saved:" in l]
        self.assertEqual([l.split()[0] for l in lines], list(tour.KINDS))
        self.assertTrue(all("saved: yes" in l for l in lines), text)
        # lane 19e: review is the real step-through run card, which moves no dial (an approval has nothing to learn: n/a)
        self.assertTrue(all("learned: yes" in l for l in lines if not l.startswith(("assign", "review"))), text)
        self.assertIn("learned: n/a", next(l for l in lines if l.startswith("review")))
        self.assertFalse(os.path.exists(os.path.join(self.state.root, "forks.jsonl")) and
                         any("popup-tour" == r.get("project") for r in self.state.read_jsonl("forks.jsonl")),
                         "the tour wrote into the person's own state")


class TestRow15Smooth(WindowCase):
    """Row 15: no flicker on open, no jump when the note box opens, the slider moves without layout, and the motion sheet is what ships."""

    def test_nothing_shows_until_the_window_is_on_screen_then_it_arrives(self):
        m = card_moment("ship", "small", lambda w: w)
        m["card"]["draft_file"] = os.path.join(self.dir, "unused-draft.json")      # gives the page its window bridge, as in the live window
        m["card"]["html"] = cards.page(m["card"])
        out = self.card_eval(m, "window.__pre = document.querySelector('#root > *').className; window.GHOST.show(); 0",
                             "JSON.stringify([window.__pre, document.querySelector('#root > *').className])")
        self.assertIn("pre", out[0].split())
        self.assertNotIn("arrive", out[0].split())
        self.assertNotIn("pre", out[1].split())

    def test_the_note_line_grows_in_place_and_the_slider_moves_by_transform(self):
        out = self.card_eval(loop_moment(before="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==",
                                         after="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="),
                             "window.GHOST.press('tab'); var tt=performance.now(); for (var i=0;i<600;i++){ setSplit(i % 100); paintSplit(); }"
                             "window.__perMove=(performance.now()-tt)/600; 0",
                             "JSON.stringify({trans: getComputedStyle(document.querySelector('[data-gnote]')).transitionProperty,"
                             "knob: document.querySelector('[data-knob]').style.transform, left: document.querySelector('[data-knob]').style.left,"
                             "perMove: window.__perMove})")
        self.assertIn("height", out["trans"])
        self.assertTrue(out["knob"].startswith("translateX("))
        self.assertEqual(out["left"], "0px")
        self.assertLess(out["perMove"], 2.0, "one slider move costs more than a frame can spare")

    def test_the_motion_sheet_is_what_ships(self):
        with open(os.path.join(REPO, "window", "card.html")) as f:
            html = f.read()
        self.assertIn(".arrive{animation:arrive 300ms var(--spring) both}", html)
        self.assertIn("@keyframes arrive{0%{opacity:0;transform:translate(26px,-14px) scale(.965)}45%{opacity:1}", html)
        self.assertIn(".leave{animation:leave 180ms var(--ease-out) both}", html)
        self.assertIn(".arrive{animation:fade 160ms ease both}", html)
        self.assertIn("springAt(t, response = 0.28)", html)
        with open(os.path.join(REPO, "window", "Sources", "Core", "Card.swift")) as f:
            self.assertIn("static let leaveMs = 180.0", f.read())


if __name__ == "__main__":
    unittest.main()
