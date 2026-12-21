"""One env value (GHOST_STATE) picks the state folder for ghost-fork, ghost-page and ghost-sleep. --state still wins; with neither the
default is ~/.vantis/ghost_state. Fake window, fake model, temp folders only: no real window, no model call, never the real home folder."""
import contextlib, io, json, os, subprocess, sys, unittest
from tests.support import patient
from unittest import mock


from tests.support import REPO, ForkBase, FakeWindow, click_at, PROJECT, sleep_line as line

from ghost import fork, memory, sleep
from ghost.state import State

BAD = os.path.join(os.sep, "nowhere-vantis-test", "wrongname")      # not temp, no ghost_state / practice in it: the name rule refuses it


class StateEnv(ForkBase):
    def setUp(self):
        super().setUp()
        self.set_sure(40)
        self.env_root = os.path.join(self.tmp, "env_ghost_state")
        self.flag_root = os.path.join(self.tmp, "flag_ghost_state")
        clean = mock.patch.dict(os.environ, {"HOME": os.path.join(self.tmp, "home")})
        clean.start()
        self.addCleanup(clean.stop)
        for k in ("GHOST_STATE", "GHOST_ANY_STATE_NAME"):
            os.environ.pop(k, None)

    def fork_main(self, args, **kw):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(args, **kw)
        lines = buf.getvalue().splitlines()
        self.assertEqual(len(lines), 1, buf.getvalue())
        return code, json.loads(lines[0])

    def ask_args(self, *extra):
        return ["ask", "--project", PROJECT, "--question", "q", "--options"] + self.files + list(extra)

    # the helper itself

    def test_neither_gives_the_default_path_and_makes_nothing(self):
        want = os.path.join(self.tmp, "home", ".vantis", "ghost_state")
        self.assertEqual(fork.state_folder(), want)
        self.assertEqual(fork.state_folder(None), want)
        os.environ["GHOST_STATE"] = "   "                                # set but empty counts as not set
        self.assertEqual(fork.state_folder(), want)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "home")))

    def test_env_only_flag_beats_env_and_tilde_is_expanded(self):
        os.environ["GHOST_STATE"] = self.env_root
        self.assertEqual(fork.state_folder(), self.env_root)
        self.assertEqual(fork.state_folder(self.flag_root), self.flag_root)
        os.environ["GHOST_STATE"] = os.path.join("~", "demo_ghost_state")
        self.assertEqual(fork.state_folder(), os.path.join(self.tmp, "home", "demo_ghost_state"))

    # ghost-fork

    def test_fork_ask_with_env_only_writes_there_and_the_background_learn_gets_the_same_folder(self):
        os.environ["GHOST_STATE"] = self.env_root
        with mock.patch.object(fork.subprocess, "Popen") as popen:
            code, out = self.fork_main(self.ask_args(), runner=FakeWindow(click_at(1)), spawner=fork.spawn_learn)
        self.assertEqual((code, out["action"]), (0, "asked"), out)
        self.assertEqual(len(State(self.env_root).read_jsonl(fork.FORKS)), 1)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "home")))
        cmd = popen.call_args[0][0]
        self.assertEqual(cmd[cmd.index("--state") + 1], self.env_root)
        self.assertEqual(cmd[cmd.index("--fork-id") + 1], out["fork_id"])

    def test_fork_flag_beats_env(self):
        os.environ["GHOST_STATE"] = self.env_root
        seen = []
        code, out = self.fork_main(self.ask_args("--state", self.flag_root), runner=FakeWindow(click_at(1)),
                                   spawner=lambda st, fid: seen.append(st.root))
        self.assertEqual((code, out["action"], seen), (0, "asked", [self.flag_root]), out)
        self.assertEqual(len(State(self.flag_root).read_jsonl(fork.FORKS)), 1)
        self.assertFalse(os.path.exists(self.env_root))

    def test_fork_stats_reads_the_env_folder(self):
        os.environ["GHOST_STATE"] = self.env_root
        code, out = self.fork_main(["stats", "--project", PROJECT])
        self.assertEqual(code, 0, out)
        self.assertTrue(os.path.isdir(os.path.join(self.env_root, "lean")))

    def test_fork_bad_env_name_is_one_json_error_not_a_traceback(self):
        os.environ["GHOST_STATE"] = BAD
        code, out = self.fork_main(["stats", "--project", PROJECT])
        self.assertEqual((code, out["action"]), (1, "error"))
        self.assertIn("ghost_state", out["error"])
        self.assertNotIn("Traceback", out["error"])
        self.assertFalse(os.path.exists(BAD))

    # ghost-page and ghost-sleep, through their real bin scripts

    def run_bin(self, name, *args, **env):
        e = dict(os.environ, GHOST_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1")
        e.update(env)
        return subprocess.run([os.path.join(REPO, "bin", name)] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, env=e, cwd=self.tmp, timeout=patient(120))

    def test_ghost_page_print_reads_the_env_folder(self):
        l = memory.new_line("S1", "x", "density", "s1", 1)
        l.update(text="Dense rows from the env folder", held=9.0, broke=0.0)
        State(self.env_root).write_json("sheet.json", {"lines": [l], "next": 2, "pick_no": 5, "learned": []})
        r = self.run_bin("ghost-page", "print", "--project", PROJECT, GHOST_STATE=self.env_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Dense rows from the env folder", r.stdout)
        r = self.run_bin("ghost-page", "print", "--project", PROJECT, "--state", self.flag_root, GHOST_STATE=self.env_root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Dense rows from the env folder", r.stdout)                 # the flag's (empty) folder won
        r = self.run_bin("ghost-page", "print", "--project", PROJECT, GHOST_STATE=BAD)
        self.assertEqual((r.returncode, r.stdout), (1, ""))                           # page's normal failure: nothing on stdout, one stderr line
        self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_ghost_sleep_dry_run_reads_the_env_folder(self):
        State(self.env_root).write_json("sheet.json", {"lines": [line("S1", broke=5)], "next": 2, "pick_no": 5, "learned": []})
        r = self.run_bin("ghost-sleep", "run", "--dry-run", GHOST_STATE=self.env_root)
        self.assertEqual(len(r.stdout.splitlines()), 1, r.stdout + r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual((r.returncode, out["dry_run"], out["dropped"]), (0, True, 1), out)
        self.assertEqual(len(State(self.env_root).read_json("sheet.json", {})["lines"]), 1)   # a dry run changes nothing
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "home")))

    def test_ghost_sleep_bad_env_name_is_one_json_error(self):
        buf = io.StringIO()
        os.environ["GHOST_STATE"] = BAD
        with contextlib.redirect_stdout(buf):
            code = sleep.main(["run"])
        out = json.loads(buf.getvalue())
        self.assertEqual((code, out["action"], len(buf.getvalue().splitlines())), (1, "error", 1))
        self.assertIn("ghost_state", out["error"])


if __name__ == "__main__":
    unittest.main()
