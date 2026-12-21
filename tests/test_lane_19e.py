"""Lane 19e (the owner's tour video, 2026-12-12): every card shows what it is asking about.
  1. Satisfied: each "Change: <part>" picture is framed on THAT part, outlined, so the pictures are visibly different (row 19).
  2. Approve: the card shows the thing being approved: old and new text, or a one-line "what changes" and a picture (row 20).
  3. Review a run: the tour sends 3 steps with 3 different pictures; arrow keys step; every step has its own "Add a note" (row 21).
  4. Taste "None of these" is a real signal: the dials move away from what the options had in common (row 23)."""
import base64, contextlib, io, json, os, re, shutil, subprocess, sys, tempfile, unittest, zlib
from tests.support import patient
from unittest import mock

from tests.support import REPO, click_at, rated_taste_options
from tests.test_cards import Capture
from tests.test_review_window import POSTS
from tests.test_wire_every_popup import SHELL, WireBase
from ghost import cardcheck, cards, dials, focus, fork, tour

LATER = {"chosen": None, "none": False, "later": True}


def card_of(moment):
    m = re.search(r"const CARD = (\{.*?\});\n", moment["card"]["html"])
    return json.loads(m.group(1))


def png_colors(data):
    """The distinct colors of a plain RGB PNG (the tour's own pictures: filter 0 rows)."""
    if isinstance(data, str):
        data = base64.b64decode(data.split(",", 1)[1])
    w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    idat, i = b"", 8
    while i < len(data):
        n = int.from_bytes(data[i:i + 4], "big")
        if data[i + 4:i + 8] == b"IDAT":
            idat += data[i + 8:i + 8 + n]
        i += 12 + n
    raw = zlib.decompress(idat)
    return {raw[r * (3 * w + 1) + 1 + 3 * x: r * (3 * w + 1) + 4 + 3 * x] for r in range(0, h, 7) for x in range(0, w, 7)}


class TourBase(WireBase):
    def run_tour(self, answer, **patches):
        root = os.path.join(self.tmp, "tour-state")
        self.win = Capture(lambda m: answer((m.get("card") or {}).get("kind"), m))
        with mock.patch("sys.stdout") as so:
            fork.main(["tour", "--state", root], runner=self.win, **patches)
        text = "".join(c.args[0] for c in so.write.call_args_list)
        return {l.split()[0]: l for l in text.splitlines() if "saved:" in l}

    def moment(self, kind):
        return next(m for m in self.win.moments if (m.get("card") or {}).get("kind") == kind)

    @staticmethod
    def last(kind, m):
        return click_at(len(m["options"]) - 1, cards=len(m["options"]))


# ---------------------------------------------------------------- 1. the satisfied card's part pictures

@unittest.skipUnless(SHELL, "needs the headless shell to draw the pictures")
class TestSatisfiedPartsLookDifferent(TourBase):
    def draw(self, html, i, work, origin):
        return cardcheck._draw(html, work, i, SHELL, 0.25, height=cardcheck.PICTURE_H, origin=origin)

    def test_each_part_picture_is_framed_on_its_part_and_visibly_different(self):
        """His words: "these all look exactly the same". The whole page and each Change: <part> card, drawn as the window draws them,
        differ from each other in at least a fifth of their pixels (the part is zoomed to and outlined, the rest dimmed)."""
        self.run_tour(lambda k, m: LATER if k == "satisfied" else self.last(k, m))
        pages = self.moment("satisfied")["card"]["pages"]
        self.assertEqual(len(pages), 3)
        work = tempfile.mkdtemp(dir=self.tmp)
        origin = cardcheck._Origin(work)
        try:
            pics = [self.draw(h, i, work, origin) for i, h in enumerate(pages)]
        finally:
            origin.close()
        total = pics[0][0] * pics[0][1]
        for i in range(3):
            for j in range(i + 1, 3):
                changed = cardcheck.changed_pixels(pics[i], pics[j])
                self.assertGreater(changed, total // 5, "cards %d and %d look nearly the same (%d of %d pixels differ)" % (i, j, changed, total))

    def dom(self, html):
        work = tempfile.mkdtemp(dir=self.tmp)
        origin = cardcheck._Origin(work)
        try:
            found = {}
            cardcheck._draw(html, work, 0, SHELL, 0.25, origin=origin, found=found)
            with open(os.path.join(work, "c0.html"), "w") as f:
                f.write(origin.page(html))
            r = subprocess.run([SHELL, "--disable-gpu", "--user-data-dir=" + os.path.join(work, "d"), "--window-size=1280,800",
                                "--virtual-time-budget=2500", "--dump-dom", "%s/__ghost/c0.html" % origin.url], capture_output=True, timeout=patient(60))
            return r.stdout.decode("utf-8", "replace")
        finally:
            origin.close()

    def test_a_found_part_is_outlined(self):
        dom = self.dom(focus.section(tour.page("Calm columns", "#f6f5f1", "#ffffff", "1fr 1fr 1fr"), "#top", "Change: Header"))
        self.assertIn('id="ghost-spot"', dom)
        self.assertNotIn('id="ghost-lost"', dom)

    def test_a_part_that_cannot_be_framed_shows_its_name_large_over_a_dimmed_page(self):
        dom = self.dom(focus.section(tour.page("Calm columns", "#f6f5f1", "#ffffff", "1fr 1fr 1fr"), "#nowhere", "Change: Footer"))
        m = re.search(r'<div id="ghost-lost"[^>]*>(.*?)</div>', dom, re.S)
        self.assertTrue(m, "no large name over the page")
        self.assertIn("Change: Footer", m.group(1))
        self.assertNotIn('id="ghost-spot"', dom)


class TestTourSamplePage(unittest.TestCase):
    def test_the_sample_page_has_a_header_and_cards_that_look_different(self):
        h = tour.page("Calm columns", "#f6f5f1", "#ffffff", "1fr 1fr 1fr")
        header = re.search(r'<header id="top"[^>]*>', h).group(0)
        self.assertIn("background", header, "the header is the same colour as the page")
        self.assertIn("<nav", h)
        cards_bg = set(re.findall(r'<div class="tile" style="background:(#[0-9a-f]{6})', h))
        self.assertGreaterEqual(len(cards_bg), 3, "the cards are all one colour")


# ---------------------------------------------------------------- 2. the approve card shows what is approved

class TestApproveShowsTheChange(unittest.TestCase):
    def test_a_copy_change_carries_its_old_and_new_text(self):
        c = cards.build("approve", "Approve the copy change?", "shop", old="Start free trial", new="Try it free for 14 days")
        self.assertEqual(c["details"]["change"], ["Start free trial", "Try it free for 14 days"])

    def test_anything_else_carries_one_line_and_a_picture(self):
        tmp = tempfile.mkdtemp()
        p = tour.png(os.path.join(tmp, "a.png"), 40, 20, [(0, 0, 20, 20, (55, 131, 240))])
        c = cards.build("approve", "Approve?", "shop", what="Run the database backup before the migration", shot=p)
        self.assertEqual(c["details"]["what"], "Run the database backup before the migration")
        self.assertTrue(c["details"]["shot"].startswith("data:image/png"))

    def test_an_old_call_with_nothing_still_works(self):
        c = cards.build("approve", "Approve the migration?", "shop")
        self.assertEqual(c["choices"], ["Hold off", "Approve"])

    def test_the_command_takes_the_new_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            win = Capture(lambda m: click_at(1, cards=2))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), mock.patch.dict(os.environ, {"TMPDIR": tmp}):
                fork.main(["ask", "--state", tmp, "--project", "shop", "--card", "approve", "--question", "Approve the copy change?",
                           "--old", "Start free trial", "--new", "Try it free", "--what", "The pricing page button"], runner=win)
            det = card_of(win.moments[0])["details"]
            self.assertEqual((det["change"], det["what"]), (["Start free trial", "Try it free"], "The pricing page button"))

    def test_the_tour_sends_a_real_before_and_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            win = Capture(lambda m: click_at(len(m["options"]) - 1, cards=len(m["options"])))
            with mock.patch("sys.stdout"), mock.patch.dict(os.environ, {"TMPDIR": tmp}):
                fork.main(["tour", "--state", os.path.join(tmp, "s")], runner=win)
            m = next(m for m in win.moments if (m.get("card") or {}).get("kind") == "approve")
            old, new = card_of(m)["details"]["change"]
            self.assertTrue(old and new and old != new)


# ---------------------------------------------------------------- 3. the review card steps through the run

class TestTourReviewSteps(TourBase):
    def test_the_tour_sends_three_steps_with_three_different_pictures(self):
        self.run_tour(lambda k, m: LATER if k == "review" else self.last(k, m))
        run = card_of(self.moment("review"))["details"]["run"]
        self.assertEqual(len(run["steps"]), 3)
        srcs = [s["src"] for s in run["steps"]]
        self.assertEqual(len(set(srcs)), 3, "two steps show the same picture")
        for s in srcs:
            self.assertGreater(len(png_colors(s)), 2, "a step picture is a blank box")

    def test_the_tour_line_for_review_says_what_happened(self):
        lines = self.run_tour(self.last)
        self.assertIn("saved: yes", lines["review"], lines["review"])


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc to build the window")
class TestRunCardSteps(TourBase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.bin = os.path.join(cls.dir, "ghost")
        subprocess.run(["bash", os.path.join(REPO, "window", "build.sh"), cls.bin], check=True, capture_output=True, timeout=patient(600))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def drive(self, script):
        self.run_tour(lambda k, m: LATER if k == "review" else self.last(k, m))
        paths = []
        for name, text in (("m.json", json.dumps(self.moment("review"))), ("first.js", POSTS + script + "\n0"),
                           ("then.js", "JSON.stringify(window.__out)")):
            paths.append(os.path.join(self.tmp, name))
            with open(paths[-1], "w") as f:
                f.write(text)
        r = subprocess.run([self.bin, "card-eval", "--moment", paths[0], "--first", paths[1], "--then", paths[2]],
                           capture_output=True, text=True, timeout=patient(90))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_arrow_keys_move_between_steps_and_the_list_shows_which(self):
        out = self.drive("""const src = () => q('[data-shot] img').src; __out.a = src(); key('ArrowRight'); __out.b = src();
            __out.cur = q('.step.cur').dataset.step; key('ArrowRight'); key('ArrowLeft'); __out.back = q('.step.cur').dataset.step;
            tap('[data-step="2"]'); __out.clicked = q('.step.cur').dataset.step; __out.c = src();""")
        self.assertNotEqual(out["a"], out["b"])
        self.assertEqual((out["cur"], out["back"], out["clicked"]), ("1", "1", "2"))
        self.assertNotIn(out["c"], (out["a"], out["b"]))

    def test_every_step_has_an_add_a_note_that_saves_against_that_step(self):
        out = self.drive("""__out.buttons = all('[data-add-note]').length; __out.words = q('[data-add-note]').textContent;
            tap('[data-add-note="1"]'); __out.cur = q('.step.cur').dataset.step;
            __out.focused = document.activeElement && document.activeElement.dataset.note;
            type(0, 'the name box is too small'); document.activeElement.blur(); key('Enter'); __out.sent = answers();""")
        self.assertEqual(out["buttons"], 3, "one Add a note per step")
        self.assertIn("Add a note", out["words"])
        self.assertEqual((out["cur"], out["focused"]), ("1", "0"))
        (a,) = out["sent"]
        self.assertEqual([(n["step"], n["text"]) for n in a["notes"]], [(2, "the name box is too small")])


from tests.test_card_window import WindowCase


class TestApproveCardPage(WindowCase):
    """Row 20 in the page itself (a plain WindowCase: the card loaded offscreen, as tests/test_card_window.py does)."""

    def test_the_approve_card_shows_the_old_words_struck_and_the_new_words_clear(self):
        c = cards.build("approve", "Tour: approve the copy change?", "shop", old="Start your free trial",
                        new="Try it free for 14 days, no card needed", what="The main button on the pricing page")
        m = {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}],
             "card": cards.window_card(c, [0, 1])}
        out = self.card_eval(m, "0", "JSON.stringify({old: (document.querySelector('[data-approve-old] s') || {}).textContent, "
                                     "now: (document.querySelector('[data-approve-new]') || {}).textContent, "
                                     "what: (document.querySelector('[data-approve-what]') || {}).textContent})")
        self.assertEqual(out, {"old": "Start your free trial", "now": "Try it free for 14 days, no card needed",
                               "what": "The main button on the pricing page"})


# ---------------------------------------------------------------- 4. "None of these" teaches the taste dials

class TestNoneOfTheseTeaches(unittest.TestCase):
    def vecs(self):
        """Three options that differ in roominess and were all light (lightness 4)."""
        return [dict({n: None for n in dials.NAMES}, roominess=r, lightness=4) for r in (1, 2, 3)]

    def test_none_is_recorded_on_the_dials_the_options_shared(self):
        obs = dials.observations(self.vecs(), [0, 1, 2], None, 1.0, "p", "f1", none=True)
        self.assertIn("lightness", obs)
        self.assertTrue(obs["lightness"]["none"])
        self.assertEqual(obs["lightness"]["c"], -1)

    def test_none_moves_the_belief_away_from_what_the_options_had_in_common(self):
        obs = dials.observations(self.vecs(), [0, 1, 2], None, 1.0, "p", "f1", none=True)
        mean, _ = dials.summary(dials.belief([(obs["lightness"], 1.0)]))
        self.assertLess(mean, 2.0, "turning down three light pages did not move the lightness belief toward dark")

    def test_a_none_never_counts_as_a_pick_for_acting_alone(self):
        obs = dials.observations(self.vecs(), [0, 1, 2], None, 1.0, "p", "f1", none=True)
        self.assertEqual(dials.amount([(obs["lightness"], 1.0)]), 0)
        self.assertEqual(dials.skill_sums([(obs["lightness"], 1.0)]), (0.0, 0.0))

    def test_no_pick_that_is_not_a_none_records_nothing(self):
        """Round 2: chosen None alone ("This is it", ship it, Later, away) is not the person turning the options down."""
        self.assertEqual(dials.observations(self.vecs(), [0, 1, 2], None, 1.0, "p", "f1"), {})

    def test_a_card_none_moves_no_card_dial(self):
        v = [dict({n: None for n in dials.NAMES}, verdict_ship=x) for x in (0, 4)]
        self.assertEqual(dials.observations(v, [0, 1], None, 1.0, "p", "f1", none=True), {})


class TestTourNoneLearns(TourBase):
    def test_none_of_these_on_the_taste_card_says_learned_yes(self):
        with rated_taste_options(3):
            lines = self.run_tour(lambda k, m: {"chosen": None, "none": True, "ms_to_pick": 900, "signals": {}} if k == "taste"
                                  else self.last(k, m), spawner=lambda st, fid: None)
        self.assertIn("None of these", lines["taste"])
        self.assertIn("learned: yes", lines["taste"], lines["taste"])


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- round 2 (outside review, finding 1): only a REAL "None of these" teaches

from tests.test_kill_the_change import page as money_page
from ghost import learn as learn_mod, memory


def two_rated():
    """Any fork of 2 options reads as two places on lightness and roominess (the fake model rates no dials by itself)."""
    real = learn_mod._option_dials

    def rated(moment, prediction, state):
        if len(moment["options"]) == 2 and not any('name="ghost-kind" content="card"' in o for o in moment["options"]):
            return [dict({n: None for n in dials.NAMES}, lightness=4, roominess=r) for r in (1, 3)]
        return real(moment, prediction, state)
    return mock.patch.object(learn_mod, "_option_dials", rated)


class TestOnlyARealNoneTeaches(WireBase):
    """"This is it", "Looks good, ship it", Later and away all come back with chosen None. None of them is the person turning the
    options down, so none may move a taste dial away from what was shown."""

    def setUp(self):
        super().setUp()
        self.cur = self.file("cur.html", money_page())
        self.vars = [self.file("v1.html", money_page(head="Money this month, at a glance")),
                     self.file("v2.html", money_page(tx="Only the bills still to pay."))]

    def taste_rows(self):
        d = memory.sheet(self.state).dials
        return {n: d[n] for n in ("lightness", "roominess") if d.get(n)}

    def refine(self, answer):
        with two_rated():
            return fork.refine("shop", self.cur, self.vars, ["Head: at a glance", "Words: only the bills"], self.state, "b",
                               runner=Capture(answer))

    def test_this_is_it_on_a_refine_round_moves_no_taste_dial(self):
        """The review's exact input: two refine variants, click This is it -> lightness and roominess beliefs unchanged."""
        out = self.refine({"chosen": None, "done": True, "none": False, "ms_to_pick": 900, "signals": {}})
        self.assertEqual(out["action"], "done")
        self.assertEqual(self.taste_rows(), {})

    def test_later_and_away_move_no_taste_dial(self):
        for ans in ({"chosen": None, "none": False, "later": True}, {"chosen": None, "away": True}, {"chosen": None, "timed_out": True}):
            with self.subTest(ans=ans):
                self.refine(ans)
                self.assertEqual(self.taste_rows(), {})

    def test_looks_good_ship_it_moves_no_taste_dial(self):
        with two_rated():
            fork.satisfied("shop", self.cur, self.state, "b2", runner=Capture({"chosen": None, "done": True, "ms_to_pick": 800}))
        self.assertEqual(self.taste_rows(), {})

    def test_a_real_none_of_these_still_teaches(self):
        self.refine({"chosen": None, "none": True, "ms_to_pick": 900, "signals": {}})
        self.assertEqual(sorted(self.taste_rows()), ["lightness", "roominess"])
        self.assertTrue(all(r["none"] for rows in self.taste_rows().values() for r in rows))
