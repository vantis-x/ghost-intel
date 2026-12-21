"""scripts/robot-report.py and scripts/robot-timeout.py: the report's logic and the hard time limit. No model, no window, no network."""
import contextlib, importlib.util, io, json, os, subprocess, sys, tempfile, time, unittest
from tests.support import patient
from unittest import mock

from .support import REPO


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(REPO, "scripts", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


report, timeout = load("robot-report"), load("robot-timeout")


def read(path):
    with open(path) as f:
        return f.read()


def use(i, name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}


def res(i, error=False, text="ok"):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "is_error": error, "content": text}]}}


class TestReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.log, self.proj, self.plugin = (os.path.join(self.tmp, d) for d in ("log", "proj", "plugin"))
        for d in (self.log, self.proj, self.plugin):
            os.makedirs(d)

    def write(self, events=(), forks=()):
        with open(os.path.join(self.log, "transcript.jsonl"), "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in events))
        with open(os.path.join(self.log, "forks.jsonl"), "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in forks))

    def run_report(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report.main(self.log, self.proj, self.plugin)
        return out.getvalue()

    def fork(self, n=1, since_start=12.5, prev=None):
        return {"fork": n, "at": 1.0, "project": "p", "question": "look?", "since_start_s": since_start, "since_prev_fork_s": prev,
                "options": [{"title": "A", "chars": 10}, {"title": "B", "chars": 11}], "picked": 1}

    def test_no_forks_says_the_trigger_did_not_fire(self):
        self.write()
        out = self.run_report()
        self.assertIn("trigger fired: NO", out)
        self.assertIn("no result line", out)

    def test_forks_are_listed_with_timing_and_unknown_start_is_not_a_number(self):
        self.write(forks=[self.fork(1, 12.5), self.fork(2, None, 7.5)])
        out = self.run_report()
        self.assertIn("trigger fired: YES", out)
        self.assertIn("fork 1  at 12.5s  (first fork)", out)
        self.assertIn("fork 2  at unknown  (+7.5s since previous)", out)
        self.assertIn("-> 1. B", out)

    def test_a_ui_write_in_the_project_before_any_fork_is_warned(self):
        page = os.path.join(self.proj, "index.html")
        self.write([use("u1", "Write", file_path=page), res("u1")])
        self.assertIn("WARNING: first UI file written", self.run_report())

    def test_ui_write_after_a_fork_is_fine(self):
        page = os.path.join(self.proj, "index.html")
        self.write([use("a1", "Bash", command="ghost-fork ask --project p"), res("a1"), use("u1", "Write", file_path=page), res("u1")])
        self.assertNotIn("WARNING", self.run_report())

    def test_option_files_outside_the_project_and_hook_refused_writes_are_not_warned(self):
        page = os.path.join(self.proj, "index.html")
        hook = "PreToolUse:Write hook error: This creates new visible UI and no Ghost Intel choice has run"
        self.write([use("o1", "Write", file_path="/tmp/ghost-fork-x/a.html"), res("o1"),
                    use("u1", "Write", file_path=page), res("u1", True, hook)])
        out = self.run_report()
        self.assertNotIn("WARNING", out)
        self.assertIn("hook stops (a tool call a hook refused): 1", out)
        self.assertIn("tool errors: 0", out)       # a hook stop is not also counted as an error

    def test_real_tool_errors_are_counted_and_the_result_line_is_read(self):
        self.write([use("e1", "Bash", command="false"), res("e1", True, "boom"),
                    {"type": "result", "subtype": "success", "duration_ms": 5000, "num_turns": 4, "total_cost_usd": 0.5, "result": "all done"}])
        out = self.run_report()
        self.assertIn("tool errors: 1", out)
        self.assertIn("claude says: success in 5s, 4 turns", out)
        self.assertIn("all done", out)

    def test_unreadable_transcript_lines_are_skipped(self):
        self.write(forks=[self.fork()])
        with open(os.path.join(self.log, "transcript.jsonl"), "w") as f:
            f.write("not json\n")
        self.assertIn("trigger fired: YES", self.run_report())

    def test_the_intent_page_call_failing_does_not_crash_the_report(self):
        os.makedirs(os.path.join(self.plugin, "bin"))
        open(os.path.join(self.plugin, "bin", "ghost-page"), "w").close()
        self.write(forks=[self.fork()])
        for err in (subprocess.TimeoutExpired("ghost-page", 60), OSError("no such program")):
            with mock.patch.object(report.subprocess, "run", side_effect=err):
                self.assertIn("intent page: could not be read", self.run_report())


class TestTimeout(unittest.TestCase):
    def test_a_command_that_finishes_keeps_its_exit_code_and_output(self):
        d = tempfile.mkdtemp()
        code = timeout.run(10, os.path.join(d, "o"), os.path.join(d, "e"), d, ["sh", "-c", "echo hi; echo bad >&2; exit 3"])
        self.assertEqual(code, 3)
        self.assertEqual(read(os.path.join(d, "o")).strip(), "hi")
        self.assertEqual(read(os.path.join(d, "e")).strip(), "bad")

    def test_a_hung_command_and_the_children_it_started_are_all_killed(self):
        d = tempfile.mkdtemp()
        pidfile = os.path.join(d, "child.pid")
        t = time.monotonic()
        code = timeout.run(1, os.path.join(d, "o"), os.path.join(d, "e"), d, ["sh", "-c", "sleep 300 & echo $! > %s; wait" % pidfile])
        self.assertEqual(code, 124)
        self.assertLess(time.monotonic() - t, 20)
        pid = int(read(pidfile))
        time.sleep(patient(0.3))
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)


if __name__ == "__main__":
    unittest.main()
