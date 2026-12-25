"""Lane 45, bug 1: the before and after slider showed the same picture twice.

The rule: with no --before, the before is the exact picture the last card of this project showed for the same page in the same frame,
whatever changed underneath (the page, its stylesheet, its script, the app behind an address). A passed --before always wins. A card
never shows two pictures that look the same: it shows one and says why in plain words.

No headless browser and no window here: a page "draws" as one flat color read from a file beside it, so a change the page source
does not show (a stylesheet, a script, the app's data) still changes the picture.
"""
import base64
import os
import re
import stat
import struct
import zlib
from pathlib import Path
from unittest import mock

from ghost import fork
from tests.support import REPO
from tests.test_cards import CardBase, Capture
from tests.test_lane_22b import solid

COLORS = {"red": (220, 20, 30), "blue": (15, 65, 210), "green": (20, 190, 65), "gold": (230, 180, 20)}
FIX = ("Fix ghost/fork.py loopback(): with no --before it must use the picture kept by _remember_page for this project, page and "
       "frame (the bytes the last card showed), not a new drawing of the page. ")


def data(url):
    return base64.b64decode(url.split(",", 1)[1])


class Shown(CardBase):
    """A page whose look lives outside its source: `look` holds a color name, and the stand-in drawer paints the page that color."""

    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp) / "site"
        self.folder.mkdir()
        self.look = self.folder / "look.txt"
        self.served = {}                                   # address -> the page source the app answers with

    def page(self, name="index.html", words="Review"):
        p = self.folder / name
        p.write_text('<html><head><script src="app.js"></script></head><body>%s</body></html>' % words, encoding="utf-8")
        return str(p)

    def draw(self, where, tmp, name, section=None):
        if not fork._is_page(str(where)):
            return where
        rgb = COLORS[self.look.read_text(encoding="utf-8").strip()]
        if section:
            rgb = tuple(255 - c for c in rgb)              # another frame of the same page is another picture
        return solid(os.path.join(tmp, name + ".png"), rgb)

    def show(self, where, color, project="shop", **kw):
        self.look.write_text(color, encoding="utf-8")
        window = Capture({"chosen": 0, "ms_to_pick": 400, "signals": {}})
        real_read = fork.read_page
        at = lambda w: fork._page_id("", w)[1]               # one spelling per address, as the page store keeps it
        read = lambda w: (self.served[at(w)], w) if at(w) in self.served else real_read(w)
        with mock.patch.object(fork, "_as_picture", side_effect=self.draw), \
                mock.patch.object(fork.see_mod, "motion", return_value=None), mock.patch.object(fork, "read_page", side_effect=read):
            fork.loopback(project, kw.pop("question", "Review the colors"), self.state, where, runner=window,
                          **dict({"item": "colors", "build": "b1"}, **kw))
        return window.moments[-1]["card"]["details"]

    def one_picture(self, details, words):
        self.assertTrue(details.get("after"), "The card must always show the result")
        self.assertFalse(details.get("before"), FIX + "This card must show one picture, not a slider")
        self.assertRegex(details.get("before_note", "").lower(), words,
                         "A card with one picture must say why in plain words (ghost/fork.py NO_BEFORE / SAME_AS_BEFORE)")


class TestThePictureLastShownIsTheBefore(Shown):
    def test_a_script_only_change_shows_the_earlier_picture(self):
        page = self.page()
        first = self.show(page, "red")
        second = self.show(page, "blue")
        self.assertEqual(second.get("before"), first["after"], FIX + "Only the script changed, so the page source is identical.")
        self.assertNotEqual(second["before"], second["after"])

    def test_an_app_on_an_address_whose_source_never_changes(self):
        url = "http://localhost:3999/"
        self.served[url] = "<html><body><div id=root></div></body></html>"
        first = self.show(url, "red")
        self.one_picture(first, r"no before|no earlier|no previous")
        second = self.show(url, "gold")
        self.assertEqual(second.get("before"), first["after"], FIX + "An app serves the same shell while its look changes.")
        third = self.show("HTTP://127.0.0.1:3999", "green")
        self.assertEqual(third.get("before"), second["after"], FIX + "Another spelling of the same address is the same page.")

    def test_every_round_compares_with_the_round_before(self):
        page = self.page()
        seen = [self.show(page, c) for c in ("red", "blue", "green", "gold")]
        for earlier, later in zip(seen, seen[1:]):
            self.assertEqual(later.get("before"), earlier["after"], FIX)
            self.assertNotEqual(later["before"], later["after"], "Never two copies of the same picture")

    def test_no_change_at_all_is_one_picture_that_says_so(self):
        page = self.page()
        self.show(page, "red")
        self.one_picture(self.show(page, "red"), r"same|unchanged|no visible change")

    def test_the_first_card_of_a_page_is_one_picture_that_says_so(self):
        for where in (self.page(), "http://localhost:4100/"):
            self.served["http://localhost:4100/"] = "<html><body>App</body></html>"
            with self.subTest(where=where):
                self.one_picture(self.show(where, "blue"), r"no before|no earlier|no previous")

    def test_a_passed_page_wins_over_the_kept_picture(self):
        page = self.page()
        self.show(page, "red")
        old = self.folder / "old.html"
        old.write_text("<html><body>Old</body></html>", encoding="utf-8")
        drawn = []

        def draw(where, tmp, name, section=None):
            if str(where) == str(old):
                drawn.append(name)
                return solid(os.path.join(tmp, name + ".png"), (1, 2, 3))
            return self.draw(where, tmp, name, section)

        self.look.write_text("blue", encoding="utf-8")
        window = Capture({"chosen": 0, "ms_to_pick": 400, "signals": {}})
        with mock.patch.object(fork, "_as_picture", side_effect=draw), mock.patch.object(fork.see_mod, "motion", return_value=None):
            fork.loopback("shop", "Review", self.state, page, before=str(old), item="colors", build="b1", runner=window)
        details = window.moments[-1]["card"]["details"]
        self.assertEqual(drawn, ["before"], "The page passed as --before must be the one drawn")
        self.assertEqual(struct.unpack(">II", data(details["before"])[16:24]), (16, 16))
        self.assertIn(bytes((1, 2, 3)), zlib.decompress(data(details["before"])[41:-16]),
                      "The --before the builder passed must win over the kept picture (ghost/fork.py loopback)")

    def test_another_project_never_lends_its_picture(self):
        page = self.page()
        self.show(page, "red", project="shop")
        self.one_picture(self.show(page, "blue", project="bakery"), r"no before|no earlier|no previous")

    def test_each_page_keeps_its_own_picture(self):
        home, about = self.page("index.html"), self.page("about.html", "About")
        first_home = self.show(home, "red")
        first_about = self.show(about, "blue")
        self.assertEqual(self.show(home, "green").get("before"), first_home["after"], FIX + "A card of another page came between.")
        self.assertEqual(self.show(about, "gold").get("before"), first_about["after"], FIX)

    def test_a_section_is_never_compared_with_the_whole_page(self):
        page = self.page()
        whole = self.show(page, "red")
        part = self.show(page, "blue", section="#pricing")
        self.assertNotEqual(part.get("before"), whole["after"],
                            "A kept picture of the whole page must never be the before of one section: keep the frame with the "
                            "picture in ghost/fork.py _remember_page and match it in loopback()")
        again = self.show(page, "green", section="#pricing")
        self.assertEqual(again.get("before"), part["after"], FIX + "Same page, same section.")

    def test_a_kept_picture_that_is_gone_means_one_picture_not_a_crash(self):
        page = self.page()
        self.show(page, "red")
        shots = Path(self.state.path(fork.PAGE_SHOTS))
        gone = [p for p in shots.iterdir() if p.suffix != ".html"]
        self.assertTrue(gone, FIX + "No picture was kept in the state folder.")
        for p in gone:
            p.unlink()
        details = self.show(page, "blue")
        self.assertTrue(details.get("after"))
        self.assertNotEqual(details.get("before"), details["after"])

    def test_odd_lines_in_the_page_list_never_stop_a_card(self):
        self.state.write_json(fork.PAGE_SHOTS_INDEX, {"other\n/x.html": {"where": "/x.html", "project": "other", "sha": None},
                                                      "junk": "not an entry", "list": [1, 2]})
        page = self.page()
        first = self.show(page, "red")
        self.assertEqual(self.show(page, "blue").get("before"), first["after"],
                         "A page list with an entry that is not as expected must not stop the picture being kept: "
                         "_remember_page in ghost/fork.py must skip what is not a full entry")

    def test_one_kept_picture_per_page_private_and_listed(self):
        page = self.page()
        for color in ("red", "blue", "green"):
            self.show(page, color)
        pictures = [p for p in Path(self.state.path(fork.PAGE_SHOTS)).iterdir() if p.suffix != ".html"]
        self.assertEqual(len(pictures), 1, "Only the picture last shown is kept per page: _remember_page must remove the older ones")
        self.assertEqual(stat.S_IMODE(pictures[0].stat().st_mode), 0o600, "A kept picture is private: write it with state.open_private")
        doc = (Path(REPO) / "docs" / "privacy.md").read_text(encoding="utf-8")
        table = doc.partition("## What is stored, and where")[2].split("\n## ", 1)[0]
        self.assertRegex(table, r"`page-shots/[^`]*%s`" % re.escape(pictures[0].suffix),
                         "docs/privacy.md must list the kept picture in its state table: add a row for page-shots/<hash>%s"
                         % pictures[0].suffix)

    def test_a_page_shown_since_on_another_card_drops_the_older_picture(self):
        page = self.page()
        first = self.show(page, "red")
        Path(page).write_text("<html><body>Rewritten for the closing card</body></html>", encoding="utf-8")
        fork.satisfied("shop", page, self.state, "b1", runner=Capture({"chosen": 0, "none": False, "ms_to_pick": 900, "signals": {}}))
        Path(page).write_text("<html><body>Rewritten again</body></html>", encoding="utf-8")
        details = self.show(page, "blue")
        self.assertNotEqual(details.get("before"), first["after"],
                            "A newer card showed this page since: the older picture is no longer the page before this change "
                            "(_remember_page must drop it when the page is shown without a picture)")


def png(path, rgb, size=12, level=6, alpha=False, text=None, mark=None):
    """A flat PNG written by hand: the same pixels can be packed at another level, with an alpha channel or with a text note."""
    px = bytes(rgb) + (b"\xff" if alpha else b"")
    rows = [bytearray(px * size) for _ in range(size)]
    if mark:
        rows[mark[1]][mark[0] * len(px):mark[0] * len(px) + 3] = bytes(mark[2])
    raw = zlib.compress(b"".join(b"\x00" + bytes(r) for r in rows), level)
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff)
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6 if alpha else 2, 0, 0, 0))
    if text:
        out += chunk(b"tEXt", b"Comment\x00" + text.encode())
    Path(path).write_bytes(out + chunk(b"IDAT", raw) + chunk(b"IEND", b""))
    return str(path)


class TestSamePixelsAreSeenWithoutTheImageTool(CardBase):
    """sips (part of macOS) reads the pictures for the "looks the same" check. When it is missing or fails, PNG pictures are read
    here in Python, so two files with the same pixels never make a slider."""
    FIX = ("Fix ghost/fork.py _looks_same(): when sips cannot run, read both PNG files in Python and compare their pixels before "
           "falling back to comparing bytes. ")

    def details(self, before, after, broken="missing"):
        real_run = fork.subprocess.run

        def run(command, *args, **kwargs):
            if isinstance(command, (list, tuple)) and Path(command[0]).name == "sips":
                if broken == "missing":
                    raise FileNotFoundError("sips is unavailable")
                return mock.Mock(returncode=1, stdout=b"", stderr=b"Error 13")
            return real_run(command, *args, **kwargs)

        window = Capture({"chosen": 1, "ms_to_pick": 500, "signals": {}})
        with mock.patch.object(fork.subprocess, "run", side_effect=run):
            fork.loopback("shop", "Check the result", self.state, after, before=before, runner=window)
        return window.moments[-1]["card"]["details"]

    def same(self, before, after, **kw):
        d = self.details(before, after, **kw)
        self.assertNotEqual(Path(before).read_bytes(), Path(after).read_bytes(), "The two files must differ for this check to mean anything")
        self.assertFalse(d.get("before"), self.FIX + "These two files hold the same pixels.")
        self.assertRegex(d.get("before_note", "").lower(), r"same|unchanged|no visible change")

    def test_packed_at_another_level(self):
        t = Path(self.tmp)
        self.same(png(t / "a.png", (40, 90, 200), size=40, level=1), png(t / "b.png", (40, 90, 200), size=40, level=9))

    def test_an_alpha_channel_that_hides_nothing(self):
        t = Path(self.tmp)
        self.same(png(t / "a.png", (40, 90, 200)), png(t / "b.png", (40, 90, 200), alpha=True))

    def test_a_text_note_when_the_tool_fails_instead_of_missing(self):
        t = Path(self.tmp)
        self.same(png(t / "a.png", (40, 90, 200)), png(t / "b.png", (40, 90, 200), text="saved again"), broken="fails")

    def test_a_change_too_small_to_see(self):
        t = Path(self.tmp)
        self.same(png(t / "a.png", (40, 90, 200), size=40), png(t / "b.png", (40, 90, 200), size=40, mark=(5, 5, (250, 250, 250))))

    def test_a_real_change_still_shows_the_slider(self):
        t = Path(self.tmp)
        for other in (png(t / "color.png", (200, 90, 40)), png(t / "size.png", (40, 90, 200), size=20)):
            with self.subTest(other=other):
                d = self.details(png(t / "a.png", (40, 90, 200)), other)
                self.assertTrue(d.get("before"), "Two pictures that differ must still be compared: the Python reader in "
                                                 "ghost/fork.py must never call different pixels the same")
                self.assertNotEqual(d["before"], d["after"])

    def test_pictures_python_cannot_read_are_still_shown(self):
        t = Path(self.tmp)
        a, b = t / "a.jpg", t / "b.jpg"
        a.write_bytes(b"\xff\xd8\xff\xe0" + b"one" * 40)
        b.write_bytes(b"\xff\xd8\xff\xe0" + b"two" * 40)
        d = self.details(str(a), str(b))
        self.assertTrue(d.get("before"), "Pictures nothing here can read are compared by bytes only: different bytes keep the slider")
