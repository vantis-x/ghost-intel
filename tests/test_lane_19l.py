"""Lane 19l: two findings from the Alex v3 real build (2026-12-13), rows 25 and 26 of the findings list.
1. The loop-back before/after picture uses the card's full width and frames the part that changed (whole page: top aligned).
2. A page option's name is never cut: a name holding a comma stays whole, a long name wraps.
The card page is loaded offscreen (no window on screen)."""
import json, os, unittest

from tests.support import click_at
from tests.test_card_window import WindowCase
from tests.test_wire_every_popup import WireBase
from tests.test_smooth_windows import data_url, loop_moment
from ghost import cards, tour

GREY, BLUE, HEAD = (210, 210, 205), (55, 131, 240), (0, 0, 1280, 90, (30, 30, 34))

FRAME = """(() => { const c = document.querySelector('[data-compare]'), w = document.querySelector('.win'), cs = getComputedStyle(w);
  const imgs = [...c.querySelectorAll('img')];
  return JSON.stringify(Object.assign(JSON.parse(c.dataset.crop || '{}'), {frameW: c.getBoundingClientRect().width,
    inner: w.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight),
    imgs: imgs.map(i => [i.style.width, i.style.transform])})); })()"""


class TestLoopBackPictureFillsTheCard(WindowCase):
    """Row 25: the picture was a small whole-page thumbnail (about a third of the card wide) with unreadable text."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        p = lambda name, boxes: data_url(tour.png(os.path.join(cls.dir, name), 1280, 2400, [HEAD] + boxes))
        cls.region_before = p("rb.png", [(64, 1900, 360, 220, GREY)])
        cls.region_after = p("ra.png", [(64, 1900, 760, 220, BLUE)])
        cls.whole_before = p("wb.png", [(0, 90, 1280, 2310, GREY)])
        cls.whole_after = p("wa.png", [(0, 90, 1280, 2310, BLUE)])

    def frame(self, before=None, after=None):
        return self.card_eval(loop_moment(before=before, after=after), "0", FRAME)

    def full_width(self, out):
        self.assertGreaterEqual(out["frameW"], out["inner"] - 2, "the picture does not use the card's full width: %r" % out)

    def test_a_change_in_one_region_is_framed_at_full_card_width(self):
        """Lane 20b: never zoomed to the change any more (it cut his headline mid-word): the whole picture, the change outlined on it."""
        out = self.frame(self.region_before, self.region_after)
        self.full_width(out)
        self.assertTrue(out["changed"])
        self.assertEqual((out["x"], out["w"]), (0, 1), "the whole picture across, never a crop")
        self.assertTrue(out["whole"])
        self.assertTrue(out["outlined"], "one region changed: it is outlined on the whole picture")
        # lane 21c: a picture taller than the frame scrolls (at full width) and opens scrolled to the change, so it is in view
        self.assertTrue(out["scroll"])
        self.assertTrue(out["y"] <= 1900 / 1280 <= out["y"] + out["h"], out)

    def test_the_whole_page_changed_shows_the_page_at_full_width_top_aligned(self):
        out = self.frame(self.whole_before, self.whole_after)
        self.full_width(out)
        self.assertEqual((out["x"], out["y"], out["w"]), (0, 0, 1))

    def test_no_before_shows_the_result_at_full_width_top_aligned(self):
        out = self.frame(after=self.region_after)
        self.full_width(out)
        self.assertEqual((out["x"], out["y"], out["w"]), (0, 0, 1))

    def test_the_slider_still_lines_up_before_and_after(self):
        for b, a in ((self.region_before, self.region_after), (self.whole_before, self.whole_after)):
            out = self.frame(b, a)
            self.assertEqual(len(out["imgs"]), 2)
            self.assertEqual(out["imgs"][0], out["imgs"][1], "before and after are not drawn at the same place and size")


SUBS = "Table with monthly, yearly and next charge, Grid of cards, Full-width card per subscription"


class TestOptionNamesAreNeverCut(WindowCase):
    """Row 26: "yearly and next charge" (front missing) and "Table with monthly" (end missing): the --choices text was split on every
    comma, so a name holding a comma became two names."""

    def test_a_name_holding_a_comma_stays_whole(self):
        self.assertEqual(cards.fit_names(SUBS, 3),
                         ["Table with monthly, yearly and next charge", "Grid of cards", "Full-width card per subscription"])

    def test_names_that_match_the_options_are_kept_as_given(self):
        self.assertEqual(cards.fit_names("Dark dashboard,Light cards", 2), ["Dark dashboard", "Light cards"])
        self.assertEqual(cards.fit_names(["A, b", "C"], 2), ["A, b", "C"])
        self.assertEqual(cards.fit_names("One; two, three; Four", 3), ["One", "two, three", "Four"])

    def test_a_page_title_name_is_not_cut_at_40_letters(self):
        t = "Subscriptions as a table with monthly, yearly and next charge columns"
        names = cards.guess_names(["<title>%s</title>" % t, "<title>Cards</title>"], ["a.html", "b.html"])
        self.assertEqual(names[0], t)

    def test_a_long_name_wraps_under_its_card_instead_of_being_cut(self):
        long = "Table with monthly, yearly and next charge, sorted by the biggest charge first, with a business tag on each row"
        card = cards.build("taste", "How the subscriptions section is laid out", "alex-finance", choices=[long, "Grid of cards", "Rows"])
        spec = cards.window_card(card, [0, 1, 2], pages=["<p>a</p>", "<p>b</p>", "<p>c</p>"])
        m = {"pick_id": "f1", "project": "alex-finance", "question": "q", "options": [{"html": "<p>%d</p>" % i} for i in range(3)], "card": spec}
        out = self.card_eval(m, "0", "(() => { const e = document.querySelector('[data-choice=\"0\"] [data-optname]'); const s = getComputedStyle(e);"
                                     "return JSON.stringify({text: e.textContent, fits: e.scrollWidth <= e.clientWidth + 1, lines: Math.round(e.clientHeight / parseFloat(s.lineHeight)),"
                                     "clip: s.textOverflow, ws: s.whiteSpace}); })()")
        self.assertEqual(out["text"], long)
        self.assertTrue(out["fits"], out)
        self.assertNotEqual(out["clip"], "ellipsis")
        self.assertNotEqual(out["ws"], "nowrap")


class TestTheAskCommandKeepsWholeNames(WireBase):
    """Row 26 end to end: `ghost-fork ask --card taste --choices "..."` with a comma inside a name, as the builder sent it."""

    def test_each_card_shows_its_whole_name(self):
        _, out, win = self.run_cli("--card", "taste", "--project", "shop", "--question", "How the subscriptions section is laid out",
                                   "--options", *self.pages, "--choices", SUBS, answer=lambda m: click_at(0, cards=3))
        order = self.rows()[-1]["shown_order"]
        names = ["Table with monthly, yearly and next charge", "Grid of cards", "Full-width card per subscription"]
        self.assertEqual([x["label"] for x in win.moments[-1]["card"]["choices"]], [names[i] for i in order])


if __name__ == "__main__":
    unittest.main()
