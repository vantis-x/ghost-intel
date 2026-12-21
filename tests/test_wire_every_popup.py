"""Lane 18: every popup a normal build meets opens the card window (never the old see-through picker), with real pictures, and every
answer is saved. One short test per popup kind, plus the loop back. A fake model and a fake window (Capture): nothing on screen.

The pictures test draws real option pages with the headless shell (skipped when it is not installed), so an option drawn by its own
script shows what the script drew, not its "Loading..." state.
"""
import base64, glob, http.server, os, threading, unittest
from unittest import mock

from tests.support import click_at
from tests.test_cards import Capture, CardBase, EXTRA, action_click
from ghost import builds, cardcheck, dials, focus, fork, links, recent, scoreboard, see, window as window_mod

SHELL = see.headless_shell()          # read before the hermetic HOME hides it


def js_page(word, color):
    """An option drawn by its script: without scripts it says Loading..."""
    return ("<!doctype html><html><body style='margin:0;font:64px system-ui'><main id=m>Loading...</main><script>"
            "var m=document.getElementById('m');m.textContent='%s';m.style.cssText='background:%s;color:#fff;height:900px;padding:60px';"
            "</script></body></html>" % (word, color))


class WireBase(CardBase):
    def file(self, name, text):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as f:
            f.write(text)
        return p

    def rows(self):
        return [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"]

    def assert_card(self, win, kind, size):
        m = win.moments[-1]
        self.assertIn("card", m, "the old picker would have opened")
        self.assertEqual((m["card"]["kind"], m["card"]["size"]), (kind, size))
        self.assertIn("<!doctype html>", m["card"]["html"].lower())
        return m["card"]


class TestTaste(WireBase):
    """Look choices (layout, copy, colors, a whole new look) are one path: a plain `ask --options`."""

    def test_each_look_choice_opens_the_taste_window_and_the_pick_is_saved(self):
        for q in ("Which layout for the summary?", "Which headline?", "Which colors?", "Which whole new look?"):
            code, out, win = self.run_cli("--project", "shop", "--question", q, "--options", *self.pages[:2],
                                          answer=lambda m: click_at(1, cards=2))
            self.assertEqual((code, out["action"]), (0, "asked"))
            self.assert_card(win, "taste", "large")
            self.assertEqual(self.rows()[-1]["question"], q)
            self.assertEqual(self.rows()[-1]["chosen"], out["chosen"])

    def test_each_card_is_named_for_what_it_is_never_option_n(self):
        _, out, win = self.run_cli("--project", "shop", "--question", "Which look?", "--options", *self.pages,
                                   "--choices", "Dark dashboard,Light cards,Paper", answer=lambda m: click_at(1, cards=3))
        c = win.moments[-1]["card"]
        order = self.rows()[-1]["shown_order"]
        names = ["Dark dashboard", "Light cards", "Paper"]
        self.assertEqual([x["label"] for x in c["choices"]], [names[i] for i in order])      # the name follows its card when shuffled
        self.assertEqual(out["chosen_path"], self.pages[order[1]])
        # no names given and nothing to tell the pages apart: no name at all, never "Option N"
        plain = [self.file("%s.html" % k, open(p).read()) for k, p in zip("ab", self.pages)]
        _, _, win = self.run_cli("--project", "shop", "--question", "Which look?", "--options", *plain,
                                 answer=lambda m: click_at(0, cards=2))
        self.assertEqual([x["label"] for x in win.moments[-1]["card"]["choices"]], ["", ""])
        self.assertNotIn("Option 1", win.moments[-1]["card"]["html"])
        # pages with their own titles are named by them
        a = self.file("t1.html", "<html><head><title>Dark dashboard</title></head><body><div>x</div></body></html>")
        b = self.file("t2.html", "<html><head><title>Paper</title></head><body><div>x</div><div>y</div></body></html>")
        _, _, win = self.run_cli("--project", "shop", "--question", "Which look?", "--options", a, b, answer=lambda m: click_at(0, cards=2))
        self.assertEqual(sorted(x["label"] for x in win.moments[-1]["card"]["choices"]), ["Dark dashboard", "Paper"])

    @unittest.skipUnless(SHELL, "needs the headless shell to draw the pictures")
    def test_options_drawn_by_script_show_their_drawing_and_differ(self):
        os.environ["GHOST_SHELL"] = SHELL
        a, b = self.file("a.html", js_page("Plan A", "#c0392b")), self.file("b.html", js_page("Plan B", "#1f6feb"))
        _, out, win = self.run_cli("--project", "shop", "--question", "Which plan block?", "--options", a, b,
                                   answer=lambda m: click_at(0, cards=2))
        shots = win.moments[-1]["card"].get("shots") or []
        self.assertEqual(len(shots), 2)
        raw = [base64.b64decode(s.split(",", 1)[1]) for s in shots]
        self.assertTrue(all(len(r) > 5000 for r in raw), "a picture is blank")
        self.assertNotEqual(raw[0], raw[1])
        self.assertEqual(out["action"], "asked")

    @unittest.skipUnless(SHELL, "needs the headless shell to draw the pictures")
    def test_two_options_that_draw_the_same_are_refused_and_nothing_opens(self):
        """Lane 20b: warned and shown (never refused); the card carries the CHECK line."""
        os.environ["GHOST_SHELL"] = SHELL
        a = self.file("a.html", js_page("Same", "#333"))
        b = self.file("b.html", js_page("Same", "#333").replace("<script>", "<script>var unused=1;"))
        code, out, win = self.run_cli("--project", "shop", "--question", "Which?", "--options", a, b, answer=lambda m: click_at(0, cards=2))
        self.assertEqual((code, out["action"]), (0, "asked"), out)
        self.assertIn("look nearly the same", " ".join(out["warnings"]))
        self.assertTrue(win.moments[-1]["card"]["warnings"])


class TestWordCards(WireBase):
    """ship, rename, approve, compare, review, assign: the small and medium windows, the pick saved as a fork row."""

    def test_each_word_card_opens_its_window_and_the_pick_is_saved(self):
        sizes = {"ship": "small", "rename": "small", "approve": "small", "compare": "medium", "review": "medium", "assign": "medium"}
        for kind, size in sizes.items():
            extra = [x.format(png=self.png) for x in EXTRA[kind]]
            _, out, win = self.run_cli("--card", kind, "--project", "shop", "--question", "the %s step" % kind, *extra)
            self.assertEqual(out["card"], kind)
            self.assertIsNotNone(out["pick"], kind)
            self.assert_card(win, kind, size)
            if kind == "review":                                     # lane 19g: the step-through run card keeps a run, not a fork row
                self.assertEqual(out["answer"], "approve")
                continue
            self.assertEqual(self.rows()[-1]["card"], kind)


class TestAfterTheBuild(WireBase):
    def test_satisfied_opens_the_closing_card_and_looks_good_ship_it_is_kept(self):
        page = self.file("page.html", js_page("Done page", "#2d6a4f"))
        win = Capture({"chosen": None, "done": True})
        out = fork.satisfied("shop", page, self.state, "b1", runner=win)
        card = self.assert_card(win, "satisfied", "large")
        self.assertEqual(card["done_label"], "Looks good, ship it")
        self.assertEqual(out["action"], "done")
        self.assertEqual(builds.load(self.state, "b1")["checks"][-1]["action"], "done")

    def test_keep_refining_then_a_refine_round_on_the_card_window(self):
        cur = self.file("cur.html", "<html><body><h1>Money</h1><p>Spent 40</p></body></html>")
        out = fork.satisfied("shop", cur, self.state, "b2", runner=Capture({"chosen": None, "none": True}))
        self.assertEqual(out["action"], "refine")
        v = [self.file("v%d.html" % i, "<html><body><h1>Money %s</h1><p>Spent 40</p></body></html>" % w) for i, w in enumerate(("now", "this month"))]
        win = Capture(lambda m: click_at(0, cards=2))
        out = fork.refine("shop", cur, v, ["Add: now", "Add: this month"], self.state, "b2", runner=win)
        card = self.assert_card(win, "refine", "large")
        self.assertEqual(card["done_label"], "This is it")
        self.assertEqual(out["action"], "asked")
        self.assertEqual(builds.load(self.state, "b2")["rounds"][-1]["picked_label"], out["label"])


    def test_a_comma_in_a_label_never_moves_a_name_onto_another_card(self):
        cur = self.file("cur2.html", "<html><body><h1>Money</h1><p>Spent 40</p></body></html>")
        v = [self.file("w%d.html" % i, "<html><body><h1>Money</h1><p>Spent 40</p>%s</body></html>" % x)
             for i, x in enumerate(("<p>Total 40, tax 9</p>", "<footer>Due Jan 15</footer>"))]
        labels = ["Add: total, tax", "Add: a due date"]
        win = Capture(lambda m: click_at(0, cards=2))
        out = fork.refine("shop", cur, v, labels, self.state, "b4", runner=win)
        order = self.rows()[-1]["shown_order"]
        self.assertEqual([c["label"] for c in win.moments[-1]["card"]["choices"]], [labels[i] for i in order])
        self.assertEqual(out["label"], labels[order[0]])
        page = self.file("sec.html", "<html><body><section id=a>Taxes and fees</section><section id=b>Spend</section></body></html>")
        win = Capture({"chosen": 1, "none": False})
        out = fork.satisfied("shop", page, self.state, "b5", runner=win, sections=["Taxes, fees=#a", "Spend=#b"])
        self.assertEqual([c["label"] for c in win.moments[-1]["card"]["choices"]], ["The whole page", "Change: Taxes, fees", "Change: Spend"])
        self.assertEqual(out["section"], "Taxes, fees")


class TestLoopBack(WireBase):
    def test_a_note_leads_to_a_loop_back_card_and_looks_good_closes_it(self):
        # 1. a pick with a note ("this one, but..."): the answer tells the agent to loop back
        _, out, _ = self.run_cli("--project", "shop", "--build", "b3", "--question", "Which hero?", "--options", *self.pages[:2],
                                 answer=lambda m: click_at(0, cards=2, note="bigger title"))
        self.assertEqual(out["note"], "bigger title")
        self.assertIn("ghost-fork loopback", out["loop_back"])
        # 2. not yet: round 1 stays open
        win = Capture(lambda m: click_at(0, cards=2, note="still small"))
        out = fork.loopback("shop", "Made the title bigger", self.state, self.png, item="hero title", build="b3", runner=win)
        card = self.assert_card(win, "loopback", "medium")
        self.assertEqual([c["label"] for c in card["choices"]], ["Not yet", "Looks good"])
        self.assertTrue(card["details"]["after"].startswith("data:image/png"))
        self.assertEqual((out["pick"], out["closed"], out["round"], out["note"]), ("Not yet", False, 1, "still small"))
        # 3. looks good: closed on round 2, learned like any card, counted for the build
        out = fork.loopback("shop", "Made it bigger again", self.state, self.png, before=self.png, item="hero title", build="b3",
                            runner=Capture(action_click))
        self.assertEqual((out["pick"], out["closed"], out["round"]), ("Looks good", True, 2))
        self.assertEqual(self.rows()[-1]["card"], "loopback")
        loops = builds.load(self.state, "b3")["loops"]
        self.assertEqual([l["closed"] for l in loops], [False, True])
        fork.main(["plan", "--state", self.state.root, "--project", "shop", "--build", "b3", "--sections", "hero"])
        b = scoreboard.score(self.state.root, sessions_dir=self.tmp, project="shop", with_baseline=False)["projects"][0]["builds"][0]
        self.assertEqual(b["forks_asked"], 3)       # the hero pick and both loop-backs



class TestRoundTwo(WireBase):
    """The outside review's confirmed problems (round 2). Each test failed before its fix."""

    def test_3_loop_back_picks_are_learned_on_their_own_dial_and_stay_out_of_taste_prompts(self):
        self.assertEqual(links.thing_of("card:loopback Made the title bigger"), "card:loopback")
        self.assertIn("verdict_loopback", dials.NAMES)
        fork.loopback("shop", "Made the title bigger", self.state, self.png, item="hero", build="b6", runner=Capture(action_click))
        self.assertIn("verdict_loopback", self.state.read_json("sheet.json", {}).get("dials") or {})
        self.assertEqual([p for p in recent.picks(self.state, "shop", "Which headline?") if p.get("same")], [])

    def test_6_a_loop_back_answered_after_decide_later_is_recorded(self):
        out = fork.loopback("shop", "Changed title", self.state, self.png, item="hero", build="b7", runner=Capture({"chosen": None, "later": True}))
        self.assertEqual(out["action"], "away")
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=Capture({"chosen": 1, "none": False})), "picked")
        loops = builds.load(self.state, "b7").get("loops") or []
        self.assertEqual([(l["item"], l["closed"], l.get("late")) for l in loops], [("hero", True, True)])
        pick = fork.later_status(self.state, [out["fork_id"]])["picks"][0]
        self.assertEqual((pick["pick"], pick["closed"]), ("Looks good", True))

    def test_8_a_stale_window_program_is_refused_not_silently_used(self):
        m = self.file("m.json", "{}")
        stale = os.path.join(window_mod.SRC, "ghost")                     # the clone's own build, older than its source
        with mock.patch.object(window_mod, "outdated", return_value=True), \
                mock.patch.object(window_mod, "binary", return_value=stale), \
                mock.patch.object(fork, "_window_proc", side_effect=AssertionError("the stale window was about to run")):
            with self.assertRaises(fork.ForkError) as e:
                fork.default_runner(m, 5)
        self.assertIn("bash window/build.sh", str(e.exception))


@unittest.skipUnless(SHELL, "needs the headless shell to draw the pictures")
class TestPicturesFromAnHttpOrigin(WireBase):
    def setUp(self):
        super().setUp()
        os.environ["GHOST_SHELL"] = SHELL

    def test_5_an_option_cannot_draw_a_local_file_into_its_picture(self):
        secret = self.file("secret.txt", "SECRET " * 400)
        evil = "<html><body style='margin:0'><iframe src='file://%s' style='width:1280px;height:900px;border:0'></iframe></body></html>" % secret
        blank = "<html><body style='margin:0'></body></html>"
        out = []
        same = cardcheck.check([evil, blank], pictures=[evil], out=out)
        self.assertIsNotNone(same, "the local file was drawn into the picture")

    def test_4_a_localhost_page_with_module_scripts_and_fetch_is_drawn_after_they_run(self):
        site = os.path.join(self.tmp, "site")
        os.makedirs(site)
        for name, text in (("app.js", "document.getElementById('m').textContent='Drawn by a module';"
                                      "document.getElementById('m').style.cssText='background:#1f6feb;color:#fff;height:600px';"),
                           ("data.json", '{"word": "Fetched data"}')):
            with open(os.path.join(site, name), "w") as f:
                f.write(text)
        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=site, **k)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        srv.RequestHandlerClass.log_message = lambda *a: None
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        url = "http://127.0.0.1:%d/" % srv.server_address[1]
        loading = "<html><head></head><body style='margin:0;font:60px system-ui'><main id=m>Loading...</main>%s</body></html>"
        module = focus.base_tag(loading % "<script type='module' src='/app.js'></script>", url)
        fetched = focus.base_tag(loading % ("<script>fetch('/data.json').then(r=>r.json()).then(d=>{var m=document.getElementById('m');"
                                            "m.textContent=d.word;m.style.cssText='background:#c0392b;color:#fff;height:600px'})</script>"), url)
        plain = loading % ""
        self.assertIsNone(cardcheck.check([module, plain]), "the module script did not run")
        self.assertIsNone(cardcheck.check([fetched, plain]), "the fetch did not run")


if __name__ == "__main__":
    unittest.main()
