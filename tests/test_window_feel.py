"""Lane 19d: the card window feels right (the owner's tour video, 2026-12-12). Rows of the findings list
(handoffs in the workspace, ghost-intel-findings-2026-12-12.md): 16 the card goes away and pops back up, 17 the main yes is Enter,
18 buttons have a hover and a press, 22 the assign card selects first and sends on Enter.
The card page is loaded offscreen and the live window runs with a recording panel: nothing is ever put on screen."""
import json, os, re, unittest

from tests.support import REPO
from tests.test_card_window import WindowCase
from ghost import cards

KEY = "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true}));"
# every answer the page gives, written down (answer is a plain function on the page, so the test can wrap it)
SPY = "window.__ans = []; var __a = answer; answer = function (c, e) { window.__ans.push([c, e || {}]); return __a(c, e); };"
CAPS = ("JSON.stringify([...document.querySelectorAll('.btn')].map(b => { const c = (b.querySelector('.cap') || {}).textContent || '';"
        " return [b.textContent.replace(c, '').trim(), c]; }))")


def moment(card):
    card["html"] = cards.page(card)
    return {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": card}


def word(kind, **kw):
    return moment(cards.window_card(cards.build(kind, "Tour: a %s card" % kind, "shop", **kw), list(range(4 if kind == "assign" else 2))))


def large(kind, done_label):
    c = cards.build(kind, "Tour: pick a look", "shop", choices="Calm,Bold,Dense")
    return moment(cards.window_card(c, [0, 1, 2], pages=["<p>a</p>", "<p>b</p>", "<p>c</p>"], extra={"done_label": done_label}))


class TestRow16TheCardNeverLeavesTheScreen(WindowCase):
    """Row 16: giving the keyboard back took the card window off screen and put it back (orderOut + orderFrontRegardless). On his
    screen the card visibly went away and came back every time the mouse left it. The keyboard now goes back without the card window
    ever being ordered out or re-ordered: nothing on screen changes."""

    def test_the_card_window_is_never_ordered_out_between_appear_and_the_answer(self):
        got = json.loads(self.run_bin("card-focus-selfcheck"))
        self.assertGreater(sum(s.count("give") for s in got["scenes"].values()), 3, "the scenes must give the keyboard back")
        self.assertEqual((got["card_ordered_out"], got["card_ordered_front_again"]), (0, 0),
                         "the card window left the screen (or was put in front again) to give the keyboard back")
        self.assertTrue(got["keys_go_back_through_another_window"])


class TestRow17EnterIsTheMainYes(WindowCase):
    """Row 17: "why is this two ... why is D the looks good chip ... it should be like enter or something normal"."""

    def run_keys(self, m, keys):
        js = SPY + "window.GHOST.mouse(20, 20, true); window.GHOST.focus();" + "".join(KEY % k for k in keys)
        return self.card_eval(m, js + " 0", "JSON.stringify({ans: window.__ans, caps: %s})" % CAPS[len("JSON.stringify("):-1])

    def test_enter_answers_the_main_yes_on_every_word_card_and_2_does_not(self):
        for kind, yes in (("ship", "Ship it"), ("rename", "Rename it"), ("approve", "Approve"), ("compare", "Looks good"),
                          ("loopback", "Looks good"), ("review", "Send notes")):
            with self.subTest(kind):
                m = word(kind)
                out = self.run_keys(m, ["2", "1"])
                self.assertEqual(out["ans"], [], "a number answered a %s card" % kind)
                out = self.run_keys(m, ["Enter"])
                self.assertEqual([a[0] for a in out["ans"]], [1])
                caps = dict(out["caps"])
                self.assertEqual(caps[next(t for t in caps if t.startswith(yes))], "⏎", "the %s button's key hint must say Enter" % yes)
                self.assertFalse([t for t, c in out["caps"] if c in ("1", "2", "D")], out["caps"])

    def test_enter_is_looks_good_on_the_big_window_and_d_is_nothing(self):
        for kind, done in (("taste", "Looks good"), ("satisfied", "Looks good, ship it")):
            with self.subTest(kind):
                m = large(kind, done)
                self.assertEqual(self.run_keys(m, ["d"])["ans"], [])
                out = self.run_keys(m, ["Enter"])
                self.assertEqual(out["ans"], [[None, {"done": True, "key": "return"}]])
                self.assertEqual(dict(out["caps"])[done], "⏎")
                out = self.run_keys(m, ["2"])                   # numbers still pick the numbered builds
                self.assertEqual([a[0] for a in out["ans"]], [1])


class TestRow22AssignSelectsThenSends(WindowCase):
    """Row 22: "this should be a click, and then whichever one I click, I then have to press enter ... it shouldn't be like preset"."""

    def m(self):
        return moment(cards.window_card(cards.build("assign", "Tour: who fixes the failing test?", "shop",
                                                    to="model,I'll fix it myself,Dana"), [0, 1, 2], guess=2))

    STATE = ("JSON.stringify({ans: window.__ans, on: [...document.querySelectorAll('.row.on')].map(r => +r.dataset.choice), "
             "give: document.querySelector('[data-give] .lbl').textContent, "
             "names: [...document.querySelectorAll('.row')].map(r => r.querySelector('[data-name]').textContent)})")

    def test_nothing_is_selected_at_first_and_enter_alone_sends_nothing(self):
        out = self.card_eval(self.m(), SPY + KEY % "Enter" + " 0", self.STATE)
        self.assertEqual((out["ans"], out["on"]), ([], []))
        self.assertEqual(out["names"], ["Let the model fix it", "I'll fix it myself", "Dana"])

    def test_a_click_selects_and_enter_sends_the_selected_one(self):
        out = self.card_eval(self.m(), SPY + "document.querySelector('.row[data-choice=\"2\"]').click();"
                             "window.__mid = window.__ans.length;" + KEY % "Enter" + " 0",
                             "JSON.stringify({mid: window.__mid, ans: window.__ans})")
        self.assertEqual(out["mid"], 0, "a click on a person must only select them")
        self.assertEqual([a[0] for a in out["ans"]], [2])

    def test_number_and_arrow_keys_select_and_the_button_sends(self):
        out = self.card_eval(self.m(), SPY + KEY % "1" + KEY % "ArrowDown" + " 0", self.STATE)
        self.assertEqual((out["ans"], out["on"]), ([], [1]))
        self.assertIn("myself", out["give"].lower())
        out = self.card_eval(self.m(), SPY + KEY % "3" + "document.querySelector('[data-give]').click(); 0", self.STATE)
        self.assertEqual([a[0] for a in out["ans"]], [2])

    def test_the_tour_asks_with_the_model_myself_and_one_teammate(self):
        with open(os.path.join(REPO, "ghost", "tour.py")) as f:
            src = f.read()
        to = re.search(r'card_ask\("assign",[^)]*to="([^"]+)"', src).group(1)
        self.assertEqual(to.split(","), ["model", "I'll fix it myself", "Dana"])


class TestRound2AHeldKeyNeverAnswers(WindowCase):
    """Round 2 blocker (outside review): finishing a note with a HELD Enter (or Esc) sent the card. Keydown 1 closed the note line, the
    key-repeat then answered "Looks good". Answering keys ignore key-repeat on every card, and the Enter or Esc that closes a note line
    never also answers, not even a fresh press within 300 ms. A press after that answers as usual."""

    FIRST = (SPY + "window.GHOST.mouse(20, 20, true); window.GHOST.focus(); window.GHOST.press('tab');"
             "var i = document.querySelector('input[data-gnote-in]'); i.value = 'make it blue';"
             "i.dispatchEvent(new KeyboardEvent('keydown', {key: '%(k)s', bubbles: true}));"
             "window.__closed = document.activeElement !== i;"
             "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%(k)s', bubbles: true, repeat: true}));"
             "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%(k)s', bubbles: true, repeat: true}));"
             "window.__held = window.__ans.length;"
             "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%(k)s', bubbles: true}));"
             "window.__fresh = window.__ans.length; 0")
    THEN = ("window.__ans.length = 0; document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));"
            "JSON.stringify({closed: window.__closed, held: window.__held, fresh: window.__fresh, later: window.__ans.length})")

    def cases(self):
        loop = cards.window_card(cards.build("loopback", "Made the title bigger", "shop"), [0, 1])
        yield "loopback", moment(loop)
        yield "taste", large("taste", "Looks good")
        yield "satisfied", large("satisfied", "Looks good, ship it")
        yield "refine", large("refine", "This is it")

    def test_a_held_enter_or_esc_that_closes_a_note_never_answers(self):
        for name, m in self.cases():
            for k in ("Enter", "Escape"):
                with self.subTest(name, key=k):
                    out = self.card_eval(m, self.FIRST % {"k": k}, self.THEN)
                    self.assertEqual(out, {"closed": True, "held": 0, "fresh": 0, "later": 1}, name)

    def test_a_held_answer_key_never_repeats_on_any_card(self):
        js = (SPY + "window.GHOST.mouse(20, 20, true); window.GHOST.focus();"
              "document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, repeat: true}));"
              "document.dispatchEvent(new KeyboardEvent('keydown', {key: ' ', bubbles: true, repeat: true}));"
              "document.dispatchEvent(new KeyboardEvent('keydown', {key: '2', bubbles: true, repeat: true}));"
              "window.__n = window.__ans.length; 0")
        for name, m in [("ship", word("ship"))] + list(self.cases()):
            with self.subTest(name):
                self.assertEqual(self.card_eval(m, js, "JSON.stringify(window.__n)"), 0)


class TestRound2AssignHint(WindowCase):
    def test_the_hint_goes_back_once_a_person_is_picked(self):
        m = TestRow22AssignSelectsThenSends.m(None)
        out = self.card_eval(m, SPY + KEY % "Enter" + "window.__nag = document.querySelector('[data-give-hint]').textContent;" + KEY % "2" + " 0",
                             "JSON.stringify([window.__nag, document.querySelector('[data-give-hint]').textContent])")
        self.assertEqual(out[0], "pick who takes it first")
        self.assertNotIn("first", out[1])


class TestRow18ButtonsHaveFeel(unittest.TestCase):
    """Row 18: every button and chip answers the mouse (hover) and the press, in the option cards' motion, and stays still under
    Reduce Motion."""

    def test_buttons_rows_and_chips_have_a_hover_and_a_press_and_respect_reduced_motion(self):
        with open(os.path.join(REPO, "window", "card.html")) as f:
            css = f.read().split("</style>")[0]
        for sel in (".btn:hover", ".btn:active", ".row:hover", ".row:active", ".x:hover", ".x:active"):
            self.assertTrue(sel in css, "no %s style" % sel)
        rm = re.findall(r"@media \(prefers-reduced-motion:reduce\)\{([^@]*)\}", css)
        self.assertTrue(any(".btn" in block and "transform:none" in block for block in rm), "Reduce Motion must stop the button motion")


if __name__ == "__main__":
    unittest.main()
