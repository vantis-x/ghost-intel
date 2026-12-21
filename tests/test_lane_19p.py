"""Lane 19p: `ghost-fork show`, the picker the person opens on purpose ("give me 10 variations").

  1. any content: pages as today, pictures as pictures, text and code as readable text with the agent's one-line summary above it
  2. any count from 2 to 12, in a grid that stays readable at 1440 wide; keys 1 to 9 pick as today
  3. records exactly like ask (signals, a fork row, a record.jsonl row with card "show", the same learn); mixed content never crashes
     the learn, and a pick that taught nothing else still writes its plain line from the labels, summaries and note
  4. guides, not gates: look-alike options are a warning on the card and in "warnings"; only real harm is refused, before any window
  5. "More like this" (M) and "Push it further" (F) on a show card answer more / further with the chosen card
Fake window and fake model, temp folders, no network. The page tests load window/card.html offscreen (never on screen).
"""
import base64, contextlib, io, json, os, re, shutil, struct, subprocess, sys, tempfile, unittest, zlib
from tests.support import patient

from tests.support import REPO, ForkBase, FakeWindow, PROJECT, click_at
from ghost import cards, fork, memory


def png(w=40, h=30, color=(220, 40, 40)):
    raw = b"".join(b"\x00" + bytes(color) * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


GIF = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="#3783f0"/></svg>'
CODE = "\n".join("def step_%d(x):\n    return x + %d" % (i, i) for i in range(60))


class ShowBase(ForkBase):
    def setUp(self):
        super().setUp()
        fork.EARLY_WINDOW = True

    def write(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        return p

    def show(self, window, paths, **kw):
        return fork.show(PROJECT, kw.pop("question", "which background"), paths, self.state, runner=window, **kw)

    def card_of(self, window_moment_path):
        with open(window_moment_path) as f:
            return json.load(f)["card"]


class Catch(FakeWindow):
    """A fake window that also keeps the card block it was given."""

    def __call__(self, moment_path, timeout):
        with open(moment_path) as f:
            self.card = json.load(f).get("card")
        return super().__call__(moment_path, timeout)


class TestAnyContent(ShowBase):
    """Item 1."""

    def test_pictures_text_and_code_each_get_their_own_card(self):
        paths = [self.write("a.png", png()), self.write("b.gif", GIF), self.write("c.svg", SVG), self.write("d.py", CODE),
                 self.write("e.md", "# Headline\n\nA short line of copy."), self.files[0]]
        w = Catch(click_at(0, cards=6))
        out = self.show(w, paths, summaries=["red", "tiny gif", "a blue dot", "each step adds its number", "a calmer headline", "the page"])
        self.assertEqual(out["action"], "picked")
        items = {it["kind"] for it in w.card["items"]}
        self.assertEqual(items, {"picture", "code", "text", "page"})
        self.assertEqual(len([it for it in w.card["items"] if it["kind"] == "picture"]), 3)
        # lane 19v: each picture is carried once, in the page the window draws
        self.assertEqual(sorted(re.findall(r"data:image/[a-z+]+(?=;base64)", w.card["html"])),
                         ["data:image/gif", "data:image/png", "data:image/svg+xml"])
        code = next(it for it in w.card["items"] if it["kind"] == "code")
        self.assertEqual(code["summary"], "each step adds its number")
        self.assertEqual(len(code["text"].splitlines()), fork.SHOW_LINES)
        self.assertTrue(code["cut"], "the card says the file goes on")
        self.assertIn("step_0", code["text"])

    def test_text_or_code_without_a_summary_is_refused_before_any_window(self):
        w = Catch(click_at(0, cards=2))
        with self.assertRaises(fork.ForkError) as e:
            self.show(w, [self.write("a.py", "x = 1\n"), self.write("b.py", "x = 2\n")])
        self.assertIn("--summaries", str(e.exception))
        self.assertEqual(w.calls, 0)

    def test_the_answer_names_the_chosen_option_as_the_agent_gave_it(self):
        paths = [self.write("p%d.png" % i, png(color=(20 * i, 40, 200))) for i in range(5)]
        w = Catch(lambda html: click_at(0, cards=5))
        out = self.show(w, paths, labels=["A", "B", "C", "D", "E"])
        shown_first = w.card["choices"][0]["label"]
        self.assertEqual(out["chosen"], "ABCDE".index(shown_first))
        self.assertEqual(out["chosen_path"], paths[out["chosen"]])
        for k in ("fork_id", "chosen", "action", "warnings"):
            self.assertIn(k, out)


class TestAnyCount(ShowBase):
    """Item 2."""

    def test_two_to_twelve_options_are_shown_and_more_or_fewer_are_refused(self):
        paths = [self.write("p%d.png" % i, png(color=(i * 20, 90, 120))) for i in range(13)]
        for n in (2, 12):
            w = Catch(click_at(0, cards=n))
            out = self.show(w, paths[:n])
            self.assertEqual(len(w.card["choices"]), n)
            self.assertEqual(out["action"], "picked")
            self.assertEqual(w.card["keys"].get("9"), 8 if n >= 9 else None)
        for n in (1, 13):
            w = Catch(click_at(0, cards=2))
            with self.assertRaises(fork.ForkError) as e:
                self.show(w, paths[:n])
            self.assertIn("2 to 12", str(e.exception))
            self.assertEqual(w.calls, 0)

    def test_the_grid_is_two_to_four_across(self):
        self.assertEqual([cards.show_cols(n) for n in range(2, 13)], [2, 3, 4, 3, 3, 4, 4, 3, 4, 4, 4])


class TestRecords(ShowBase):
    """Item 3."""

    def test_a_show_pick_writes_a_fork_row_and_a_record_row_with_card_show(self):
        paths = [self.write("a.png", png()), self.write("b.py", CODE), self.files[1]]
        w = Catch(click_at(1, cards=3, note="but bolder"))
        out = self.show(w, paths, labels=["Red", "Steps", "List"], summaries=["red", "steps add up", "a list"])
        rows = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("fork_id") == out["fork_id"]]
        self.assertEqual(rows[0]["card"], "show")
        recs = [r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"]]
        self.assertEqual(len(recs), 1, recs)
        rec = recs[0]
        self.assertEqual(rec["card"], "show")
        self.assertEqual(rec["chosen"], out["chosen"])
        self.assertEqual(rec["note"], "but bolder")
        for k in ("dwell_ms", "visits", "first_hover"):
            self.assertIn(k, rec["signals"])
        self.assertIsNotNone(rec.get("ms_to_pick"))

    def test_a_pick_that_taught_nothing_else_writes_a_plain_line_from_the_labels(self):
        paths = [self.write("a.py", "a = 1\n"), self.write("b.py", "b = 2\n")]
        w = Catch(click_at(0, cards=2))
        out = self.show(w, paths, question="how the retry loop is written", labels=["Plain loop", "Backoff helper"],
                        summaries=["a for loop that tries three times", "a helper that waits longer each time"])
        rec = next(r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"])
        lines = memory.lean(self.state, PROJECT).lines
        picked = ["Plain loop", "Backoff helper"][out["chosen"]]
        self.assertTrue(any(picked in l["text"] for l in lines), lines)
        self.assertTrue(rec.get("plain_line"))
        # the same choice again makes the memory sharper, not longer
        n = len(lines)
        self.show(Catch(click_at(0, cards=2)), paths, question="how the retry loop is written", labels=["Plain loop", "Backoff helper"],
                  summaries=["a for loop that tries three times", "a helper that waits longer each time"])
        self.assertLessEqual(len(memory.lean(self.state, PROJECT).lines), n)

    def test_mixed_content_learns_in_the_background_step_too(self):
        from tests.support import Spawner
        sp = Spawner(self.state)
        paths = [self.write("a.png", png()), self.write("b.ts", "export const a = 1;\n"), self.files[2]]
        out = fork.show(PROJECT, "which one", paths, self.state, runner=Catch(click_at(2, cards=3)), spawner=sp,
                        summaries=["red", "one export", "a list"])
        self.assertEqual(sp.run(), "learned")
        recs = [r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"]]
        self.assertEqual([r["card"] for r in recs], ["show"])
        self.assertEqual(sp.run(), "gone")
        self.assertEqual(len([r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == out["fork_id"]]), 1)


class TestGuidesNotGates(ShowBase):
    """Item 4."""

    def test_look_alike_options_are_a_warning_never_a_refusal(self):
        paths = [self.write("a.png", png()), self.write("b.png", png()), self.write("c.png", png(color=(0, 200, 0)))]
        w = Catch(click_at(0, cards=3))
        out = self.show(w, paths)
        self.assertEqual(out["action"], "picked")
        self.assertEqual(out["warnings"], ["options 1 and 2 look nearly the same (a.png, b.png)"])
        self.assertEqual(len(w.card["warnings"]), 1)
        self.assertRegex(w.card["warnings"][0], r"^\d+ and \d+ look nearly the same$")

    def test_real_harm_is_refused_in_one_line_before_any_window(self):
        big = self.write("big.png", png() + b"\x00" * (5 * 1024 * 1024 + 10))
        cases = {"does not exist": [os.path.join(self.tmp, "nope.png"), self.files[0]],
                 "empty": [self.write("e.txt", "  \n"), self.files[0]],
                 "draw blank": [self.write("blank.html", "<html><body>  <div></div> </body></html>"), self.files[0]],
                 "5 MB": [big, self.files[0]],
                 "not a real": [self.write("bad.png", b"not a png at all"), self.files[0]]}
        for why, paths in cases.items():
            with self.subTest(why=why):
                w = Catch(click_at(0, cards=2))
                with self.assertRaises(fork.ForkError) as e:
                    self.show(w, paths, summaries=["x", "y"])
                self.assertIn(why, str(e.exception))
                self.assertEqual(w.calls, 0)
                self.assertNotIn("\n", str(e.exception))

    def test_labels_or_summaries_of_the_wrong_count_are_refused(self):
        with self.assertRaises(fork.ForkError):
            self.show(Catch(click_at(0, cards=2)), self.files[:2], labels=["only one"])

    def test_the_command_line_takes_the_shared_interface(self):
        paths = [self.write("a.png", png()), self.write("b.py", CODE)]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["show", "--project", PROJECT, "--question", "which", "--options"] + paths +
                             ["--labels", "Red", "Code", "--summaries", "red", "steps", "--build", "b1", "--state", self.state.root],
                             runner=Catch(click_at(1, cards=2)))
        out = json.loads(buf.getvalue())
        self.assertEqual(code, 0, out)
        self.assertEqual(out["action"], "picked")
        self.assertEqual(out["warnings"], [])

    def test_ask_still_refuses_look_alikes_and_more_than_four(self):
        same = [self.write("s1.txt", "Same words"), self.write("s2.txt", "Same words")]
        with self.assertRaises(fork.ForkError):
            fork.ask(PROJECT, "q", same, self.state, runner=Catch(click_at(0, cards=2)))
        five = [self.write("f%d.png" % i, png(color=(i * 30, 0, 0))) for i in range(5)]
        with self.assertRaises(fork.ForkError):
            fork.ask(PROJECT, "q", five, self.state, runner=Catch(click_at(0, cards=5)))


class TestMoreAndFurther(ShowBase):
    """Item 5 (the Python side: the window's answer)."""

    def test_more_and_further_come_back_with_the_chosen_option(self):
        paths = [self.write("p%d.png" % i, png(color=(i * 40, 10, 10))) for i in range(3)]
        for act in ("more", "further"):
            w = Catch(click_at(1, cards=3, show_action=act))
            out = self.show(w, paths)
            self.assertEqual(out["action"], act)
            self.assertIsInstance(out["chosen"], int)
        w = Catch(click_at(1, cards=3, signals={"dwell_ms": [1, 2, 3], "show_action": "further"}))
        self.assertEqual(self.show(w, paths)["action"], "further", "the action may ride in the signals")

    def test_none_and_later_map_to_the_interface(self):
        paths = [self.write("p%d.png" % i, png(color=(i * 40, 10, 10))) for i in range(2)]
        out = self.show(Catch({"chosen": None, "none": True, "ms_to_pick": 100, "signals": {}}), paths)
        self.assertEqual((out["action"], out["chosen"]), ("none", None))
        out = self.show(Catch({"chosen": None, "later": True, "signals": {}}), paths, later_spawner=lambda s, f: None)
        self.assertEqual(out["action"], "later")


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc to build the window")
class TestShowPage(unittest.TestCase):
    """The card page itself, loaded offscreen: the grid, the panels, the warning, and M / F."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.bin = os.path.join(cls.dir, "ghost")
        subprocess.run(["bash", os.path.join(REPO, "window", "build.sh"), cls.bin], check=True, capture_output=True, timeout=patient(600))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def spec(self, n):
        items = [{"kind": "picture", "src": "data:image/png;base64," + base64.b64encode(png()).decode()} for _ in range(n - 1)]
        items.append({"kind": "code", "summary": "steps add up", "text": "\n".join("line %d" % i for i in range(40)), "cut": True})
        card = {"kind": "show", "size": "large", "width": 1400, "label": "Pick one", "title": "Which background", "agent": "", "project": "p",
                "action": None, "guess": None, "sure": None, "away": 90, "keys": {str(i + 1): i for i in range(n)}, "details": {},
                "choices": [{"label": "Option %d" % i} for i in range(n)], "pages": ["<p>x</p>"] * n, "items": items,
                "warnings": ["2 and 3 look nearly the same"]}
        card["html"] = cards.page(card)
        return {"pick_id": "f1", "project": "p", "question": "q", "options": [{"html": "<p>x</p>"}] * n, "card": card}

    def drive(self, n, script):
        posts = ("window.__posts = []; window.webkit = {messageHandlers: {ghost: {postMessage: m => window.__posts.push(m)}}};"
                 "const q = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];"
                 "const tap = s => q(s).dispatchEvent(new MouseEvent('click', {bubbles: true}));"
                 "const key = k => document.body.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true, cancelable: true}));"
                 "const answers = () => window.__posts.filter(m => m.type === 'answer'); window.__out = {};"
                 "window.GHOST.mouse(20, 20, true); window.GHOST.focus();\n")
        paths = []
        for name, text in (("m.json", json.dumps(self.spec(n))), ("first.js", posts + script + "\n0"), ("then.js", "JSON.stringify(window.__out)")):
            paths.append(os.path.join(self.dir, name))
            with open(paths[-1], "w") as f:
                f.write(text)
        r = subprocess.run([self.bin, "card-eval", "--moment", paths[0], "--first", paths[1], "--then", paths[2]],
                           capture_output=True, text=True, timeout=patient(90))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_grid_panels_and_warning(self):
        out = self.drive(10, """__out.cols = getComputedStyle(q('[data-grid]')).gridTemplateColumns.split(' ').length;
            __out.cards = all('[data-grid] > [data-choice]').length; __out.pics = all('[data-grid] img').length;
            __out.code = q('[data-code]').textContent.split('\\n').length; __out.summary = q('[data-summary]').textContent;
            __out.warn = q('[data-warn]').textContent; __out.more = !!q('[data-more-like]'); __out.further = !!q('[data-further]');
            __out.order = all('.lacts > .btn').map(b => b.textContent.trim());""")
        self.assertEqual((out["cols"], out["cards"], out["pics"]), (4, 10, 9))
        self.assertEqual(out["code"], 40)
        self.assertEqual(out["summary"], "steps add up")
        self.assertIn("2 and 3 look nearly the same", out["warn"])
        self.assertTrue(out["more"] and out["further"])
        names = [t.split(" ", 1)[-1] if t[:1].isupper() is False else t for t in out["order"]]
        none_at = next(i for i, t in enumerate(out["order"]) if "None of these" in t)
        self.assertIn("More like this", out["order"][none_at + 1])
        self.assertIn("Push it further", out["order"][none_at + 2])

    def test_m_then_a_number_answers_more_and_f_then_a_click_answers_further(self):
        out = self.drive(3, """key('m'); __out.waiting = answers().length; __out.armed = q('[data-more-like]').classList.contains('hot');
            key('2'); __out.a = answers();""")
        self.assertEqual(out["waiting"], 0, "M alone never answers: it needs a card")
        self.assertTrue(out["armed"])
        (a,) = out["a"]
        self.assertEqual((a["chosen"], a["show_action"], a["signals"]["show_action"]), (1, "more", "more"))
        out = self.drive(3, """tap('[data-further]'); tap('[data-grid] > [data-choice="0"]'); __out.a = answers();""")
        (a,) = out["a"]
        self.assertEqual((a["chosen"], a["show_action"]), (0, "further"))
        out = self.drive(3, """key('f'); key('Escape'); __out.after = answers().length; key('3'); __out.a = answers();""")
        self.assertEqual(out["after"], 0, "Esc only lets go of More / Further")
        (a,) = out["a"]
        self.assertEqual(a["chosen"], 2)
        self.assertNotIn("show_action", a)


if __name__ == "__main__":
    unittest.main()
