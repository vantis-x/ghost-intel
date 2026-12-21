"""Lane 19i (the 19b / 19e Neon reviews): tour wording, and the assign card's empty box.
  1. Review a run moves no dial by design, whatever was clicked: the tour line says "learned: n/a" (as assign does), never "no".
  2. An assign card with no log draws no box: the people list takes the full width and the card is only as tall as its content.
     With a log the layout is as it was (the log on the left, the people on the right)."""
import os, tempfile, unittest

from tests.support import click_at
from tests.test_lane_19e import LATER, TourBase
from tests.test_window_feel import moment
from tests.test_card_window import WindowCase
from ghost import cards


class TestReviewLineSaysNA(TourBase):
    def test_review_says_learned_na_for_every_answer(self):
        for name, review in (("approve", click_at(1, cards=2)),
                             ("send notes", {"chosen": 0, "notes": [{"step": 2, "x": 0.4, "y": 0.3, "text": "The button is cut off"}]}),
                             ("later", LATER)):
            answer = lambda k, m, r=review: r if k == "review" else self.last(k, m)
            with self.subTest(name):
                lines = self.run_tour(answer)
                self.assertIn("learned: n/a", lines["review"], lines["review"])
                self.assertNotIn("learned: no", lines["review"], lines["review"])


def assign(log=None):
    details = None
    if log:
        details = os.path.join(tempfile.mkdtemp(), "ci.log")
        with open(details, "w") as f:
            f.write(log)
    return moment(cards.window_card(cards.build("assign", "Tour: who fixes the failing test?", "shop",
                                                to="model,I'll fix it myself,Dana", details=details), [0, 1, 2]))


LAYOUT = ("JSON.stringify({empty: !!document.querySelector('.empty'), log: !!document.querySelector('.log'),"
          " grid: document.querySelector('.mgrid').getBoundingClientRect().width,"
          " row: document.querySelector('.row').getBoundingClientRect().width,"
          " last: document.querySelector('.row:last-of-type') && [...document.querySelectorAll('.row')].pop().getBoundingClientRect().bottom,"
          " gridBottom: document.querySelector('.mgrid').getBoundingClientRect().bottom,"
          " h: window.GHOST.size().h})")


class TestAssignWithNoLogHasNoBox(WindowCase):
    def test_no_log_no_box_full_width_and_only_as_tall_as_its_content(self):
        out = self.card_eval(assign(), "0", LAYOUT)
        self.assertFalse(out["empty"], "an assign card with no log still drew the empty 'no log was sent' box")
        self.assertGreater(out["row"], out["grid"] * 0.9, "the people list must use the full width when there is no log")
        # the grid holds the list and the brain line, no fixed tall box under them
        self.assertLess(out["gridBottom"] - out["last"], 90, out)

    def test_with_a_log_the_layout_stays_two_columns(self):
        out = self.card_eval(assign("FAIL tests/test_pay.py::test_refund\nAssertionError: 12 != 10"), "0", LAYOUT)
        self.assertTrue(out["log"])
        self.assertFalse(out["empty"])
        self.assertLess(out["row"], out["grid"] * 0.6, "with a log the people stay on the right half")

    def test_no_log_card_is_shorter_than_the_card_with_a_log(self):
        small = self.card_eval(assign(), "0", LAYOUT)["h"]
        big = self.card_eval(assign("FAIL tests/test_pay.py::test_refund"), "0", LAYOUT)["h"]
        self.assertLess(small, big)


if __name__ == "__main__":
    unittest.main()
