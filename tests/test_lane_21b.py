"""Lane 21b: look-alike options are told apart by what differs (ghost/see.py).

Test C (2026-12-13, Tally landing): both refine rounds offered four variants of ONE page, each with one change further down (a bigger first
quote, a Monthly / Yearly toggle, a three-step strip, a blue closing panel). Drawn from the top at 1280x800 the four pictures were the
same, the reading wrote the same 50 words four times, the guesser said "All four options are described as identical" (sure 25) and the
picks taught almost nothing. Now each option is drawn framed on its OWN change, the reading is told what each option's code changes, and
a reply that describes two look-alike options the same way is refused (retried, never cached)."""
import gzip, json, os, re

from tests.support import Base, page
from ghost import llm, see

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "refine_rounds_test_c_2026-12-13.json.gz")


def rounds():
    with gzip.open(FIXTURE, "rt") as f:
        return json.load(f)


def html_render(html_text, out_path):
    """A fake picture that holds the page it was given, so a test can read what was drawn and how it was framed."""
    with open(out_path, "w") as f:
        f.write(html_text.ljust(800))


class SeeModel:
    """Answers the picture call. same=True: the Test C answer, one text for every picture."""

    def __init__(self, same=False):
        self.same, self.calls, self.prompts, self.drawn = same, [], [], {}

    def __call__(self, system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
        self.calls.append(tag)
        self.prompts.append(prompt)
        names = sorted(n for n in os.listdir(image_dir) if n.endswith(".png"))
        for n in names:
            with open(os.path.join(image_dir, n)) as f:
                self.drawn[n] = f.read()
        if self.same:
            out = {n: {"text": "Centered single-column landing hero on a light page, sparse and airy. Looks identical to the other options.",
                       "dials": None} for n in names}
        else:
            out = {n: {"text": "Changes %s. A light page, centered, airy spacing, short copy." % n, "dials": None} for n in names}
        out = json.dumps(out)
        if validate:
            validate(out)                       # the real llm.call retries a reply that fails this, and never caches it
        return out


class TestTellLookAlikesApart(Base):
    def setUp(self):
        super().setUp()
        see.render_png = html_render
        see._SECTIONS.clear()

    def test_each_refine_option_gets_its_own_change_named_from_the_code(self):
        r = rounds()
        for key, want in (("round1", ["quotes", "toggle", "steps", "closing"]), ("round2", ["quotes", "toggle", "faq", "closing"])):
            ch = see.variant_changes(r[key]["options"])
            self.assertIsNotNone(ch, key)
            self.assertEqual(len(ch), 4)
            for c, w in zip(ch, want):
                self.assertIn(w, c["hint"].lower(), (key, c["hint"]))
            self.assertEqual(len({c["hint"] for c in ch}), 4, key)
            self.assertEqual(len({c["region"] for c in ch}), 4, key)        # four different parts of the page, each framed on its own
        # framed on the part that changed, never the announcement strip or the hero at the top (generic <span>/<b> do not count)
        for key, parts in (("round1", ["quotes", "pricing", "steps", "closing blue"]), ("round2", ["quotes", "pricing", "faq", "closing blue"])):
            for c, part in zip(see.variant_changes(r[key]["options"]), parts):
                opened = re.match(r"<[^>]*>", c["page"][c["region"]:]).group(0)
                self.assertIn(part, opened, (key, opened))
                self.assertTrue(c["frame"] and c["frame"] in ("#" + part, "#ghost-change"), c["frame"])

    def test_options_that_are_not_variants_of_one_page_are_left_alone(self):
        self.assertIsNone(see.variant_changes([page(3), page(7)]))
        self.assertIsNone(see.variant_changes(["<html><body><h1>Warm paper</h1></body></html>",
                                               "<html><body><main>Night ledger</main></body></html>"]))

    def test_the_picture_call_is_told_what_each_variant_changes_and_draws_it_framed_on_that_change(self):
        fake = SeeModel()
        llm.call = fake
        opts = rounds()["round1"]["options"]
        texts = see.describe_options(opts, self.state)
        self.assertEqual(len(fake.calls), 1)                                 # one picture call per card, as before
        p = fake.prompts[0]
        self.assertIn("same page", p)
        self.assertIn("Log your hours", p)                                   # the three-step strip, named from its code
        self.assertIn("Monthly", p)
        self.assertEqual(len(set(texts)), 4)
        drawn = list(fake.drawn.values())
        self.assertTrue(all('id="ghost-change"' in d or "data-ghost-section" in d or "#ghost-change" in d for d in drawn))

    def test_a_reply_that_describes_look_alikes_the_same_is_refused_and_the_change_still_leads(self):
        fake = SeeModel(same=True)
        llm.call = fake
        opts = rounds()["round2"]["options"]
        texts = see.describe_options(opts, self.state)
        self.assertEqual(len(set(texts)), 4, texts)                          # never four times the same words
        for t, w in zip(texts, ["quote", "toggle", "faq", "closing"]):
            self.assertIn(w, t.lower(), t)
        self.assertEqual(self.state.read_json("see.json", {}), {})           # a refused reply is never cached

    def test_labels_the_agent_gave_lead_the_hint(self):
        fake = SeeModel()
        llm.call = fake
        opts = rounds()["round2"]["options"]
        labels = ["Change: bigger first quote", "Add: monthly / yearly price toggle", "Add: FAQ", "Change: blue closing panel"]
        see.describe_options(opts, self.state, labels=labels)
        self.assertIn("Add: monthly / yearly price toggle", fake.prompts[0])

    def test_a_variant_reading_does_not_stand_in_for_the_same_page_in_another_set(self):
        fake = SeeModel()
        llm.call = fake
        r = rounds()["round1"]["options"]
        see.describe_options(r, self.state)
        see.describe_options(r[:2] + [page(3)], self.state)                  # option 0 again, but next to other options
        self.assertEqual(len(fake.calls), 2)
