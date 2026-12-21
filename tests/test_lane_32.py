"""Lane 32: (1) an option whose part that differs draws empty is refused before any window opens; (2) in a refine round, the note
that opened it leads the guess.

Rule 1, in one sentence: when the part that differs is empty in one option and full in the others, ask (and a refine round) is refused
before the window opens, naming the blank file; a real minimal choice (an empty state, one big line, airy, a dark page, a removal that
says so) is shown. Rule 2: in a refine round the newest review or round note of the same build goes to the guesser first, above lines,
recent picks and dials, and the guess does what it asks; no note = as before; it is never written as a memory line.
None of the pages below are the test F pages (Harbor's list and chart): other products, other layouts, light and dark.
"""
import json, os, shutil, unittest
from unittest import mock

from tests import support
from ghost import builds, cardcheck, fork, memory, predict as predict_mod, see

SHELL = see.headless_shell()
DRAWS = bool(SHELL) and bool(shutil.which("sips"))

CSS = """<style>body{margin:0;font:16px system-ui;background:%(bg)s;color:%(ink)s} header{padding:24px 40px;font-size:28px}
.panel{margin:24px 40px;padding:24px;border:1px solid #8884;border-radius:8px} .row{padding:10px 0;border-bottom:1px solid #8883}
footer{padding:40px;font-size:14px} .grid{display:grid;grid-template-columns:repeat(3,1fr);gap:16px} .tile{height:90px;background:#8884}
%(extra)s</style>"""
ROWS = "".join('<div class="row">Invoice %d &middot; Acme Supply &middot; $%d.00 &middot; due in %d days</div>' % (i, 120 + 7 * i, i)
               for i in range(1, 13))
ROWS6 = "".join(ROWS.split("</div>")[:6]).replace("<div", "</div><div")[6:] + "</div>"   # a page that fits the card check's 800 px frame
TILES = '<div class="grid">' + "".join('<div class="tile">Order %d</div>' % i for i in range(9)) + "</div>"


PAY = "".join('<div class="row">Payment %d &middot; Northwind &middot; $%d.00 received</div>' % (i, 300 + 11 * i) for i in range(1, 31))


def page(body, bg="#ffffff", ink="#1a1a1a", extra="", attr="", tall=True, above=30):
    """A Ledgerly page. tall: a payments panel above (`above` rows) makes it taller than the card window (1190 px), as Harbor's were."""
    above = "<section class='panel'><h2>Payments</h2>%s</section>" % "".join(PAY.split("</div>")[:above]).replace("<div", "</div><div")[6:] if tall else ""
    return ("<!doctype html><html><head><meta charset='utf-8'>" + CSS % {"bg": bg, "ink": ink, "extra": extra} +
            "</head><body %s><header>Ledgerly</header>%s<section class='panel'><h2>Invoices</h2>%s</section>"
            "<footer>Ledgerly &middot; help &middot; privacy</footer></body></html>" % (attr, above, body))


def variants(view, shown_rule):
    """The test F bug in another product: three views of one list, each shown by a CSS rule on <body data-view>. A broken rule hides one."""
    extra = "#rows,#tiles,#plain{display:none} " + shown_rule
    body = '<div id="rows">%s</div><div id="tiles">%s</div><div id="plain">%s</div>' % (ROWS, TILES, ROWS.replace("row", "line"))
    return page(body, extra=extra, attr='data-view="%s"' % view)


GOOD = {"rows": 'body[data-view="rows"] #rows{display:block}', "tiles": 'body[data-view="tiles"] #tiles{display:block}',
        "plain": 'body[data-view="plain"] #plain{display:block}'}
EMPTY = "<div style='height:260px'></div>"
CHART = "<svg width='900' height='260'>" + "".join("<rect x='%d' y='%d' width='60' height='%d' fill='#3366cc'/><text x='%d' y='255' "
                                                   "font-size='14'>W%d</text>" % (20 + 90 * i, 250 - 22 * i, 22 * i, 30 + 90 * i, i)
                                                   for i in range(1, 10)) + "</svg>"


class Files(support.Base):
    def setUp(self):
        super().setUp()
        if DRAWS:
            os.environ["GHOST_SHELL"] = SHELL                         # the test's own HOME hides the shell's usual place

    def write(self, name, html):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as f:
            f.write(html)
        return p

    def shown(self, files, ref=None, labels=None, blank_ok=False, whole=True):
        """The real display step of ask / refine: raises ForkError for a blank option, else returns the cards. Each option's stylesheet
        differs (as in test F, where a CSS rule made each variant), so every card is the whole page, drawn as tall as it runs."""
        files = [(n, h.replace("</style>", ".v%d{}</style>" % i) if whole else h) for i, (n, h) in enumerate(files)]
        paths = [self.write(n, h) for n, h in files]
        return fork._display([h for _, h in files], paths, ref=ref, labels=labels, shots=[], warn=([], []), blank_ok=blank_ok)

    def refused(self, files, **kw):
        with self.assertRaises(fork.ForkError) as e:
            self.shown(files, **kw)
        msg = str(e.exception)
        self.assertIn("looks blank", msg)
        self.assertIn("Nothing was shown", msg)
        self.assertIn("--blank-ok", msg)                               # meant that way: one retry, never a lost option
        self.assertEqual(len(self.shown(files, blank_ok=True, **kw)), len(files))
        return msg


@unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")
class TestBlankIsRefused(Files):
    def test_a_view_whose_css_rule_broke_is_refused_and_named(self):
        broken = dict(GOOD, tiles='body[data-view="rows"] #tiles{display:block}')      # the rule names the wrong view
        msg = self.refused([("rows.html", variants("rows", " ".join(GOOD.values()))),
                            ("tiles.html", variants("tiles", " ".join(broken.values()))),
                            ("plain.html", variants("plain", " ".join(GOOD.values())))])
        self.assertIn("option 2 (tiles.html)", msg)
        self.assertIn("hidden or missing", msg)

    def test_two_options_one_with_an_empty_panel_on_a_dark_page(self):
        dark = dict(bg="#0e1116", ink="#e8eef2")
        self.refused([("full.html", page(ROWS, **dark)), ("broken.html", page("<div class='list'>%s</div>" % ROWS, extra=".list{display:none}", **dark))])

    def test_a_chart_panel_collapsed_to_an_empty_bar(self):
        self.refused([("bars.html", page(CHART)), ("area.html", page("<div class='chart'>%s</div>" % CHART, extra=".chart{display:none}")),
                      ("dots.html", page(CHART.replace("rect", "rect rx='30'")))])

    def test_a_refine_variant_whose_part_draws_empty_is_refused(self):
        # a refine round compares each variant with the current page framed on the same change (a whole tall page at that size is
        # too small to read: it says nothing, see the report)
        msg = self.refused([("timeline.html", page("<div style='visibility:hidden'>%s</div>" % ROWS, tall=False))], ref=page(ROWS, tall=False),
                           labels=["Show the invoices as a timeline"], whole=False)
        self.assertIn("the current page", msg)

    def test_a_one_line_empty_state_costs_one_retry_never_the_option(self):
        self.refused([("list.html", page(ROWS)), ("first-run.html", page("<p class='none'>None</p>", extra=".none{margin:120px 0;font-size:11px;color:#999}"))])


@unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")
class TestReviewerCases(Files):
    """The review's cases that are caught: an option that differs only in the body and whose change is drawn nowhere; labels shorter
    than the options. (The collapsed option is a rule test below; the shapes still missed are listed in the report.)"""

    def test_body_only_options_with_an_inline_hidden_list(self):
        self.refused([("full.html", page("<div>%s</div>" % ROWS)), ("broken.html", page("<div style='display:none'>%s</div>" % ROWS))], whole=False)

    def test_labels_shorter_than_the_options_never_crash(self):
        self.assertEqual(len(self.shown([("a.html", page(ROWS)), ("b.html", page(ROWS.replace("Acme", "Zenith")))], labels=["Your usual"],
                                        whole=False)), 2)


@unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")
class TestRealMinimalChoicesAreShownBodyOnly(unittest.TestCase):
    """Every minimal choice below again, with options that differ only in the body (each card framed on its own change). Filled in
    at the end of this file."""


@unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")
class TestRealMinimalChoicesAreShown(Files):
    def test_an_empty_state_next_to_a_full_list(self):
        empty = "<div style='height:260px;display:grid;place-items:center'><div>No invoices yet<br><button>New invoice</button></div></div>"
        self.assertEqual(len(self.shown([("list.html", page(ROWS)), ("first-run.html", page(empty))])), 2)

    def test_one_big_line_next_to_a_full_page(self):
        big = "<h1 style='font-size:72px;margin:80px 0'>Paid on time.</h1>"
        self.assertEqual(len(self.shown([("busy.html", page(ROWS + TILES)), ("quiet.html", page(big))])), 2)

    def test_airy_next_to_dense(self):
        airy = "".join("<p style='margin:56px 0'>Invoice %d &middot; $%d</p>" % (i, 100 + i) for i in range(1, 5))
        self.assertEqual(len(self.shown([("dense.html", page(ROWS + ROWS)), ("airy.html", page(airy))])), 2)

    def test_a_dark_page_next_to_a_light_one(self):
        self.assertEqual(len(self.shown([("light.html", page(ROWS)), ("dark.html", page(ROWS, bg="#0b0d10", ink="#f2f2f2"))])), 2)

    def test_a_refine_variant_that_says_it_removes_a_section(self):
        cur = page(ROWS + "<section class='panel'><h2>Reviews</h2>" + ROWS.replace("Invoice", "Review") + "</section>")
        out = self.shown([("no-reviews.html", page(ROWS + "<section class='panel'><h2>Reviews</h2><div style='height:420px'></div></section>"))],
                         ref=cur, labels=["Remove the reviews list"], whole=False)
        self.assertEqual(len(out), 1)

    def test_an_ask_option_named_without_something(self):
        self.assertEqual(len(self.shown([("with-list.html", page(ROWS)), ("without-list.html", page(EMPTY))])), 2)

    def test_a_page_shorter_than_the_window_says_nothing(self):
        self.assertEqual(len(self.shown([("full.html", page(ROWS, tall=False)), ("broken.html", page(EMPTY, tall=False))])), 2)

    def test_options_that_only_recolor_a_full_list(self):
        self.assertEqual(len(self.shown([("blue.html", page(ROWS, extra=".row{color:#1d4ed8}")),
                                         ("green.html", page(ROWS, extra=".row{color:#15803d}"))])), 2)

    def test_no_drawing_says_nothing_as_before(self):
        with mock.patch.dict(os.environ, {"GHOST_CARD_CHECK": "0"}):
            self.assertEqual(len(self.shown([("full.html", page(ROWS)), ("broken.html", page(EMPTY))])), 2)


def grid(rows):
    """Luminance rows from a picture drawn as text: '.' = background, '#' and '@' = text strokes (the same shape, drawn apart)."""
    return [[240 if r[x // 4] == "." else (20 if (x // 2) % 2 == (r[x // 4] == "@") else 240) for x in range(4 * len(r))]
            for r in rows for _ in range(4)]


class TestTheRuleOnPictures(unittest.TestCase):
    """empty_part on plain pictures (no drawing): the shapes behind the refusal."""
    TOP, BOTTOM = ["#" * 40] * 3 + ["." * 40] * 70, ["#" * 40] * 2      # as tall as a page taller than the window

    def test_an_empty_middle_against_a_full_one_is_empty(self):
        self.assertTrue(cardcheck.empty_part(grid(self.TOP + ["." * 40] * 8 + self.BOTTOM), grid(self.TOP + ["#" * 40] * 8 + self.BOTTOM)))

    def test_the_full_side_is_never_empty(self):
        self.assertFalse(cardcheck.empty_part(grid(self.TOP + ["#" * 40] * 8 + self.BOTTOM), grid(self.TOP + ["." * 40] * 8 + self.BOTTOM)))

    def test_a_message_and_a_button_in_the_empty_middle_are_content(self):
        mid = ["." * 40] * 3 + ["." * 12 + "#" * 16 + "." * 12, "." * 16 + "#" * 8 + "." * 16] + ["." * 40] * 3
        self.assertFalse(cardcheck.empty_part(grid(self.TOP + mid + self.BOTTOM), grid(self.TOP + ["@" * 40] * 8 + self.BOTTOM)))

    def test_one_short_word_alone_reads_as_blank_and_costs_one_retry(self):
        mid = ["." * 40] * 9 + ["." * 14 + "#" * 12 + "." * 14] + ["." * 40] * 10           # 12 cells next to a list of 800
        self.assertTrue(cardcheck.empty_part(grid(self.TOP + mid + self.BOTTOM), grid(self.TOP + ["@" * 40] * 20 + self.BOTTOM)))

    def test_an_option_that_collapsed_under_the_window_is_still_compared(self):
        bmp = lambda g: (len(g[0]), len(g), 3, [bytes(v for p in r for v in (p, p, p)) for r in g])    # as the window's picture
        full = grid(self.TOP + ["@" * 40] * 20 + self.BOTTOM)                                           # taller than the window
        gone = grid(self.TOP[:60] + ["." * 40] * 2 + self.BOTTOM)                                       # its list collapsed: shorter
        self.assertGreater(len(full), cardcheck.PICTURE_H * cardcheck.BLANK_W // 1280 + 2)
        self.assertLessEqual(len(gone), cardcheck.PICTURE_H * cardcheck.BLANK_W // 1280 + 2)
        self.assertEqual(cardcheck.blank_options([bmp(full), bmp(gone)]), [1])

    def test_pictures_that_match_have_no_part_that_differs(self):
        same = grid(self.TOP + ["#" * 40] * 8 + self.BOTTOM)
        self.assertFalse(cardcheck.empty_part(same, [list(r) for r in same]))

    def test_the_removal_words_are_read_from_any_of_its_words(self):
        for said in ("drop the chart", "no testimonials", "without list", "Remove the reviews", "hide the map", "cut the footer",
                     "chart dropped", "fewer rows", "none"):
            self.assertTrue(cardcheck.REMOVES.search(said), said)
        for said in ("board view", "noteworthy cards", "dropdown html", "striped html", "opt no 2 html", "cutout html", "lessons",
                     "strips of color", "drops shadow"):
            self.assertFalse(cardcheck.REMOVES.search(said), said)


class _BodyOnly:
    def shown(self, files, whole=True, **kw):
        return Files.shown(self, files, whole=False, **kw)


TestRealMinimalChoicesAreShownBodyOnly = unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")(
    type("TestRealMinimalChoicesAreShownBodyOnly", (_BodyOnly, TestRealMinimalChoicesAreShown), {}))


# ---------------------------------------------------------------- part 2: the note that opened the refine round leads the guess
CUR = "<!doctype html><html><body><h1>Clients</h1><p>%s</p></body></html>"


class Spy:
    def __init__(self):
        self.notes = []

    def __call__(self, moment, project, state, descs=None):
        self.notes.append(moment.get("lead_note"))
        return None


class TestTheNoteReachesTheGuess(support.Base):
    def round(self, build="studio-b", window=None):
        cur = os.path.join(self.tmp, "cur.html")
        with open(cur, "w") as f:
            f.write(CUR % "lots of things")
        v = os.path.join(self.tmp, "v.html")
        with open(v, "w") as f:
            f.write(CUR % "fewer things")
        spy = Spy()
        with mock.patch.object(predict_mod, "predict", spy), mock.patch.dict(os.environ, {"GHOST_CARD_CHECK": "0"}):
            fork.refine("studio", cur, [v], ["Show fewer things"], self.state, build,
                        runner=window or (lambda m, t: {"chosen": 0, "ms_to_pick": 700}))
        return spy.notes[0]                      # the round's own guess (the gate asks again when the spy gives none)

    def review(self, note, build="studio-b", done=False):
        cur = os.path.join(self.tmp, "cur.html")
        with open(cur, "w") as f:
            f.write(CUR % "lots of things")
        ans = {"chosen": None, "done": True, "none": False, "ms_to_pick": 900} if done else {"chosen": None, "none": True, "ms_to_pick": 900}
        if note:
            ans["note"] = note
        fork.satisfied("studio", cur, self.state, build, runner=lambda m, t: dict(ans))

    def test_the_review_note_leads_the_first_round(self):
        self.review("  Too much on the first screen, it feels crowded  ")
        self.assertEqual(self.round(), "Too much on the first screen, it feels crowded")

    def test_the_last_rounds_note_leads_the_next_round(self):
        self.review("feels crowded")
        self.round(window=lambda m, t: {"chosen": 0, "ms_to_pick": 700, "note": "and the buttons are too loud"})
        self.assertEqual(self.round(), "and the buttons are too loud")

    def test_a_newer_round_without_a_note_means_no_note(self):
        self.review("feels crowded")
        self.round()
        self.assertIsNone(self.round())

    def test_no_note_is_as_before(self):
        self.review(None)
        self.assertIsNone(self.round())

    def test_another_builds_note_never_leads(self):
        self.review("feels crowded", build="other-b")
        self.assertIsNone(self.round())


class TestTheNoteOutranksTheRest(support.Base):
    """The guesser's prompt and answer with a note: first in the prompt, above recent picks and dials, and it decides the pick."""

    def guess(self, note, recent=False):
        opts = [support.page(d) for d in (3, 9, 5)]
        if recent:
            self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "fA", "project": "alpha", "question": "Round 1: pick a change",
                                                    "options": opts})
            self.state.append_jsonl("record.jsonl", {"pick_id": "fA", "project": "alpha", "chosen": 1, "n": 3})
        seen = {}

        def fake(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, **kw):
            seen.update(system=system, prompt=prompt)
            letter = prompt.split("OPTION ")[1][0] if note else "Z"
            return json.dumps({"pick": letter, "second": None, "line": "none", "reason": "It does what you just asked.", "sure": 70})
        descs = ["A light page with density %d." % d for d in (3, 9, 5)]
        with mock.patch.object(predict_mod.llm, "call", fake):
            m = {"pick_id": "fB", "project": "alpha", "options": opts, "question": "Round 2: pick a change"}
            out = predict_mod.predict(dict(m, lead_note=note) if note else m, "alpha", self.state, descs)
        return out, seen

    def test_the_note_is_first_and_marked_as_what_he_asked_to_change(self):
        out, seen = self.guess("too dense, give it room", recent=True)
        p = seen["prompt"]
        self.assertTrue(p.startswith("WHAT THE USER JUST ASKED TO CHANGE"))
        self.assertIn('"too dense, give it room"', p)
        self.assertLess(p.index("too dense"), p.index("YOUR LAST PICKS"))
        self.assertIn("outranks", seen["system"])
        self.assertEqual(out["used"], "note")

    def test_the_guess_is_the_option_the_model_says_does_what_it_asks(self):
        out, seen = self.guess("too dense, give it room", recent=True)
        first = seen["prompt"].split("OPTION ")[1][0]
        self.assertEqual(out["pick"], predict_mod.blind.shown_index_of(out["order"], first))
        self.assertNotIn("conflict", out)

    def test_no_note_never_adds_the_note_block(self):
        out, seen = self.guess(None, recent=True)
        self.assertNotIn("JUST ASKED", seen.get("prompt", ""))
        self.assertNotEqual(out.get("used"), "note")

    def test_the_note_is_never_written_as_a_memory_line(self):
        before = (json.dumps(memory.sheet(self.state).lines), json.dumps(memory.lean(self.state, "alpha").lines))
        self.guess("too dense, give it room")
        self.assertEqual(before, (json.dumps(memory.sheet(self.state).lines), json.dumps(memory.lean(self.state, "alpha").lines)))


if __name__ == "__main__":
    unittest.main()
