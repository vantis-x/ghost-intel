"""scripts/robot-picker.py: the test-only auto-picker used by the overnight rehearsal. No window, no model, no network."""
import json, os, subprocess, sys, tempfile, unittest
from tests.support import patient

from .support import REPO

PICKER = os.path.join(REPO, "scripts", "robot-picker.py")


class TestRobotPicker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.moment = os.path.join(self.tmp, "m.json")
        with open(self.moment, "w") as f:
            json.dump({"project": "p", "question": "q?", "options": [{"html": "<title>One</title>"}, {"html": "<h1>Two</h1>"}, {"html": "plain three"}]}, f)
        self.log = os.path.join(self.tmp, "forks.jsonl")

    def run_picker(self, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("GHOST_ROBOT")}
        e.update(GHOST_ROBOT_LOG=self.log, **env)
        p = subprocess.run([sys.executable, PICKER, "show", "--moment", self.moment, "--timeout", "5"], env=e, capture_output=True, text=True, timeout=patient(30))
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout.strip().splitlines()[-1])

    def test_answers_like_the_window_and_logs_each_fork(self):
        out = self.run_picker(GHOST_ROBOT_PICK="2,0", GHOST_ROBOT_T0="0")
        self.assertEqual((out["chosen"], out["none"]), (2, False))
        self.assertEqual(self.run_picker(GHOST_ROBOT_PICK="2,0")["chosen"], 0)      # second fork takes the second number
        self.assertEqual(self.run_picker(GHOST_ROBOT_PICK="2,0")["chosen"], 0)      # the last number repeats
        with open(self.log) as f:
            rows = [json.loads(l) for l in f]
        self.assertEqual([r["fork"] for r in rows], [1, 2, 3])
        self.assertIsNone(rows[0]["since_prev_fork_s"])
        self.assertIsNotNone(rows[1]["since_prev_fork_s"])
        self.assertEqual([o["title"] for o in rows[0]["options"]], ["One", "Two", "plain three"])
        self.assertEqual(rows[0]["question"], "q?")

    def test_out_of_range_is_clamped_and_default_is_the_first_card(self):
        self.assertEqual(self.run_picker(GHOST_ROBOT_PICK="9")["chosen"], 2)
        self.assertEqual(self.run_picker()["chosen"], 0)

    def test_start_time_unset_zero_or_future_is_unknown_never_a_made_up_number(self):
        import time
        for t0 in (None, "", "0", "junk", str(time.time() + 1000)):
            env = {} if t0 is None else {"GHOST_ROBOT_T0": t0}
            self.run_picker(**env)
        with open(self.log) as f:
            self.assertEqual([json.loads(l)["since_start_s"] for l in f], [None] * 5)
        self.run_picker(GHOST_ROBOT_T0=str(time.time() - 30))
        with open(self.log) as f:
            seen = json.loads(f.readlines()[-1])["since_start_s"]
        self.assertTrue(29 <= seen <= 40, seen)

    def test_a_hold_file_keeps_the_robot_at_the_picker_until_it_is_gone(self):
        import time
        hold, touch = os.path.join(self.tmp, "hold"), os.path.join(self.tmp, "touch")
        for nothing_to_wait_for in ("", hold):                # unset or a file that is not there: it answers as always
            self.assertEqual(self.run_picker(GHOST_ROBOT_HOLD=nothing_to_wait_for)["chosen"], 0)
        with open(hold, "w"):
            pass
        e = {k: v for k, v in os.environ.items() if not k.startswith("GHOST_ROBOT")}
        e.update(GHOST_ROBOT_HOLD=hold, GHOST_ROBOT_PICK="1")
        p = subprocess.Popen([sys.executable, PICKER, "show", "--moment", self.moment, "--touch", touch], env=e, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())

        def moved_since(t):
            deadline = time.monotonic() + patient(20)
            while time.monotonic() < deadline and p.poll() is None:
                if os.path.exists(touch) and os.stat(touch).st_mtime > t:
                    return True
                time.sleep(0.02)
            return False
        why = ("the robot did not stay at the picker while its GHOST_ROBOT_HOLD file was there: scripts/robot-picker.py must touch "
               "the --touch file and not answer until that file is gone")
        self.assertTrue(moved_since(0), why)
        os.utime(touch, (1, 1))                                # an old touch: only a robot still at the picker makes it new again
        self.assertTrue(moved_since(1), why)
        self.assertIsNone(p.poll(), why)
        os.unlink(hold)
        out, err = p.communicate(timeout=patient(30))
        self.assertEqual((p.returncode, json.loads(out)["chosen"]), (0, 1), err)

    def test_no_log_env_means_no_file(self):
        e = {k: v for k, v in os.environ.items() if not k.startswith("GHOST_ROBOT")}
        p = subprocess.run([sys.executable, PICKER, "--moment", self.moment], env=e, capture_output=True, text=True, timeout=patient(30))
        self.assertEqual(json.loads(p.stdout)["chosen"], 0)
        self.assertFalse(os.path.exists(self.log))


if __name__ == "__main__":
    unittest.main()
