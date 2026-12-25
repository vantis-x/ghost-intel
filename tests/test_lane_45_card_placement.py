"""Lane 45, bug 3: the card sat on top of the site it had just opened.

The rule: once a page is opened from the card, the card steps aside to a place where it covers none of the site window's top-left
400 by 300 points (where a page starts) and only a small part of the window at all; it stays whole on the screen and still shows the
question and its answer buttons, so the site and the card can both be used without moving either by hand.

The real live window places the real card page here (tests/lane45_window.py); the screen and the browser window are given by the
test, and nothing is put on screen. Rectangles are [x, y, width, height] in screen points from the top-left corner.
"""
import shutil
import sys
from unittest import skipUnless

from tests import lane45_window as window
from tests.test_cards import CardBase

MENU = 25
START = (400, 300)       # the part of the site a page starts in
SMALL_PART = 0.2         # the most of the site window the card may cover


def overlap(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def maximized(w, h):
    return [0, MENU, w, h - MENU]


# name -> (screen width, screen height, the browser window or None when it is not known)
SCREENS = {
    "small laptop, site maximized": (1280, 800, maximized(1280, 800)),
    "13 inch laptop, site maximized": (1440, 900, maximized(1440, 900)),
    "old projector, site maximized": (1024, 768, maximized(1024, 768)),
    "tiny screen, site maximized": (800, 600, maximized(800, 600)),
    "wide screen, site on the right half": (3440, 1440, [1720, MENU, 1720, 1415]),
    "wide screen, site on the left half": (3440, 1440, [0, MENU, 1720, 1415]),
    "site in a small window bottom right": (1512, 982, [900, 500, 600, 460]),
    "site in a small window bottom left": (1512, 982, [0, 500, 700, 480]),
    "site in a low window in the middle": (1512, 982, [400, 600, 700, 380]),
    "site in a low window right of the middle": (1512, 982, [700, 560, 780, 420]),
    "site window not found": (1920, 1080, None),
}


@skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "Requires the native macOS card window")
class TestCardStepsAsideOfTheSite(window.Built, CardBase):
    def setUp(self):
        super().setUp()
        self.moment, self.pages = window.moment(self.tmp, self.png)

    def opened(self, w, h, browser, steps=("take", "click:after", "aside"), **more):
        setup = dict({"frame": [0, 0, w, h], "visible": [0, 0, w, h - MENU], "browser": browser}, **more)
        got = window.run(self.bin, self.moment, list(steps), setup=setup, env=self.home())
        self.assertEqual(got["opened"], [self.pages["after"]])
        return got

    def home(self):
        import os
        os.makedirs(os.environ["HOME"], exist_ok=True)     # the sealed test HOME is not made by default
        return dict(os.environ)

    def check(self, got, w, h, browser, name):
        card, where = got["card"], "%s (screen %dx%d, site %s, card %s). " % (name, w, h, browser, got["card"])
        fix = ("Fix the placement in window/Sources/Core/Card.swift CardAside.stripFrame(): choose the spot on the screen edge that "
               "keeps the card clear of the site. ")
        self.assertTrue(got["aside"], where + "The card must step aside when a page is opened from it (CardLive.stepAside)")
        self.assertNotEqual(card, got["full"], where + "The card did not move")
        self.assertTrue(card[0] >= 0 and card[1] >= MENU and card[0] + card[2] <= w and card[1] + card[3] <= h,
                        where + "The card must stay whole on the screen. " + fix)
        self.assertGreaterEqual(len(got["page"]["strip"]), 2, where + "The card aside must still show its answer buttons "
                                                                      "(window/card.html stripHtml)")
        self.assertEqual(got["page"]["strip_title"], "Review the result", where + "The card aside must still say what it asks")
        if browser:
            start = [browser[0], browser[1], min(START[0], browser[2]), min(START[1], browser[3])]
            self.assertEqual(overlap(card, start), 0, where + "The card covers the top-left of the site, where the page starts. " + fix)
            self.assertLessEqual(overlap(card, browser) / float(browser[2] * browser[3]), SMALL_PART,
                                 where + "The card covers too much of the site. " + fix)

    def test_the_card_is_clear_of_the_site_on_every_screen(self):
        for name, (w, h, browser) in SCREENS.items():
            with self.subTest(screen=name):
                self.check(self.opened(w, h, browser), w, h, browser, name)

    def test_the_key_places_the_card_like_the_click(self):
        w, h, browser = SCREENS["small laptop, site maximized"]
        by_click = self.opened(w, h, browser)
        by_key = self.opened(w, h, browser, steps=("take", "key:o", "aside"))
        self.assertEqual(by_key["card"], by_click["card"], "O and the click must leave the card in the same place")

    def test_a_site_window_that_shows_up_after_the_open_is_still_cleared(self):
        w, h, late = 1512, 982, [756, MENU, 756, 957]
        got = self.opened(w, h, None, browser_later=late)
        self.assertGreaterEqual(got["lookups"], 2, "The window must look for the browser again once it has had time to open "
                                                   "(CardLive.stepAside)")
        self.check(got, w, h, late, "site window appears a second after the open")
