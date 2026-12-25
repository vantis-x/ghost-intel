"""Lane 22b (test D, 3 builders at once, 2026-12-14; evidence: handoffs/ghost-intel-test-d-audit.md): cards that show the right thing
and get out of the way.

The first three classes are copied as they are from branch audit-test-d (commit 7b07db8, tests/test_audit_testd.py); its
TestQueueWaitIsKept and TestWrongPage are left out (out of scope by his call). Then one class per fix:
  1. the loop-back before: the last picture of the SAME page, never an old pick of another item, never a slider whose sides match
  2. Open (key O) on every card about a page, and a small hint instead of a silently dropped key
  4. "Looks good, and also..." on the loop-back card: closes the item, the note is the next ask, learned as an approval
  5. every card with a note field reports how long the note took (ms_to_note), and the fork row keeps it
(Fix 3, the card stepping aside, is window logic: window/Tests/main.swift and the card-aside selfcheck below.)
Fake window, fake model, temp folders, no network. The window tests build the real Swift program once and load the page offscreen:
nothing is put on screen."""
import json, os, tempfile, time, unittest
from unittest import mock

from tests.support import ForkBase, PROJECT, click_at, page
from tests.test_cards import PNG, Capture, CardBase
from tests.test_card_window import WindowCase
from ghost import cards, fork, tour
from ghost.state import State

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------- copied from audit-test-d (7b07db8), unchanged

class TestStaleBefore(CardBase):
    """A. test D, Relay: loopbacks at 18:23:49 and 18:25:02 (Quotes) showed /tmp/ghost-fork-relay-words/c.html, the hero-headline
    option picked at 18:17:42 with a note, as the BEFORE of a quotes change; 18:33:24, 18:34:54 and 18:36:46 showed the chat-rain
    background option picked at 18:31:10. ghost/fork.py `_picked_before` takes the latest page pick that had a note, however old
    and whatever item it was for. Proven on the real rows: fork._picked_before on Relay's forks.jsonl cut at each call time."""

    def test_an_old_pick_for_another_item_is_never_the_before(self):
        old = os.path.join(self.tmp, "hero-words-c.html")
        with open(old, "w") as f:
            f.write(page(3))
        long_ago = time.time() - 600                                # ten minutes before this change
        self.state.append_jsonl("forks.jsonl", {
            "event": "fork", "fork_id": "f1", "project": "shop", "build": "b1", "question": "The hero headline and subhead",
            "paths": [old, old], "chosen": 0, "note": "This one's good but make it: Hear every customer", "kinds": ["page", "page"],
            "ts": long_ago, "action": "asked"})
        win = Capture(lambda m: {"chosen": 1, "ms_to_pick": 4000, "signals": {}})

        def draw(where, tmp, name, *section):                       # no headless browser in a hermetic test: any page file "draws" as a picture
            out = os.path.join(tmp, name + ".png")
            with open(out, "wb") as f:
                f.write(PNG + (b"\0" if name == "before" else b""))
            return out
        with mock.patch.object(fork, "_as_picture", draw):
            fork.loopback("shop", "Quotes now read as a Slack thread", self.state, self.png, item="Quotes as a Slack thread",
                          build="b1", runner=win)
        details = win.moments[-1]["card"].get("details") or {}
        self.assertFalse(details.get("before"),
                         "no --before was given and the only earlier pick was a different item from 10 minutes ago: the card must show "
                         "the result alone (or a snapshot taken before this change), never that old option as the before")


class TestOpenKeyOnTheSatisfiedCard(ForkBase):
    """D. item 8. window/card.html GHOST_API.press("o"): the card under the mouse opens ITS target, else the card-wide
    details.open.after. A "Satisfied?" card only gives each OPTION an `open` (fork.py ~1824 extra opens=[target]*n) and no
    details.open, so O does nothing (returns false, silently) when the mouse is on the header, the gap or the buttons.
    (Clicking the Open button always works: it carries its own data-open index.)"""

    def test_the_satisfied_card_has_a_card_wide_open_target_for_the_key(self):
        cur = os.path.join(self.tmp, "cur.html")
        with open(cur, "w") as f:
            f.write("<html><body><section id='today'>Today</section></body></html>")
        win = Capture({"chosen": None, "away": True, "signals": {}})
        fork.satisfied(PROJECT, cur, self.state, "b2", runner=win, sections=["Today=#today"])
        card = win.moments[-1]["card"]
        open_all = ((card.get("details") or {}).get("open") or {}).get("after")
        self.assertTrue(open_all, "pressing O with the mouse anywhere on the card must open the page; only per-option targets exist: %s"
                        % [c.get("open") for c in card["choices"]])


class TestNoteTimeIsReported(unittest.TestCase):
    """E. ms_to_note is on 0 of the 50 rows. Output.swift (the big picker) sends it; Card.output (the small loop-back and
    "Satisfied?" cards, where the notes were typed) never does, so the time he spent typing is invisible: for note cards the gap
    between window time and pick time cannot be split into queue wait, launch and typing. (Static check of the Swift source.)"""

    def test_the_small_card_answer_carries_ms_to_note(self):
        with open(os.path.join(REPO, "window", "Sources", "Core", "Card.swift")) as f:
            src = f.read()
        self.assertTrue("ms_to_note" in src, "Card.output must forward how long the note took")


# ---------------------------------------------------------------- helpers

def solid(path, rgb, size=16):
    """A real little picture of one color: two of them differ in every pixel, so the pixel check tells them apart."""
    return tour.png(path, size, size, [], bg=rgb)


def drawer(log=None):
    """Stands in for fork._as_picture (no headless browser in a hermetic test): a picture is used as it is; a page draws as a picture
    whose color comes from its words, so the same page draws the same picture and a changed page a different one."""
    def draw(where, tmp, name, section=None):
        if not str(where).lower().endswith((".html", ".htm")):
            if log is not None:
                log.append((name, where, section))
            return where
        with open(where, encoding="utf-8") as f:
            text = f.read()
        if log is not None:
            log.append((name, text, section))                 # the words drawn (the loop-back's temp folder is gone afterwards)
        h = sum(text.encode()) % 200
        return solid(os.path.join(tmp, name + ".png"), (h, 255 - h, (h * 7) % 255))
    return draw


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


# ---------------------------------------------------------------- 1. the loop-back before

class TestTheBeforeIsTheSamePage(CardBase):
    """Fix 1. Ghost Intel keeps the last page it showed on any card (file or URL, per project), and a loop-back with no --before shows
    the picture of that same page as it was before this change. A picked option counts only for the same item and when recent. A
    slider whose two sides look the same is never shown: the result alone, and the card says why."""

    def satisfied_then(self, cur, change):
        fork.satisfied("shop", cur, self.state, "b1", runner=Capture({"chosen": 0, "none": False, "ms_to_pick": 900, "signals": {}}))
        if change:
            write(cur, change)
        win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        with mock.patch.object(fork, "_as_picture", drawer()):
            out = fork.loopback("shop", "Quotes now read as a Slack thread", self.state, cur, item="Quotes", build="b1", runner=win)
        return out, win.moments[-1]["card"]

    def test_the_page_shown_on_the_last_card_is_the_before(self):
        cur = write(os.path.join(self.tmp, "relay.html"), "<html><body><p>Quotes as cards</p></body></html>")
        out, card = self.satisfied_then(cur, "<html><body><p>Quotes as a Slack thread, much longer now</p></body></html>")
        d = card["details"]
        self.assertTrue(d.get("before"), "the page as the Satisfied card showed it is the before")
        self.assertNotEqual(d["before"], d["after"])

    def test_a_page_that_did_not_change_shows_the_result_alone_and_says_so(self):
        cur = write(os.path.join(self.tmp, "relay.html"), "<html><body><p>Quotes as cards</p></body></html>")
        out, card = self.satisfied_then(cur, None)
        d = card["details"]
        self.assertFalse(d.get("before"), "the two sides would match: no slider")
        self.assertEqual(d.get("before_note"), "looks the same as before")

    def test_the_first_time_a_page_is_shown_says_there_is_no_before_picture(self):
        cur = write(os.path.join(self.tmp, "relay.html"), "<html><body><p>Quotes</p></body></html>")
        win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        with mock.patch.object(fork, "_as_picture", drawer()):
            fork.loopback("shop", "Quotes", self.state, cur, item="Quotes", build="b1", runner=win)
        d = win.moments[-1]["card"]["details"]
        self.assertFalse(d.get("before"))
        self.assertEqual(d.get("before_note"), "no before picture")

    def test_each_loop_back_after_is_the_next_loop_backs_before(self):
        cur = write(os.path.join(self.tmp, "relay.html"), "<html><body><p>Version one</p></body></html>")
        log = []
        with mock.patch.object(fork, "_as_picture", drawer(log)):
            first = Capture({"chosen": 0, "ms_to_pick": 5, "signals": {}})
            fork.loopback("shop", "v1", self.state, cur, item="Quotes", build="b1", runner=first)
            write(cur, "<html><body><p>Version two, with more words</p></body></html>")
            win = Capture({"chosen": 1, "ms_to_pick": 5, "signals": {}})
            fork.loopback("shop", "v2", self.state, cur, item="Quotes", build="b1", runner=win)
        d = win.moments[-1]["card"]["details"]
        self.assertTrue(d.get("before"))
        self.assertNotEqual(d["before"], d["after"])
        drawn = [w for n, w, _ in log if n == "after"]
        self.assertIn("Version one", drawn[0])
        self.assertEqual(d["before"], first.moments[-1]["card"]["details"]["after"],
                         "the before is the picture of version one that the first card showed (lane 45: kept, not drawn again)")

    def test_an_unreadable_page_store_shows_the_result_and_is_never_written_over(self):
        cur = write(os.path.join(self.tmp, "relay.html"), "<html><body><p>Quotes</p></body></html>")
        bad = write(self.state.path(fork.PAGE_SHOTS_INDEX), "{not json")
        win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        with mock.patch.object(fork, "_as_picture", drawer()):
            fork.loopback("shop", "Quotes", self.state, cur, item="Quotes", build="b1", runner=win)
        self.assertEqual(win.moments[-1]["card"]["details"].get("before_note"), "no before picture")
        kept = [n for n in os.listdir(os.path.dirname(bad)) if n.startswith(os.path.basename(bad) + ".damaged-")]   # lane 35: set aside
        self.assertEqual(open(os.path.join(os.path.dirname(bad), kept[0])).read(), "{not json", "an unreadable store is never lost")

    def test_a_slider_whose_two_sides_match_is_never_shown(self):
        a = solid(os.path.join(self.tmp, "a.png"), (40, 90, 200))
        b = solid(os.path.join(self.tmp, "b.png"), (40, 90, 200))
        with open(b, "ab") as f:
            f.write(b"\0")                                   # other bytes, the same picture
        win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        out = fork.loopback("shop", "Made it bigger", self.state, after=b, before=a, runner=win)
        d = win.moments[-1]["card"]["details"]
        self.assertFalse(d.get("before"), "the before and the after look the same: the result alone, no slider")
        self.assertEqual(d.get("before_note"), "looks the same as before")
        self.assertEqual(out["warnings"], ["the before and the after look the same"])

    def test_a_recent_noted_pick_of_this_item_is_still_the_before(self):
        _, out, _ = self.run_cli("--project", "shop", "--build", "b1", "--question", "Which hero?", "--options", *self.pages[:2],
                                 answer=lambda m: click_at(0, cards=2, note="a bit wider"))
        win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        with mock.patch.object(fork, "_as_picture", drawer()):
            fork.loopback("shop", "Made it wider", self.state, self.png, item="hero", build="b1", runner=win)
        self.assertTrue(win.moments[-1]["card"]["details"].get("before"), "the pick right before this loop-back is its before")

    def test_one_page_is_one_page_however_its_address_is_written(self):
        same = ["http://localhost:8731", "http://localhost:8731/", "http://127.0.0.1:8731/", "HTTP://LOCALHOST:8731/#top",
                "http://0.0.0.0:8731"]
        self.assertEqual(len({fork._page_id("shop", w)[0] for w in same}), 1, [fork._page_id("shop", w)[1] for w in same])
        self.assertEqual(len({fork._page_id("shop", w)[0] for w in ("http://localhost:8731/a/", "http://localhost:8731/a")}), 1)
        for other in ("http://localhost:8732/", "http://localhost:8731/pricing", "http://localhost:8731/?v=2"):
            self.assertNotEqual(fork._page_id("shop", other)[0], fork._page_id("shop", same[0])[0], other)
        self.assertNotEqual(fork._page_id("shop", same[0])[0], fork._page_id("other", same[0])[0], "per project")
        fork._remember_page(self.state, "shop", "http://127.0.0.1:8731", "<html><body>v1</body></html>", "http://127.0.0.1:8731/")
        entry, html = fork._shown_page(self.state, "shop", "http://localhost:8731/")
        self.assertEqual(html, "<html><body>v1</body></html>", "the page shown under one spelling is found under the other")

    def test_a_noted_pick_is_the_before_for_five_minutes_and_no_longer(self):
        opt = write(os.path.join(self.tmp, "hero-b.html"), page(3))
        for age, want in ((240, True), (360, False)):
            with self.subTest(minutes=age / 60):
                state = self.fresh_state("age%d" % age)
                state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "f%d" % age, "project": "shop", "build": "b1",
                                                   "question": "Which hero?", "paths": [opt, opt], "chosen": 0, "note": "a bit wider",
                                                   "kinds": ["page", "page"], "ts": time.time() - age, "action": "asked"})
                win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
                with mock.patch.object(fork, "_as_picture", drawer()):
                    fork.loopback("shop", "Made it wider", state, self.png, item="hero", build="b1", runner=win)
                self.assertEqual(bool(win.moments[-1]["card"]["details"].get("before")), want)
        self.assertEqual(fork.PICKED_BEFORE_MAX_S, 300)

    def test_a_pick_followed_by_a_loop_back_of_another_item_is_not_the_before(self):
        self.run_cli("--project", "shop", "--build", "b1", "--question", "Which hero?", "--options", *self.pages[:2],
                     answer=lambda m: click_at(0, cards=2, note="a bit wider"))
        with mock.patch.object(fork, "_as_picture", drawer()):
            fork.loopback("shop", "Hero is wider", self.state, self.png, item="hero", build="b1",
                          runner=Capture({"chosen": 1, "ms_to_pick": 5, "signals": {}}))
            win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
            fork.loopback("shop", "Quotes as a Slack thread", self.state, self.png, item="quotes", build="b1", runner=win)
        self.assertFalse(win.moments[-1]["card"]["details"].get("before"), "the hero pick is not the before of the quotes change")


# ---------------------------------------------------------------- 2. Open on every card about a page

class TestOpenOnEveryPageCard(CardBase):
    """Fix 2 (b, c). Every card about a page has a card-wide Open target: the Satisfied card its --current page (the copied test above),
    a refine round its current page, a loop-back whose --after is a picture the page the builder is working on (the last page shown)."""

    def test_a_picture_after_opens_the_page_the_builder_is_working_on(self):
        cur = write(os.path.join(self.tmp, "harbor.html"), "<html><body><section id='today'>Today</section></body></html>")
        fork.satisfied("shop", cur, self.state, "b1", runner=Capture({"chosen": 0, "none": False, "ms_to_pick": 900, "signals": {}}))
        win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        fork.loopback("shop", "Today list is denser", self.state, self.png, item="today", build="b1", runner=win)
        self.assertEqual(win.moments[-1]["card"]["details"]["open"]["after"], os.path.abspath(cur))

    def test_a_picture_after_with_no_page_known_has_no_target(self):
        win = Capture({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        fork.loopback("shop", "Today list is denser", self.state, self.png, item="today", build="b1", runner=win)
        self.assertIsNone(win.moments[-1]["card"]["details"]["open"]["after"])

    def test_a_refine_round_opens_its_current_page(self):
        cur = write(os.path.join(self.tmp, "cur.html"), page(5))
        win = Capture(lambda m: click_at(0, cards=2))
        fork.refine("shop", cur, self.pages[:2], ["Add: a banner", "Drop: the footer"], self.state, "b1", runner=win)
        self.assertEqual(win.moments[-1]["card"]["details"]["open"]["after"], os.path.abspath(cur))


# ---------------------------------------------------------------- 4. "Looks good, and also..."

class TestLooksGoodAndAlso(CardBase):
    """Fix 4. 13 of 14 Satisfied cards came about 2 s after a loop-back "Looks good"; twice he pressed "Not yet" to say "good, and also
    do X". The loop-back card now offers "Looks good, and also..." (the item closes and the note is the next ask, learned as an approval)
    and the answer tells the builder what comes next: the Satisfied card only after a plain "Looks good" on the last open item."""

    def loop(self, answer, item="hero", build="b1"):
        return fork.loopback("shop", "Hero is wider", self.state, self.png, item=item, build=build, runner=Capture(answer))

    def test_looks_good_and_also_closes_the_item_and_the_note_is_the_next_ask(self):
        out = self.loop({"chosen": 1, "ms_to_pick": 800, "signals": {}, "note": "now add a soft gradient behind it"})
        self.assertEqual((out["pick"], out["closed"], out.get("also")), ("Looks good", True, True))
        self.assertEqual(out["next"], "apply_note")
        self.assertIn("no Satisfied card", out["why"])
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("fork_id") == out["fork_id"]][0]
        self.assertEqual(row["chosen"], 1, "learned as Looks good (an approval), never as Not yet")

    def test_a_plain_looks_good_on_the_last_open_item_says_satisfied_comes_next(self):
        out = self.loop({"chosen": 1, "ms_to_pick": 800, "signals": {}})
        self.assertEqual((out["closed"], out.get("also")), (True, False))
        self.assertEqual(out["next"], "satisfied")
        self.assertIn("ghost-fork satisfied", out["why"])

    def test_looks_good_with_another_item_still_open_says_go_on(self):
        self.loop({"chosen": 0, "ms_to_pick": 800, "signals": {}, "note": "taller"}, item="quotes")
        out = self.loop({"chosen": 1, "ms_to_pick": 800, "signals": {}}, item="hero")
        self.assertEqual(out["next"], "next_item")

    def test_not_yet_goes_round_again(self):
        out = self.loop({"chosen": 0, "ms_to_pick": 800, "signals": {}, "note": "taller"})
        self.assertEqual((out["closed"], out["next"]), (False, "loop_again"))


# ---------------------------------------------------------------- 5. ms_to_note on the cards' rows

class TestNoteTimeOnTheRow(CardBase):
    """Fix 5. The window sends ms_to_note with a note; the fork row (and the record row) keep it, on every card kind."""

    def test_the_satisfied_row_keeps_how_long_the_note_took(self):
        cur = write(os.path.join(self.tmp, "cur.html"), page(2))
        out = fork.satisfied("shop", cur, self.state, "b1", runner=Capture({"chosen": 0, "none": False, "ms_to_pick": 900,
                                                                             "note": "tighter footer", "ms_to_note": 4200, "signals": {}}))
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("fork_id") == out["check_id"]][0]
        self.assertEqual(row["ms_to_note"], 4200)

    def test_the_loop_back_row_keeps_how_long_the_note_took(self):
        out = fork.loopback("shop", "Wider", self.state, self.png, item="hero", build="b1",
                            runner=Capture({"chosen": 0, "ms_to_pick": 900, "note": "taller", "ms_to_note": 3100, "signals": {}}))
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("fork_id") == out["fork_id"]][0]
        self.assertEqual(row["ms_to_note"], 3100)


# ---------------------------------------------------------------- the window (offscreen): fixes 2, 3, 4, 5

KEY = "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true}));"
TYPE = ("var i = document.querySelector('input[data-gnote-in]'); i.focus(); i.value = '%s';"
        "i.dispatchEvent(new Event('input', {bubbles: true}));")


def with_bridge(spec, folder):
    """The card page with its window bridge, as in the live window (a draft file gives it the message handler)."""
    spec["draft_file"] = os.path.join(folder, "unused-draft.json")
    spec["html"] = cards.page(spec)
    return {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": spec}


class TestTheCardPage(WindowCase):

    def loop_card(self, **details):
        card = cards.build("loopback", "Hero is wider", "shop")
        card["details"] = details
        return with_bridge(cards.window_card(card, [0, 1]), self.dir)

    def test_fix2_o_opens_the_page_with_the_mouse_on_the_header_of_a_satisfied_card(self):
        """The Satisfied card as fork.satisfied builds it (the reviewer: a card built by hand proved nothing about the real path)."""
        work = tempfile.mkdtemp(dir=self.dir)
        cur = write(os.path.join(work, "harbor.html"), "<html><body><section id='today'>Today</section></body></html>")
        win = Capture({"chosen": None, "away": True, "signals": {}})
        with mock.patch.dict(os.environ, {"GHOST_CARD_CHECK": "0"}):          # no pictures drawn: the card page is what is tested
            fork.satisfied("shop", cur, State(os.path.join(work, "ghost_state")), "b1", runner=win, sections=["Today=#today"])
        out = self.card_eval(with_bridge(win.moments[-1]["card"], self.dir),
                             "window.__ghostSpy = []; window.GHOST.mouse(30, 30, true); window.GHOST.focus();" + KEY % "o" + " 0",
                             "JSON.stringify(window.__ghostSpy.filter(m => m.type === 'open'))")
        self.assertEqual(out, [{"type": "open", "url": os.path.abspath(cur)}])

    def test_fix2_a_dropped_key_shows_a_hint_instead_of_nothing(self):
        out = self.card_eval(self.loop_card(), "window.GHOST.mouse(30, 30, true);" + KEY % "o" + " 0",
                             "JSON.stringify({done: done, hint: (document.querySelector('[data-key-hint]') || {}).textContent || ''})")
        self.assertFalse(out["done"])
        self.assertIn("pause", out["hint"].lower(), "the key did not reach the card: the card says so and how to make it")

    def test_fix2_the_hint_shows_once_per_card(self):
        out = self.card_eval(self.loop_card(), "window.GHOST.mouse(30, 30, true); window.__first = window.GHOST.missed();"
                             + KEY % "o" + "window.__second = window.GHOST.missed(); 0",
                             "JSON.stringify([window.__first, window.__second])")
        self.assertEqual(out, [True, False])

    def test_fix2_a_key_that_went_to_another_app_shows_the_hint(self):
        out = self.card_eval(self.loop_card(), "window.GHOST.missed(); 0",
                             "JSON.stringify((document.querySelector('[data-key-hint]') || {}).textContent || '')")
        self.assertIn("pause", out.lower())

    def test_fix3_aside_shrinks_to_a_strip_with_the_question_and_the_answers_and_comes_back(self):
        m = self.loop_card()
        out = self.card_eval(m, "window.__full = window.GHOST.size(); window.GHOST.aside(true); window.__strip = window.GHOST.size();"
                             "window.__strip_text = document.querySelector('[data-strip]').textContent;"
                             "window.__strip_btns = [...document.querySelectorAll('[data-strip] [data-choice]')].map(b => b.textContent.trim());"
                             "window.GHOST.aside(false); window.__back = window.GHOST.size(); 0",
                             "JSON.stringify({full: window.__full, strip: window.__strip, back: window.__back, text: window.__strip_text,"
                             "btns: window.__strip_btns})")
        self.assertLess(out["strip"]["h"], out["full"]["h"] / 2, "the strip is a small part of the card")
        self.assertLess(out["strip"]["w"], out["full"]["w"])
        self.assertIn("Hero is wider", out["text"])
        self.assertEqual([b.replace("⏎", "").strip() for b in out["btns"]], ["Not yet", "Looks good"])
        self.assertEqual(out["back"], out["full"])

    def test_fix3_a_card_key_brings_the_strip_back_to_full_size(self):
        out = self.card_eval(self.loop_card(), "window.GHOST.aside(true); window.GHOST.mouse(30, 30, true); window.GHOST.focus();"
                             + KEY % "Tab" + " 0",
                             "JSON.stringify({strip: !!document.querySelector('body.aside'), note: document.activeElement.tagName})")
        self.assertEqual(out, {"strip": False, "note": "INPUT"})

    def test_fix4_looks_good_and_also_asks_for_the_note_then_answers_looks_good(self):
        m = self.loop_card()
        out = self.card_eval(m, "window.__ghostSpy = []; var x = s => document.querySelector(s).getBoundingClientRect().left;"
                             "window.__order = [x('.btn[data-choice=\"0\"]'), x('[data-also]'), x('.btn[data-choice=\"1\"]')];"
                             "document.querySelector('[data-also]').click();"
                             "window.__first = {done: done, open: document.querySelector('[data-gnote]').classList.contains('open')};"
                             + TYPE % "now add a gradient" + "document.querySelector('[data-also]').click(); 0",
                             "JSON.stringify({first: window.__first, order: window.__order, ans: window.__ghostSpy.filter(x => x.type === 'answer')})")
        self.assertEqual(out["order"], sorted(out["order"]), "Not yet, then Looks good and also, then the main yes on the far right")
        self.assertEqual(out["first"], {"done": False, "open": True}, "with no note yet it opens the note line, nothing is sent")
        a = out["ans"][0]
        self.assertEqual((a["chosen"], a["note"], a.get("also")), (1, "now add a gradient", True))

    def test_fix5_the_loop_back_card_reports_how_long_the_note_took(self):
        m = self.loop_card()
        out = self.card_eval(m, "window.__ghostSpy = []; window.GHOST.mouse(30, 30, true); window.GHOST.focus(); window.GHOST.press('tab');"
                             + TYPE % "taller" + "document.querySelector('.btn[data-choice=\"0\"]').click(); 0",
                             "JSON.stringify(window.__ghostSpy.filter(x => x.type === 'answer'))")
        self.assertEqual(out[0]["note"], "taller")
        self.assertIsInstance(out[0].get("ms_to_note"), int)
        self.assertGreaterEqual(out[0]["ms_to_note"], 0)

    def test_fix5_the_note_time_is_the_real_time_the_note_took(self):
        """The reviewer's probe (review of d3f1e6e): a note answered half a second after the line opened reports about that, never 0."""
        first = ("window.__ghostSpy = []; window.GHOST.mouse(30, 30, true); window.GHOST.focus(); window.GHOST.press('tab');"
                 + TYPE % "taller" + "setTimeout(() => document.querySelector('.btn[data-choice=\"0\"]').click(), 500); 0")
        out = self.card_eval(self.loop_card(), first, "JSON.stringify(window.__ghostSpy.filter(x => x.type === 'answer'))")
        self.assertGreaterEqual(out[0]["ms_to_note"], 450)
        self.assertLessEqual(out[0]["ms_to_note"], out[0]["ms_to_pick"])

    def test_fix5_no_note_sends_no_note_time(self):
        first = ("window.__ghostSpy = []; window.GHOST.mouse(30, 30, true); window.GHOST.focus(); window.GHOST.press('tab');"
                 "document.querySelector('input[data-gnote-in]').blur(); document.querySelector('.btn[data-choice=\"0\"]').click(); 0")
        out = self.card_eval(self.loop_card(), first, "JSON.stringify(window.__ghostSpy.filter(x => x.type === 'answer'))")
        self.assertNotIn("ms_to_note", out[0])

    def test_fix2_the_window_tells_the_card_once_when_he_reached_for_it_and_the_key_went_elsewhere(self):
        """The hint is for a key he meant for the card: within 1.5 s of the mouse arriving on it, once per card. Never for typing in
        another app with the mouse resting on the card (the reviewer's finding on da9de60: it flashed on every keystroke)."""
        got = json.loads(self.run_bin("card-focus-selfcheck"))["missed"]
        self.assertEqual(got, {"key_with_the_mouse_elsewhere": 0, "reached_for_the_card_then_pressed_a_key": 1,
                               "then_typed_on_with_the_mouse_resting_there": 1, "typing_under_a_card_that_appeared_under_the_mouse": 0,
                               "key_while_the_card_has_the_keyboard": 0, "typing_after_the_mouse_rested_there_a_while": 0})

    def test_fix3_opening_a_page_steps_the_card_aside_and_hovering_brings_it_back(self):
        got = json.loads(self.run_bin("card-aside-selfcheck"))
        self.assertEqual(got["strip"]["page"], ["aside:true"], got)
        self.assertLess(got["strip"]["height"], got["strip"]["full_height"])
        self.assertTrue(got["strip"]["away_from_browser"], got)
        self.assertEqual(got["strip"]["hover"], ["aside:false"])
        self.assertEqual((got["stay"]["page"], got["stay"]["hover"], got["stay"]["height"]), ([], [], got["stay"]["full_height"]))
        self.assertEqual((got["strip"]["alpha"], got["stay"]["alpha"]), (1, 1), "never see-through: hide mode is gone")
        self.assertEqual(got["opened"], 2, "the page itself is opened every time, whatever the setting")
        self.assertEqual(got["ordered_out"], 0, "the card never leaves the screen (row 16)")

    def test_fix3_hide_is_gone_and_an_unknown_setting_is_a_strip_said_once(self):
        """Review round 2: hide kept the card's whole frame, only see-through, so the first mouse move onto the opened page (which a
        big card mostly covers) brought it straight back over the page. GHOST_CARD_ASIDE is strip or stay; anything else is strip."""
        got = json.loads(self.run_bin("card-aside-selfcheck"))
        self.assertNotIn("hide", got)
        self.assertEqual(got["hide_is"], "strip")
        self.assertIn("GHOST_CARD_ASIDE=hide is not a setting (strip or stay)", got["hide_says"])
        with open(os.path.join(REPO, "window", "Sources", "App", "CardWindow.swift")) as f:
            src = f.read()
        self.assertEqual(src.count("CardAside.unknown(ProcessInfo.processInfo.environment)"), 1, "said once, when the window starts")


if __name__ == "__main__":
    unittest.main()
