"""Lane 19o. Section picks still taught nothing on 3 of 5 section cards (the shop-tracker build of 2026-12-13 14:23, on main d5da8b2).

Evidence: records f20261213143241-* (#trend), f20261213143256-* (#best) and f20261213143612-* (#tax) have used: guess and
dials_learned: []. Their options are the SAME page except one attribute on the <html> tag (data-l-best="b"), and the page's CSS does the
switching ([data-l-best="b"] #best .body {...}). The body text and the script-drawn page are identical, so the lane 19k finder saw no
differing part, every option was drawn from the top of the page, every reading was the same, and the dials moved nowhere.
#month "learned" only by luck: its option a (the base page, shared by every section card) came back from the cache with the reading
drawn for the chart card. The fixture holds those real option pages (sample shop data), each card's page once plus its <html> tags.
"""
import gzip, json, os, unittest
from unittest import mock

from tests.support import Base
from tests.test_lane_19k import PictureModel, SHELL
from ghost import dials, learn as learn_mod, llm, memory, see

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "section_forks_2026-12-13_shop.json.gz")


def card(name):
    with gzip.open(FIXTURE, "rt") as fh:
        c = json.load(fh)["pages"][name]
    return c["fork_id"], [c["page"].replace("@@HTML@@", t, 1) for t in c["html_tags"]]


class TestStyleSwitchedSection(unittest.TestCase):
    """Item 1: the part a CSS switch on <html> restyles is found from the HTML alone (no browser)."""

    def test_each_section_card_finds_its_section(self):
        for name in ("month", "trend", "best", "tax"):
            self.assertEqual(see._section_by_style(card(name)[1]), "#" + name, name)

    def test_whole_page_cards_have_no_section(self):
        self.assertIsNone(see._section_by_style(card("look")[1]))      # [data-look="b"] { ... }: the whole page
        self.assertIsNone(see._section_by_style(card("copy")[1]))      # wording everywhere, no CSS rule at all

    def test_rules_on_two_separate_parts_are_not_one_section(self):
        page = ('<html data-v="a"><head><style>[data-v="b"] #one .x{color:red}[data-v="b"] #two .y{color:red}</style></head>'
                '<body><div id="one"><p class="x">1</p></div><div id="two"><p class="y">2</p></div></body></html>')
        self.assertIsNone(see._section_by_style([page, page.replace('data-v="a"', 'data-v="b"', 1)]))


@unittest.skipUnless(SHELL, "the headless shell is not installed")
class TestSectionCardsTeach(Base):
    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL
        see.render_png = self._saved[1]           # the real drawing, not the test's fake
        self.model = PictureModel()
        llm.call = self.model

    def _reads_and_learns(self, name):
        fid, htmls = card(name)
        self.assertEqual(see.differing_section(htmls), "#" + name)
        texts, vecs = see.describe_with_dials(htmls, self.state)
        self.assertEqual(len(set(texts)), len(htmls), "the readings must differ: %s" % texts)
        self.assertTrue(all(vecs) and len({json.dumps(v, sort_keys=True) for v in vecs}) == len(htmls), vecs)
        self.assertIn("#" + name, self.model.prompts[-1])
        moment = {"pick_id": fid, "project": "shop-tracker", "options": htmls, "question": "How the %s section is laid out" % name}
        learned = learn_mod.quick(moment, None, {"chosen": 0, "ms_to_pick": 21000, "source": "click", "action": "ask"},
                                  "shop-tracker", self.state)
        self.assertTrue(learned, "a section pick must teach at least one dial")
        return texts

    def test_trend_pick_teaches(self):
        self._reads_and_learns("trend")

    def test_best_pick_teaches(self):
        self._reads_and_learns("best")

    def test_tax_pick_teaches(self):
        self._reads_and_learns("tax")

    def test_the_shared_base_page_is_read_again_on_each_section(self):
        """Item 2: option a is the same base page on every section card. Its reading framed on #trend must not stand in for #best."""
        trend = self._reads_and_learns("trend")
        calls = len(self.model.prompts)
        best = self._reads_and_learns("best")
        self.assertEqual(len(self.model.prompts), calls + 1, "the #best card is drawn and read, not taken from the #trend cache")
        self.assertNotEqual(trend[0], best[0], "option a read on #best, not the #trend reading")
        again, _ = see.describe_with_dials(card("best")[1], self.state)
        self.assertEqual(again, best)                             # the same card asked again is a cache hit
        self.assertEqual(len(self.model.prompts), calls + 1)


BEST = ["Two columns side by side: a ranked list of five best sellers with share bars, and the regulars as small cards on the right.",
        "One column: a ruled table of best sellers with five columns, then the regulars as a second table below it.",
        "Tabs over one panel: best sellers in one tab, regulars in the other; only one list shows at a time."]
NOTHING = {"supports": [], "contradicts": [], "new": [], "rewrite": []}


class TestAPickIsNeverLost(Base):
    """Item 3: an answered section card whose options read differently, where no dial moved and the model wrote no line (the reader found
    no scale they differ on: table vs list vs tabs), still writes one plain line on the project, so the pick is never lost."""

    def learn_with(self, question, prediction_extra=None, pick_id="B1", chosen=0, reply=NOTHING):
        out = json.dumps(reply)

        def model(system, prompt, *a, **k):
            k["validate"](out)
            return out
        moment = {"pick_id": pick_id, "project": "shop-tracker", "options": card("best")[1], "question": question}
        pred = dict({"pick": 1, "sure": 35, "reason": "a guess", "line": "none", "used": "guess"}, **(prediction_extra or {}))
        with mock.patch.object(learn_mod.llm, "ask", model):
            learn_mod.learn(moment, pred, {"chosen": chosen, "ms_to_pick": 26220, "source": "click", "action": "ask"},
                            "shop-tracker", self.state, descs=BEST)
        return memory.lean(self.state, "shop-tracker").lines, self.state.read_jsonl("record.jsonl")[-1]

    def test_a_pick_that_moved_no_dial_writes_a_plain_line(self):
        lines, rec = self.learn_with("How best sellers and regulars are laid out")
        self.assertEqual(rec["dials_learned"], [])
        self.assertEqual(len(lines), 1, lines)
        text = lines[0]["text"]
        self.assertTrue(text.startswith("For best sellers and regulars you picked two columns side by side"), text)
        self.assertIn("over one column", text)
        self.assertFalse(memory.about_position(text))
        self.assertTrue(rec["plain_line"].startswith("added:"), rec)

    def test_the_same_section_picked_again_the_other_way_counts_against_that_line(self):
        self.learn_with("How best sellers and regulars are laid out")
        lines, rec = self.learn_with("How best sellers and regulars are laid out", pick_id="B2", chosen=2)
        self.assertEqual(len(lines), 1)                             # the memory's own rule for an opposite claim on the same screens
        self.assertEqual(lines[0]["broke"], 1.0)
        self.assertIn("plain_line", rec)

    def test_plain_words(self):
        self.assertEqual(learn_mod._subject("How the 'Money in, money out' section is laid out"), "the 'Money in, money out' section")
        self.assertEqual(learn_mod._subject("How the sales tax set-aside is shown"), "sales tax set-aside")
        self.assertEqual(learn_mod._short("Dark chart panel with two thin weekly lines, blue revenue above orange costs, and dots."),
                         "dark chart panel with two thin weekly lines")

    def test_a_pick_that_moved_a_dial_writes_no_plain_line(self):
        vecs = [{k: i for k in dials.KIND_DIALS["page"]} for i in (0, 2, 4)]
        lines, rec = self.learn_with("How best sellers and regulars are laid out", {"option_dials": vecs})
        self.assertTrue(rec["dials_learned"])
        self.assertEqual(lines, [])

    def test_a_line_the_model_wrote_is_enough(self):
        reply = dict(NOTHING, new=[{"text": "You want best sellers ranked, not tabled.", "topic": "layout", "stance": "ranked list",
                                    "scope": "project"}])
        lines, rec = self.learn_with("How best sellers and regulars are laid out", reply=reply)
        self.assertEqual([l["text"] for l in lines], ["You want best sellers ranked, not tabled."])
        self.assertNotIn("plain_line", rec)

    def test_a_whole_page_choice_writes_no_plain_line(self):
        out = json.dumps(NOTHING)
        moment = {"pick_id": "W1", "project": "shop-tracker", "options": card("look")[1], "question": "Overall look of the dashboard"}
        with mock.patch.object(learn_mod.llm, "ask", lambda *a, **k: (k["validate"](out), out)[1]):
            learn_mod.learn(moment, {"pick": 1, "sure": 35, "reason": "r", "line": "none"}, {"chosen": 0, "ms_to_pick": 9000,
                            "source": "click", "action": "ask"}, "shop-tracker", self.state, descs=BEST)
        self.assertEqual(memory.lean(self.state, "shop-tracker").lines, [])

    def test_a_card_writes_no_plain_line(self):
        lines, rec = self.learn_with("card:loopback Best sellers are now a ranked list")
        self.assertEqual(lines, [])


if __name__ == "__main__":
    unittest.main()
