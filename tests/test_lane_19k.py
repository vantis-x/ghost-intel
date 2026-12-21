"""Lane 19k item 1. A section choice must teach: the reading of each option (what the voter and the dials see) is drawn on the part of
the page that differs, not the top of the page. (Item 2, the loop-back note, is tests/test_lane_19k_note.py.)

Evidence: the real Alex v3 build of 2026-12-13. Records f20261213121622-02533b (subscriptions) and f20261213121659-44ab82 (taxes) said
"All three options are described identically" and learned no dial: each option was drawn at 1280x800 from the top of the page, and the
three pictures were the same bytes, because the options differ only inside #subs / #taxes, further down. The fixture holds those six real
option pages (sample data only, nothing personal), copied from forks.jsonl.

The section tests use the real headless shell (no window, no Dock icon; see ghost/see.py) and a stand-in model that reads each picture's
bytes: the same picture gets the same words and the same dial numbers, a different picture gets different ones. So "the readings differ"
here means exactly "the pictures the reader drew differ".
"""
import gzip, hashlib, json, os, unittest

from tests import support
from tests.support import Base
from ghost import dials, learn as learn_mod, llm, see

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "section_forks_2026-12-13.json.gz")
SHELL = see.headless_shell()            # read before the hermetic HOME hides it


def forks():
    with gzip.open(FIXTURE, "rt") as fh:
        return json.load(fh)


class PictureModel:
    """Stands in for the picture model: one description and one set of dial numbers per distinct picture (by its bytes)."""

    def __init__(self):
        self.prompts = []

    def __call__(self, system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
        assert tag.startswith("see"), tag
        self.prompts.append(prompt)
        digests = {}
        for name in sorted(os.listdir(image_dir)):
            with open(os.path.join(image_dir, name), "rb") as fh:
                digests[name] = hashlib.sha1(fh.read()).hexdigest()
        rank = {d: i for i, d in enumerate(sorted(set(digests.values())))}
        page_dials = dials.KIND_DIALS["page"]
        return json.dumps({n: {"text": "A section drawn as picture %s, laid out its own way." % d[:10],
                               "dials": {k: rank[d] % 5 for k in page_dials}} for n, d in digests.items()})


@unittest.skipUnless(SHELL, "the headless shell is not installed")
class TestSectionReading(Base):
    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL
        see.render_png = self._saved[1]           # the real drawing, not the test's fake
        self.model = PictureModel()
        llm.call = self.model

    def test_the_part_that_differs_is_found_on_the_real_pages(self):
        f = forks()
        self.assertEqual(see.differing_section(f["subs"]["options"]), "#subs")
        self.assertEqual(see.differing_section(f["taxes"]["options"]), "#taxes")

    def test_a_whole_page_change_has_no_section(self):
        self.assertIsNone(see.differing_section([support.page(2), support.page(5)]))
        self.assertIsNone(see.differing_section([support.page(2)]))

    def _reads_and_learns(self, name):
        fk = forks()[name]
        htmls = fk["options"]
        texts, vecs = see.describe_with_dials(htmls, self.state)
        self.assertEqual(len(set(texts)), 3, "the three readings must differ: %s" % texts)
        self.assertTrue(all(vecs) and len({json.dumps(v, sort_keys=True) for v in vecs}) == 3, vecs)
        self.assertIn("#%s" % name, self.model.prompts[-1])            # the model is told it sees one section of the page
        moment = {"pick_id": fk["fork_id"], "project": "alex-finance", "options": htmls, "question": fk["question"]}
        learned = learn_mod.quick(moment, None, {"chosen": fk["chosen"], "ms_to_pick": 21577, "source": "click", "action": "ask"},
                                  "alex-finance", self.state)
        self.assertTrue(learned, "a section pick must teach at least one dial")

    def test_subscriptions_pick_reads_three_different_options_and_teaches(self):
        self._reads_and_learns("subs")

    def test_taxes_pick_reads_three_different_options_and_teaches(self):
        self._reads_and_learns("taxes")


if __name__ == "__main__":
    unittest.main()
