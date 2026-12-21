"""Lane 19n: background variants must be showable; picture files as options must show as pictures.

What happened (shop tracker build, 2026-12-13): the person asked for 3 to 4 background looks. `ghost-fork refine` refused real background
variants twice as "0 pixels differ", so the builder passed four .png screenshots to `ghost-fork ask --options`, and every card showed the
PNG's raw bytes as garbage text. The person picked by label.

  1. a picture file (.png .jpg .jpeg .webp) given as an option is shown as that picture, scaled to fit the card, in every card kind that
     takes options; a file that is neither a page, text nor a supported picture is refused in one line before any window opens
  2. page-wide background, texture and glow changes count as different in the drawn check; truly identical options are still refused
  3. when the drawn check refuses, the error names the honest next step for a background, texture or motion difference
"""
import base64, contextlib, io, json, os, shutil, struct, subprocess, unittest, zlib

from tests import support
from tests.support import ForkBase, FakeWindow, PROJECT, click_at
from ghost import cardcheck, focus, fork, see

SHELL = see.headless_shell()
DRAWS = bool(SHELL and shutil.which("sips"))


def png(w, h, colors=((220, 40, 40), (40, 60, 220))):
    """A real PNG: the left half one color, the right half the other."""
    raw = b"".join(b"\x00" + b"".join(bytes(colors[0] if x < w // 2 else colors[1]) for x in range(w)) for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
WEBP = b"RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"

# a dark dashboard like the shop tracker's: cards with words on top of a page-wide background
DASH = ("<!doctype html><html data-bg='%s'><head><meta charset='utf-8'><title>Shop</title><style>"
        "*{box-sizing:border-box}body{margin:0;color:#eef3f1;font:15px/1.5 system-ui;background:#101614}"
        "[data-bg=glow] body{background:radial-gradient(900px 420px at 8%% -8%%,rgba(79,209,165,.14),transparent 70%%),#101614}"
        "[data-bg=ember] body{background:radial-gradient(1200px 700px at 50%% 100%%,rgba(226,112,63,.30),transparent 70%%),#15110f}"
        "[data-bg=grid] body{background:radial-gradient(rgba(79,209,165,.30) 1.2px,transparent 1.6px) 0 0/22px 22px,#101614}"
        "[data-bg=aurora] body{background:linear-gradient(115deg,rgba(79,209,165,.30),rgba(51,140,237,.24) 30%%,rgba(130,90,230,.2) 55%%,"
        "rgba(47,181,137,.26) 80%%),#101614;background-size:220%% 220%%;animation:drift 30s ease-in-out infinite alternate}"
        "@keyframes drift{from{background-position:0 0}to{background-position:100%% 100%%}}"
        ".wrap{padding:40px;display:grid;grid-template-columns:2fr 1fr;gap:20px}"
        "section{background:rgba(23,32,32,.62);border:1px solid #253330;border-radius:12px;padding:24px;min-height:%dpx}"
        "</style></head><body><div class='wrap'><section><h1>December so far</h1><p>Your sales since the 1st</p></section>"
        "<section><h2>Your tax pot</h2><p>$2,050.79</p></section>"
        "<section><h2>Money in, money out</h2></section><section><h2>Best sellers</h2></section></div></body></html>")


def dash(bg, tall=260, rows=None):
    """rows: the page's data inline, as the builder's options carried it (the current page had none: it fetched its CSV)."""
    return (DASH % (bg, tall)).replace("</body>", "<script>var rows=%s</script></body>" % (rows or "[]"))


class TestPictureOptions(ForkBase):
    """Item 1: a picture is shown as a picture, never as its bytes."""

    def write(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        return p

    def test_every_supported_picture_becomes_a_picture_card_and_no_bytes_are_printed(self):
        files = [self.write("a.png", png(8, 6)), self.write("b.jpg", JPEG), self.write("c.jpeg", JPEG + b"\x00"), self.write("d.webp", WEBP)]
        cards = fork._read_options(files)
        for card, mime in zip(cards, ("png", "jpeg", "jpeg", "webp")):
            self.assertIn('src="data:image/%s;base64,' % mime, card)
            self.assertIn("object-fit:contain", card)                 # scaled to fit the card, never cropped
            self.assertNotIn("IHDR", card)
            self.assertNotIn("�", card)                          # the replacement character the garbage text was made of
            self.assertNotIn("JFIF", card)
        self.assertIn(base64.b64encode(png(8, 6)).decode(), cards[0])

    def test_ask_shows_picture_options_as_pictures(self):
        files = [self.write("0-current.png", png(40, 30)), self.write("ember.png", png(40, 30, ((20, 17, 15), (226, 112, 63))))]
        w = FakeWindow(lambda html: click_at(1, cards=2))
        out = self.ask(w, files=files, question="Which background for the dashboard")
        self.assertEqual(w.calls, 1)
        for h in w.shown[0]:
            self.assertIn("<img", h)
            self.assertIn("data:image/png;base64,", h)
            self.assertNotIn("IHDR", h)
        self.assertEqual(out["chosen_path"], files[out["chosen"]])

    def test_collect_shows_picture_options_as_pictures(self):
        files = [self.write("a.png", png(20, 10)), self.write("b.png", png(20, 10, ((0, 0, 0), (255, 255, 255))))]
        w = FakeWindow(lambda html: click_at(0, cards=2))
        fork.collect(PROJECT, "which look", files, self.state, runner=w)
        self.assertTrue(all("data:image/png;base64," in h and "IHDR" not in h for h in w.shown[0]))

    def test_a_file_that_is_not_a_page_text_or_supported_picture_is_refused_before_any_window(self):
        bad = [("anim.gif", b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"), ("doc.pdf", b"%PDF-1.4\n\x00\x01\x02binary"),
               ("blob.bin", b"\x00\x01\x02\x03\xff\xfe"), ("fake.png", b"this is not a png")]
        for name, data in bad:
            files = [self.write(name, data), self.write("ok.png", png(4, 4))]
            w = FakeWindow(lambda html: click_at(0, cards=2))
            with self.assertRaises(fork.ForkError) as e:
                self.ask(w, files=files)
            msg = str(e.exception)
            self.assertEqual(w.calls, 0, name)
            self.assertNotIn("\n", msg)
            self.assertIn(name, msg)
            self.assertIn(".png", msg)                                 # it says which pictures are supported

    def test_text_and_code_options_still_work(self):
        files = [self.write("a.txt", "Money this month"), self.write("b.txt", "Where it all went")]
        w = FakeWindow(lambda html: click_at(0, cards=2))
        self.ask(w, files=files)
        self.assertTrue(any("Money this month" in h for h in w.shown[0]))

    @unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")
    def test_a_big_picture_is_drawn_whole_inside_the_card(self):
        """A 2560 x 2000 screenshot (red left, blue right) drawn in the card frame: both halves are on the card, nothing cut off."""
        os.environ["GHOST_SHELL"] = SHELL
        card = fork._read_options([self.write("big.png", png(2560, 2000))])[0]
        work = os.path.join(self.tmp, "draw")
        os.makedirs(work)
        origin = cardcheck._Origin(work)
        try:
            w, h, step, rows = cardcheck._draw(card, work, 0, SHELL, 0.5, origin=origin)
        finally:
            origin.close()
        mid = rows[h // 2]
        px = lambda x: (mid[x * step + 2], mid[x * step + 1], mid[x * step])       # BGR on disk
        left, right = px(int(w * 0.30)), px(int(w * 0.70))
        self.assertGreater(left[0], 150, left)                     # red
        self.assertGreater(right[2], 150, right)                   # blue
        self.assertNotEqual(px(int(w * 0.5) - 3), px(int(w * 0.5) + 3))    # the middle of the picture is the middle of the card


class TestPictureOptionsOnTheTasteCard(__import__("tests.test_cards", fromlist=["CardBase"]).CardBase):
    """Item 1 on the large card window (`--card taste`), and the one-line refusal through the real command line."""

    def test_the_taste_card_draws_each_picture_as_a_picture(self):
        shots = []
        for i, c in enumerate(((20, 17, 15), (16, 22, 20), (40, 60, 220))):
            p = os.path.join(self.tmp, "bg%d.png" % i)
            with open(p, "wb") as f:
                f.write(png(30, 20, (c, c)))
            shots.append(p)
        code, out, win = self.run_cli("--card", "taste", "--project", "shop", "--question", "Which background for the dashboard",
                                      "--options", *shots, answer=lambda m: click_at(2, cards=len(m["options"])))
        self.assertEqual(code, 0, out)
        pages = win.moments[-1]["card"]["pages"]
        self.assertEqual(len(pages), 3)
        self.assertTrue(all("data:image/png;base64," in h and "IHDR" not in h for h in pages))
        self.assertIn(out["chosen_path"], shots)

    def test_an_unsupported_file_is_one_error_line_and_no_window(self):
        gif = os.path.join(self.tmp, "anim.gif")
        with open(gif, "wb") as f:
            f.write(b"GIF89a\x01\x00\x01\x00\x00\x00\x00;")
        buf = io.StringIO()
        win = FakeWindow(lambda html: click_at(0, cards=2))
        with contextlib.redirect_stdout(buf):
            code = fork.main(["ask", "--state", self.state.root, "--project", "shop", "--question", "q", "--options", gif, self.png],
                             runner=win)
        out = json.loads(buf.getvalue())
        self.assertEqual((code != 0, out["action"], win.calls), (True, "error", 0))
        self.assertIn("anim.gif", out["error"])


@unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")
class TestBackgroundsLookDifferent(support.HermeticCase):
    """Item 2: the four background looks of the shop tracker are different cards; the same page twice is still refused."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL

    def test_background_variants_are_different_as_options(self):
        looks = [dash(b) for b in ("glow", "ember", "aurora", "grid")]
        self.assertIsNone(cardcheck.check(focus.prepare(looks)))

    def test_background_variants_are_different_from_the_current_page_in_a_refine_round(self):
        cur = dash("glow")
        variants = [dash(b) for b in ("ember", "aurora", "grid")]
        self.assertTrue(fork._display(variants, ["/x/%s.html" % c for c in "abc"], ref=cur, labels=["Ember", "Aurora", "Grid"]))

    def test_a_long_page_with_a_script_difference_still_sees_its_background(self):
        """The real shape: options carry their data inline (a script differs, so the cards show the whole page) on a long page."""
        cur = dash("grid", tall=900)
        variants = [dash(b, tall=900, rows="[1,2,3]") for b in ("ember", "aurora")]
        self.assertTrue(fork._display(variants, ["/x/a.html", "/x/b.html"], ref=cur, labels=["Ember", "Aurora"]))

    def test_the_same_background_twice_is_still_refused(self):
        cur = dash("grid")
        warn = ([], [])                                                    # lane 20b: a warning from the drawn check, never a refusal
        fork._display([dash("grid", rows="[1,2,3]")], ["/x/a.html"], ref=cur, labels=["Grid"], warn=warn)
        self.assertIn("look nearly the same at card size", warn[1][0])
        got = cardcheck.check(focus.prepare([dash("ember"), dash("ember", rows="[1]")]))
        self.assertIsNotNone(got)


@unittest.skipUnless(DRAWS, "drawing needs the headless shell and sips")
class TestRefusalSaysTheNextStep(support.HermeticCase):
    """Item 3: a refusal tells the builder what to do when the difference is a background, texture or motion."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL

    def test_the_error_names_screenshots_through_ask_options(self):
        warn = ([], [])                                                    # lane 20b: the warning says the next step, as the refusal did
        fork._display([dash("grid", rows="[1]")], ["/x/a.html"], ref=dash("grid"), labels=["Grid"], warn=warn)
        msg = warn[1][0]
        self.assertIn("look nearly the same at card size", msg)
        self.assertIn("background, texture or motion", msg)
        self.assertIn("ghost-fork ask", msg)
        self.assertIn(".png", msg)


if __name__ == "__main__":
    unittest.main()
