"""Lane 21c (his Test C, 2026-12-13): show what he is working on, big; make variations far apart.

  1. The card shows the scope he is working on (findings 39 and 43). "If I'm working on the whole page, then yes, show the whole page,
     but if I'm working section by section, show each section so I can have a detailed view on what's changed."
     a. a whole page fits the card's WIDTH and runs on below (the card scrolls it); it was shrunk to the card's height, a thin strip
     b. a change inside one section is shown as that section, full width; a change spread over the page stays the whole page
     c. a section ask (ask / refine / loopback --section, or the section picked on the last Satisfied card) draws that section only;
        a selector not on the page falls back to the whole page
     d. the window: a picture taller than its frame scrolls inside the card (fork cards and the loop-back before / after)
  2. Variations far apart (finding 40): `ghost-fork spread` names the pairs that look alike and the axes nobody used, before any card is
     shown; show says the same in "push_apart". A warning, never a refusal.
Fake window, temp folders, no network. Drawing uses the headless shell only; the window tests draw OFFSCREEN.
"""
import base64, contextlib, io, json, os, re, subprocess, tempfile, unittest
import html as html_mod
from unittest import mock

from tests import support
from tests.support import PROJECT, click_at
from tests.test_card_window import WindowCase
from tests.test_lane_19p import ShowBase, Catch
from tests.test_smooth_windows import data_url, loop_moment
from tests.test_wire_every_popup import SHELL
from ghost import cardcheck, cards, focus, fork, tour

TEST_C = os.environ.get("GHOST_TEST_C_FORKS", "")    # his Test C forks.jsonl (read only; never copied into the repo); unset = skipped
RED, BLUE, GREEN, GREY = "#d23c3c", "#2f5bff", "#2fa85a", "#9a9a9a"


def landing(pricing="Start free. Upgrade when the work picks up.", hero="Invoice like a freelancer.", quotes="Fewer late payments.",
            bg="#ffffff"):
    """A long landing page: a red hero (700 px with its padding), a blue pricing section (900), a green quotes section (800) and a grey
    footer (600): 3000 px at 1280 wide."""
    return ("<!doctype html><html><head><style>html,body{margin:0;background:%s;font:20px system-ui}"
            "header,section,footer{display:block;padding:40px}h1,h2{margin:0}</style></head><body>"
            "<header style='height:620px;background:%s'><h1>%s</h1></header>"
            "<section id='pricing' style='height:820px;background:%s'><h2>%s</h2></section>"
            "<section id='quotes' style='height:720px;background:%s'><h2>%s</h2></section>"
            "<footer style='height:520px;background:%s'>Tally</footer></body></html>" % (bg, RED, hero, BLUE, pricing, GREEN, quotes, GREY))


def state_of(test, card, query=""):
    """window.__ghostState of a card page, drawn in the headless shell at the card's size (1280 x 1190)."""
    probe = card.replace("</body>", "<script>setTimeout(function(){document.title=JSON.stringify(window.__ghostState)},500)</script></body>")
    path = os.path.join(test.tmp, "probe%d.html" % len(os.listdir(test.tmp)))
    with open(path, "w") as f:
        f.write(probe)
    r = subprocess.run([SHELL, "--disable-gpu", "--hide-scrollbars", "--window-size=1280,1190",
                        "--user-data-dir=" + path + ".prof", "--virtual-time-budget=2000", "--dump-dom", "file://" + path + query],
                       capture_output=True, text=True, timeout=60)
    return json.loads(html_mod.unescape(re.search(r"<title>(.*?)</title>", r.stdout, re.S).group(1)))


def picture(test, card):
    """The card as the window gets it (ghost/cardcheck.py), as (width, height, pixel(x, y) -> (r, g, b))."""
    shots = []
    cardcheck.check([], pictures=[card], out=shots)
    jpg, bmp = os.path.join(test.tmp, "p.jpg"), os.path.join(test.tmp, "p.bmp")
    with open(jpg, "wb") as f:
        f.write(base64.b64decode(shots[0].split(",", 1)[1]))
    subprocess.run(["sips", "-s", "format", "bmp", jpg, "--out", bmp], capture_output=True, check=True)
    w, h, step, rows = cardcheck._bmp(bmp)
    return w, h, lambda x, y: (rows[y][x * step + 2], rows[y][x * step + 1], rows[y][x * step])


def near(c, hex_color, tol=40):
    want = tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return all(abs(a - b) <= tol for a, b in zip(c, want))


@unittest.skipUnless(SHELL, "no headless shell installed")
class TestScopeOnTheCard(support.HermeticCase):
    """Item 1a and 1b: what the card page frames."""

    def test_a_whole_page_fits_the_width_and_runs_on_below(self):
        s = state_of(self, focus.whole(landing()))
        self.assertEqual(s["full"], 1, "the page at the card's full width, never shrunk to its height")
        self.assertGreaterEqual(s["tall"], 2900, "the card says how far the page runs on, so the picture can scroll through it")

    def test_the_look_alike_check_still_sees_the_whole_page_on_one_screen(self):
        s = state_of(self, focus.whole(landing()), "?ghost-fit=page")
        self.assertLess(s["full"], 0.5)

    def test_a_change_inside_one_section_shows_that_section_full_width(self):
        a, b = landing(), landing(pricing="Pay once a year, save two months.")
        for card in focus.prepare([a, b]):
            s = state_of(self, card)
            self.assertTrue(s["auto"] and s["focused"], s)
            self.assertFalse(s["whole"])
            self.assertEqual(round(s["box"]["y"]), 700, "framed on the pricing section, where it starts")
            self.assertAlmostEqual(s["zoom"], 1, places=2)                # full width: readable, never a strip
            self.assertGreaterEqual(s["tall"], 900)

    def test_a_refine_variant_is_framed_on_the_section_it_changes(self):
        cur = landing()
        v = landing(quotes="Fewer awkward emails. Fewer late payments.")
        s = state_of(self, focus.prepare([v], ref=cur)[0])
        self.assertTrue(s["auto"])
        self.assertEqual(round(s["box"]["y"]), 700 + 900)

    def test_a_change_spread_over_the_page_stays_the_whole_page(self):
        a, b = landing(), landing(hero="Get paid by Friday.", quotes="More on time payments.")
        s = state_of(self, focus.prepare([a, b])[1])
        self.assertTrue(s["whole"])
        self.assertFalse(s["auto"])
        self.assertEqual(s["full"], 1)


@unittest.skipUnless(SHELL and os.path.exists("/usr/bin/sips"), "needs the headless shell and sips")
class TestThePicture(support.HermeticCase):
    """Item 1c and the finish test: the picture the window shows."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL

    def test_a_section_ask_renders_the_section_region_only(self):
        w, h, px = picture(self, focus.section(landing(), "#pricing"))
        self.assertEqual((w, h), (1280, 1190))
        blue = sum(near(px(x, y), BLUE) for x in range(40, 1240, 40) for y in range(60, 820, 40))
        red = sum(near(px(x, y), RED, 60) for x in range(0, 1280, 40) for y in range(0, h, 40))
        self.assertGreater(blue, 0.9 * 30 * 19, "the pricing section fills the card")
        self.assertEqual(red, 0, "nothing of the hero above it")

    def test_a_whole_page_is_one_tall_picture_at_full_width(self):
        w, h, px = picture(self, focus.whole(landing()))
        self.assertEqual(w, 1280)
        self.assertGreaterEqual(h, 2900, "the whole page at full width, to scroll through")
        self.assertTrue(near(px(640, 300), RED) and near(px(640, 1000), BLUE) and near(px(640, 1900), GREEN) and near(px(640, 2800), GREY),
                        [px(640, y) for y in (300, 1000, 1900, 2800)])

    def test_a_hero_sized_to_the_screen_keeps_its_height_in_the_tall_picture(self):
        page = landing().replace("height:620px", "height:100vh")
        w, h, px = picture(self, focus.whole(page))
        # 100vh = one card screen (1190) plus its 40 px padding above and below: 1270, never the stacked window's height
        self.assertTrue(near(px(640, 1240), RED) and near(px(640, 1300), BLUE), [px(640, 1240), px(640, 1300)])


class TestForkSections(ShowBase):
    """Item 1c: which section the loop-back and the refine round show."""

    def setUp(self):
        super().setUp()
        if SHELL:
            os.environ["GHOST_SHELL"] = SHELL

    def loop(self, **kw):
        got = []

        def pic(where, tmp, name, section=None):
            got.append(section)
            return self.write(name + ".png", _png())
        w = Catch({"chosen": 1, "ms_to_pick": 100, "signals": {}})
        with mock.patch.object(fork, "_as_picture", pic):
            out = fork.loopback(PROJECT, "Bigger", self.state, after=self.write("after.html", landing()), runner=w, **kw)
        return got, out

    def satisfied_row(self, selector):
        self.state.append_jsonl(fork.FORKS, {"event": "fork", "fork_id": "f1", "project": PROJECT, "card": "satisfied", "build": "b1",
                                             "section": "Pricing", "section_selector": selector} if selector else
                                {"event": "fork", "fork_id": "f2", "project": PROJECT, "card": "satisfied", "build": "b1"})

    def test_the_loop_back_after_a_section_pick_shows_that_section(self):
        self.satisfied_row("#pricing")
        got, out = self.loop(build="b1")
        self.assertEqual(got, ["#pricing"])
        self.assertEqual(out["section"], "#pricing")

    def test_a_whole_page_pick_or_whole_shows_the_whole_page(self):
        self.satisfied_row("#pricing")
        self.assertEqual(self.loop(build="b1", whole=True)[0], [None])
        self.satisfied_row(None)                                  # the latest Satisfied pick was the whole page
        self.assertEqual(self.loop(build="b1")[0], [None])

    def loop_pick(self, item, pick, **kw):
        """A loop-back answered with "Looks good" or "Not yet" (whichever screen position carries it)."""
        for pos in (0, 1):
            w = Catch({"chosen": pos, "ms_to_pick": 100, "signals": {}})
            got = []
            with mock.patch.object(fork, "_as_picture", lambda where, tmp, name, section=None: got.append(section) or
                                   self.write(name + ".png", _png())):
                out = fork.loopback(PROJECT, item, self.state, after=self.write("after.html", landing()), runner=w, item=item, **kw)
            if out.get("pick") == pick:
                return got, out
            self.state.append_jsonl(fork.FORKS, {"event": "noise"})
        self.fail("no position gave %r" % pick)

    # Reviewer round 1: the saved pick must not outlive the work it was about.
    def test_no_build_means_the_whole_page_not_an_old_pick_from_any_build(self):
        self.satisfied_row("#pricing")
        self.assertEqual(self.loop()[0], [None])

    def test_a_pick_from_another_build_is_not_used(self):
        self.satisfied_row("#pricing")
        self.assertEqual(self.loop(build="b2")[0], [None])

    def test_a_newer_pick_on_the_build_ends_the_saved_section(self):
        self.satisfied_row("#pricing")
        self.state.append_jsonl(fork.FORKS, {"event": "fork", "fork_id": "r1", "project": PROJECT, "card": "refine", "build": "b1"})
        self.assertEqual(self.loop(build="b1")[0], [None])

    def test_the_saved_section_follows_one_item_only(self):
        self.satisfied_row("#pricing")
        got, _ = self.loop_pick("Pricing copy", "Not yet", build="b1")
        self.assertEqual(got, ["#pricing"])
        got, _ = self.loop_pick("Pricing copy", "Not yet", build="b1")
        self.assertEqual(got, ["#pricing"], "the same item goes round again on the same section")
        got, _ = self.loop_pick("Hero headline", "Not yet", build="b1")
        self.assertEqual(got, [None], "a different item is the whole page, never the old section")

    def test_once_the_item_is_closed_the_saved_section_stops(self):
        self.satisfied_row("#pricing")
        self.loop_pick("Pricing copy", "Looks good", build="b1")
        got, _ = self.loop_pick("Pricing copy", "Not yet", build="b1")
        self.assertEqual(got, [None])

    def test_a_section_that_does_not_show_the_change_falls_back_to_the_whole_page(self):
        def pic(where, tmp, name, section=None):
            return self.write(name + ("-sec" if section else "-whole") + ".png", _png() if section else _png() + name.encode())
        w = Catch({"chosen": 1, "ms_to_pick": 100, "signals": {}})
        with mock.patch.object(fork, "_as_picture", pic):
            out = fork.loopback(PROJECT, "Hero", self.state, after=self.write("after.html", landing(hero="New")),
                                before=self.write("before.html", landing()), runner=w, section="#pricing")
        self.assertIsNone(out.get("section"))
        self.assertIn("whole page", out.get("section_fallback", ""))
        self.assertNotIn("warn", w.card or {})

    def test_an_explicit_section_wins(self):
        self.assertEqual(self.loop(section="#quotes")[0], ["#quotes"])

    def test_the_loop_back_picture_falls_back_to_the_whole_page_when_the_section_is_not_there(self):
        if not SHELL:
            self.skipTest("no headless shell")
        with tempfile.TemporaryDirectory() as tmp:
            pic = fork._as_picture(self.write("p.html", landing()), tmp, "after", "#nowhere")
            self.assertTrue(os.path.exists(pic))
            r = subprocess.run(["sips", "-g", "pixelHeight", pic], capture_output=True, text=True)
            self.assertGreater(int(r.stdout.split()[-1]), 2000, "the whole page, not the top of it passed off as the section")

    def test_refine_takes_section_and_the_command_line_takes_both_flags(self):
        seen = {}
        with mock.patch.object(fork, "ask", lambda *a, **k: seen.update(k["show"]) or {"action": "done", "chosen": None}):
            fork.refine(PROJECT, self.write("cur.html", landing()), [self.write("v.html", landing(pricing="x"))], ["Change: x"],
                        self.state, "b1", section="#pricing")
        self.assertEqual(seen["section"], "#pricing")
        with mock.patch.object(fork, "loopback", lambda *a, **k: {"action": "asked", "k": sorted(k)}):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                fork.main(["loopback", "--project", PROJECT, "--after", "a.png", "--section", "#p", "--whole", "--state", self.state.root])
        self.assertIn("section", json.loads(buf.getvalue())["k"])


def _png():
    from tests.test_lane_19p import png
    return png()


class TestTheWindowScrolls(WindowCase):
    """Item 1d: the card window (offscreen)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tall = data_url(tour.png(os.path.join(cls.dir, "tall.png"), 1280, 3600, [(0, 0, 1280, 700, (210, 60, 60)), (0, 700, 1280, 900, (47, 91, 255))]))
        cls.short = data_url(tour.png(os.path.join(cls.dir, "short.png"), 1280, 1190, [(0, 0, 1280, 300, (210, 60, 60))]))

    def test_a_tall_option_scrolls_inside_its_card_at_full_width(self):
        card = cards.build("taste", "Which background", PROJECT, choices=["Calm", "Bold"])
        spec = cards.window_card(card, [0, 1], pages=["<p>a</p>", "<p>b</p>"], shots=[self.tall, self.short])
        moment = {"pick_id": "f1", "project": PROJECT, "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": spec}
        out = self.card_eval(moment, "0", """JSON.stringify([...document.querySelectorAll('[data-frame]')].map(f => {
            const im = f.querySelector('img'); return {tall: f.hasAttribute('data-tall'), scrolls: f.scrollHeight > f.clientHeight + 10,
            fill: Math.round(im.getBoundingClientRect().width) >= Math.round(f.clientWidth) - 1}; }))""")
        self.assertEqual(out[0], {"tall": True, "scrolls": True, "fill": True})
        self.assertEqual(out[1]["tall"], False, "a one-screen picture stays as it was")

    def test_the_loop_back_tall_picture_is_full_width_and_scrolls(self):
        crop = self.card_eval(loop_moment(before=self.tall, after=self.tall), "0", "document.querySelector('[data-compare]').dataset.crop")
        self.assertTrue(crop["scroll"])
        self.assertEqual(crop["drawn"], crop["fw"], "drawn at the card's full width, not shrunk to a strip")


def plain(bg):
    """The landing page with see-through sections, on the page background `bg` (a CSS background value)."""
    page = landing(bg=bg)
    for c in (RED, GREEN, BLUE, GREY):
        page = page.replace("background:%s" % c, "background:transparent")
    return page


def near_pages():
    """Five 'variations' as Test C had them: the same near-white page, five faint backgrounds."""
    return [plain(b) for b in ("#f7f8fb", "#fbfbfd", "#f6f5f1", "#f8f8fa", "#fafafa")]


def far_pages():
    """Five spread across the axes: warm paper, a cool glow, a darker slate grid, one bold, a dotted texture."""
    return [plain(b) for b in (
        "#f6efe2", "#e9f0ff;background-image:radial-gradient(1100px 700px at 0 0,rgba(47,91,255,.4),transparent 60%)",
        "#c9ced8;background-image:linear-gradient(rgba(20,30,60,.2) 1px,transparent 1px),linear-gradient(90deg,rgba(20,30,60,.2) 1px,"
        "transparent 1px);background-size:24px 24px",
        "#1d3fd1", "#fbfaf7;background-image:radial-gradient(rgba(0,0,0,.25) 1.2px,transparent 1.3px);background-size:10px 10px")]


@unittest.skipUnless(SHELL and os.path.exists("/usr/bin/sips"), "needs the headless shell and sips")
class TestSpread(ShowBase):
    """Item 2."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL

    def test_near_variations_are_named_with_the_axes_to_push_them_along(self):
        rep = fork.spread_report(near_pages())
        self.assertFalse(rep["far_apart"])
        self.assertEqual(len(rep["pairs"]), 10, rep["gaps"])
        self.assertEqual(rep["unused"], list(cardcheck.AXES))
        self.assertIn("Options 1 and 2", rep["advice"])
        for ax in cardcheck.AXES:
            self.assertIn(ax, rep["advice"])
        self.assertIn("clearly bolder", rep["advice"])

    def test_variations_spread_over_the_axes_pass(self):
        rep = fork.spread_report(far_pages())
        self.assertTrue(rep["far_apart"], rep["gaps"])
        self.assertGreaterEqual(rep["min_gap"], fork.ALIKE_GAP)
        self.assertEqual(rep["bolder"], 3, "the bold blue one stands out")

    @unittest.skipUnless(TEST_C and os.path.exists(TEST_C), "GHOST_TEST_C_FORKS does not point at his Test C forks.jsonl")
    def test_his_test_c_five_backgrounds_are_too_close(self):
        with open(TEST_C) as f:
            row = next(r for r in map(json.loads, f) if r.get("fork_id") == "f20261213202322-6c64ee")
        rep = fork.spread_report(row["options"], names=["Blueprint grid", "Two soft corner glows", "Paper grain", "Fine pinstripe", "Plus marks"])
        self.assertEqual(len(rep["pairs"]), 10)
        self.assertLess(rep["min_gap"], 2)
        self.assertIn("1 (Blueprint grid) and 2 (Two soft corner glows)", rep["advice"])

    def test_the_command_runs_without_a_window(self):
        paths = [self.write("v%d.html" % i, p) for i, p in enumerate(near_pages()[:3])]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["spread", "--options"] + paths + ["--state", self.state.root], runner=Catch(click_at(0, cards=3)))
        out = json.loads(buf.getvalue())
        self.assertEqual((code, out["action"], out["far_apart"]), (0, "spread", False))
        self.assertEqual(out["pairs"][0][:2], [1, 2], "numbered from 1, as the person sees them")

    def test_show_still_shows_them_and_says_how_to_push_them_apart(self):
        paths = [self.write("v%d.html" % i, p) for i, p in enumerate(near_pages()[:3])]
        w = Catch(click_at(0, cards=3))
        out = self.show(w, paths)
        self.assertEqual(out["action"], "picked", "a warning, never a refusal")
        self.assertTrue(out["warnings"])
        self.assertEqual([p[:2] for p in out["push_apart"]["pairs"]], [[1, 2], [1, 3], [2, 3]])
        self.assertIn("light to dark", out["push_apart"]["advice"])
        w = Catch(click_at(0, cards=3))
        out = self.show(w, [self.write("f%d.html" % i, p) for i, p in enumerate(far_pages()[:3])])
        self.assertEqual(out["warnings"], [])
        self.assertNotIn("push_apart", out)


class TestTheSkillSaysSo(unittest.TestCase):
    def test_the_skill_tells_the_agent_both_rules(self):
        with open(os.path.join(support.REPO, "skills", "ghost-intel", "SKILL.md")) as f:
            text = f.read()
        self.assertIn("ghost-fork spread", text)
        self.assertIn("light to dark, quiet to loud, flat to textured, warm to cool", text)
        self.assertIn("loopback", text)
        self.assertIn("--section", text)


if __name__ == "__main__":
    unittest.main()
