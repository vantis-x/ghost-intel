"""scripts/robot-rehearsal.sh end to end with a stub `claude` (ROBOT_CLAUDE): no login, no network, no window, nothing outside a temp folder."""
import json, os, shutil, subprocess, tempfile, textwrap, unittest
from tests.support import patient

from .support import REPO

SCRIPT = os.path.join(REPO, "scripts", "robot-rehearsal.sh")

STUB = textwrap.dedent("""\
    #!/bin/bash
    # stub claude. MODE comes from $STUB_MODE: ok | nologin | hang
    case "$1" in
      plugin)
        if [ "$2" = install ]; then
          d="$CLAUDE_CONFIG_DIR/plugins/cache/ghost-intel/ghost-intel/0.1.0"; mkdir -p "$d"
          cp -R "$GHOST_REPO/bin" "$GHOST_REPO/ghost" "$d/"
        fi; exit 0;;
      -p)
        if [ "$2" = "reply with the single word ok" ]; then
          [ "$STUB_MODE" = nologin ] && { echo "Not logged in"; exit 1; }
          echo ok; exit 0
        fi
        [ "$STUB_MODE" = hang ] && { sleep 300 & echo $! > "$STUB_PIDFILE"; wait; }
        echo '{"options":[{"html":"<title>A</title>"},{"html":"<title>B</title>"}],"project":"p","question":"q"}' > "$TMPDIR/m.json"
        sh -c "$GHOST_SHOW_CMD --moment $TMPDIR/m.json"
        echo '<html></html>' > index.html
        echo '{"type":"result","subtype":"success","duration_ms":1000,"num_turns":1,"total_cost_usd":0,"result":"done"}';;
    esac
""")


class TestRehearsalScript(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.stub = os.path.join(self.tmp, "claude")
        with open(self.stub, "w") as f:
            f.write(STUB)
        os.chmod(self.stub, 0o755)
        self.work = os.path.join(self.tmp, "work")

    def run_script(self, mode="fresh", stub_mode="ok", work_arg=False, **extra):
        env = dict(os.environ, ROBOT_CLAUDE=self.stub, ROBOT_WORK=self.work, STUB_MODE=stub_mode, GHOST_REPO=REPO,
                   STUB_PIDFILE=os.path.join(self.tmp, "pid"), GHOST_ROBOT_PICK="0", **extra)
        args = ["bash", SCRIPT, mode] + ([self.work] if work_arg else [])
        return subprocess.run(args, env=env, capture_output=True, text=True, timeout=patient(120))

    def forks(self, run):
        with open(os.path.join(self.work, "logs", run, "forks.jsonl")) as f:
            return [json.loads(l) for l in f]

    def test_the_mode_that_used_the_real_login_is_gone(self):
        with open(SCRIPT) as f:
            text = f.read()
        self.assertNotIn("ROBOT_REAL_LOGIN", text)
        self.assertNotIn("--plugin-dir", text)

    def test_fresh_run_installs_builds_logs_a_sane_start_time_and_reports(self):
        p = self.run_script()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.work, "alex-money-tracker-fresh", "index.html")))
        rows = self.forks("fresh")
        self.assertEqual(len(rows), 1)
        self.assertTrue(0 <= rows[0]["since_start_s"] < 60, rows[0]["since_start_s"])      # the build's own clock, not the epoch
        self.assertIn("trigger fired: YES", p.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, ".claude")))

    def test_without_a_login_it_stops_at_the_login_check_and_says_so(self):
        p = self.run_script(stub_mode="nologin")
        self.assertEqual(p.returncode, 3)
        self.assertIn("not logged in", p.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.work, "alex-money-tracker-fresh", "index.html")))

    def test_a_hung_build_is_stopped_at_the_limit_and_leaves_no_orphan(self):
        p = self.run_script(stub_mode="hang", ROBOT_MAX_SECONDS="2")
        self.assertEqual(p.returncode, 124, p.stdout + p.stderr)
        self.assertIn("TIMED OUT", p.stdout)
        with open(os.path.join(self.tmp, "pid")) as f:
            pid = int(f.read())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_second_run_seeds_by_hand_from_the_first_builds_repo_then_builds(self):
        self.assertEqual(self.run_script().returncode, 0)
        p = self.run_script("second", work_arg=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("seed exit 0", p.stdout)
        self.assertTrue(os.path.isdir(os.path.join(self.work, "alex-money-tracker-fresh", ".git")))
        self.assertTrue(os.path.isfile(os.path.join(self.work, "alex-money-tracker-second", "index.html")))
        self.assertEqual(len(self.forks("second")), 1)


if __name__ == "__main__":
    unittest.main()
