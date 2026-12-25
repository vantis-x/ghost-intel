"""Lane 45, bug 2: the Open key (O) failed where a click on the same button worked.

The rule: on a card that has the keyboard, O does exactly what a click on "Open result" does: it asks for the same page, once. Asking
for the same page again within a moment (a second press, a double click, a click then the key) opens nothing new; asking again later,
or for another page, opens it. A letter typed in the note line is a letter. The window works wherever it is started from, also when
the HOME folder it is given is not there.

Every key here is a real key event sent to the real card window (tests/lane45_window.py); nothing calls the page's key handler.
"""
import os
import shutil
import sys
from unittest import skipUnless

from tests import lane45_window as window
from tests.test_cards import CardBase

ONCE = ("Fix window/Sources/App/CardWindow.swift CardLive.handle(), case \"open\": the same page asked for again within "
        "CardOpen.again seconds must open nothing new. ")


@skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires the native macOS card window")
class TestOpenKey(window.Built, CardBase):
    def setUp(self):
        super().setUp()
        self.missing_home = dict(os.environ)
        os.makedirs(os.environ["HOME"])                    # the sealed test HOME is not made by default: see the last test
        self.moment, self.pages = window.moment(self.tmp, self.png, ("after", "before"))

    def run_steps(self, *steps, **kw):
        got = window.run(self.bin, self.moment, list(steps), **kw)
        self.assertEqual(got["page"]["answers"], 0, "Opening a page must never answer the card")
        return got

    def test_the_key_opens_what_the_click_opens(self):
        clicked = self.run_steps("take", "click:after")
        self.assertEqual(clicked["opened"], [self.pages["after"]])
        for steps in (["take", "key:o"], ["take", "shift:o"], ["take", "held:o"]):
            with self.subTest(steps=steps):
                got = self.run_steps(*steps)
                self.assertEqual(got["opened"], clicked["opened"],
                                 "A real O press on a card that has the keyboard must open the same page as the click, once "
                                 "(window/card.html GHOST_API.press, key \"o\")")
                self.assertTrue(got["aside"], "After opening, the card steps aside exactly as it does after the click")

    def test_asking_twice_in_a_moment_opens_one_page(self):
        for steps in (["take", "key:o", "key:o"], ["take", "click:after", "click:after"], ["take", "click:after", "key:o"],
                      ["take", "key:o", "key:o", "key:o", "click:after"]):
            with self.subTest(steps=steps):
                self.assertEqual(self.run_steps(*steps)["opened"], [self.pages["after"]], ONCE)
        got = self.run_steps("take", "key:o", "aside", "key:o", "aside")
        self.assertEqual(got["opened"], [self.pages["after"]], ONCE)
        self.assertTrue(got["aside"], "A repeated ask opens nothing new but must still leave the card aside, clear of the page: "
                                      "CardLive.handle() calls stepAside for a repeat too")

    def test_asking_again_later_opens_it_again(self):
        got = self.run_steps("take", "key:o", "wait:5", "key:o")
        self.assertEqual(got["opened"], [self.pages["after"]] * 2,
                         "A press seconds later is the person asking again (they closed the tab): it must open. Keep "
                         "CardOpen.again short in window/Sources/App/CardWindow.swift")

    def test_another_page_right_after_still_opens(self):
        got = self.run_steps("take", "click:before", "click:after", "click:before")
        self.assertEqual(got["opened"], [self.pages["before"], self.pages["after"], self.pages["before"]],
                         "Only the SAME page asked for twice in a row is dropped: compare the target in CardLive.handle()")

    def test_a_letter_in_the_note_line_is_a_letter(self):
        got = self.run_steps("take", "note", "type:not too bold", "key:o")
        self.assertEqual(got["page"]["note"], "not too boldo",
                         "Every letter typed in the note line must stay in the note: the keydown handler in window/card.html must "
                         "leave keys alone while the note line has the caret")
        self.assertEqual(got["opened"], [], "Typing a note must not open a page")

    def test_esc_leaves_the_note_line_and_then_the_key_opens(self):
        got = self.run_steps("take", "note", "type:not too bold", "esc", "key:o")
        self.assertEqual(got["opened"], [self.pages["after"]],
                         "Esc must take the caret out of the note line so the next O is the Open key again "
                         "(window/card.html keydown: Escape in the note line blurs it)")
        self.assertEqual(got["page"]["note"], "not too bold", "Leaving the note line keeps the words typed so far")

    def test_a_key_the_card_does_not_have_opens_nothing_and_says_so(self):
        got = self.run_steps("key:o")
        self.assertEqual(got["opened"], [])
        self.assertIn("Key not taken", got["page"]["hint"],
                      "A key pressed before the card has the keyboard is dropped and said on the card (window/card.html keyHint)")

    def test_the_key_brings_the_page_up_again_from_the_strip(self):
        got = self.run_steps("take", "key:o", "aside", "wait:5", "key:o", "aside")
        self.assertEqual(got["opened"], [self.pages["after"]] * 2)
        self.assertTrue(got["aside"], "After the second open the card is aside again, not left covering the page")

    def test_it_opens_when_the_home_folder_it_was_given_is_not_there(self):
        self.assertFalse(os.path.exists(self.missing_home["HOME"] + "-none"))
        env = dict(self.missing_home, HOME=self.missing_home["HOME"] + "-none")
        got = self.run_steps("take", "key:o", env=env)
        self.assertEqual(got["opened"], [self.pages["after"]],
                         "The card window must load when HOME names a folder that does not exist: make the folder before the web "
                         "view is made (window/Sources/App/Page.swift WebHome.ensure, called from CardLive.configuration)")

