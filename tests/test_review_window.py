"""Lane 16b: `ghost-fork review` wires the review engine (ghost/review.py) into the card window. A fake or robot window, a fake model,
temp folders. The page tests load the card in a WKWebView that is never put on screen."""
import contextlib, io, json, os, re, shutil, subprocess, sys, tempfile, unittest
from tests.support import patient
from unittest import mock

from tests.support import REPO, Base
from ghost import fork, llm, review, window

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx"
       b"\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x35\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82")
NOTE = {"step": 2, "x": 0.25, "y": 0.75, "text": "Let me skip the colour"}


def card_of(moment):
    """The card block as the page itself gets it."""
    m = re.search(r"const CARD = (\{.*?\});\n", moment["card"]["html"])
    return json.loads(m.group(1))


class Window:
    def __init__(self, answer):
        self.answer, self.moments = answer, []

    def __call__(self, moment_path, timeout):
        with open(moment_path) as f:
            self.moments.append(json.load(f))
        return self.answer


def said(chosen, notes=None, **extra):
    out = dict({"chosen": chosen, "none": False, "ms_to_pick": 1000, "signals": {}}, **extra)
    if notes is not None:
        out["notes"] = notes
    return out


class ReviewCli(Base):
    def setUp(self):
        super().setUp()
        self.shots = os.path.join(self.tmp, "shots")
        os.makedirs(self.shots)
        for name in ("1-sign-up.png", "2-name-the-workspace.png", "3-invite.png"):
            with open(os.path.join(self.shots, name), "wb") as f:
                f.write(PNG)

    def cli(self, *argv, answer=None, source=None):
        win = Window(answer if answer is not None else said(1))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["review", "--state", self.state.root, "--project", "plotline", "--steps", source or self.shots] + list(argv),
                             runner=win)
        lines = buf.getvalue().splitlines()
        self.assertEqual(len(lines), 1, buf.getvalue())
        self.line = lines[0]
        return code, json.loads(lines[0]), win


class TestShown(ReviewCli):
    def test_the_steps_of_the_folder_are_in_the_review_card_with_their_screenshots(self):
        _, _, win = self.cli("--question", "Approve the new onboarding?")
        c = card_of(win.moments[0])
        self.assertEqual((c["kind"], c["size"], c["title"]), ("review", "medium", "Approve the new onboarding?"))
        run = c["details"]["run"]
        self.assertEqual([s["title"] for s in run["steps"]], ["sign up", "name the workspace", "invite"])
        self.assertTrue(all(s["src"].startswith("data:image/png;base64,") for s in run["steps"]))
        self.assertEqual((c["action"], c["keys"]), (1, {"1": 0, "2": 1, "return": 1}))
        self.assertEqual([x["label"] for x in c["choices"]], ["Needs work", "Approve"])
        self.assertNotIn("base64", json.dumps(win.moments[0]["card"]["details"]))      # the pictures travel once, in the page

    def test_a_missing_folder_is_one_error_line_and_no_window(self):
        code, out, win = self.cli(source=os.path.join(self.tmp, "nope"))
        self.assertEqual((code, out["action"], win.moments), (1, "error", []))
        self.assertTrue(out["error"].startswith("There is no folder"), out)

    def test_pictures_too_big_together_are_refused_before_the_window(self):
        with mock.patch.object(fork, "REVIEW_MAX_BYTES", 100):
            code, out, win = self.cli()
        self.assertEqual((code, win.moments), (1, []))
        self.assertIn("too big", out["error"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not installed")
    def test_a_recording_becomes_steps_and_its_frames_are_removed(self):
        clip = os.path.join(self.tmp, "run.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=10", "-t", "2", "-pix_fmt", "yuv420p", clip],
                       check=True, timeout=patient(60))
        _, _, win = self.cli("--frames", "3", source=clip)
        self.assertEqual(len(card_of(win.moments[0])["details"]["run"]["steps"]), 3)
        self.assertEqual([d for d in os.listdir(self.tmp) if d.startswith("ghost-review-")], [])


class TestAnswer(ReviewCli):
    def test_approve_is_the_one_answer_line_and_no_model_is_called(self):
        code, out, _ = self.cli("--run-id", "onboarding")
        self.assertEqual((code, self.line), (0, review.answer_line(review.approve("onboarding"))))
        self.assertIsNotNone(self.state.read_json("review/plotline/approved/onboarding.json", None))
        self.assertEqual(self.fake.calls, [])

    def test_notes_are_saved_and_fed_to_the_learn_step(self):
        for chosen in (0, 1):                       # either button, once there are notes, is "needs work"
            with self.subTest(chosen=chosen):
                rid = "run%d" % chosen
                code, out, _ = self.cli("--run-id", rid, answer=said(chosen, [NOTE]))
                self.assertEqual((code, self.line), (0, review.answer_line(review.needs_work(rid, [NOTE]))))
                self.assertEqual(review.load_run(self.state, rid, "plotline")["answer"], out)
                prompts = [p for tag, p in self.fake.prompts if tag.startswith("learn")]
                self.assertIn("Let me skip the colour", prompts[-1])
                self.assertIn("THE CLICK (review)", prompts[-1])

    def test_needs_work_without_a_note_is_an_error_and_nothing_is_kept(self):
        for bad in (said(0), said(1, "unreadable"), said(1, [dict(NOTE, step=9)])):
            code, out, _ = self.cli("--run-id", "r", answer=bad)
            self.assertEqual((code, out["action"]), (1, "error"), bad)
            self.assertFalse(os.path.isdir(self.state.path("review")))

    def test_later_away_and_a_timeout_approve_nothing(self):
        for win, word in ((said(None, later=True), "later"), ({"away": True}, "away"), (said(None, timed_out=True), "away"),
                          ({"chosen": None, "none": True}, "later")):
            code, out, _ = self.cli("--run-id", "r", answer=win)
            self.assertEqual((code, out["answer"], out["run_id"]), (0, word, "r"), win)
            self.assertFalse(os.path.isdir(self.state.path("review")))
            with self.assertRaises(review.ReviewError):
                review.read_answer(self.line, 3)

    def test_a_run_id_that_is_already_kept_is_refused_before_the_window(self):
        for first, rid in ((said(1), "a"), (said(1, [NOTE]), "b")):
            self.cli("--run-id", rid, answer=first)
            code, out, win = self.cli("--run-id", rid)
            self.assertEqual((code, out["action"], win.moments), (1, "error", []))

    def test_a_learn_that_fails_still_gives_the_notes_and_is_tried_again(self):
        with mock.patch.object(llm, "call", side_effect=RuntimeError("model down")):
            code, out, _ = self.cli("--run-id", "r", answer=said(1, [NOTE]))
        self.assertEqual((code, out["answer"], out["notes"]), (0, "needs_work", [NOTE]))
        self.assertIn("warning", out)
        self.assertEqual(len(os.listdir(self.state.path("review-pending"))), 1)
        self.cli("--run-id", "next")
        self.assertEqual(os.listdir(self.state.path("review-pending")), [])
        self.assertTrue([t for t in self.fake.calls if t.startswith("learn")])

    def test_the_real_command_hands_the_learn_to_a_background_step(self):
        started = []
        out = fork.review_run("plotline", self.state, self.shots, runner=Window(said(1, [NOTE])), run_id="r",
                              spawner=lambda state, project, rid: started.append((project, rid)))
        self.assertEqual((out["answer"], started, self.fake.calls), ("needs_work", [("plotline", "r")], []))
        self.assertEqual(fork.review_learn(self.state, "plotline", "r"), "learned")
        self.assertEqual(os.listdir(self.state.path("review-pending")), [])

    def test_the_robot_picker_through_the_real_command(self):
        env = dict(os.environ, GHOST_SHOW_CMD="%s %s show" % (sys.executable, os.path.join(REPO, "scripts", "robot-picker.py")),
                   GHOST_ROBOT_PICK="1")
        r = subprocess.run([os.path.join(REPO, "bin", "ghost-fork"), "review", "--state", self.state.root, "--project", "plotline",
                            "--steps", self.shots, "--run-id", "robot"], capture_output=True, text=True, env=env, timeout=patient(60))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, review.answer_line(review.approve("robot"))), r.stderr)


class Typed(Window):
    """A window the person typed in (the window program keeps the notes in the card's draft file) that then ended without an answer."""

    def __init__(self, notes, end):
        super().__init__(end)
        self.notes = notes

    def __call__(self, moment_path, timeout):
        out = super().__call__(moment_path, timeout)
        with open(self.moments[-1]["card"]["draft_file"], "w") as f:
            json.dump({"notes": self.notes}, f)
        if isinstance(out, Exception):
            raise out
        return out


class TestUnsentNotes(ReviewCli):
    HALF = [NOTE, {"step": 3, "x": 0.5, "y": 0.5, "text": "half a sen"}]

    def ask(self, window_, **kw):
        return fork.review_run("plotline", self.state, self.shots, runner=window_, **kw)

    def restored(self, **kw):
        win = Window(said(None, later=True))
        self.ask(win, **kw)
        return card_of(win.moments[0])["details"]["run"]["draft"]

    def test_notes_survive_every_way_a_card_ends_without_an_answer(self):
        for end in ({"away": True}, said(None, timed_out=True), said(None, later=True), fork.ForkError("the window failed")):
            with self.subTest(end=str(end)):
                shutil.rmtree(self.state.path("review-drafts"), ignore_errors=True)
                try:
                    out = self.ask(Typed(self.HALF, end))
                    self.assertIn("unsent notes are kept", out["why"])
                except fork.ForkError:
                    pass
                self.assertEqual(self.restored(), self.HALF)           # asked again with the same command: they are back

    def test_a_loop_back_keeps_its_own_unsent_notes(self):
        self.ask(Window(said(1, [NOTE])), run_id="onb")
        self.ask(Typed(self.HALF, {"away": True}), came_from="onb")
        self.assertEqual(self.restored(came_from="onb"), self.HALF)
        self.assertEqual(self.restored(run_id="other"), [])

    def test_sent_notes_do_not_come_back(self):
        self.ask(Typed(self.HALF, {"away": True}))
        self.ask(Window(said(0, self.HALF)))
        self.assertEqual(self.restored(), [])

    def test_a_note_on_a_step_that_is_gone_moves_to_the_last_step_with_its_words(self):
        self.ask(Typed(self.HALF, {"away": True}))
        os.remove(os.path.join(self.shots, "3-invite.png"))
        self.assertEqual([(n["step"], n["text"]) for n in self.restored()], [(2, NOTE["text"]), (2, "half a sen")])

    def test_two_reviews_of_the_same_thing_cannot_overwrite_each_others_notes(self):
        inner = []

        def first(moment_path, timeout):
            with self.assertRaises(fork.ForkError) as c:
                self.ask(Window(said(1)))
            inner.append(str(c.exception))
            return said(None, later=True)
        self.ask(first)
        self.assertIn("already waiting", inner[0])


class TestOldWindowProgram(ReviewCli):
    """A source clone keeps its own window/ghost. One built before the notes existed would drop them."""

    def test_a_window_program_older_than_its_source_is_refused_before_it_opens(self):
        src = os.path.join(self.tmp, "window")
        os.makedirs(os.path.join(src, "Sources"))
        for i, name in enumerate(("ghost", "build.sh", os.path.join("Sources", "Card.swift"))):
            with open(os.path.join(src, name), "w") as f:
                f.write("x")
            os.utime(os.path.join(src, name), (1000 + i, 1000 + i))
        os.chmod(os.path.join(src, "ghost"), 0o755)
        self.assertTrue(window.outdated(src))
        os.utime(os.path.join(src, "ghost"), (2000, 2000))
        self.assertFalse(window.outdated(src))
        with mock.patch.object(window, "outdated", lambda *a: True), self.assertRaises(fork.ForkError) as c:
            fork.review_run("plotline", self.state, self.shots)
        self.assertIn("bash window/build.sh", str(c.exception))


class TestLoopBack(ReviewCli):
    def test_a_run_that_comes_back_asks_how_it_looks_now_with_the_earlier_notes(self):
        self.cli("--run-id", "onb", answer=said(1, [NOTE]))
        _, out, win = self.cli("--came-from", "onb", answer=said(1, [dict(NOTE, text="Still too low")]))
        c = card_of(win.moments[0])
        self.assertEqual(c["title"], "How does it look now?")
        run = c["details"]["run"]
        self.assertEqual((run["round"], [(n["round"], n["step"], n["text"]) for n in run["earlier"]]), (2, [(1, 2, "Let me skip the colour")]))
        self.assertEqual(out["run_id"], "onb-r2")
        self.assertEqual(review.load_run(self.state, "onb-r2", "plotline")["came_from"], "onb")

    def test_approving_the_fixed_run_ends_the_loop(self):
        self.cli("--run-id", "onb", answer=said(1, [NOTE]))
        calls = len(self.fake.calls)
        code, out, win = self.cli("--came-from", "onb", answer=said(1))
        self.assertEqual((code, self.line), (0, review.answer_line(review.approve("onb-r2"))))
        self.assertEqual(card_of(win.moments[0])["title"], "How does it look now?")
        kept = self.state.read_json("review/plotline/approved/onb-r2.json", None)
        self.assertEqual(kept["came_from"], "onb")
        self.assertEqual(len(self.fake.calls), calls)                  # an approval teaches nothing
        for rid in ("onb-r2", "onb"):                                   # nothing comes back from it, and it is not asked again
            code, out, win = self.cli("--came-from", rid)
            self.assertEqual((code, out["action"], win.moments), (1, "error", []), rid)

    def test_nothing_comes_back_from_an_approved_or_unknown_run(self):
        self.cli("--run-id", "ok")
        for rid in ("ok", "never"):
            code, out, win = self.cli("--came-from", rid)
            self.assertEqual((code, out["action"], win.moments), (1, "error", []))


# ---------------------------------------------------------------- the page

POSTS = """window.__posts = []; window.webkit = {messageHandlers: {ghost: {postMessage: m => window.__posts.push(m)}}};
const q = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];
const tap = (s) => q(s).dispatchEvent(new MouseEvent('click', {bubbles: true}));
const pin = (x, y) => { const r = q('[data-shot]').getBoundingClientRect();
  q('[data-shot]').dispatchEvent(new MouseEvent('click', {bubbles: true, clientX: r.left + r.width * x, clientY: r.top + r.height * y})); };
const type = (i, t) => { const f = q('input[data-note="' + i + '"]'); f.focus(); f.value = t; f.dispatchEvent(new Event('input', {bubbles: true})); };
const key = (k, on) => (on || document.body).dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true, cancelable: true}));
const answers = () => window.__posts.filter(m => m.type === 'answer');
const label = i => q('.btn[data-choice="' + i + '"] .lbl').textContent;
window.__out = {};
window.GHOST.mouse(20, 20, true); window.GHOST.focus();     // lane 19b: as the window does once the mouse is on the card; keys count only then
"""


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc to build the window")
class TestRunPage(ReviewCli):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.bin = os.path.join(cls.dir, "ghost")
        subprocess.run(["bash", os.path.join(REPO, "window", "build.sh"), cls.bin], check=True, capture_output=True, timeout=patient(600))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def drive(self, script, *argv, posts=POSTS):
        """Show the run card offscreen, run `script` in it, -> window.__out."""
        _, _, win = self.cli(*argv, answer=said(None, later=True))
        paths = []
        self.draft_file = win.moments[0]["card"]["draft_file"]
        for name, text in (("m.json", json.dumps(win.moments[0])), ("first.js", posts + script + "\n0"),
                           ("then.js", "JSON.stringify(window.__out)")):
            paths.append(os.path.join(self.tmp, name))
            with open(paths[-1], "w") as f:
                f.write(text)
        r = subprocess.run([self.bin, "card-eval", "--moment", paths[0], "--first", paths[1], "--then", paths[2]],
                           capture_output=True, text=True, timeout=patient(90))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_clicking_a_step_shows_its_screenshot(self):
        for i, shade in enumerate((0, 90, 200)):                      # three different pictures
            with open(os.path.join(self.shots, ("1-sign-up.png", "2-name-the-workspace.png", "3-invite.png")[i]), "wb") as f:
                f.write(PNG + bytes([shade]))
        out = self.drive("""const src = () => q('[data-shot] img').src; __out.first = src(); tap('[data-step="2"]');
            __out.third = src(); __out.cur = q('.step.cur').dataset.step;""")
        self.assertNotEqual(out["first"], out["third"])
        self.assertEqual(out["cur"], "2")

    def test_pins_get_numbers_and_note_lines_and_the_button_counts_them(self):
        out = self.drive("""__out.l0 = label(1); pin(.25, .75); type(0, 'skip the colour'); __out.l1 = label(1);
            tap('[data-step="2"]'); pin(.5, .5); type(1, 'too low'); __out.l2 = label(1);
            __out.numbers = all('.pin').map(p => p.textContent); __out.lines = all('input[data-note]').length;
            key('Enter', q('input[data-note="1"]')); __out.after_field_enter = answers().length;
            key('Enter'); __out.right_after = answers().length; noteClosedAt -= 1000;
            key('Enter'); __out.sent = answers();""")
        self.assertEqual((out["l0"], out["l1"], out["l2"]), ("Approve", "Send 1 note", "Send 2 notes"))
        # lane 19d round 2: the Enter that closed the line, or another within 300 ms, never sends; one after that does
        self.assertEqual((out["numbers"], out["lines"], out["after_field_enter"], out["right_after"]), (["2"], 2, 0, 0))
        (a,) = out["sent"]
        self.assertEqual(a["chosen"], 0)       # with notes it is "needs work": a window that loses the notes can never read as approve
        self.assertEqual([(n["step"], round(n["x"], 2), round(n["y"], 2), n["text"]) for n in a["notes"]],
                         [(1, .25, .75, "skip the colour"), (3, .5, .5, "too low")])

    def test_typing_in_a_note_never_answers_the_card(self):
        out = self.drive("""pin(.5, .5); const f = q('input[data-note="0"]');
            for (const k of [' ', '1', '2', 'Escape', 'n']) key(k, f); __out.n = answers().length;""")
        self.assertEqual(out["n"], 0)

    def test_needs_work_with_no_pin_asks_for_one_and_an_empty_pin_is_not_sent(self):
        out = self.drive("""key('1'); tap('.btn[data-choice="0"]'); __out.none = answers().length; __out.hint = q('[data-hint]').textContent;
            pin(.5, .5); key('Enter'); __out.empty = answers().length;
            tap('[data-unpin="0"]'); __out.label = label(1); key('2'); __out.two = answers().length; key('Enter'); __out.sent = answers();""")
        self.assertEqual(out["two"], 0)       # lane 19d: a number never answers; Enter is the main yes
        self.assertEqual((out["none"], out["empty"], out["label"]), (0, 0, "Approve"))
        self.assertIn("Click the picture", out["hint"])
        (a,) = out["sent"]
        self.assertEqual((a["chosen"], a.get("notes")), (1, None))

    def test_later_keeps_the_notes_and_sends_none(self):
        out = self.drive("""pin(.5, .5); type(0, 'x'); document.activeElement.blur(); key(' '); __out.sent = answers();""")
        self.assertEqual([(a["later"], a.get("notes")) for a in out["sent"]], [(True, None)])

    def test_every_keystroke_is_on_disk_before_the_card_is_answered(self):
        """No stand-in for the window's message channel here: the window program itself writes the file, and the card is then
        simply closed, mid-sentence, as a timeout or a crash would."""
        real = POSTS.split("\n", 1)[1]
        out = self.drive("""pin(.25, .75); type(0, 'skip the col'); __out.ok = 1;""", posts=real)
        with open(self.draft_file) as f:
            notes = json.load(f)["notes"]
        self.assertEqual([(n["step"], round(n["x"], 2), round(n["y"], 2), n["text"]) for n in notes], [(1, .25, .75, "skip the col")])

    def test_kept_notes_are_back_on_the_card(self):
        self.drive("""pin(.5, .5); type(0, 'too low'); __out.ok = 1;""", posts=POSTS.split("\n", 1)[1])
        out = self.drive("""__out.label = label(1); __out.words = q('input[data-note="0"]').value; __out.pins = all('.pin').length;""")
        self.assertEqual((out["label"], out["words"], out["pins"]), ("Send 1 note", "too low", 1))

    def test_the_card_with_notes_keeps_saying_the_person_is_here(self):
        with mock.patch.dict(os.environ, {"GHOST_AWAY": "1"}):
            out = self.drive("""pin(.5, .5); window.__posts.length = 0;
                setTimeout(() => { __out.touches = window.__posts.filter(m => m.type === 'touch').length; }, 800);""")
        self.assertGreaterEqual(out["touches"], 1)

    def test_after_ten_minutes_of_no_input_the_card_stops_holding_the_queue(self):
        with mock.patch.dict(os.environ, {"GHOST_AWAY": "1"}):
            out = self.drive("""pin(.5, .5); const real = performance.now.bind(performance); performance.now = () => real() + 11 * 60000;
                window.__posts.length = 0;
                setTimeout(() => { __out.touches = window.__posts.filter(m => m.type === 'touch').length; }, 800);""")
        self.assertEqual(out["touches"], 0)

    def test_the_loop_back_card_lists_the_earlier_notes_as_words_only(self):
        evil = "<img src=x onerror=\"window.__pwned=1\">"
        self.cli("--run-id", "onb", answer=said(1, [dict(NOTE, text=evil)]))
        out = self.drive("""__out.text = document.body.textContent; __out.pwned = window.__pwned || null;
            __out.injected = all('[onerror]').length;""", "--came-from", "onb")
        self.assertEqual((out["pwned"], out["injected"]), (None, 0))
        self.assertIn(evil, out["text"])
        self.assertIn("How does it look now?", out["text"])


if __name__ == "__main__":
    unittest.main()
