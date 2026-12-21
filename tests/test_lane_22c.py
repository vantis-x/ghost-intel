"""Lane 22c (his Test D, 2026-12-14): motion shows as motion in cards. His words: "if there's an efficient way to do this that's not token
heavy or really slow, this is a must."

Evidence: Relay 18:31:10 had four "chat rain" backgrounds that differ only in how they move; every pair was called "look nearly the same"
and that card took him 66.9 s. Later he approved a still picture of a moving background and 33 s on asked where the movement went.

  a. moving options are told apart without a model: two headless frames about 1 s apart, compared pixel by pixel, cached by input
  b. moving options play live in the card, still ones stay pictures; with more than 3 moving only the one under the mouse plays, and one
     off screen never plays
  c. the "look nearly the same" check counts motion: the same still with different motion is not "the same"
  d. the describer gets a short plain motion fact computed without a model, so memory can learn motion in words
  e. a loop-back whose after page moves plays the after live (details.after_live on the card)

The fixture is two pages with the SAME first frame (two soft pills behind a headline); in one the pills rise 10 px a second, as slowly
as Relay's chat rain drifted. (Measured: a still of a fast animation already differs by chance, 116 to 284 pixels from run to run, but a
drift this slow draws the same still every time, so the old check called the pair "the same".) Drawing uses the headless shell only (no
window, nothing on screen). Every model call is counted: none is added.
"""
import json, os, re, subprocess, time, unittest
import html as html_mod
from unittest import mock

from tests import support
from tests.support import PROJECT, FakeWindow, click_at, patient
from ghost import cardcheck, cards, focus, fork, llm, see

SHELL = see.headless_shell()            # read before the hermetic HOME hides it
DRAWS = bool(SHELL and os.path.exists("/usr/bin/sips"))

HEAD = ('<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0;height:100vh;background:#0b0f14;color:#e8eef5;'
        'font:600 48px system-ui;display:grid;place-items:center;overflow:hidden}.b{position:absolute;width:90px;height:44px;'
        'border-radius:22px;background:#3783f055}h1{position:relative}</style></head><body>')
PILLS = '<div class="b" style="left:20%;top:30%"></div><div class="b" style="left:65%;top:60%"></div><h1>Hear every customer.</h1>'
STILL = HEAD + PILLS + "</body></html>"
MOVING = (HEAD + "<style>.b{animation:up 30s linear infinite}@keyframes up{from{transform:translateY(0)}to{transform:translateY(-300px)}}"
          "</style>" + PILLS + "</body></html>")
SIDEWAYS = MOVING.replace("translateY(-300px)", "translateX(300px)")


def forget():
    """As a new process would start: no motion reading in memory (the disk cache stays). (getattr: on the code before lane 22c there is
    no cache, and the tests must fail on what they check, not here.)"""
    if hasattr(see, "_motion_mem"):
        see._motion_mem.clear()
        see._motion_disk = None


class MotionCase(support.HermeticCase):
    """The real headless shell, a temp HOME (so the motion cache starts empty), and every model call counted (none allowed)."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL
        self.model_calls = 0

        def count(*a, **k):
            self.model_calls += 1
            raise AssertionError("a model was called")
        saved = llm.call
        llm.call = count
        self.addCleanup(setattr, llm, "call", saved)
        self.forget()

    def forget(self):
        forget()


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestA_MotionIsSeen(MotionCase):
    """Part a."""

    def test_the_two_fixture_pages_draw_the_same_still(self):
        work = os.path.join(self.tmp, "w")
        os.makedirs(work)
        origin = cardcheck._Origin(work)
        try:
            a, b = (cardcheck._draw(h, work, i, SHELL, cardcheck.SCALE, origin=origin) for i, h in enumerate((STILL, MOVING)))
        finally:
            origin.close()
        self.assertLess(cardcheck.changed_pixels(a, b), cardcheck.NEAR_PIXELS, "the premise: a still of each looks the same")

    def test_a_moving_page_and_its_still_twin_are_told_apart_without_a_model(self):
        still, moving = see.motion(STILL), see.motion(MOVING)
        self.assertFalse(still["moves"])
        self.assertEqual(still["fact"], "")
        self.assertTrue(moving["moves"])
        self.assertGreater(moving["share"], 0)
        self.assertIn("moves up", moving["fact"])
        self.assertRegex(moving["fact"], r"about \d+ px a second")
        self.assertIn("looping every 30 s", moving["fact"])
        self.assertEqual(self.model_calls, 0)

    def test_the_way_it_moves_is_read_from_the_page(self):
        self.assertIn("moves right", see.motion(SIDEWAYS)["fact"])
        self.assertEqual(see.motion(MOVING)["parts"][0]["speed"], 10, "300 px in 30 s")

    def test_a_repeat_costs_nothing_in_this_process_and_the_next(self):
        see.motion(MOVING)
        with mock.patch.object(see.subprocess, "run", side_effect=AssertionError("drew again")):
            t = time.monotonic()
            self.assertTrue(see.motion(MOVING)["moves"])
            self.forget()                                    # a new process: read from the disk cache
            self.assertTrue(see.motion(MOVING)["moves"])
            self.assertLess(time.monotonic() - t, 0.5)
        self.assertTrue(os.path.isfile(see._motion_file()))
        self.assertTrue(see._motion_file().startswith(os.path.expanduser("~")), "kept in the user's cache folder, never in the repo")

    def test_the_same_page_reads_the_same_every_time(self):
        first = see.motion(MOVING)
        os.remove(see._motion_file())
        self.forget()
        again = see.motion(MOVING)
        self.assertEqual((first["mask"], first["parts"], first["fact"]), (again["mask"], again["parts"], again["fact"]))

    def test_one_option_is_two_drawings_side_by_side_on_the_virtual_clock(self):
        """What keeps it quick (the brief's target is under 1.5 s per option; measured alone: 0.3 to 0.6 s): exactly two headless
        drawings, run at the same time, each on the shell's virtual clock (it skips the waiting, so the 1.2 s gap costs no real time),
        plus two `sips` reads. Nothing else is started."""
        real, runs, lock = subprocess.run, [], __import__("threading").Lock()

        def timed(cmd, *a, **k):
            t0 = time.monotonic()
            try:
                return real(cmd, *a, **k)
            finally:
                with lock:
                    runs.append((cmd, t0, time.monotonic()))
        with mock.patch.object(see.subprocess, "run", timed):
            see.motion(MOVING)
        shells = [r for r in runs if r[0][0] == SHELL]
        self.assertEqual(len(shells), 2)
        self.assertEqual(sorted(int(next(a for a in c if a.startswith("--virtual-time-budget=")).split("=")[1]) for c, _, _ in shells),
                         [see.MOTION_AT, see.MOTION_AT + see.MOTION_GAP])
        (_, a0, a1), (_, b0, b1) = shells
        self.assertLess(max(a0, b0), min(a1, b1), "the two frames are drawn at the same time")
        self.assertEqual([c[0] for c, _, _ in runs if c[0] != SHELL], ["sips", "sips"])

    def test_one_option_reads_in_under_one_and_a_half_seconds(self):
        """The brief's target, per option, the first time (measured alone: 0.3 to 0.6 s). The limit stretches with machine load as every
        fixed wait in these tests does (lane 21f, support.patient: exactly 1.5 s on a quiet machine), and the better of two first reads
        counts, so one burst from the other test workers does not decide it (one read took 2.25 s at load 23)."""
        took = []
        for _ in range(2):
            if os.path.exists(see._motion_file()):
                os.remove(see._motion_file())
            self.forget()
            t = time.monotonic()
            see.motion(MOVING)
            took.append(time.monotonic() - t)
        self.assertLess(min(took), patient(1.5), took)

    def test_off_means_no_reading(self):
        os.environ["GHOST_MOTION"] = "0"
        self.assertIsNone(see.motion(MOVING))
        self.assertIsNone(see.moving(MOVING), "nothing read, nothing claimed")


PLAIN = ('<html><head><style>body{margin:0;background:#111;color:#eee;font:20px sans-serif}.box{width:200px;height:120px;'
         'background:#3783f0;position:absolute}</style></head><body><h1 style="padding:40px">Title</h1>%s</body></html>')
# still pages that decide something at random, or by the clock, once on load (review of lane 22c: read as moving 3 of 3 and 2 of 3 runs)
RANDOM_BOX = PLAIN % ('<div class="box" id="b"></div><script>var b=document.getElementById("b");b.style.left=Math.round(Math.random()*900)'
                      '+"px";b.style.top=Math.round(150+Math.random()*400)+"px"</script>')
RANDOM_QUOTE = PLAIN % ('<div id="q" style="padding:40px"></div><script>var qs=["Fast and simple, we love it.","Changed how our team works '
                        'every Monday.","Best tool we bought this year."];document.getElementById("q").textContent=qs[Math.floor(Math.random()*3)]</script>')
RANDOM_BYTES = PLAIN % ('<div class="box" id="b"></div><script>var a=new Uint16Array(1);crypto.getRandomValues(a);'
                        'document.getElementById("b").style.left=(a[0]%900)+"px"</script>')
CLOCK_BOX = PLAIN % ('<div class="box" id="b"></div><script>document.getElementById("b").style.left=(Date.now()%900)+"px";'
                     'document.querySelector("h1").textContent="Today "+new Date().toISOString()</script>')
NOISE = PLAIN % ('<canvas id="c" width="400" height="300" style="position:absolute;top:150px;left:200px"></canvas><script>'
                 'var c=document.getElementById("c").getContext("2d");function f(){var d=c.createImageData(400,300);for(var i=0;i<d.data.length;'
                 'i+=4){var v=Math.random()*255;d.data[i]=d.data[i+1]=d.data[i+2]=v;d.data[i+3]=255}c.putImageData(d,0,0);requestAnimationFrame(f)}f()'
                 '</script>')
SLOW_CSS = PLAIN % ('<style>.box{top:200px;left:300px;animation:sl 120s linear infinite}@keyframes sl{to{transform:translateX(200px)}}'
                    '</style><div class="box"></div>')


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestA_AStillPageThatPicksAtRandomIsStill(MotionCase):
    """Part a, review fix 1: the two frames come from two loads of the page, so both loads draw the same random numbers and the same clock.
    A page that decides once on load is still, every time; one that keeps changing still moves."""

    def fresh_reads(self, html, n=3):
        out = []
        for _ in range(n):
            if os.path.exists(see._motion_file()):
                os.remove(see._motion_file())
            self.forget()
            out.append(see.motion(html)["moves"])
        return out

    def test_random_on_load_is_still(self):
        for name, page in (("box", RANDOM_BOX), ("quote", RANDOM_QUOTE), ("crypto", RANDOM_BYTES), ("clock", CLOCK_BOX)):
            with self.subTest(name=name):
                self.assertEqual(self.fresh_reads(page), [False] * 3)

    def test_a_page_placed_by_the_clock_is_still_on_a_busy_machine(self):
        # the full check failed here once: the clock counted real loading time, which differs between the two loads when the machine
        # is busy. Eight copies read at the same time make it busy on purpose (8 of 8 read as moving before the clock ran on timers)
        from concurrent.futures import ThreadPoolExecutor
        pages = [CLOCK_BOX.replace("</body>", "<!-- %d --></body>" % i) for i in range(8)]
        with ThreadPoolExecutor(max_workers=8) as ex:
            self.assertEqual(list(ex.map(lambda h: see.motion(h)["moves"], pages)), [False] * 8)

    def test_random_that_keeps_changing_still_moves(self):
        self.assertEqual(self.fresh_reads(NOISE, 2), [True] * 2)

    def test_two_copies_of_a_random_still_design_make_no_motion_claim(self):
        # (whether their stills match is the still check's own business: it draws each copy with its own random box, as before lane 22c)
        self.assertFalse(see.moves_apart(RANDOM_BOX, RANDOM_BOX.replace("</body>", "<!-- b --></body>")), "part c must not tell them apart")


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestA_SlowCSSMotionIsSaidAsCSS(MotionCase):
    """Part a, review fix 2: a CSS animation slow enough to move under 2 px between the frames (about 1.7 px a second) is still the page's
    own animation, said with its name, way and pace, never "a script changes it"."""

    def test_slow_css_is_named(self):
        m = see.motion(SLOW_CSS)
        self.assertTrue(m["moves"])
        self.assertNotIn("script", m["fact"])
        self.assertIn('animation "sl"', m["fact"])
        self.assertIn("moves right very slowly (about 2 px a second)", m["fact"])


class TestA_NoShellNoClaim(support.HermeticCase):
    """Part a: where nothing can be drawn, motion is unknown (None), never guessed."""

    def test_no_shell_means_unknown(self):
        os.environ["GHOST_SHELL"] = os.path.join(self.tmp, "nothing-here")
        forget()
        self.assertIsNone(see.motion(MOVING))
        self.assertFalse(see.moves_apart(STILL, MOVING), "unknown motion makes no claim either way")


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestC_LookAlikeCountsMotion(MotionCase):
    """Part c: the card check (ask, refine) and the spread check (show) count motion."""

    def test_the_same_still_with_different_motion_is_not_the_same(self):
        self.assertIsNone(cardcheck.check([STILL, MOVING]))
        self.assertIsNone(cardcheck.check(focus.prepare([STILL, MOVING])), "framed as the window shows them")
        self.assertEqual(self.model_calls, 0)

    def test_two_ways_of_moving_are_not_the_same(self):
        self.assertIsNone(cardcheck.check([MOVING, SIDEWAYS]))

    def test_the_same_motion_twice_is_still_the_same(self):
        same = cardcheck.check([MOVING, MOVING.replace("</body>", "<!-- b --></body>")])
        self.assertIsNotNone(same)
        self.assertEqual(same[:2], (0, 1))

    def test_two_stills_that_look_the_same_are_still_flagged(self):
        self.assertIsNotNone(cardcheck.check([STILL, STILL.replace("</body>", "<!-- b --></body>")]))

    def test_a_refine_variant_that_only_adds_motion_is_not_the_current_page(self):
        cur = STILL
        refs = [focus.prepare([cur], ref=MOVING)[0]]
        self.assertIsNone(cardcheck.check(focus.prepare([MOVING], ref=cur), refs))

    def test_spread_does_not_call_them_alike(self):
        rep = fork.spread_report([STILL, MOVING])
        self.assertEqual(rep["pairs"], [], rep["gaps"])
        self.assertTrue(rep["far_apart"])
        self.assertLess(rep["gaps"]["1-2"], fork.ALIKE_GAP, "the stills alone are this close")
        self.assertEqual(self.model_calls, 0)

    def test_spread_still_names_a_pair_that_moves_the_same(self):
        rep = fork.spread_report([MOVING, MOVING.replace("</body>", "<!-- b --></body>")])
        self.assertEqual([p[:2] for p in rep["pairs"]], [[0, 1]])


class ShowCase(support.ForkBase):
    """A show / ask on the fake window, with the real headless shell for the drawing (the fake model stays for the describer)."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL
        fork.EARLY_WINDOW = True
        forget()

    def write(self, name, text):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as f:
            f.write(text)
        return p


class Catch(FakeWindow):
    """The fake window, keeping the card block it was given."""

    def __call__(self, moment_path, timeout):
        with open(moment_path) as f:
            self.card = json.load(f).get("card")
        return super().__call__(moment_path, timeout)


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestC_TheCardSaysNothingFalse(ShowCase):
    """Part c, end to end: neither the answer nor the card calls a moving option and its still twin "the same"; no model call is added."""

    def test_show(self):
        paths = [self.write("still.html", STILL), self.write("moving.html", MOVING)]
        w = Catch(click_at(0, cards=2))
        out = fork.show(PROJECT, "which background", paths, self.state, runner=w)
        self.assertFalse([x for x in out["warnings"] if "look nearly the same" in x], out["warnings"])
        self.assertNotIn("push_apart", out)
        self.assertFalse([x for x in w.card.get("warnings") or [] if "look nearly the same" in x])

    def test_ask(self):
        paths = [self.write("still.html", STILL), self.write("moving.html", MOVING)]
        w = Catch(click_at(0, cards=2))
        out = fork.ask(PROJECT, "which background", paths, self.state, runner=w)
        self.assertFalse([x for x in out.get("warnings") or [] if "look nearly the same" in x], out.get("warnings"))
        self.assertFalse([x for x in w.card.get("warnings") or [] if "look nearly the same" in x])

    def test_no_model_call_is_added(self):
        paths = [self.write("still.html", STILL), self.write("moving.html", MOVING)]
        os.environ["GHOST_MOTION"] = "0"
        fork.show(PROJECT, "which background", paths, self.state, runner=Catch(click_at(0, cards=2)))
        off = list(self.fake.calls)
        self.fresh_state("on")
        del os.environ["GHOST_MOTION"]
        fork.show(PROJECT, "which background", paths, self.state, runner=Catch(click_at(0, cards=2)))
        self.assertEqual([c.split(":")[0] for c in self.fake.calls[len(off):]], [c.split(":")[0] for c in off])


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestD_TheDescriberIsToldWhatMoves(support.Base):
    """Part d: the one picture call that describes a fork is told, in plain words read without a model, which options move and how; the
    reading memory learns from says it. The fake model and fake pictures stand in; the motion is read for real."""

    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL
        forget()

    def see_prompts(self):
        return [p for tag, p in self.fake.prompts if tag.startswith("see:")]

    def test_the_moving_option_is_named_with_how_it_moves(self):
        texts = see.describe_options([STILL, MOVING], self.state)
        prompts = self.see_prompts()
        self.assertEqual(len(prompts), 1, "one picture call, as before: none added")
        self.assertEqual(len(self.fake.calls), 1)
        self.assertIn("these pages MOVE", prompts[0])
        fact = see.motion(MOVING)["fact"]
        self.assertIn(fact, prompts[0])
        self.assertEqual(prompts[0].count("It moves"), 1, "only the moving option has a motion line")
        self.assertIn("moves up very slowly", texts[1], "the reading memory learns from says how it moves")
        self.assertNotIn("moves", texts[0])

    def test_a_fork_of_still_pages_asks_exactly_as_before(self):
        other = STILL.replace("#3783f055", "#f0378355")
        see.describe_options([STILL, other], self.state)
        on = self.see_prompts()[-1]
        self.fresh_state("off")
        os.environ["GHOST_MOTION"] = "0"
        see.describe_options([STILL, other], self.state)
        self.assertEqual(self.see_prompts()[-1], on, "the proof's cached calls stay cached for still pages")

    def test_an_older_reading_gets_the_motion_words_without_a_model(self):
        self.state.write_json("see.json", {see.option_key(h): {"text": "A dark page with a big centred headline.", "source": "picture"}
                                           for h in (STILL, MOVING)})
        texts = see.describe_options([STILL, MOVING], self.state)
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(texts[0], "A dark page with a big centred headline.")
        self.assertTrue(texts[1].startswith("A dark page with a big centred headline. It moves"), texts[1])
        self.assertEqual(self.state.read_json("see.json", {})[see.option_key(MOVING)]["text"], "A dark page with a big centred headline.",
                         "nothing saved over the reading")

    def test_words_the_describer_already_wrote_are_not_said_twice(self):
        self.state.write_json("see.json", {see.option_key(MOVING): {"text": "Two soft pills drift slowly upward.", "source": "picture"}})
        self.assertEqual(see.describe_options([MOVING], self.state), ["Two soft pills drift slowly upward."])

    def test_motion_every_option_shares_is_not_told(self):
        pink = MOVING.replace("#3783f055", "#f0378355")             # the same drift, another color: the same motion fact
        self.assertEqual(see.motion(MOVING)["fact"], see.motion(pink)["fact"])
        texts = see.describe_options([MOVING, pink], self.state)
        on = self.see_prompts()[-1]
        self.assertEqual(len(self.fake.calls), 1)
        self.assertNotIn("MOVE", on)
        for t in texts:
            self.assertNotIn("It moves", t)
        self.fresh_state("off")
        os.environ["GHOST_MOTION"] = "0"
        see.describe_options([MOVING, pink], self.state)
        self.assertEqual(self.see_prompts()[-1], on, "asked exactly as with motion off: the shared drift tells neither apart")

    def test_motion_only_one_option_has_is_still_told(self):
        pink = MOVING.replace("#3783f055", "#f0378355")
        texts = see.describe_options([MOVING, pink, SIDEWAYS], self.state)
        prompt = self.see_prompts()[-1]
        self.assertIn("these pages MOVE", prompt)
        self.assertIn(see.motion(SIDEWAYS)["fact"], prompt)
        self.assertEqual(prompt.count("It moves"), 3, "two share a drift, the third drifts the other way: all three are told")
        self.assertIn("moves right very slowly", texts[2])


TOAST = 'It moves (two frames 1.2 s apart: under 1% of the first screen changed, at the bottom): animation "rise" on 1 div element (.toast) fades.'
DRIFT = 'It moves (two frames 1.2 s apart: 12% of the first screen changed, all over the screen): animation "rain" on 30 span elements moves down.'
SPIN = 'It moves (two frames 1.2 s apart: 3% of the first screen changed, in the middle of the screen): animation "spin" on 1 svg element turns.'


def moved(fact):
    return {"moves": True, "fact": fact}


STILL_READ = {"moves": False, "fact": ""}


class TestD_AFactEveryOptionSharesIsNoDifference(unittest.TestCase):
    """Part d, found by the proof gate (Relay pick 6c64ee): four backgrounds that all carry the same toast were each described as "barely
    moves: only a toast", which told no option apart but changed what memory learned. A motion fact every option on the card shares is
    left out of the describer prompt and the readings; a fact only some options have is kept, and so is a single option's. No shell."""

    def told(self, moves):
        names = {"option-%d.png" % i: i for i in range(len(moves))}
        ents = [{"text": "A dark page %d." % i, "source": "picture"} for i in range(len(moves))]
        return see._motion_prompt(names, moves), [e["text"] for e in see._with_motion(ents, moves)]

    def assertKept(self, moves):
        prompt, texts = self.told(moves)
        facts = [m["fact"] for m in moves if m and m.get("moves") and m.get("fact")]
        self.assertTrue(facts)
        for f in facts:
            self.assertIn(f, prompt)
        self.assertEqual(prompt.count("It moves"), len(facts))
        for i, m in enumerate(moves):
            if m and m.get("moves"):
                self.assertEqual(texts[i], "A dark page %d. %s" % (i, m["fact"]))
            else:
                self.assertEqual(texts[i], "A dark page %d." % i)

    def test_all_four_share_one_fact_so_none_is_told(self):
        prompt, texts = self.told([moved(TOAST)] * 4)
        self.assertEqual(prompt, "", "the prompt is exactly what it is for still pages")
        self.assertEqual(texts, ["A dark page %d." % i for i in range(4)], "no reading says it")

    def test_two_options_that_share_one_fact_are_not_told(self):
        self.assertEqual(self.told([moved(DRIFT), moved(DRIFT)]), ("", ["A dark page 0.", "A dark page 1."]))

    def test_two_of_four_share_and_two_differ_so_all_are_told(self):
        self.assertKept([moved(TOAST), moved(DRIFT), moved(TOAST), moved(SPIN)])

    def test_only_one_moves_so_it_is_told(self):
        self.assertKept([STILL_READ, moved(DRIFT), STILL_READ, STILL_READ])

    def test_all_move_each_its_own_way_so_all_are_told(self):
        self.assertKept([moved(TOAST), moved(DRIFT), moved(SPIN)])

    def test_the_same_fact_on_all_but_one_that_moves_its_own_way_so_all_are_told(self):
        self.assertKept([moved(TOAST), moved(TOAST), moved(TOAST), moved(DRIFT)])

    def test_the_same_fact_on_all_but_one_still_option_so_all_are_told(self):
        self.assertKept([moved(TOAST), moved(TOAST), STILL_READ, moved(TOAST)])

    def test_an_option_whose_motion_is_unknown_is_not_counted_as_sharing(self):
        prompt, texts = self.told([moved(TOAST), None, moved(TOAST)])
        self.assertEqual(prompt.count("It moves"), 2)
        self.assertEqual(texts, ["A dark page 0. " + TOAST, "A dark page 1.", "A dark page 2. " + TOAST])

    def test_a_single_option_is_told(self):
        self.assertKept([moved(TOAST)])


CARD_HTML = os.path.join(support.REPO, "window", "card.html")


class _RealWait(__import__("http.server").server.BaseHTTPRequestHandler):
    """GET /wait?ms=N answers after N real milliseconds."""

    def log_message(self, *a):
        pass

    def do_GET(self):
        time.sleep(min(1000, int(self.path.rsplit("ms=", 1)[-1] or 0)) / 1000.0)
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()


POLL = """const __wait = ms => fetch("%(url)s/wait?ms=" + ms, {mode: "no-cors", cache: "no-store"}).catch(() => null);
async function until(cond, what) {          /* each step: 100 ms on the page's own clock, then 40 ms of real time for its frames */
  for (let k = 0; k < %(steps)d; k++) { try { if (cond()) return; } catch (e) {} await new Promise(r => setTimeout(r, 100)); await __wait(40); }
  if (!cond()) throw new Error("waited in vain for: " + what);
}
(async () => { let out; try { out = await (async () => { %(js)s })(); } catch (e) { out = {waitError: String(e)}; }
  document.title = JSON.stringify(out === undefined ? null : out); })();"""


def card_state(test, html, js, size="1600,1100"):
    """Run `js` (the body of an async function: it may `await until(() => condition, "what")`, and returns what the test reads) in a card
    page drawn offscreen by the headless shell -> what it returned. The headless shell runs the page's timers on a virtual clock that
    races ahead, while frames (what the card shows, what is on screen) and frame loads take real time; on a busy machine a fixed wait
    on that clock ran out before the card had drawn once. So the page waits FOR its condition: every step gives the page's timers 100 ms
    and its frames 40 ms of real time (a fetch held open by the test pauses the virtual clock), until the condition holds or the deadline
    (20 s on a quiet machine, stretched with load) passes."""
    import http.server, threading
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RealWait)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    test.addCleanup(srv.server_close)
    test.addCleanup(srv.shutdown)
    steps = int(patient(20) / 0.04)
    path = os.path.join(test.tmp, "card%d.html" % len(os.listdir(test.tmp)))
    with open(path, "w") as f:
        f.write(html.replace("</body>", "<script>%s</script></body>" % (POLL % {"url": "http://127.0.0.1:%d" % srv.server_address[1],
                                                                                  "steps": steps, "js": js})))
    r = subprocess.run([SHELL, "--disable-gpu", "--hide-scrollbars", "--window-size=" + size, "--user-data-dir=" + path + ".prof",
                        "--virtual-time-budget=%d" % (steps * 100 + 5000), "--dump-dom", "file://" + path], capture_output=True, text=True,
                       timeout=patient(60) + patient(20))
    m = re.search(r"<title>(.*?)</title>", r.stdout, re.S)
    out = json.loads(html_mod.unescape(m.group(1)))
    if isinstance(out, dict) and "waitError" in out:
        test.fail(out["waitError"])
    return out


FRAMES = """[].map.call(document.querySelectorAll('[data-frame]'), function(fr){ var f = fr.querySelector('iframe');
  return {img: !!fr.querySelector('img'), frame: !!f, live: !!(f && f.hasAttribute('data-live')), playing: !!(f && f.hasAttribute('data-playing')),
          loaded: !!(f && f.srcdoc), on: !!(f && f.hasAttribute('data-on')), held: !!(f && f.srcdoc.indexOf('ghostLive') >= 0),
          tag: (fr.querySelector('[data-moves]') || {}).textContent || null}; })"""


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestB_MovingOptionsPlayLive(MotionCase):
    """Part b: the card data says which pages move, and the card plays those live; a still one stays a picture."""

    def show_card(self, pages):
        card = cards.build("show", "which background", PROJECT, choices=["option %d" % (i + 1) for i in range(len(pages))])
        return cards.window_card(card, list(range(len(pages))), pages=pages, extra={"items": [{"kind": "page"}] * len(pages)})

    def test_the_card_data_marks_the_pages_that_move(self):
        card = cards.build("taste", "which background", PROJECT, choices=["Calm", "Drift"])
        self.assertNotIn("live", cards.window_card(card, [0, 1], pages=[STILL, MOVING]), "nothing read yet: as before")
        see.motion(STILL), see.motion(MOVING)
        self.assertEqual(cards.window_card(card, [0, 1], pages=[STILL, MOVING])["live"], [False, True])
        self.assertEqual(cards.window_card(card, [1, 0], pages=[MOVING, STILL])["live"], [True, False], "in screen order")
        self.assertNotIn("live", cards.window_card(card, [0, 1], pages=[STILL, STILL + " "]), "no still page is marked")

    def test_more_than_three_moving_only_the_one_under_the_mouse_plays(self):
        pages = [MOVING.replace("Hear every", "Hear %d every" % i) for i in range(5)]
        for p in pages:
            see.motion(p)
        spec = self.show_card(pages)
        out = card_state(self, spec["html"], """const fr = () => %s;
            await until(() => fr().every(f => f.loaded && f.on) && document.querySelectorAll('iframe[data-seen]').length === 5,
                        "all five loaded and seen on screen");
            const before = fr(), c = document.querySelector('[data-choice="2"]').getBoundingClientRect();
            dispatchEvent(new MouseEvent('mousemove', {clientX: c.left + 20, clientY: c.top + 20}));
            dispatchEvent(new MouseEvent('mousemove', {clientX: c.left + 30, clientY: c.top + 30}));
            await until(() => fr()[2].playing, "option 3 (index 2) plays under the mouse");
            return {before: before, after: fr()};""" % FRAMES)
        self.assertEqual([f["playing"] for f in out["before"]], [False] * 5, "five move: none plays until the mouse is on it")
        self.assertTrue(all(f["loaded"] and f["held"] for f in out["before"]), "a show card has no picture under it: loaded, held")
        self.assertEqual([f["playing"] for f in out["after"]], [False, False, True, False, False])
        self.assertEqual(out["before"][0]["tag"], "MOVES · HOVER TO PLAY")
        self.assertEqual(out["after"][2]["tag"], "MOVING")

    def test_one_off_screen_never_plays(self):
        pages = [STILL.replace("Hear every", "Hear %d every" % i) for i in range(9)]
        for k in (0, 1, 8):
            pages[k] = MOVING.replace("Hear every", "Hear %d every" % k)
        for p in pages:
            see.motion(p)
        spec = self.show_card(pages)
        self.assertEqual([i for i, v in enumerate(spec["live"]) if v], [0, 1, 8])
        # the visibility watcher reports every watched frame in one go, so once the two on screen play, the ninth has been told too
        out = card_state(self, spec["html"], """const fr = () => %s;
            await until(() => fr()[0].playing && fr()[1].playing && fr()[0].on && fr()[1].on, "the two on screen play");
            await new Promise(r => setTimeout(r, 300)); await __wait(200);    /* only more time for a wrong play of the ninth to show */
            return fr();""" % FRAMES, size="1600,700")
        live = {i: f for i, f in enumerate(out) if f["live"]}
        self.assertEqual(sorted(live), [0, 1, 8])
        self.assertTrue(live[0]["playing"] and live[1]["playing"], "three move: every one on screen plays")
        self.assertFalse(live[8]["playing"], "the ninth is scrolled out of sight")
        self.assertFalse(any(f["live"] for i, f in enumerate(out) if i not in live), "still pages are not marked")

    def test_a_page_holds_and_plays_on_the_cards_word(self):
        with open(CARD_HTML) as f:
            expr = re.search(r"const LIVE_JS = (.*?);\n", f.read(), re.S).group(1)
        live_js = "".join(json.loads('"%s"' % s) for s in re.findall(r'"((?:[^"\\]|\\.)*)"', expr))
        page = MOVING.replace("<head>", "<head>" + live_js, 1)
        out = card_state(self, page, """const st = () => ({html: document.documentElement.getAttribute('data-ghost-live'),
            anims: document.getAnimations().map(a => a.playState)});
            await until(() => document.getAnimations().length === 2, "the page's two animations run");
            postMessage({ghostLive: false}, '*');
            await until(() => st().html === 'held', "the page heard hold");
            const held = st();
            postMessage({ghostLive: true}, '*');
            await until(() => st().html === 'playing', "the page heard play");
            return {held: held, played: st()};""")
        self.assertEqual(out["held"], {"html": "held", "anims": ["paused", "paused"]})
        self.assertEqual(out["played"], {"html": "playing", "anims": ["running", "running"]})


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestB_TheAskCardPlaysIt(ShowCase):
    """Part b, end to end: a taste card (ask) keeps its pictures; the moving option plays live over its own."""

    def test_ask(self):
        paths = [self.write("still.html", STILL), self.write("moving.html", MOVING)]
        w = Catch(click_at(0, cards=2))
        fork.ask(PROJECT, "which background", paths, self.state, runner=w)
        moves = ["animation:up" in p for p in w.card["pages"]]
        self.assertEqual(w.card["live"], moves, "the card says which of its pages move, in screen order")
        self.assertTrue(all(w.card["shots"]), "both keep their picture")
        out = card_state(self, w.card["html"], """const fr = () => %s;
            await until(() => fr()[%d].on && fr()[%d].playing, "the moving option loaded and plays");
            return fr();""" % (FRAMES, moves.index(True), moves.index(True)))
        mv, st = out[moves.index(True)], out[moves.index(False)]
        self.assertEqual((mv["img"], mv["frame"], mv["live"], mv["playing"], mv["loaded"], mv["on"], mv["held"]), (True,) * 7, mv)
        self.assertEqual(mv["tag"], "MOVING")
        self.assertEqual((st["img"], st["frame"], st["tag"]), (True, False, None), "the still one stays a picture")


AFTER = """(function(){ var f = document.querySelector('iframe[data-after-live]'), im = f && f.previousElementSibling;
  return f ? {loaded: !!f.srcdoc, on: f.hasAttribute('data-on'), playing: f.hasAttribute('data-playing'), held: f.srcdoc.indexOf('ghostLive') >= 0,
              over: im.tagName, sameLeft: Math.abs(f.getBoundingClientRect().left - im.getBoundingClientRect().left) < 2,
              sameWidth: Math.abs(f.getBoundingClientRect().width - im.getBoundingClientRect().width) < 2,
              inAfter: !!f.closest('[data-after]'), tag: (document.querySelector('[data-compare] [data-moves]') || {}).textContent || null} : null; })()"""


# the after frame has loaded, and the slider code has sized the picture it lies over (the frame follows it)
AFTER_READY = """await until(() => { const f = document.querySelector('iframe[data-after-live]'), im = f && f.previousElementSibling;
    return f && f.hasAttribute('data-on') && parseFloat(im.style.width) > 0 && f.style.transform.indexOf('scale') >= 0; },
    "the after frame loaded and laid over its picture");
"""


@unittest.skipUnless(DRAWS, "needs the headless shell and sips")
class TestE_TheLoopBackPlaysAMovingAfter(ShowCase):
    """Part e: a loop-back whose after page moves carries it (details.after_live) and the card plays it over the after picture."""

    def loop(self, after, before=None):
        w = Catch(click_at(1, cards=2))
        fork.loopback(PROJECT, "made the pills drift up", self.state, after, before=before, runner=w)
        return w.card

    def test_a_moving_after_is_carried_and_played(self):
        card = self.loop(self.write("after.html", MOVING))
        live = card["details"].get("after_live")
        self.assertTrue(live and "Hear every customer." in live and "animation:up" in live, "the after page itself, framed as drawn")
        out = card_state(self, card["html"], AFTER_READY + "return %s;" % AFTER)
        self.assertEqual((out["loaded"], out["on"], out["playing"], out["held"], out["over"]), (True, True, True, True, "IMG"), out)
        self.assertTrue(out["sameLeft"] and out["sameWidth"], "laid over the picture, at its size")
        self.assertEqual(out["tag"], "MOVING")

    def test_with_a_before_it_plays_on_the_after_side_of_the_slider(self):
        card = self.loop(self.write("after.html", MOVING), before=self.write("before.html", STILL.replace("Hear every", "Hear all")))
        out = card_state(self, card["html"], AFTER_READY + "return %s;" % AFTER)
        self.assertTrue(out["inAfter"], "cut by the slider where the after picture is")
        self.assertTrue(out["playing"] and out["on"])

    def test_a_still_after_stays_a_picture(self):
        card = self.loop(self.write("after.html", STILL))
        self.assertNotIn("after_live", card["details"])
        self.assertIsNone(card_state(self, card["html"], """await until(() => document.body.dataset.ready === "1", "the card is drawn");
            return %s;""" % AFTER))

    def test_a_picture_after_is_shown_as_it_is(self):
        shot = os.path.join(self.tmp, "after.png")
        with open(shot, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + b"\0" * 64)
        self.assertIsNone(fork._live_after(shot))


if __name__ == "__main__":
    unittest.main()
