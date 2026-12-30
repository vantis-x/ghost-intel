"""The person's own answer is never guessed for an approval, crossed with another project, or lost (hunt 2026-12-26, 1 to 4):
the cases beyond the ones the test files named after each finding already hold."""
import ast, glob, io, json, os, re, select, struct, subprocess, sys, time, unicodedata
from contextlib import redirect_stdout
from unittest import mock

from ghost import builds, cardcheck, cards, decisions, fork, learn, memory, page, predict, seed
from ghost.state import State
from tests.support import REPO, Base, FakeWindow, ForkBase, HermeticCase, click_at, moment, patient
from tests.test_card_window import WindowCase
from tests.test_cards import CardBase

YES = {'pick': 1, 'second': 0, 'sure': 99, 'line': 'none', 'reason': 'Earlier approvals', 'used': 'dial', 'evidence': 100,
       'live_evidence': 100, 'picks': 100, 'probs': [0.01, 0.99]}
LEAN = {'pick': 1, 'second': 0, 'sure': 35, 'line': 'none', 'reason': 'A lean, not enough to act on', 'evidence': 0, 'used': 'guess'}


class Stopped(BaseException):
    """The worker process was killed at this point."""


def stop_after(state, method, match):
    """state.<method>(rel, ...) does its write, then the worker is gone, the first time `match(rel, value)` is true."""
    real, armed = getattr(state, method), [True]

    def write(rel, value):
        real(rel, value)
        if armed[0] and match(rel, value):
            armed[0] = False
            raise Stopped()
    return mock.patch.object(state, method, side_effect=write)


def cli(state, *argv, runner=None):
    buf = io.StringIO()
    with redirect_stdout(buf):
        fork.main([argv[0], "--state", state.root] + list(argv[1:]), runner=runner)
    return json.loads(buf.getvalue())


# ---------------------------------------------------------------- 1. an approval is the person's own answer
class TestApprovalIsNeverGuessed(ForkBase):
    def approve(self, win, project="Maple", build=None):
        card = cards.build("approve", "Send the invoices?", project, what="Emails 40 invoices")
        with mock.patch.object(predict, "predict", return_value=dict(YES)):
            return fork.ask(project, "Send the invoices?", [], self.state, runner=FakeWindow(win), card=card, build=build)

    def test_no_way_of_not_answering_returns_a_pick_and_a_plain_choice_card_keeps_its_unsure_guess(self):
        for win in ({"away": True}, {"timed_out": True}, {"chosen": None, "later": True}):
            with self.subTest(win=win):
                out = self.approve(win)
                self.assertEqual((out["action"], out["pick"], out["chosen"]), ("away", None, None), out)
                self.assertEqual((out["chosen_path"], out["guess_from"], out["unsure"]), (None, None, True))
                self.assertIn("nothing is approved", out["why"])
        self.assertEqual(self.state.read_jsonl("forks.jsonl"), [])
        self.assertEqual([w["guess"] for w in fork.waiting_list(self.state)], [None, None, None])
        rename = cards.build("rename", "Rename the page?", "Maple", old="Orders", new="Purchases")
        with mock.patch.object(predict, "predict", return_value=dict(LEAN)):
            kept = fork.ask("Maple", "Rename the page?", [], self.state, runner=FakeWindow({"away": True}), card=rename)
        self.assertEqual((kept["action"], kept["chosen"], kept["pick"], kept["unsure"]), ("away", 1, "Rename it", True))
        self.assertTrue(kept["guess_from"])

    def test_the_late_answer_is_the_instruction_whichever_way_the_person_answers(self):
        for chosen, pick in ((1, "Approve"), (0, "Hold off")):
            with self.subTest(pick=pick):
                fid = self.approve({"chosen": None, "later": True})["later"]
                self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(click_at(chosen, cards=2))), "picked")
                res, = fork.later_status(self.state, [fid])["picks"]
                self.assertEqual((res["action"], res["pick"], res["guess"], res["guess_pick"]), ("asked", pick, None, None))
                self.assertTrue(res["change"], "with no guess there is nothing the answer could leave unchanged")
                self.assertIn("they answered %s" % pick, res["why"])

    def test_an_approval_nobody_answered_is_closed_as_not_approved(self):
        builds.plan(self.state, "Maple", "home")
        fid = self.approve({"away": True}, build="home")["later"]
        rename = cards.build("rename", "Rename the page?", "Maple", old="Orders", new="Purchases")
        fork.ask("Maple", "Rename the page?", [], self.state, runner=FakeWindow({"away": True}), card=rename, build="home")
        fin = cli(self.state, "finish", "--project", "Maple", "--build", "home")
        self.assertIn("1 card not answered (your guess stood).", fin["line"])
        self.assertIn("1 approval not answered: nothing was approved", fin["line"])
        res, = fork.later_status(self.state, [fid])["picks"]
        self.assertEqual((res["action"], res["card"], res["guess"], res["chosen"]), ("unanswered", "approve", None, None))
        self.assertNotIn("guess_pick", res)
        self.assertIn("nothing is approved", res["why"])
        self.assertNotIn("your guess stood", res["why"])

    def test_the_card_says_it_waits_and_names_no_guess(self):
        approve = cards.build("approve", "Send the invoices?", "Maple", what="Emails 40 invoices")
        spec = cards.window_card(approve, [0, 1], guess=1, sure=99)
        self.assertEqual((spec["waits"], spec["guess"], spec["sure"]), (True, None, None))
        ship = cards.window_card(cards.build("ship", "Ship it?", "Maple"), [0, 1], guess=1, sure=80)
        self.assertEqual((ship.get("waits"), ship["guess"], ship["sure"]), (None, 1, 80))
        with open(cards.TEMPLATE, encoding="utf-8") as f:
            self.assertIn("if (C.waits) return", f.read(), "window/card.html must draw the waits line instead of 'Then I go with'")


class TestApprovalCardPage(WindowCase):
    """The line over the countdown, read from the page the window really draws (loaded offscreen)."""

    def line(self, kind, **kw):
        m = {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}],
             "card": cards.window_card(cards.build(kind, "Send the invoices?", "shop", **kw), [0, 1], guess=1, sure=90)}
        return self.card_eval(m, "0", "JSON.stringify((document.querySelector('.guess') || {}).textContent || '')")

    def test_an_approve_card_says_it_waits_and_every_other_small_card_still_names_its_guess(self):
        self.assertEqual(self.line("approve", what="Emails 40 invoices"), "Then it waits for your answer")
        self.assertEqual(self.line("ship"), "Then I go with Ship it90% sure")

    PICTURES = os.path.join(REPO, "docs", "pictures", "approve-card-waits")     # the card before and after, drawn by this command

    def test_the_approve_card_is_whole_on_a_laptop_and_on_a_phone_wide_screen(self):
        card = cards.build("approve", "Send the 40 invoices?", "shop", what="Emails the March invoices to 40 customers")
        path = os.path.join(self.dir, "approve.json")
        with open(path, "w") as f:
            json.dump({"pick_id": "f1", "project": "shop", "question": "q", "later": True, "card": cards.window_card(card, [0, 1], away=20),
                       "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}]}, f)

        def pixels(png):
            with open(png, "rb") as f:
                return struct.unpack(">II", f.read(24)[16:24])

        for w, h in ((1440, 900), (375, 812)):
            with self.subTest(width=w):
                out = os.path.join(self.dir, "%d.png" % w)
                r = subprocess.run([self.bin, "card-render", "--moment", path, "--out", out, "--size", "%dx%d" % (w, h), "--at", "6"],
                                   capture_output=True, text=True, timeout=patient(90))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                x, y, cw, ch = (int(v) for v in re.search(r"card (\d+) (\d+) (\d+) (\d+)", r.stdout + r.stderr).groups())
                self.assertTrue(x >= 0 and y >= 0 and x + cw <= w and y + ch <= h,
                                "the approve card (%d wide at %d, %d tall at %d) is cut off on a %dx%d screen: make the card fit that "
                                "screen where the window places it (window/Sources)" % (cw, x, ch, y, w, h))
                drawn = pixels(out)
                for when in ("before", "after"):
                    name = "approve-%s-%d.png" % (when, w)
                    kept = pixels(os.path.join(self.PICTURES, name))
                    self.assertEqual(kept[0] * drawn[1], kept[1] * drawn[0],
                                     "docs/pictures/approve-card-waits/%s is not a %dx%d picture: draw it again with `ghost-window "
                                     "card-render --size %dx%d --at 6`" % (name, w, h, w, h))


# ---------------------------------------------------------------- 2. one memory per project name
class TestProjectKeys(Base):
    KEPT = {"MyApp": "myapp", "My App": "myapp", "shop-tracker": "shop-tracker", "relay_landing 2": "relay_landing2",
            "---": "---", "_": "_", "unknown": "unknown", None: "unknown", "": "unknown", "   ": "unknown"}
    OWN = {"my app!": "myapp", "東京-app": "-app", "cafe\u0301": "cafe"}      # a name the plain key would lose a character of: its own key

    def test_names_with_no_plain_letter_or_digit_get_their_own_key_and_every_other_name_keeps_its_exact_one(self):
        for name, key in self.KEPT.items():
            with self.subTest(name=name):
                self.assertEqual(memory.safe_name(name), key)
        for name, start in self.OWN.items():
            with self.subTest(name=name):
                self.assertRegex(memory.safe_name(name), "^%s~[0-9a-f]{24}$" % re.escape(start))
        names = ["東京", "大阪", "!!!", "???", "🌲", "-!-", "-?-", "東-京", "京-東", "Жю"]
        keys = [memory.safe_name(n) for n in names]
        self.assertEqual(len(set(keys)), len(names), keys)
        for key in keys:
            self.assertRegex(key, r"^id~[0-9a-f]{24}$")                   # "~" is in no key a plain name can make
        self.assertEqual(memory.safe_name("東京 "), memory.safe_name("東京"))
        self.assertEqual(memory.safe_name("МОСКВА"), memory.safe_name("москва"))
        nfc, nfd = unicodedata.normalize("NFC", "서울"), unicodedata.normalize("NFD", "서울")
        self.assertNotEqual(nfc, nfd)
        self.assertEqual(memory.safe_name(nfc), memory.safe_name(nfd))
        other = subprocess.run([sys.executable, "-c", "import sys; from ghost import memory; print(memory.safe_name(sys.argv[1]))", "東京"],
                               cwd=REPO, capture_output=True, text=True, timeout=patient(30),
                               env=dict(os.environ, PYTHONHASHSEED="12345"))
        self.assertEqual(other.stdout.strip(), memory.safe_name("東京"), other.stderr)

    def test_the_old_shared_file_is_left_as_it_is_and_no_longer_read_for_such_a_name(self):
        shared = memory.lean(self.state, "unknown")
        shared.add("Keep the old shared line.", "layout", "rows", general=False)
        shared.save()
        with open(self.state.path("lean/unknown.json"), "rb") as f:
            before = f.read()
        mine = memory.lean(self.state, "東京")
        self.assertEqual(mine.lines, [])
        mine.add("Tokyo keeps cards.", "layout", "cards", general=False)
        mine.save()
        with open(self.state.path("lean/unknown.json"), "rb") as f:
            self.assertEqual(f.read(), before)
        reopened = State(self.state.root)
        self.assertEqual([l["text"] for l in memory.lean(reopened, None).lines], ["Keep the old shared line."])
        self.assertEqual([l["text"] for l in memory.lean(reopened, "東京").lines], ["Tokyo keeps cards."])
        self.assertEqual(memory.lean(reopened, "大阪").lines, [])
        self.assertNotIn("Tokyo keeps cards", page.render(reopened, "大阪"))

    def test_a_rule_learned_in_one_such_project_is_on_its_own_page_only(self):
        """The brief's tests/test_unicode_project_memory.py, with the words as the page prints them: a line with a why is
        printed "rule (why: ...)." so the rule's own full stop is never on the page, whatever the project is called."""
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "rewrite": [], "new": [
            {"scope": "project", "topic": "layout", "stance": "rows", "where": "orders", "area": "layout",
             "text": "Keep orchid orders in rows.", "why": "Fast scanning"}]}
        m = moment(1, [2, 9, 4, 1], project="東京")
        prediction = {"pick": 0, "second": None, "reason": "Test choice", "sure": 40, "line": "none", "pick_id": m["pick_id"],
                      "project": "東京", "descs": ["A", "B", "C", "D"], "order": [0, 1, 2, 3]}
        learn.learn(m, prediction, {"chosen": 1, "ms_to_pick": 15000, "action": "ask"}, "東京", self.state)
        reopened = State(self.state.root)
        self.assertIn("Keep orchid orders in rows (why: Fast scanning).", page.render(reopened, "東京"))
        for other in ("大阪", "Maple", None, "unknown"):
            self.assertNotIn("orchid", page.render(reopened, other), other)
        self.assertEqual(memory.lean(reopened, "大阪").lines, [])
        self.assertEqual(memory.sheet(reopened).lines, [])

    def test_the_seed_record_is_kept_per_name_too(self):
        seed.write_record(self.state, "東京", {"status": "seeded"})
        self.assertEqual(seed.read_record(self.state, "東京")["status"], "seeded")
        self.assertFalse(seed.read_record(self.state, "大阪"))
        self.assertFalse(seed.read_record(self.state, None))


class TestSessionStartHookKey(HermeticCase):
    """The hook's own quick look for a seed record must not find another project's: the stub ghost-fork writes down what it starts."""

    def test_a_record_under_the_old_shared_name_does_not_stop_this_projects_seed(self):
        home, state = os.path.join(self.tmp, "plugin"), os.path.join(self.tmp, "ghost_state")
        pipe = os.path.join(self.tmp, "started")
        os.makedirs(os.path.join(home, "bin"))
        os.makedirs(os.path.join(state, "seeds"))
        os.mkfifo(pipe)
        fd = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)      # both ends held here: the stub never blocks and the wait never sees an end
        self.addCleanup(os.close, fd)
        with open(os.path.join(home, "bin", "ghost-fork"), "w") as f:
            f.write('#!/bin/bash\nprintf \'%%s\\n\' "$*" >> "%s"\n' % pipe)
        os.chmod(os.path.join(home, "bin", "ghost-fork"), 0o755)
        with open(os.path.join(home, "bin", "ghost-page"), "w") as f:      # the hook asks ghost-page for the project's key
            f.write('#!/bin/bash\nexec "%s" "$@"\n' % os.path.join(REPO, "bin", "ghost-page"))
        os.chmod(os.path.join(home, "bin", "ghost-page"), 0o755)
        for name in ("unknown.json", "shop.json", "_migrated-lane10.json"):
            with open(os.path.join(state, "seeds", name), "w") as f:
                f.write("{}")
        env = dict(os.environ, GHOST_AUTOSEED="1", GHOST_STATE=state, GHOST_HOME=home)
        for project in ("shop", "東京"):
            p = subprocess.run(["bash", os.path.join(REPO, "hooks", "session-start.sh")], input=json.dumps({"cwd": self.tmp}),
                               env=dict(env, GHOST_PROJECT=project), capture_output=True, text=True, timeout=patient(10))
            self.assertEqual(p.returncode, 0, p.stderr)
        deadline, started = time.monotonic() + patient(20), b""
        while "東京".encode() not in started:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                break
            started += os.read(fd, 65536)
        started = started.decode()
        self.assertIn("autoseed --project 東京", started, "hooks/session-start.sh took seeds/unknown.json for this project's record: "
                      "the hook must look for the record under the key ghost-page session gives (ghost/memory.safe_name)")
        self.assertNotIn("--project shop", started)                        # a plain name's own record still stops it at the hook


# ---------------------------------------------------------------- 3. one build, one project
class TestBuildsSavedBeforeProjectsWereKeptApart(ForkBase):
    def test_a_record_holding_two_projects_answers_never_passes_the_other_ones_review(self):
        """Before: Cedar approved, then Maple planned the same name, which renamed the record to Maple's with Cedar's answers in it."""
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "cedar-round", "project": "Cedar", "build": "homepage",
                                                "action": "asked", "chosen": None, "done": True, "refine": 1, "ts": 2})
        mixed = {"project": "Maple", "build": "homepage", "plan": {"asks": [], "decided": [], "made": 5},
                 "rounds": [{"round": 1, "action": "done", "fork_id": "cedar-round", "at": 2}],
                 "checks": [{"project": "Cedar", "action": "done", "check_id": "cedar-check", "at": 3}]}
        self.state.write_json("builds/homepage.json", mixed)
        rows = self.state.read_jsonl("forks.jsonl")
        maple = builds.finish(self.state, "Maple", "homepage", rows)
        self.assertEqual((maple["passed"], maple["rounds"]), (False, 0), maple)
        kept = self.state.read_json("builds/homepage.json", {})
        self.assertEqual((kept["rounds"], kept["checks"]), (mixed["rounds"], mixed["checks"]))      # nothing of Cedar's is deleted

    def test_each_project_gets_its_own_rounds_back_from_a_record_that_held_both(self):
        """Before: Birch's first round was in the record when Elm planned the same name, so the record became Elm's with it inside."""
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "birch-1", "project": "Birch", "build": "home",
                                                "action": "asked", "chosen": 0, "refine": 1, "ts": 2})
        birch = {"round": 1, "action": "asked", "chosen": 0, "picked_label": "Wider", "fork_id": "birch-1", "at": 2}
        waiting = {"round": 2, "fork_id": "birch-away", "project": "Birch", "at": 3}
        self.state.write_json("builds/home.json", {"project": "Elm", "build": "home", "plan": {"asks": [], "decided": [], "made": 4},
                                                   "rounds": [birch], "checks": [], "pending": [waiting]})
        self.assertEqual(builds.next_round(builds.load(self.state, "home", "Elm")), 1)
        self.assertEqual(builds.next_round(builds.load(self.state, "home", "Birch")), 3)
        elm = {"round": 1, "action": "asked", "chosen": 1, "picked_label": "Taller", "fork_id": "elm-1", "at": 5}
        for _ in range(2):                                              # Elm saves twice: Birch's part is kept, and kept once
            builds.save(self.state, "home", dict(builds.load(self.state, "home", "Elm"), rounds=[elm]), "Elm")
        self.assertEqual(builds.load(self.state, "home", "Birch")["rounds"], [birch])
        self.assertEqual(sorted(r["fork_id"] for r in self.state.read_json("builds/home.json", {})["rounds"]), ["birch-1", "elm-1"])
        self.assertTrue(builds.settle_pending(self.state, "home", "birch-away", dict(waiting, action="asked", chosen=1), "Birch"))
        reopened = State(self.state.root)
        self.assertEqual([r["fork_id"] for r in builds.load(reopened, "home", "Birch")["rounds"]], ["birch-1", "birch-away"])
        self.assertEqual(builds.load(reopened, "home", "Birch").get("pending"), [])
        self.assertEqual(builds.load(reopened, "home", "Elm")["rounds"], [elm])
        self.assertNotIn("plan", builds.load(reopened, "home", "Birch"))       # the plan stays with the project that made it
        rows = reopened.read_jsonl("forks.jsonl")
        self.assertEqual([builds.finish(reopened, who, "home", rows)["rounds"] for who in ("Birch", "Elm")], [2, 1])

    def test_a_record_no_plan_ever_named_belongs_to_the_project_its_answers_came_from(self):
        for how, rec in (("a check that names its project", {"build": "b", "rounds": [], "checks": [
                              {"project": "Cedar", "action": "done", "check_id": "c1", "at": 3}]}),
                         ("a round whose card is Cedar's in the fork log", {"build": "b", "checks": [], "rounds": [
                              {"round": 1, "action": "done", "fork_id": "cedar-card", "at": 3}]})):
            with self.subTest(how=how):
                state = self.fresh_state(how.split()[1])
                state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "cedar-card", "project": "Cedar", "build": "b"})
                state.write_json("builds/b.json", rec)
                builds.plan(state, "Maple", "b")
                rows = state.read_jsonl("forks.jsonl")
                self.assertFalse(builds.finish(state, "Maple", "b", rows)["passed"])
                self.assertTrue(builds.finish(state, "Cedar", "b", rows)["passed"])
                self.assertEqual(state.read_json("builds/b.json", {})["project"], "Cedar")

    def test_a_record_with_no_answers_and_no_owner_goes_to_the_first_project_that_writes_it(self):
        self.state.write_json("builds/b.json", {"build": "b", "rounds": [], "checks": []})
        builds.plan(self.state, "Maple", "b")
        self.assertEqual(self.state.read_json("builds/b.json", {})["project"], "Maple")
        builds.plan(self.state, "Cedar", "b")
        self.assertEqual(self.state.read_json("builds/b.json", {})["project"], "Maple")
        self.assertEqual(builds.load(self.state, "b", "Cedar")["project"], "Cedar")


class TestOneBuildOneProject(ForkBase):
    def test_the_closing_review_put_off_in_one_project_is_not_on_the_others_build(self):
        for project in ("Cedar", "Maple"):
            builds.plan(self.state, project, "home")
        with mock.patch.object(cardcheck, "check", return_value=None):
            out = fork.satisfied("Maple", self.files[0], self.state, "home", runner=FakeWindow({"away": True}))
        self.assertEqual(out["action"], "away")
        self.assertEqual(len(builds.load(self.state, "home", "Maple")["put_off"]), 1)
        self.assertNotIn("put_off", builds.load(self.state, "home", "Cedar"))

    def test_the_same_project_typed_another_way_is_the_same_build_and_a_long_name_still_saves(self):
        builds.plan(self.state, "My App", "home")
        builds.record_check(self.state, "home", {"action": "done", "at": 1}, "myapp")
        self.assertTrue(builds.finish(self.state, "MyApp", "home", [])["passed"])
        long_a, long_b, build = "a" * 199 + "1", "a" * 199 + "2", "b" * 80
        for project in ("first", long_a, long_b):
            builds.plan(self.state, project, build)
        builds.record_check(self.state, build, {"action": "done", "at": 1}, long_a)
        self.assertTrue(builds.finish(self.state, long_a, build, [])["passed"])
        self.assertFalse(builds.finish(self.state, long_b, build, [])["passed"])
        self.assertLessEqual(max(len(n) for n in os.listdir(self.state.path("builds"))), 200)

    def test_reused_and_decided_ask_which_project_when_two_have_the_build(self):
        for project in ("Cedar", "Maple"):
            builds.plan(self.state, project, "home")
        src = decisions.said(self.state, "Maple", "Headings stay in sentence case on every page", build="earlier")["id"]
        with self.assertRaises(ValueError) as e:
            decisions.reused(self.state, "home", "headlines", src)
        self.assertIn("pass --project", str(e.exception))
        self.assertIn("Cedar", str(e.exception))
        self.assertIn("Maple", str(e.exception))
        out = cli(self.state, "reused", "--build", "home", "--project", "Maple", "--fork", "headlines", "--from", src)
        self.assertEqual(out["carried"], 1)
        self.assertEqual([e["fork"] for e in builds.load(self.state, "home", "Maple")["reused"]], ["headlines"])
        self.assertNotIn("reused", builds.load(self.state, "home", "Cedar"))
        with self.assertRaises(ValueError):
            decisions.said(self.state, None, "Headings go back to title case on this page", build="home", changes="headlines")
        decisions.said(self.state, "Maple", "Headings go back to title case on this page", build="home", changes="headlines")
        self.assertTrue(builds.load(self.state, "home", "Maple")["reused"][0]["changed"])
        builds.plan(self.state, "Maple", "only-maple")                     # one project on the build: found without --project, as before
        self.assertEqual(decisions.reused(self.state, "only-maple", "headlines", src)["carried"], 1)
        with self.assertRaises(ValueError) as e:
            decisions.reused(self.state, "never-planned", "headlines", src)
        self.assertIn("has no plan", str(e.exception))

    def test_every_build_record_call_in_the_product_says_whose_build_it_is(self):
        """A call without the project reads the plain record, whoever holds it: fine for a tool that knows there is one project,
        wrong anywhere in ghost/. Fix a hit by passing the project the caller already has (the job's, the row's, the command's)."""
        names = {"load": 3, "save": 4, "record_round": 4, "record_check": 4, "record_pending": 4, "record_put_off": 4,
                 "record_loop": 4, "settle_pending": 5}
        missing = []
        for path in sorted(glob.glob(os.path.join(REPO, "ghost", "*.py"))):
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                fn = node.func if isinstance(node, ast.Call) else None
                if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id in ("builds", "builds_mod") \
                        and fn.attr in names and len(node.args) < names[fn.attr] and not any(k.arg == "project" for k in node.keywords):
                    missing.append("%s:%d builds.%s" % (os.path.basename(path), node.lineno, fn.attr))
        self.assertEqual(missing, [], "pass the project as the last argument of each of these calls")


# ---------------------------------------------------------------- 4. a saved answer beats "unanswered"
class TestSavedAnswerWins(ForkBase):
    def deferred(self, build="home"):
        if build:
            builds.plan(self.state, "Maple", build)
        with mock.patch.object(cardcheck, "check", return_value=None):
            out = fork.ask("Maple", "Which heading?", self.files[:2], self.state, runner=FakeWindow({"away": True}), build=build)
        job = self.state.read_json("later/%s.json" % out["later"], None)
        other = 1 - out["chosen"]
        return out["later"], other, click_at(job["order"].index(other), cards=2, note="Use the other heading.")

    def test_stopped_after_the_click_reached_the_fork_log_the_answer_still_reaches_the_agent_once(self):
        fid, other, click = self.deferred()
        nobody = self.deferred()[0]                                         # a second card nobody answers: it must still close
        with self.state.open_private(self.state.path("later/%s.result.json" % nobody)) as f:
            f.write("{not json")                                           # an answer file that does not read is no answer
        with stop_after(self.state, "append_jsonl", lambda rel, row: rel == fork.FORKS and row.get("fork_id") == fid):
            with self.assertRaises(Stopped):
                fork.run_later(self.state, fid, runner=FakeWindow(click))
        reopened = State(self.state.root)
        self.assertIsNone(reopened.read_json("later/%s.result.json" % fid, None))       # stopped before the answer was published
        self.assertEqual([w["fork_id"] for w in fork.waiting_list(reopened)], [fid, nobody])
        fin = cli(reopened, "finish", "--project", "Maple", "--build", "home")
        self.assertEqual([c["fork_id"] for c in fin["unanswered"]], [nobody])
        self.assertEqual(fork.later_status(reopened, [nobody])["picks"][0]["action"], "unanswered")
        res, = fork.later_status(reopened, [fid])["picks"]
        self.assertEqual((res["action"], res["chosen"], res["chosen_path"], res["note"], res["change"]),
                         ("asked", other, self.files[other], "Use the other heading.", True))
        self.assertEqual(fork.waiting_list(reopened), [])
        again = FakeWindow(click_at(0, cards=2))
        self.assertEqual(fork.run_later(reopened, fid, runner=again), "gone")
        self.assertEqual(again.calls, 0)
        self.assertEqual(len([r for r in reopened.read_jsonl("forks.jsonl") if r.get("fork_id") == fid]), 1)

    def test_the_agent_that_asks_for_its_answer_gets_it_without_waiting_for_finish_or_a_new_worker(self):
        fid, other, click = self.deferred(build=None)
        with stop_after(self.state, "append_jsonl", lambda rel, row: rel == fork.FORKS and row.get("fork_id") == fid):
            with self.assertRaises(Stopped):
                fork.run_later(self.state, fid, runner=FakeWindow(click))
        got = cli(State(self.state.root), "later", "--fork-id", fid)
        self.assertEqual(got["waiting"], [])
        self.assertEqual([(p["action"], p["chosen"], p["note"]) for p in got["picks"]], [("asked", other, "Use the other heading.")])
        self.assertNotIn("again", got["picks"][0])
        self.assertTrue(cli(self.state, "later", "--fork-id", fid)["picks"][0]["again"])

    def test_a_restarted_worker_never_shows_an_answered_card_again(self):
        for stop_at in ("the click's fork row", "the published answer"):
            with self.subTest(stop_at=stop_at):
                self.fresh_state(stop_at.split()[-1])
                fid, other, click = self.deferred(build=None)
                result = "later/%s.result.json" % fid
                cut = stop_after(self.state, "append_jsonl", lambda rel, row: rel == fork.FORKS and row.get("fork_id") == fid) \
                    if "row" in stop_at else stop_after(self.state, "write_json", lambda rel, value: rel == result)
                with cut, self.assertRaises(Stopped):
                    fork.run_later(self.state, fid, runner=FakeWindow(click))
                again = FakeWindow(click_at(0, cards=2, note="A second, different answer."))
                self.assertEqual(fork.run_later(self.state, fid, runner=again), "picked")
                self.assertEqual(again.calls, 0, "the person was asked a question they had already answered")
                res, = fork.later_status(self.state, [fid])["picks"]
                self.assertEqual((res["chosen"], res["note"]), (other, "Use the other heading."))
                self.assertFalse(os.path.exists(self.state.path("later/%s.json" % fid)))
                self.assertEqual(fork._waiting_changed(self.state), 0)
                listing = fork.later_status(self.state)
                self.assertEqual((listing["waiting"], [a["fork_id"] for a in listing["arrived"]]), ([], [fid]))

    def test_a_late_refine_round_is_recorded_once_when_the_worker_stops_before_publishing(self):
        builds.plan(self.state, "Maple", "home")
        with mock.patch.object(cardcheck, "check", return_value=None):
            away = fork.refine("Maple", self.files[0], self.files[1:3], ["Bigger heading", "Smaller footer"], self.state, "home",
                               runner=FakeWindow({"away": True}))
        fid = away["later"]
        job = self.state.read_json("later/%s.json" % fid, None)
        click = click_at(job["order"].index(1), cards=2)
        with mock.patch.object(self.state, "write_json", side_effect=self.refuse(self.state.write_json, "later/%s.result.json" % fid)):
            with self.assertRaises(Stopped):
                fork.run_later(self.state, fid, runner=FakeWindow(click))
        self.assertEqual([r["fork_id"] for r in builds.load(self.state, "home", "Maple")["rounds"]], [fid])
        self.assertEqual(fork.close_build_later(self.state, "Maple", "home"), [])
        res, = fork.later_status(self.state, [fid])["picks"]
        self.assertEqual((res["action"], res["chosen"]), ("asked", 1))
        rec = builds.load(self.state, "home", "Maple")
        self.assertEqual([(r["fork_id"], r["picked_label"]) for r in rec["rounds"]], [(fid, "Smaller footer")])
        self.assertEqual(rec.get("pending") or [], [])

    @staticmethod
    def refuse(real, result):
        def write(rel, value):
            if rel == result:
                raise Stopped()                          # gone before the answer file was written
            return real(rel, value)
        return write


class TestSavedLoopBackWins(CardBase):
    def test_a_late_loop_back_answer_is_kept_once_when_the_worker_stops_before_publishing(self):
        builds.plan(self.state, "shop", "home")
        away = fork.loopback("shop", "Widened the card", self.state, self.png, item="width", build="home",
                             runner=FakeWindow({"chosen": None, "later": True}))
        fid, result = away["fork_id"], "later/%s.result.json" % away["fork_id"]
        with mock.patch.object(self.state, "write_json", side_effect=TestSavedAnswerWins.refuse(self.state.write_json, result)):
            with self.assertRaises(Stopped):
                fork.run_later(self.state, fid, runner=FakeWindow(click_at(0, cards=2, note="Still too narrow.")))
        fin = cli(self.state, "finish", "--project", "shop", "--build", "home")
        self.assertNotIn("unanswered", fin)
        res, = fork.later_status(self.state, [fid])["picks"]
        self.assertEqual((res["action"], res["pick"], res["closed"], res["note"], res["round"]),
                         ("asked", "Not yet", False, "Still too narrow.", 1))
        mine = [l for l in builds.load(self.state, "home", "shop")["loops"] if l.get("fork_id") == fid]
        self.assertEqual([(l["pick"], bool(l.get("unanswered"))) for l in mine], [("Not yet", False)])
