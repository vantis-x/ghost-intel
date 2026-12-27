"""Lane 12: one queue for every terminal and project. Real `ghost-fork` processes, the robot picker (scripts/robot-picker.py) as the
window, a fake model: never a real window on screen.

  1. four agents on two projects ask at overlapping times: all answered in arrival order, none errors or decides alone, one picker at a time
  2. each picker carries its project and "N more waiting" with the next projects' names, right at every step
  3. the person walks away: waiting agents (and the one whose picker is open) get "away" with a guess marked unsure, and the pick that
     arrives later comes back as a change to apply
  4. "Decide later" gives the same "away" at once
  5. two waiting asks of one project are shown back to back, before the next project
  6. a killed waiting agent leaves the queue cleanly; a crashed picker frees the next one
"""
import json, os, re, signal, subprocess, sys, time, unittest

from tests.support import REPO, HeldPicker, HermeticCase, page, patient, patient_list
from ghost import fork, window
from ghost.state import State

STUB = ("from ghost import llm, see\nfrom tests import support\n"
        "llm.call = support.FakeModel()\nsee.render_png = support.fake_render\nllm.call_cap = None\n")
ROBOT = os.path.join(REPO, "scripts", "robot-picker.py")
TICKET = re.compile(r"^\d{12}\.json$")


class QueueCase(HeldPicker, HermeticCase):
    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        self.state_dir = os.path.join(self.tmp, "ghost_state")
        stub = os.path.join(self.tmp, "stub")
        os.makedirs(stub)
        with open(os.path.join(stub, "sitecustomize.py"), "w") as f:
            f.write(STUB)
        self.log = os.path.join(self.tmp, "robot.jsonl")
        self.opens = os.path.join(self.tmp, "opens.txt")
        self.home = os.path.join(self.tmp, "home")
        self.env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        self.env.update(HOME=self.home, TMPDIR=self.tmp, PYTHONPATH=stub, WARMER_CHROME="/usr/bin/false", PYTHONDONTWRITEBYTECODE="1",
                        GHOST_SHOW_CMD="%s %s show" % (sys.executable, ROBOT), GHOST_STATE=self.state_dir,
                        GHOST_ROBOT_LOG=self.log, GHOST_ROBOT_OPENS=self.opens, GHOST_AWAY="60")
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
        self.wait_for(lambda: not self._later_jobs(), 30)      # no background step outlives the test's temp folder

    def _later_jobs(self):
        d = os.path.join(self.state_dir, "later")
        return [n for n in os.listdir(d) if n.endswith(".json") and not n.endswith(".result.json")] if os.path.isdir(d) else []

    def start(self, project, question):
        p = subprocess.Popen([os.path.join(REPO, "bin", "ghost-fork"), "ask", "--project", project, "--question", question,
                              "--options", "a.html", "b.html"], cwd=self.work, env=self.env, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        p.t0 = time.monotonic()
        self.procs.append(p)
        return p

    def finish(self, p, timeout=60):
        out, err = p.communicate(timeout=patient(timeout))
        p.seconds = time.monotonic() - p.t0
        return p.returncode, (json.loads(out) if out.strip() else {"stderr": err})

    def run_bin(self, *args):
        p = subprocess.run([os.path.join(REPO, "bin", "ghost-fork")] + list(args), cwd=self.work, env=self.env, capture_output=True,
                           text=True, timeout=patient(60))
        return json.loads(p.stdout)

    def wait_for(self, cond, timeout=30):
        deadline = time.monotonic() + patient(timeout)
        while time.monotonic() < deadline:
            if cond():
                return True
            time.sleep(0.05)
        return False

    def queue(self):
        d = os.path.join(self.home, "Library", "Caches", "ghost-intel", "queue")
        return sorted(n for n in os.listdir(d) if TICKET.match(n)) if os.path.isdir(d) else []

    def opened(self):
        if not os.path.exists(self.opens):
            return 0
        with open(self.opens) as f:
            return len([l for l in f if l.strip()])

    def rows(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return [json.loads(l) for l in f if l.strip()]

    def first(self, project, question):
        """Start the ask the others will wait behind. Its picker stays open, the robot person at it, until go()."""
        self.hold_picker()
        p = self.start(project, question)
        self.assertTrue(self.wait_for(lambda: self.opened() == 1), "the first picker never opened: read the ask's own error with "
                        "self.finish(p), and check GHOST_SHOW_CMD still points at scripts/robot-picker.py")
        self._held = (p, time.monotonic())
        return p

    def go(self):
        """The person at the first picker is free to answer, or to walk away: its think time and the away clock start now."""
        p, since = self._held
        p.t0 += time.monotonic() - since                 # the time this test held the picker is not the agent waiting on the person
        self.let_go()

    def arrive(self, project, question, waiting):
        """Start an ask and wait until it is really in the queue (its own ticket is there), so arrival order is the order of these calls."""
        p = self.start(project, question)
        here = lambda: self.in_queue(p) and len(self.queue()) >= waiting
        self.assertTrue(self.wait_for(lambda: here() or p.poll() is not None) and here(),
                        "ask %s never waited in the queue: the picker ahead of it has to be open when it arrives. Start that one "
                        "with self.first() and call self.go() only after this ask has arrived, never a think time" % question)
        return p

    def assert_one_at_a_time(self, rows):
        rows = sorted(rows, key=lambda r: r["opened_at"])
        for a, b in zip(rows, rows[1:]):
            self.assertGreaterEqual(b["opened_at"], a["closed_at"] - 0.001, "two pickers were open at once: %s and %s" % (a["question"], b["question"]))


class TestOrder(QueueCase):
    def test_1_four_agents_two_projects_answered_in_arrival_order_one_picker_at_a_time(self):
        self.env["GHOST_ROBOT_DELAY"] = patient_list("0.3")
        first = self.first("shop", "shop 1")
        rest = [self.arrive("shop", "shop 2", 1), self.arrive("blog", "blog 1", 2), self.arrive("blog", "blog 2", 3)]
        self.go()
        outs = [self.finish(p) for p in [first] + rest]
        for code, out in outs:
            self.assertEqual(code, 0, out)
            self.assertEqual(out["action"], "asked", out)            # nobody errored, nobody decided alone because of waiting
        rows = self.rows()
        self.assertEqual([r["question"] for r in rows], ["shop 1", "shop 2", "blog 1", "blog 2"])
        self.assertEqual([r["fork_id"] for r in rows], [o["fork_id"] for _, o in outs])
        self.assertEqual(self.opened(), 4)
        self.assert_one_at_a_time(rows)
        self.assertEqual(self.queue(), [])

    def test_2_and_5_project_name_waiting_count_next_names_and_batching(self):
        self.env["GHOST_ROBOT_DELAY"] = patient_list("0.3")
        first = self.first("shop", "shop 1")
        rest = [self.arrive("blog", "blog 1", 1), self.arrive("shop", "shop 2", 2), self.arrive("docs", "docs 1", 3)]
        self.go()
        for p in [first] + rest:
            code, out = self.finish(p)
            self.assertEqual((code, out["action"]), (0, "asked"), out)
        rows = self.rows()
        # 5: the second shop ask jumps the blog ask that came before it, because shop is on screen: back to back
        self.assertEqual([r["question"] for r in rows], ["shop 1", "shop 2", "blog 1", "docs 1"])
        self.assertEqual([r["project"] for r in rows], ["shop", "shop", "blog", "docs"])
        # 2: the count and the next projects, as each picker opened
        self.assertEqual([(r["queue"]["waiting"], r["queue"]["next"]) for r in rows],
                         [(0, []), (2, ["blog", "docs"]), (1, ["docs"]), (0, [])])
        self.assert_one_at_a_time(rows)

    def test_5_batching_stops_after_three_in_a_row_when_another_project_waits(self):
        self.env["GHOST_ROBOT_DELAY"] = patient_list("0.2")
        first = self.first("shop", "shop 1")
        rest = [self.arrive("blog", "blog 1", 1)] + [self.arrive("shop", "shop %d" % i, i) for i in (2, 3, 4)]
        self.go()
        for p in [first] + rest:
            self.assertEqual(self.finish(p)[1]["action"], "asked")
        self.assertEqual([r["question"] for r in self.rows()], ["shop 1", "shop 2", "shop 3", "blog 1", "shop 4"])
        # the Next line on the third shop in a row names blog first: that is what really comes next (review #6)
        self.assertEqual([r["queue"]["next"] for r in self.rows()][:4], [[], ["shop", "blog"], ["blog", "shop"], ["shop"]])


class TestAway(QueueCase):
    def test_3_away_answers_at_once_with_an_unsure_guess_and_the_later_pick_comes_back_as_a_change(self):
        self.env.update(GHOST_AWAY="%g" % patient(1.5), GHOST_ROBOT_DELAY=patient_list("30,30,0"), GHOST_ROBOT_PICK="0,0,other,guess")   # one late pick differs from the guess, one keeps it
        a = self.first("shop", "shop 1")
        b = self.arrive("blog", "blog 1", 1)
        self.go()                                            # the person walks away with both asks in
        outs = {}
        for p, name in ((a, "shop"), (b, "blog")):
            code, out = self.finish(p)
            self.assertEqual(code, 0, out)
            self.assertEqual(out["action"], "away", out)
            self.assertTrue(out["unsure"])
            self.assertIn(out["chosen"], (0, 1))
            self.assertTrue(out["chosen_path"].endswith(("a.html", "b.html")))
            self.assertIn("ghost-fork later --fork-id %s" % out["fork_id"], out["why"])
            self.assertLess(p.seconds, 15, "the agent waited for the person instead of going on")
            outs[name] = out
        # lane 20b review: the second ask opened its own picker (it is never skipped); both cards then wait, held, until he opens
        # them from the pill: `ghost-fork waiting --open`, and the robot answers each
        self.assertEqual(self.opened(), 2)
        self.assertEqual(len(self.run_bin("waiting")["waiting"]), 2)
        self.run_bin("waiting", "--open")
        st = State(self.state_dir)
        self.assertTrue(self.wait_for(lambda: not self._later_jobs(), 60), "the deferred asks were never shown again")
        self.assertEqual(self.opened(), 4)                   # each ask's own picker, then each waiting card once
        self.assert_one_at_a_time(self.rows())
        got = {}
        listed = self.run_bin("later", "--project", "shop")
        self.assertEqual(listed["picks"], [])                # no fork id: nothing is handed out, it only lists
        self.assertEqual([a["fork_id"] for a in listed["arrived"]], [outs["shop"]["fork_id"]])
        for name in ("shop", "blog"):
            res = self.run_bin("later", "--fork-id", outs[name]["fork_id"])
            self.assertEqual(res["action"], "later")
            self.assertEqual(len(res["picks"]), 1, res)
            got[name] = pick = res["picks"][0]
            self.assertEqual(pick["fork_id"], outs[name]["fork_id"])
            self.assertEqual(pick["guess"], outs[name]["chosen"])
            self.assertEqual(pick["change"], pick["chosen"] != pick["guess"])
            self.assertIn("apply" if pick["change"] else "kept", pick["why"])
            self.assertIn(pick["chosen"], (0, 1))
            again = self.run_bin("later", "--fork-id", outs[name]["fork_id"])["picks"]
            self.assertEqual([(p["chosen"], p.get("again")) for p in again], [(pick["chosen"], True)])   # still yours, marked again
        # both paths really ran (review #7): one pick is a change to apply, the other keeps the guess
        self.assertEqual(sorted(p["change"] for p in got.values()), [False, True], got)
        changed = next(p for p in got.values() if p["change"])
        self.assertNotEqual(changed["chosen"], changed["guess"])
        self.assertIn("apply", changed["why"])
        rows = {r["fork_id"]: r for r in st.read_jsonl("forks.jsonl") if r.get("event") == "fork"}
        for name, out in outs.items():
            row = rows[out["fork_id"]]
            self.assertTrue(row["late"])
            self.assertEqual(row["chosen"], got[name]["chosen"])
            self.assertEqual(row["guessed"], out["chosen"])
        self.assertTrue(self.wait_for(lambda: len([r for r in st.read_jsonl("record.jsonl") if r.get("pick_id")]) >= 2, 60),
                        "the late picks were not learned")

    def test_4_decide_later_answers_at_once_and_the_pick_goes_only_to_the_agent_that_asked(self):
        self.env.update(GHOST_LATER_REST="0.5", GHOST_ROBOT_PICK="later,1,0")
        code, out = self.finish(self.start("shop", "shop 1"))           # terminal A
        self.assertEqual((code, out["action"]), (0, "away"), out)
        self.assertTrue(out["unsure"])
        self.assertIn("Decide later", out["why"])
        self.assertTrue(self.wait_for(lambda: not self._later_jobs(), 30))
        self.assertEqual(self.opened(), 2)
        rows = self.rows()
        self.assertTrue(rows[0]["later"])
        self.assertGreaterEqual(rows[1]["opened_at"] - rows[0]["closed_at"], 0.5)      # it rested before it came back
        code, nxt = self.finish(self.start("shop", "shop 2"))           # terminal B, same project, asks next
        self.assertEqual(nxt["action"], "asked")
        self.assertNotIn("later_picks", nxt)                             # B never gets A's pick
        self.assertEqual(self.run_bin("later", "--fork-id", nxt["fork_id"])["picks"], [])
        mine = self.run_bin("later", "--fork-id", out["fork_id"])        # A still gets it
        self.assertEqual([p["fork_id"] for p in mine["picks"]], [out["fork_id"]])
        self.assertEqual(self.run_bin("later", "--fork-id", "../x")["action"], "error")

    def test_2_typing_a_note_for_longer_than_the_away_limit_keeps_the_picker_and_the_note(self):
        self.env.update(GHOST_AWAY="%g" % patient(1.5), GHOST_ROBOT_DELAY=patient_list("4"), GHOST_ROBOT_TYPE="make the button bolder")
        code, out = self.finish(self.start("shop", "shop 1"))
        self.assertEqual((code, out["action"]), (0, "asked"), out)       # never killed for "away" while keys are pressed
        self.assertEqual(out["note"], "make the button bolder")
        self.assertEqual(self.opened(), 1)
        self.assertFalse(self._later_jobs())

    def test_away_a_deferred_picker_does_not_restart_the_clock_while_the_person_is_gone(self):
        # lane 20b review (replaces review #2): one timeout never hides the next card. The timed-out card is held (it never pops back
        # by itself), and a new live ask, of this project or another, opens its own picker and waits its full wait.
        self.env.update(GHOST_AWAY="%g" % patient(2), GHOST_ROBOT_DELAY=patient_list("30,30,0,0"))
        code, out = self.finish(self.start("shop", "shop 1"))
        self.assertEqual(out["action"], "away", out)
        time.sleep(patient(1))
        self.assertEqual(self.opened(), 1, "the timed-out card popped straight back up")
        for i, project in enumerate(("blog", "shop")):
            b = self.start(project, project + " 2")
            code, nxt = self.finish(b)
            self.assertEqual(self.opened(), 2 + i, "the new ask skipped its window")
            self.assertIn(nxt["action"], ("away", "asked"), nxt)      # shown: answered by the robot, or waited its full wait
            if nxt["action"] == "away":
                self.assertGreaterEqual(b.seconds, 1.8, "the new ask did not wait its full wait")
        self.assertEqual(self.opened(), 3, "every new ask opened its own picker")
        self.run_bin("waiting", "--open")
        self.assertTrue(self.wait_for(lambda: not self._later_jobs(), 60))

    def test_a_later_ask_never_jumps_an_agent_that_is_waiting(self):
        self.env.update(GHOST_LATER_REST="0", GHOST_ROBOT_PICK="later,0", GHOST_ROBOT_DELAY=patient_list("0.6,0.6"))
        a = self.first("shop", "shop 1")
        b = self.arrive("blog", "blog 1", 1)
        self.go()
        self.assertEqual(self.finish(a)[1]["action"], "away")
        self.assertEqual(self.finish(b)[1]["action"], "asked")
        self.assertTrue(self.wait_for(lambda: not self._later_jobs(), 30))
        self.assertEqual([r["question"] for r in self.rows()], ["shop 1", "blog 1", "shop 1"])


class TestCleanExits(QueueCase):
    def test_6_a_killed_waiting_agent_leaves_the_queue(self):
        a = self.first("shop", "shop 1")
        b = self.arrive("blog", "blog 1", 1)
        b.send_signal(signal.SIGKILL)
        b.wait()
        c = self.arrive("docs", "docs 1", 1)
        self.go()
        self.assertEqual(self.finish(a)[1]["action"], "asked")
        self.assertEqual(self.finish(c)[1]["action"], "asked")
        self.assertEqual([r["question"] for r in self.rows()], ["shop 1", "docs 1"])
        self.assertEqual(self.queue(), [])

    def test_6_a_crashed_picker_frees_the_next_one(self):
        self.env["GHOST_ROBOT_PICK"] = "crash,0"
        a = self.first("shop", "shop 1")
        b = self.arrive("blog", "blog 1", 1)
        self.go()                                            # the picker crashes with the second ask waiting behind it
        code, out = self.finish(a)
        self.assertEqual((code, out["action"]), (1, "error"))
        self.assertIn("window failed", out["error"])
        code, out = self.finish(b)
        self.assertEqual((code, out["action"]), (0, "asked"), out)
        self.assertLess(b.seconds, 10)
        self.assertEqual(self.queue(), [])


class TestWindowTree(HermeticCase):
    def test_4_away_stops_the_whole_window_tree_not_just_a_wrapper(self):
        tmp = os.path.realpath(self.tmp)
        pidfile = os.path.join(tmp, "window.pid")
        wrapper = os.path.join(tmp, "launcher.sh")
        with open(wrapper, "w") as f:                                    # a launcher: the "real window" is its child and inherits the lock fd
            f.write("%s -c 'import time; time.sleep(60)' &\necho $! > %s\nwait\n" % (sys.executable, pidfile))
        moment = os.path.join(tmp, "m.json")
        with open(moment, "w") as f:
            json.dump({"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "a"}, {"html": "b"}]}, f)
        os.environ.update(GHOST_AWAY="1", GHOST_SHOW_CMD="sh %s" % wrapper)
        t = time.monotonic()
        self.assertEqual(fork.default_runner(moment, 30), {"away": True, "open": True})
        self.assertLess(time.monotonic() - t, 10)
        with open(pidfile) as f:
            pid = int(f.read())
        deadline = time.monotonic() + patient(5)
        alive = True
        while alive and time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
                time.sleep(0.05)
            except ProcessLookupError:
                alive = False
        self.assertFalse(alive, "the real window under the launcher lived on")
        self.assertFalse(window.picker_busy(), "the picker lock is still held: the queue would stay blocked")


class TestInterruptClosesThePicker(HermeticCase):
    """Commander check: the window runs in its own process group, so Ctrl-C on the agent no longer reached it. Whatever stops the
    agent (Ctrl-C to its group, SIGTERM, SIGHUP) must close the window it opened, and free the picker."""

    def run_and_stop(self, how):
        tmp = os.path.realpath(self.tmp)
        pidfile = os.path.join(tmp, "window-%s.pid" % how)
        win = os.path.join(tmp, "win.sh")
        with open(win, "w") as f:
            f.write("echo $$ > %s\nexec %s -c 'import time; time.sleep(120)'\n" % (pidfile, sys.executable))
        moment = os.path.join(tmp, "m.json")
        with open(moment, "w") as f:
            json.dump({"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "a"}, {"html": "b"}]}, f)
        env = dict(os.environ, GHOST_AWAY="600", GHOST_SHOW_CMD="sh %s" % win, PYTHONPATH=REPO)
        agent = subprocess.Popen([sys.executable, "-c", "from ghost import fork; fork.default_runner(%r, 300)" % moment],
                                 env=env, cwd=REPO, start_new_session=True,           # its own group, like a terminal's foreground job
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: agent.poll() is None and agent.kill())
        deadline = time.monotonic() + patient(20)
        while not os.path.exists(pidfile) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(os.path.exists(pidfile), "the window never started")
        time.sleep(patient(0.3))
        with open(pidfile) as f:
            pid = int(f.read())
        if how == "ctrl-c":
            os.killpg(agent.pid, signal.SIGINT)                          # what the terminal sends: the agent's whole group
        else:
            agent.send_signal({"term": signal.SIGTERM, "hup": signal.SIGHUP}[how])
        agent.wait(timeout=patient(20))
        deadline, alive = time.monotonic() + patient(5), True
        while alive and time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
                time.sleep(0.05)
            except ProcessLookupError:
                alive = False
        if alive:
            os.kill(pid, signal.SIGKILL)
        self.assertFalse(alive, "%s on the agent left its window open" % how)
        self.assertFalse(window.picker_busy(), "%s on the agent left the picker lock held" % how)
        return agent.returncode

    def test_ctrl_c_on_the_agent_closes_its_window(self):
        self.assertNotEqual(self.run_and_stop("ctrl-c"), 0)

    def test_sigterm_on_the_agent_closes_its_window_and_still_ends_it_as_terminated(self):
        self.assertEqual(self.run_and_stop("term"), -signal.SIGTERM)

    def test_sighup_on_the_agent_closes_its_window(self):
        self.assertEqual(self.run_and_stop("hup"), -signal.SIGHUP)


class TestShowOrder(unittest.TestCase):
    def t(self, seq, project, kind="live", not_before=0):
        return {"seq": seq, "project": project, "kind": kind, "not_before": not_before}

    def test_live_first_then_batched_by_the_project_on_screen_then_arrival(self):
        w = [self.t(1, "b"), self.t(2, "a", "later"), self.t(3, "a"), self.t(4, "c"), self.t(5, "b"), self.t(6, "z", "later", 10 ** 12)]
        order = window.show_order(w, {"project": "a", "run": 1}, now=1000)
        self.assertEqual([t["seq"] for t in order], [3, 1, 5, 4, 2])            # z rests: not shown, not counted
        self.assertEqual(window.queue_info(order[1:]), {"waiting": 4, "next": ["b", "c", "a"]})
        order = window.show_order(w, {"project": "a", "run": window.BATCH_MAX}, now=1000)
        self.assertEqual([t["seq"] for t in order], [1, 5, 4, 3, 2])            # a has had its run: every other project goes first

    def test_a_project_that_had_its_run_goes_behind_the_others_even_when_it_came_first(self):
        # review #6: shop came first AND has had 3 in a row: blog goes now
        order = window.show_order([self.t(4, "shop"), self.t(5, "blog")], {"project": "shop", "run": window.BATCH_MAX}, now=1000)
        self.assertEqual([t["project"] for t in order], ["blog", "shop"])


class TestAwayThenNext(HermeticCase):
    def test_1_after_a_picker_closes_for_away_the_next_ask_goes_on_without_opening_one(self):
        # lane 20b review (replaces review #1): after a picker closes for away, the next ask still opens its OWN picker and waits its
        # full wait: the away mark never makes a live ask skip its window
        tmp = os.path.realpath(self.tmp)
        opened = os.path.join(tmp, "opened.txt")
        win = os.path.join(tmp, "win.sh")
        with open(win, "w") as f:                                        # a window nobody touches: it never answers
            f.write("echo x >> %s\nexec %s -c 'import time; time.sleep(60)'\n" % (opened, sys.executable))
        moment = os.path.join(tmp, "m.json")
        with open(moment, "w") as f:
            json.dump({"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "a"}, {"html": "b"}]}, f)
        os.environ.update(GHOST_AWAY="1", GHOST_SHOW_CMD="sh %s" % win)
        self.assertEqual(fork.default_runner(moment, 30), {"away": True, "open": True})
        t = time.monotonic()
        self.assertEqual(fork.default_runner(moment, 30), {"away": True, "open": True})
        self.assertGreaterEqual(time.monotonic() - t, 0.9, "the next ask skipped its window")
        with open(opened) as f:
            self.assertEqual(len(f.read().split()), 2, "the next ask never opened its own picker")
        window._touch()                                                  # the person is back (the mouse moved on a picker)
        os.environ["GHOST_SHOW_CMD"] = "%s -c 'print(\"{\\\"chosen\\\": 1}\")'" % sys.executable
        self.assertEqual(fork.default_runner(moment, 30), {"chosen": 1})


class TestAwayCheckUnderTheLock(HermeticCase):
    def test_3_a_waiting_ask_looks_at_the_picker_only_while_it_holds_the_queue_lock(self):
        # review #3: looked at outside the lock, a waiting ask can see a picker another ask JUST took, before its clock restarted
        import fcntl, threading
        from unittest import mock
        os.makedirs(window.queue_dir(), exist_ok=True)
        pfd = os.open(os.path.join(window.cache_root(), "picker.lock"), os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(pfd, fcntl.LOCK_EX)                                  # a picker is up and fresh: the ask waits
        window._touch()
        seen, real = [], window.picker_busy

        def held():
            fd = os.open(os.path.join(window.cache_root(), "queue.lock"), os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return False
            except OSError:
                return True
            finally:
                os.close(fd)

        def busy():
            seen.append(held())
            return real()
        threading.Timer(0.4, lambda: os.close(pfd)).start()
        with mock.patch.object(window, "picker_busy", busy):
            with window.turn("shop", "f1", away=90) as (fd, info):
                self.assertIsNotNone(fd)
        self.assertTrue(seen, "the waiting ask never looked at the picker")
        self.assertTrue(all(seen), "the away check ran outside the queue lock %d of %d times" % (seen.count(False), len(seen)))


if __name__ == "__main__":
    unittest.main()
