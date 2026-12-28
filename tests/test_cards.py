"""Lane 14: the new card types on the picker (ship it, rename, approve, before and after, assign, review, and a taste fork in the large
window). Each card is a fork with two to four choices on the brain that already exists. A fake model and a fake (or robot) window:
never a real window on screen.

  1. `ghost-fork ask --card KIND` opens the right window at the right size, and the answer is one JSON line naming the card and its pick
  2. keys follow screen order (1 = left), Enter is the action on the right; the mouse and timing signals are kept like a taste pick's
  3. every card answer goes through the same learn step; after enough answers that always ship, the gate acts on that kind alone
  4. assign: the names come from --to; "model" answers with a hand-off, not a person
  5. a card and a taste fork from two terminals are answered in arrival order, and "N more waiting" stays right
  6. old forks: plain `ask` without --card shows no card block and answers exactly as before
"""
import contextlib, io, json, os, subprocess, sys, time, unittest
from unittest import mock

from tests.support import REPO, Base, HeldPicker, HermeticCase, click_at, page, patient, patient_list
from ghost import cards, fork, gate

ROBOT = os.path.join(REPO, "scripts", "robot-picker.py")
STUB = ("from ghost import llm, see\nfrom tests import support\n"
        "llm.call = support.FakeModel()\nsee.render_png = support.fake_render\nllm.call_cap = None\n")
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx"
       b"\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x35\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82")


class Capture:
    """A fake window: keeps every moment it was handed, answers with a dict or answer(moment) -> dict."""

    def __init__(self, answer):
        self.answer, self.moments = answer, []

    def __call__(self, moment_path, timeout):
        with open(moment_path) as f:
            m = json.load(f)
        self.moments.append(m)
        return self.answer(m) if callable(self.answer) else self.answer


def action_click(m):
    """Press Enter: the card's action (on the right)."""
    c = m["card"]
    return click_at(c["action"], cards=len(m["options"]), key="return")


class CardBase(Base):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"TMPDIR": self.tmp, "GHOST_AWAY": "90"})
        env.start()
        self.addCleanup(env.stop)
        self.png = os.path.join(self.tmp, "shot.png")
        with open(self.png, "wb") as f:
            f.write(PNG)
        self.pages = []
        for i in range(3):
            p = os.path.join(self.tmp, "build%d.html" % i)
            with open(p, "w") as f:
                f.write(page(i + 1))
            self.pages.append(p)

    def run_cli(self, *argv, answer=action_click):
        win = Capture(answer)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["ask", "--state", self.state.root] + list(argv), runner=win)
        lines = [l for l in buf.getvalue().splitlines() if l.strip()]
        self.assertEqual(len(lines), 1, "one JSON line, got %r" % buf.getvalue())
        return code, json.loads(lines[0]), win


EXTRA = {
    "ship": [],
    "rename": ["--old", "Guides", "--new", "Learn"],
    "approve": [],
    "compare": ["--before", "{png}", "--after", "{png}", "--steps", "Headline cut to 6 words|Black button"],
    "review": ["--shot", "{png}", "--steps", "Sign up|Name the workspace"],
    "assign": ["--to", "Abdul,Fabian,team lead,model"],
}


class TestSizes(CardBase):
    """1. the right window at the right size, and one JSON line the agent can act on."""

    def test_every_card_kind_opens_its_size_and_names_its_pick(self):
        want = {"ship": "small", "rename": "small", "approve": "small", "compare": "medium", "review": "medium", "assign": "medium"}
        for kind, size in want.items():
            argv = ["--card", kind, "--project", "shop", "--question", "Fix the signup button on mobile"]
            argv += [a.replace("{png}", self.png) for a in EXTRA[kind]]
            code, out, win = self.run_cli(*argv)
            self.assertEqual(code, 0, out)
            m = win.moments[-1]
            self.assertEqual((m["card"]["kind"], m["card"]["size"]), (kind, size))
            self.assertEqual(m["card"]["width"], cards.SIZES[size])
            self.assertIn("<html", m["card"]["html"])               # the window draws this page; the robot ignores it
            labels = [c["label"] for c in m["card"]["choices"]]
            self.assertEqual(out["card"], kind)
            self.assertEqual(out["pick"], labels[m["card"]["action"]])
            self.assertEqual(out["action"], "asked")
            self.assertIsNone(out["chosen_path"])                   # a word card has no file to hand back

    def test_a_taste_fork_on_a_card_is_large_and_hands_back_the_page(self):
        code, out, win = self.run_cli("--card", "taste", "--project", "shop", "--question", "Which pricing page should shop use?",
                                      "--options", *self.pages, answer=lambda m: click_at(1, cards=len(m["options"])))
        self.assertEqual(code, 0, out)
        m = win.moments[-1]
        self.assertEqual((m["card"]["kind"], m["card"]["size"], m["card"]["width"]), ("taste", "large", cards.SIZES["large"]))
        self.assertEqual(len(m["card"]["pages"]), 3)               # the real builds, side by side
        self.assertEqual(out["card"], "taste")
        self.assertIn(out["chosen_path"], self.pages)
        self.assertEqual(out["pick"], out["chosen_path"])

    def test_two_choice_cards_put_the_hold_left_and_the_action_right(self):
        for kind, hold, act in (("ship", "Not yet", "Ship it"), ("approve", "Hold off", "Approve"), ("compare", "Undo it", "Looks good"),
                                ("review", "Needs work", "Approve"), ("rename", "Keep Guides", "Rename it")):
            argv = ["--card", kind, "--project", "shop", "--question", "q"] + [a.replace("{png}", self.png) for a in EXTRA[kind]]
            _, out, win = self.run_cli(*argv)
            c = win.moments[-1]["card"]
            self.assertEqual([x["label"] for x in c["choices"]], [hold, act], kind)
            self.assertEqual(c["action"], 1, kind)

    def test_bad_card_lines_are_refused_with_one_error_line(self):
        for argv in (["--card", "nope", "--project", "p", "--question", "q"],
                     ["--card", "assign", "--project", "p", "--question", "q"],                       # no --to
                     ["--card", "assign", "--project", "p", "--question", "q", "--to", "only one"],
                     ["--card", "taste", "--project", "p", "--question", "q"],                        # no pages
                     ["--card", "ship", "--project", "p", "--question", "q", "--choices", "a,b,c,d,e"],
                     ["--card", "ship", "--project", "p", "--question", "q", "--options", "{page}"],            # a word card has no pages
                     ["--card", "assign", "--project", "p", "--question", "q", "--to", "a,b", "--options", "{page}"]):
            argv = [a.replace("{page}", self.pages[0]) for a in argv]
            win = Capture(action_click)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = fork.main(["ask", "--state", self.state.root] + argv, runner=win)
            self.assertEqual(code, 1, argv)
            self.assertEqual(json.loads(buf.getvalue())["action"], "error")
            self.assertEqual(win.moments, [], "nothing shown for a bad card")


class TestKeys(CardBase):
    """2. keys 1 and 2 by screen order, Enter on the action; the signals are kept the way a taste pick keeps them."""

    def test_the_card_tells_the_window_which_key_answers_what(self):
        _, _, win = self.run_cli("--card", "ship", "--project", "shop", "--question", "q")
        self.assertEqual(win.moments[-1]["card"]["keys"], {"1": 0, "2": 1, "return": 1})
        _, _, win = self.run_cli("--card", "assign", "--project", "shop", "--question", "q", "--to", "Abdul,Fabian,team lead,model")
        keys = win.moments[-1]["card"]["keys"]
        self.assertEqual({k: keys[k] for k in "1234"}, {"1": 0, "2": 1, "3": 2, "4": 3})
        self.assertIn(keys["return"], range(4))

    def test_key_one_answers_the_left_choice(self):
        _, out, _ = self.run_cli("--card", "ship", "--project", "shop", "--question", "q",
                                 answer=lambda m: click_at(0, cards=2, key="1"))
        self.assertEqual((out["pick"], out["chosen"]), ("Not yet", 0))

    def test_signals_and_the_key_are_learned_like_a_taste_pick(self):
        seen = []
        real = fork.learn_mod.learn

        def spy(moment, prediction, click, project, state, descs=None, shown=None, **kw):
            seen.append(click)
            return real(moment, prediction, click, project, state, descs, shown, **kw)
        with mock.patch.object(fork.learn_mod, "learn", spy):
            self.run_cli("--card", "approve", "--project", "shop", "--question", "q")
        click = seen[-1]
        self.assertEqual(click["chosen"], 1)
        self.assertEqual(click["signals"]["dwell_ms"], [100, 200])       # per choice, in the choices' order
        self.assertEqual(click["signals"]["mouse_px"], 500.0)           # worked out from the path, like a taste pick
        self.assertEqual(click["ms_to_pick"], 4321)
        self.assertEqual(click["key"], "return")
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertEqual((row["card"], row["key"], row["chosen"]), ("approve", "return", 1))


class TestPickCardGuessPreselected(CardBase):
    """The owner's yes 2026-12-14: a pick card (taste, refine, show, satisfied) still always asks, but a guess known before the window
    opens is drawn selected and Enter confirms it. A number or a click picks any other option. The pick record says which happened."""

    def spec(self, kind, order, guess, **extra):
        names = ["Calm", "Bold", "Cobalt print"]
        card = cards.build(kind, "Which hero?", "shop", choices=names)
        return cards.window_card(card, order, guess=guess, pages=["<p>%s</p>" % n for n in names], extra=extra or None)

    def test_a_pick_card_with_a_guess_gives_enter_to_the_guess(self):
        for kind in cards.PAGE_KINDS:
            with self.subTest(kind):
                c = self.spec(kind, [2, 0, 1], guess=0)                  # option 0 is drawn second
                self.assertEqual(c["keys"], {"1": 0, "2": 1, "3": 2, "return": 1})
                self.assertEqual((c["action"], c["guess"]), (1, 1))

    def test_no_guess_means_no_enter(self):
        for kind in cards.PAGE_KINDS:
            for guess, order in ((None, [0, 1, 2]), (2, [0, 1]), (True, [0, 1, 2]), ("1", [0, 1, 2])):
                with self.subTest(kind=kind, guess=guess):
                    c = self.spec(kind, order, guess=guess)
                    self.assertNotIn("return", c["keys"], "nothing selected: Enter answers nothing until he picks")
                    self.assertEqual(c["keys"], {str(i + 1): i for i in range(len(order))})
                    self.assertIsNone(c["action"])

    def test_a_done_button_keeps_enter(self):
        for kind, done in (("refine", "This is it"), ("satisfied", fork.DONE_SHIP)):
            with self.subTest(kind):
                c = self.spec(kind, [0, 1, 2], guess=1, done_label=done)
                self.assertNotIn("return", c["keys"])
                self.assertIsNone(c["action"])
                self.assertEqual(c["done_label"], done)

    def test_word_and_assign_cards_are_unchanged(self):
        for guess in (None, 0, 1):
            ship = cards.window_card(cards.build("ship", "q", "shop"), [0, 1], guess=guess)
            self.assertEqual((ship["keys"], ship["action"]), ({"1": 0, "2": 1, "return": 1}, 1))
        assign = cards.build("assign", "q", "shop", to="Abdul,Fabian,model")
        self.assertEqual(cards.window_card(assign, [0, 1, 2], guess=2)["keys"]["return"], 2)
        self.assertEqual(cards.window_card(assign, [0, 1, 2])["keys"]["return"], 0)

    def ask_taste(self, answer):
        """A taste card on the full path (the guess is known before the window opens) -> (answer, the window's card, row, click)."""
        seen = []
        real = fork.learn_mod.learn

        def spy(moment, prediction, click, project, state, descs=None, shown=None, **kw):
            seen.append(click)
            return real(moment, prediction, click, project, state, descs, shown, **kw)
        with mock.patch.object(fork, "EARLY_WINDOW", False), mock.patch.object(fork.learn_mod, "learn", spy):
            _, out, win = self.run_cli("--card", "taste", "--project", "shop", "--question", "Which hero?", "--options", *self.pages,
                                       answer=answer)
        rows = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"]
        return out, win.moments[-1]["card"], (rows[-1] if rows else None), (seen[-1] if seen else None)

    def test_enter_confirms_the_preselected_guess_and_the_record_says_so(self):
        out, c, row, click = self.ask_taste(lambda m: click_at(m["card"]["keys"]["return"], cards=len(m["options"]), key="return"))
        self.assertEqual(out["action"], "asked", out)
        self.assertEqual(c["keys"]["return"], c["guess"], "the guess is what Enter sends")
        guess = row["prediction"]["pick"]
        self.assertEqual((row["preselected"], row["chosen"], row["key"]), (guess, guess, "return"))
        self.assertEqual((click["preselected"], click["chosen"], click["key"]), (guess, guess, "return"))
        self.assertEqual(out["chosen_path"], self.pages[guess])

    def test_a_different_number_is_recorded_as_choosing_differently(self):
        def other(m):
            pos = (m["card"]["keys"]["return"] + 1) % len(m["options"])
            return click_at(pos, cards=len(m["options"]), key=str(pos + 1))
        out, c, row, click = self.ask_taste(other)
        self.assertEqual(out["action"], "asked", out)
        self.assertNotEqual(row["chosen"], row["preselected"])
        self.assertEqual(row["preselected"], row["prediction"]["pick"])
        self.assertEqual(row["key"], str(row["shown_order"].index(row["chosen"]) + 1))
        self.assertEqual((click["preselected"], click["chosen"]), (row["preselected"], row["chosen"]))

    def test_a_click_is_recorded_with_no_key(self):
        out, c, row, _ = self.ask_taste(lambda m: click_at(m["card"]["keys"]["return"], cards=len(m["options"])))
        self.assertEqual(row["chosen"], row["preselected"])
        self.assertNotIn("key", row, "a click on the guess: agreed, but not by Enter")

    def test_no_timer_ever_answers_with_the_guess(self):
        """The window timing out (or him being away) is never his pick: nothing is recorded as chosen, the card is held for him, and
        his later Enter is recorded as the confirm it is."""
        out, c, row, click = self.ask_taste({"chosen": None, "none": True, "timed_out": True})
        self.assertIn("return", c["keys"])
        self.assertEqual((out["action"], out["unsure"]), ("away", True))
        self.assertIsNone(row, "no pick row until he answers")
        self.assertIsNone(click, "nothing learned from a timeout")
        job = self.state.read_json(fork._later_rel(out["fork_id"]), None)
        self.assertTrue(job["held"])
        pre = job["show"]["preselected"]
        enter = lambda p, t: click_at(job["window_moment"]["card"]["keys"]["return"], cards=3, key="return")
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=enter), "picked")
        late = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertEqual((late["late"], late["preselected"], late["chosen"], late["key"]), (True, pre, pre, "return"))

    def test_the_early_path_preselects_nothing(self):
        with mock.patch.object(fork, "EARLY_WINDOW", True):
            _, out, win = self.run_cli("--card", "taste", "--project", "shop", "--question", "Which hero?", "--options", *self.pages,
                                       answer=lambda m: click_at(0, cards=len(m["options"]), key="1"))
        self.assertNotIn("return", win.moments[-1]["card"]["keys"])
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertNotIn("preselected", row)


class TestLearnsToAct(CardBase):
    """3. the same learn step, under its own kind: after enough answers that always ship, the gate acts and shows nothing."""

    def test_a_person_who_always_ships_stops_being_asked_on_ship_cards_only(self):
        win = Capture(action_click)
        acted_at = None
        for i in range(60):
            before = len(win.moments)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                fork.main(["ask", "--state", self.state.root, "--card", "ship", "--project", "shop",
                           "--question", "Ship change %d" % i], runner=win)
            out = json.loads(buf.getvalue())
            self.assertIn(out["action"], ("asked", "act"), out)
            if out["action"] == "act":
                self.assertEqual(len(win.moments), before, "an act shows nothing")
                self.assertEqual((out["card"], out["pick"]), ("ship", "Ship it"))
                acted_at = i
                break
        self.assertIsNotNone(acted_at, "the gate never acted on a person who always ships")
        # the gate it used is the existing one, with its bar unchanged
        self.assertEqual(gate.NEED, 0.70)
        # another kind of card has no picks of its own: it still asks
        buf = io.StringIO()
        before = len(win.moments)
        with contextlib.redirect_stdout(buf):
            fork.main(["ask", "--state", self.state.root, "--card", "approve", "--project", "shop", "--question", "Run the backup"],
                      runner=win)
        self.assertEqual(json.loads(buf.getvalue())["action"], "asked")
        self.assertEqual(len(win.moments), before + 1)

    def test_card_choices_sit_on_their_own_dial(self):
        from ghost import dials
        h = cards.choice_html("ship", "Ship it")
        self.assertEqual(dials.kind_of(h), "card")
        self.assertIn("verdict_ship", dials.NAMES)
        self.assertNotIn("verdict_ship", dials.rubric())               # never asked of the picture model
        self.assertLessEqual(len(dials.DIALS), dials.MAX_DIALS)


class TestAssign(CardBase):
    """4. names from a per-project list; "model" hands off."""

    def test_names_come_from_the_list_and_model_hands_off(self):
        to = ["--to", "Abdul,Fabian,team lead,model"]
        _, out, win = self.run_cli("--card", "assign", "--project", "plotline", "--question", "CI failed", *to,
                                   answer=lambda m: click_at(1, cards=4, key="2"))
        self.assertEqual([c["label"] for c in win.moments[-1]["card"]["choices"]], ["Abdul", "Fabian", "team lead", "model"])
        self.assertEqual((out["pick"], out["person"], out.get("handoff")), ("Fabian", "Fabian", None))
        _, out, _ = self.run_cli("--card", "assign", "--project", "plotline", "--question", "CI failed", *to,
                                 answer=lambda m: click_at(3, cards=4, key="4"))
        self.assertEqual((out["pick"], out["person"], out["handoff"]), ("model", None, "model"))


class TestAssignByName(CardBase):
    """A person is a name, not a place in --to: a changed or reordered list never hands the job to whoever now sits there."""

    def ask(self, to, answer):
        return self.run_cli("--card", "assign", "--project", "plotline", "--question", "CI failed", "--to", to, answer=answer)

    def teach(self, times=80):
        """Always pick Fabian, first in the list. -> how often the brain acted alone."""
        acted = 0
        for _ in range(times):
            win = Capture(lambda m: click_at(0, cards=2, key="1"))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                fork.main(["ask", "--state", self.state.root, "--card", "assign", "--project", "plotline", "--question", "CI failed",
                           "--to", "Fabian,Abdul"], runner=win)
            acted += json.loads(buf.getvalue())["action"] == "act"
        return acted

    def test_an_assign_card_never_acts_alone(self):
        self.assertEqual(self.teach(), 0)

    def test_a_reordered_list_is_never_answered_alone(self):
        self.teach()
        _, out, win = self.ask("Abdul,Fabian", lambda m: click_at(1, cards=2, key="2"))
        self.assertEqual((out["action"], len(win.moments)), ("asked", 1), out)

    def test_a_changed_list_guesses_by_name(self):
        self.teach()
        for to, want in (("Abdul,Fabian,team lead,model", 1), ("model,team lead,Dana,fabian", 3), ("Abdul,Dana,team lead,model", None)):
            with self.subTest(to):
                _, out, win = self.ask(to, lambda m: {"chosen": None, "none": False, "later": True})
                c = win.moments[-1]["card"]
                self.assertEqual(c["guess"], want)
                self.assertEqual(c["keys"]["return"], want or 0)           # Enter = the guess, else the first name
                self.assertEqual(out["action"], "away")
                if want is not None:
                    self.assertEqual(out["pick"].lower(), "fabian")


class TestCardPictures(CardBase):
    def refused(self, path):
        for flag, kind in (("--before", "compare"), ("--after", "compare"), ("--shot", "review")):
            win = Capture(action_click)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = fork.main(["ask", "--state", self.state.root, "--card", kind, "--project", "p", "--question", "q", flag, path],
                                 runner=win)
            self.assertEqual((code, win.moments), (1, []), flag)
            self.assertIn("picture", json.loads(buf.getvalue())["error"], flag)

    def test_a_file_with_no_extension_is_not_taken_for_a_picture(self):
        p = os.path.join(self.tmp, "id_rsa")
        with open(p, "w") as f:
            f.write("not a picture")
        self.refused(p)

    def test_a_folder_is_a_plain_error(self):
        os.mkdir(os.path.join(self.tmp, "shots.png"))
        for name in ("", "shots.png"):
            with self.subTest(name):
                self.refused(os.path.join(self.tmp, name))


class TestOldForks(CardBase):
    """6. plain ask: the taste card window (lane 18), the same answer keys as before."""

    def test_plain_ask_has_no_card(self):
        win = Capture(lambda m: click_at(0, cards=len(m["options"])))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fork.main(["ask", "--state", self.state.root, "--project", "shop", "--question", "what the empty list looks like",
                       "--options", *self.pages], runner=win)
        out = json.loads(buf.getvalue())
        self.assertEqual(win.moments[-1]["card"]["kind"], "taste")      # lane 18: a look choice opens the card window, not the old picker
        self.assertNotIn("card", out)
        self.assertNotIn("pick", out)

    def test_plain_ask_without_options_is_the_same_error_as_before(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(["ask", "--state", self.state.root, "--project", "shop", "--question", "q"])
        self.assertEqual((code, json.loads(buf.getvalue())), (1, {"action": "error", "error": "bad command line (see docs/agent-protocol.md)"}))


class LiveQueue(HeldPicker):
    """Shared setup for the tests that run real ghost-fork processes with the robot picker as the window (mixed into a HermeticCase)."""

    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        stub = os.path.join(self.tmp, "stub")
        os.makedirs(stub)
        with open(os.path.join(stub, "sitecustomize.py"), "w") as f:
            f.write(STUB)
        self.log = os.path.join(self.tmp, "robot.jsonl")
        self.opens = os.path.join(self.tmp, "opens.txt")
        self.env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        self.env.update(HOME=os.path.join(self.tmp, "home"), TMPDIR=self.tmp, PYTHONPATH=stub, WARMER_CHROME="/usr/bin/false",
                        PYTHONDONTWRITEBYTECODE="1", GHOST_SHOW_CMD="%s %s show" % (sys.executable, ROBOT),
                        GHOST_STATE=os.path.join(self.tmp, "ghost_state"), GHOST_ROBOT_LOG=self.log, GHOST_ROBOT_OPENS=self.opens,
                        GHOST_AWAY="60", GHOST_ROBOT_DELAY=patient_list("0,0.3,0"), GHOST_ROBOT_PICK="1,0,1")
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)
        for i, name in enumerate(("a.html", "b.html")):
            with open(os.path.join(self.work, name), "w") as f:
                f.write(page(i + 1))
        self.procs = []
        self.addCleanup(self._reap)

    def _reap(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.communicate()

    def start(self, *argv):
        p = subprocess.Popen([os.path.join(REPO, "bin", "ghost-fork"), "ask"] + list(argv), cwd=self.work, env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(p)
        return p

    def first(self, *argv):
        """Start the card the others will wait behind. Its picker stays open, the robot person at it, until let_go()."""
        self.hold_picker()
        p = self.start(*argv)
        self.assertTrue(self.wait_for(lambda: self.opened() == 1), "the first card never opened")
        return p

    def arrive(self, *argv):
        """Start an ask and wait until its own ticket is in the queue, so arrival order is the order of these calls."""
        p = self.start(*argv)
        self.assertTrue(self.wait_for(lambda: self.in_queue(p) or p.poll() is not None) and self.in_queue(p),
                        "this ask never waited in the queue: the card ahead of it has to be open when it arrives. Start that one "
                        "with self.first() and call self.let_go() only after this ask has arrived, never a think time: %s" % (argv,))
        return p

    def opened(self):
        try:
            with open(self.opens) as f:
                return len([l for l in f if l.strip()])
        except OSError:
            return 0

    def wait_for(self, cond, timeout=60):
        end = time.monotonic() + patient(timeout)
        while time.monotonic() < end:
            if cond():
                return True
            time.sleep(0.05)
        return False



class TestQueue(LiveQueue, HermeticCase):
    """5. one queue: a card and a taste fork from two terminals, real ghost-fork processes, the robot picker as the window."""

    def test_a_card_and_a_taste_fork_are_answered_in_arrival_order(self):
        a = self.first("--card", "ship", "--project", "shop", "--question", "Fix the signup button")
        b = self.arrive("--project", "docs", "--question", "what the empty list looks like", "--options", "a.html", "b.html")
        c = self.arrive("--card", "approve", "--project", "docs", "--question", "Run the backup")
        self.let_go()
        outs = []
        for p in (a, b, c):
            out, err = p.communicate(timeout=patient(90))
            self.assertEqual(p.returncode, 0, err)
            outs.append(json.loads(out))
        with open(self.log) as f:
            rows = [json.loads(l) for l in f if l.strip()]
        self.assertEqual([r["project"] for r in rows], ["shop", "docs", "docs"])
        self.assertEqual([r["fork_id"] for r in rows], [o["fork_id"] for o in outs])
        self.assertEqual([(r["queue"] or {}).get("waiting") for r in rows], [0, 1, 0])
        self.assertEqual((outs[0]["card"], outs[0]["pick"]), ("ship", "Ship it"))
        self.assertNotIn("card", outs[1])
        self.assertEqual((outs[2]["card"], outs[2]["pick"]), ("approve", "Approve"))



class TestReviewFindings(CardBase):
    """Outside review of lane 14c, findings 1 and 2."""

    def test_a_live_card_shows_its_sure_line_as_a_whole_percent(self):
        # the full path (the gate ran before the window opened, and asked): the card knows the guess and how sure. The early path opens
        # the window before any guess exists, on purpose (no wait on the model), and says "my best guess" with no percent.
        with mock.patch.object(fork, "EARLY_WINDOW", False):
            _, out, win = self.run_cli("--card", "ship", "--project", "shop", "--question", "Fix it")
        self.assertEqual(out["action"], "asked")
        c = win.moments[-1]["card"]
        self.assertIsNotNone(c["guess"], "the brain's guess is known before the window opens")
        self.assertIsInstance(c["sure"], int)                     # the gate's chance is a whole percent (gate.py), so "N% sure" is drawn
        self.assertTrue(0 <= c["sure"] <= 100, c["sure"])
        self.assertIn('"sure": %d' % c["sure"], c["html"])

    def test_a_card_answered_later_names_the_guess_even_with_no_prediction(self):
        self.assertEqual(fork._guess(None, None, 2)[0], 0)        # no prediction: the guess is the first choice, never None
        _, out, win = self.run_cli("--card", "rename", "--project", "shop", "--question", "Rename the page",
                                   answer={"chosen": None, "none": False, "later": True})     # not approve: that card has no guess
        self.assertEqual(out["action"], "away")
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=lambda p, t: click_at(0, cards=2)), "picked")
        res = fork.later_status(self.state, [out["fork_id"]])["picks"][0]
        self.assertEqual((res["card"], res["pick"]), ("rename", "Keep it"))
        self.assertIn(res["guess_pick"], ("Keep it", "Rename it"))
        job_rel = fork._later_rel(out["fork_id"])
        self.assertIsNone(self.state.read_json(job_rel, None))    # the job is done and gone

    def test_an_approve_card_answered_later_was_never_guessed(self):
        _, out, win = self.run_cli("--card", "approve", "--project", "shop", "--question", "Run the backup",
                                   answer={"chosen": None, "none": False, "later": True})
        self.assertEqual((out["action"], out["pick"], out["chosen"], out["guess_from"]), ("away", None, None, None))
        self.assertIn("do not do this step until the person answers", out["why"])
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=lambda p, t: click_at(1, cards=2)), "picked")
        res = fork.later_status(self.state, [out["fork_id"]])["picks"][0]
        self.assertEqual((res["card"], res["pick"], res["guess_pick"], res["change"]), ("approve", "Approve", None, True))
        self.assertIn("nobody guessed for the person", res["why"])
        self.assertIsNone(self.state.read_json(fork._later_rel(out["fork_id"]), None))


class TestReviewCard(CardBase):
    """The review card as approved (docs/pictures/lane-14/07): a summary line, step times, numbered notes pinned to the picture and to
    a step, and "Send N notes" on the button. The choice the brain learns stays "Send notes", the same option every time."""

    NOTES = "Let me skip the colour: Most teams do not care yet. @87,48 #2|Continue sits too low: It hides under the keyboard. @87,90 #2"

    def test_notes_pins_and_step_times_are_parsed(self):
        c = cards.build("review", "Approve the new onboarding?", "plotline", shot=self.png, steps="Sign up@0:14|Name the workspace @ 0:09|Invite the team",
                        notes=self.NOTES)
        d = c["details"]
        self.assertEqual(d["steps"], ["Sign up", "Name the workspace", "Invite the team"])
        self.assertEqual(d["step_times"], ["0:14", "0:09", None])
        self.assertEqual(d["notes"][0], {"title": "Let me skip the colour", "body": "Most teams do not care yet.", "at": [87, 48], "step": 2})
        self.assertEqual(d["notes"][1]["title"], "Continue sits too low")
        self.assertEqual(d["shot_size"], [1, 1])                     # the PNG's own size, so the pins land on the picture
        self.assertEqual(c["choices"], ["Needs work", "Send notes"])  # the label the brain learns does not change with the count

    def test_a_note_with_no_pin_or_step_and_bad_numbers(self):
        d = cards.build("review", "q", "p", notes="Just a thought|Off the picture: body @150,-3 #9")["details"]
        self.assertEqual(d["notes"][0], {"title": "Just a thought", "body": "", "at": None, "step": None})
        self.assertEqual(d["notes"][1]["at"], [100, 0])              # kept on the picture
        self.assertIsNone(d["notes"][1]["step"])                     # there is no step 9
        self.assertEqual(len(cards.build("review", "q", "p", notes="|".join("n%d" % i for i in range(9)))["details"]["notes"]), cards.MAX_NOTES)

    def test_the_cli_review_card_answers_send_notes_and_draws_the_count(self):
        _, out, win = self.run_cli("--card", "review", "--project", "plotline", "--question", "Approve the new onboarding?", "--shot", self.png,
                                   "--steps", "Sign up@0:14|Name the workspace@0:09", "--notes", self.NOTES)
        self.assertEqual(out["pick"], "Approve")                     # lane 19g: the step-through run card, one step for the one shot
        c = win.moments[-1]["card"]
        self.assertEqual(len(c["details"]["run"]["draft"]), 2)       # the agent's notes are pins on that step
        self.assertIn("Send ${n} notes", c["html"])                  # the page draws the count from the notes it has


class TestUpNextAndMeter(CardBase):
    """The approved queue + ask-less meter panel (docs/pictures/lane-14/04): the asks waiting behind a card (agent, project, size, wait),
    asks per day over 14 days, and "acted alone N times this week, you undid M". Counted from forks.jsonl, nothing new is stored."""

    DAY = 86400.0

    def rows(self, now):
        r = []
        for d in range(14):                       # day d (0 = 13 days ago): 14 - d asks, so the line falls
            for k in range(14 - d):
                r.append({"event": "fork", "fork_id": "a%d_%d" % (d, k), "action": "asked", "ts": now - (13 - d) * self.DAY - k})
        for k in range(5):                        # acted alone 5 times in the last 7 days, one undone
            r.append({"event": "fork", "fork_id": "x%d" % k, "action": "act", "ts": now - k * self.DAY})
        r.append({"event": "fork", "fork_id": "old", "action": "act", "ts": now - 9 * self.DAY})      # outside the week
        r.append({"event": "fork", "fork_id": "nn", "action": "none", "ts": now - 1})                 # "none of these" was an ask too
        r.append({"event": "undo", "fork_id": "x2"})
        r.append({"event": "undo", "fork_id": "old"})                                                 # an undo of an older act: not this week
        return r

    def test_the_meter_counts_asks_per_day_and_acts_this_week(self):
        now = 1_800_000_000.0
        m = cards.meter(self.rows(now), now=now)
        self.assertEqual(len(m["days"]), 14)
        self.assertEqual(m["days"][0], 14)
        self.assertEqual(m["days"][-1], 1 + 1)    # one ask and one "none of these" today
        self.assertEqual((m["acted"], m["undone"]), (5, 1))

    def test_no_history_is_an_empty_meter_not_an_error(self):
        m = cards.meter([], now=1_800_000_000.0)
        self.assertEqual((m["days"], m["acted"], m["undone"]), ([0] * 14, 0, 0))

    def test_every_card_moment_carries_the_meter(self):
        _, out, win = self.run_cli("--card", "ship", "--project", "shop", "--question", "Fix it")
        _, out, win = self.run_cli("--card", "ship", "--project", "shop", "--question", "Fix it again")
        m = win.moments[-1]["card"]["meter"]
        self.assertEqual(len(m["days"]), 14)
        self.assertEqual(m["days"][-1], 1)        # the first card was asked today; the one on screen is not counted yet
        self.assertIn('"meter"', win.moments[-1]["card"]["html"])                 # the page the window draws has it

    def test_the_up_next_list_names_each_waiting_ask(self):
        from ghost import window
        now = time.time()
        rest = [{"seq": 2, "project": "shop", "at": now - 12, "about": {"title": "Ship the new booking flow?", "agent": "Claude Code", "size": "small"}},
                {"seq": 3, "project": "plotline", "at": now - 125, "about": {"title": "Which hero layout?", "agent": "", "size": "large"}},
                {"seq": 4, "project": "docs", "at": now - 3}]                                      # an old ticket with no about
        items = window.queue_items(rest, now=now)
        self.assertEqual([i["title"] for i in items], ["Ship the new booking flow?", "Which hero layout?", ""])
        self.assertEqual([i["size"] for i in items], ["S", "L", ""])
        self.assertEqual([i["project"] for i in items], ["shop", "plotline", "docs"])
        self.assertEqual([i["wait_s"] for i in items], [12, 125, 3])
        self.assertEqual(len(window.queue_items(rest * 3, now=now)), window.UP_NEXT_MAX)
        self.assertEqual(window.queue_info(rest), {"waiting": 3, "next": ["shop", "plotline", "docs"]})   # unchanged shape


class TestUpNextLive(LiveQueue, HermeticCase):
    """The up-next list through real ghost-fork processes and the robot picker: the card on screen lists the card waiting behind it."""

    def test_a_card_lists_the_card_waiting_behind_it(self):
        # the queue line is taken when a window opens: b opens after a, by then c is waiting behind it
        a = self.first("--card", "ship", "--project", "shop", "--question", "Fix the signup button", "--agent", "Claude Code")
        b = self.arrive("--card", "rename", "--project", "docs", "--question", "In the nav", "--old", "Guides", "--new", "Learn")
        c = self.arrive("--card", "approve", "--project", "plotline", "--question", "Run the backup", "--agent", "Codex")
        self.let_go()
        for p in (a, b, c):
            out, err = p.communicate(timeout=patient(90))
            self.assertEqual(p.returncode, 0, err)
        with open(self.log) as f:
            rows = [json.loads(l) for l in f if l.strip()]
        self.assertEqual([r["project"] for r in rows], ["shop", "docs", "plotline"])
        q = rows[1]["queue"]
        self.assertEqual(q["waiting"], 1)
        item = q["items"][0]
        self.assertEqual((item["title"], item["agent"], item["project"], item["size"]), ("Run the backup", "Codex", "plotline", "S"))
        self.assertIsInstance(item["wait_s"], int)
        self.assertEqual(rows[2]["queue"]["items"], [])


class TestSlowStartBehindACard(LiveQueue, HermeticCase):
    """Nightly 2026-12-27: on a busy Mac the second ask can take longer to start than any think time the first card's person has.
    The two tests above still hold then, because the first card stays open until the asks behind it have arrived."""

    def start(self, *argv):
        from ghost import window
        if len(self.procs) == 1:                                     # the second ask is slow to start
            gone = self.wait_for(lambda: not window.picker_busy(), 3)
            self.assertFalse(gone, "the first card closed on a timer before the ask behind it could arrive: start it with self.first() "
                             "and let it answer with self.let_go() only after self.arrive() returned for every ask behind it")
        return super().start(*argv)

    test_arrival_order_survives_a_slow_second_start = TestQueue.test_a_card_and_a_taste_fork_are_answered_in_arrival_order
    test_up_next_survives_a_slow_second_start = TestUpNextLive.test_a_card_lists_the_card_waiting_behind_it


if __name__ == "__main__":
    unittest.main()
