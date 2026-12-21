"""ghost/window.py: the picker window is built on first need into a cache folder, never inside the plugin copy.
No real Swift build: a stand-in build.sh writes a small program where it is told. Everything happens in a temp folder."""
import os, shutil, subprocess, sys, threading, unittest
from tests.support import patient
from unittest import mock

from tests.support import REPO, HermeticCase
from ghost import fork, window

STUB_BUILD = """#!/bin/bash
# stand-in for window/build.sh: count the builds, then write a program that answers like the window
set -e
echo x >>"$(dirname "$0")/builds"
{ printf '#!/bin/sh\\n'; printf 'echo "{\\\\"chosen\\\\": 0, \\\\"none\\\\": false, \\\\"ms_to_pick\\\\": 5, \\\\"signals\\\\": {}}"\\n'; } >"$1"
chmod +x "$1"
"""


class WindowCase(HermeticCase):
    def setUp(self):
        super().setUp()
        self.src = os.path.join(self.tmp, "plugin copy", "window")
        os.makedirs(os.path.join(self.src, "Sources", "Core"))
        self.put("Sources/Core/A.swift", "let a = 1\n")
        self.put("build.sh", STUB_BUILD)
        tools = mock.patch.object(window, "tools_missing", return_value=None)
        tools.start()
        self.addCleanup(tools.stop)

    def put(self, rel, text):
        with open(os.path.join(self.src, rel), "w") as f:
            f.write(text)

    def builds(self):
        try:
            with open(os.path.join(self.src, "builds")) as f:
                return len(f.read().split())
        except FileNotFoundError:
            return 0


class TestWhereItGoes(WindowCase):
    def test_the_cache_is_under_the_home_library_not_the_plugin(self):
        path = window.binary_path(self.src)
        self.assertTrue(path.startswith(os.path.join(os.environ["HOME"], "Library", "Caches", "ghost-intel", "window-")), path)
        self.assertFalse(path.startswith(os.path.dirname(self.src)))

    def test_a_changed_source_file_means_a_new_build_folder(self):
        before = window.binary_path(self.src)
        self.put("Sources/Core/A.swift", "let a = 2\n")
        self.assertNotEqual(window.binary_path(self.src), before)

    def test_a_new_source_file_or_a_changed_build_script_means_a_new_build_folder(self):
        seen = {window.binary_path(self.src)}
        self.put("Sources/Core/B.swift", "let b = 1\n")
        seen.add(window.binary_path(self.src))
        self.put("build.sh", STUB_BUILD + "# changed\n")
        seen.add(window.binary_path(self.src))
        self.assertEqual(len(seen), 3)

    def test_files_the_build_does_not_compile_do_not_count(self):
        before = window.binary_path(self.src)
        os.makedirs(os.path.join(self.src, "Tests"))
        self.put("Tests/main.swift", "// tests\n")
        self.put("Sources/Core/notes.txt", "x\n")
        self.assertEqual(window.binary_path(self.src), before)

    def test_the_real_window_source_hashes(self):
        self.assertRegex(window.source_hash(), r"^[0-9a-f]{16}$")
        self.assertTrue(os.path.isfile(os.path.join(window.SRC, "build.sh")))


class TestBuildOnFirstNeed(WindowCase):
    def test_the_first_call_builds_and_the_second_reuses_it(self):
        path = window.binary(self.src)
        self.assertTrue(os.access(path, os.X_OK))
        self.assertEqual(window.binary(self.src), path)
        self.assertEqual(self.builds(), 1)
        self.assertEqual(sorted(os.listdir(os.path.dirname(path))), [".lock", "ghost"])     # no leftover work folder

    def test_a_window_built_in_the_source_is_used_and_nothing_is_built(self):
        own = os.path.join(self.src, "ghost")          # what `bash window/build.sh` leaves in a source clone
        with open(own, "w") as f:
            f.write("#!/bin/sh\n")
        os.chmod(own, 0o755)
        self.assertEqual(window.binary(self.src), own)
        self.assertEqual(window.find(self.src), own)
        self.assertEqual(self.builds(), 0)
        self.assertFalse(os.path.exists(window.cache_root()))

    def test_a_source_ghost_that_cannot_run_is_not_used(self):
        own = os.path.join(self.src, "ghost")
        with open(own, "w") as f:
            f.write("not a program\n")
        os.chmod(own, 0o644)
        self.assertNotEqual(window.binary(self.src), own)
        self.assertEqual(self.builds(), 1)

    def test_find_is_none_before_any_build(self):
        self.assertIsNone(window.find(self.src))

    def test_two_asks_at_once_build_once(self):
        got, errors = [], []

        def one():
            try:
                got.append(window.binary(self.src))
            except Exception as e:          # noqa: BLE001 - reported below
                errors.append(e)
        threads = [threading.Thread(target=one) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(patient(60))
        self.assertEqual(errors, [])
        self.assertEqual(len(set(got)), 1)
        self.assertEqual(self.builds(), 1)

    def test_missing_tools_is_one_plain_error_and_nothing_is_written(self):
        with mock.patch.object(window, "tools_missing", return_value=window.NO_TOOLS):
            with self.assertRaises(window.BuildError) as e:
                window.binary(self.src)
        self.assertIn("xcode-select --install", str(e.exception))
        self.assertFalse(os.path.exists(window.cache_root()))

    def test_a_failed_build_leaves_no_half_program(self):
        self.put("build.sh", "#!/bin/bash\necho 'error: no such module' >&2\nprintf partial >\"$1\"\nexit 3\n")
        with self.assertRaises(window.BuildError) as e:
            window.binary(self.src)
        self.assertIn("exit 3", str(e.exception))
        self.assertIn("no such module", str(e.exception))
        folder = os.path.dirname(window.binary_path(self.src))
        self.assertEqual(os.listdir(folder), [".lock"])

    def test_a_build_that_writes_nothing_is_an_error(self):
        self.put("build.sh", "#!/bin/bash\nexit 0\n")
        with self.assertRaises(window.BuildError):
            window.binary(self.src)

    def test_nothing_is_written_inside_the_plugin_copy_except_by_the_build_script_itself(self):
        before = sorted(os.listdir(self.src))
        window.binary(self.src)
        self.assertEqual(sorted(os.listdir(self.src)), sorted(before + ["builds"]))     # "builds" is the stand-in's own counter


class TestTheToolsCheck(HermeticCase):
    def test_no_command_line_tools_means_no_swiftc_is_run(self):
        calls = []

        def run(cmd, **kw):
            calls.append(cmd[0])
            return subprocess.CompletedProcess(cmd, 2)
        with mock.patch.object(window.sys, "platform", "darwin"), mock.patch.object(window.subprocess, "run", run):
            self.assertEqual(window.tools_missing(), window.NO_TOOLS)
        self.assertEqual(calls, ["xcode-select"])          # /usr/bin/swiftc would open a system dialog, so it is never asked

    def test_tools_present_means_no_reason(self):
        with mock.patch.object(window.sys, "platform", "darwin"), \
                mock.patch.object(window.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0)):
            self.assertIsNone(window.tools_missing())


class TestTheCommand(HermeticCase):
    def run_module(self, *args):
        return subprocess.run([sys.executable, "-m", "ghost.window"] + list(args), cwd=REPO, env=dict(os.environ),
                              capture_output=True, text=True, timeout=patient(60))

    def test_an_argument_is_refused(self):
        p = self.run_module("build")
        self.assertEqual(p.returncode, 2)
        self.assertIn("usage", p.stderr)

    def test_a_build_error_is_one_line_on_stderr(self):
        with mock.patch.object(window, "binary", side_effect=window.BuildError("no tools")), \
                mock.patch("sys.stdout"), mock.patch("sys.stderr") as err:
            self.assertEqual(window.main([]), 1)
        self.assertIn("error: no tools", "".join(c.args[0] for c in err.write.call_args_list))


class TestForkUsesIt(WindowCase):
    def test_the_window_runner_runs_the_built_program(self):
        real = window.binary
        with mock.patch.object(window, "binary", lambda: real(self.src)):
            moment = os.path.join(self.tmp, "m.json")
            with open(moment, "w") as f:
                f.write("{}")
            out = fork.default_runner(moment, 5)
        self.assertEqual(out["chosen"], 0)
        self.assertEqual(self.builds(), 1)

    def test_no_tools_becomes_a_fork_error_so_ask_prints_one_json_error(self):
        with mock.patch.object(window, "binary", side_effect=window.BuildError(window.NO_TOOLS)):
            with self.assertRaises(fork.ForkError) as e:
                fork.default_runner(os.path.join(self.tmp, "m.json"), 5)
        self.assertIn("xcode-select --install", str(e.exception))

    def test_ghost_show_cmd_still_wins_and_nothing_is_built(self):
        script = os.path.join(self.tmp, "win.sh")
        with open(script, "w") as f:
            f.write("echo '{\"chosen\": 1, \"none\": false, \"ms_to_pick\": 5, \"signals\": {}}'\n")
        os.environ["GHOST_SHOW_CMD"] = "sh %s" % script
        with mock.patch.object(window, "binary", side_effect=AssertionError("built")):
            self.assertEqual(fork.default_runner(os.path.join(self.tmp, "m.json"), 5)["chosen"], 1)


class TestNothingIsWrittenInsideThePlugin(HermeticCase):
    def test_the_render_cache_is_in_the_user_cache_folder(self):
        from ghost import render
        path = render._cache_path()
        self.assertTrue(path.startswith(window.cache_root() + os.sep), path)
        self.assertFalse(os.path.realpath(path).startswith(os.path.realpath(REPO) + os.sep))

    def test_every_command_runs_from_a_read_only_plugin_copy_and_leaves_it_as_it_was(self):
        copy = os.path.join(self.tmp, "plugin copy")
        for part in ("bin", "ghost"):
            shutil.copytree(os.path.join(REPO, part), os.path.join(copy, part), ignore=shutil.ignore_patterns("__pycache__"))

        def snapshot():
            return sorted((os.path.relpath(os.path.join(b, f), copy), os.path.getmtime(os.path.join(b, f)))
                          for b, _, fs in os.walk(copy) for f in fs) + sorted(b for b, _, _ in os.walk(copy))
        for b, ds, fs in os.walk(copy):
            for name in ds + fs:
                os.chmod(os.path.join(b, name), 0o555)
        os.chmod(copy, 0o555)
        self.addCleanup(lambda: [os.chmod(os.path.join(b, n), 0o755) for b, ds, fs in os.walk(copy) for n in ds + fs])
        self.addCleanup(os.chmod, copy, 0o755)
        before = snapshot()
        state = os.path.join(self.tmp, "ghost_state")
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="")     # bytecode writes would also be caught here
        for cmd in (["ghost-fork", "stats", "--project", "x", "--state", state],
                    ["ghost-page", "print", "--project", "x", "--state", state],
                    ["ghost-sleep", "run", "--state", state]):
            with self.subTest(cmd=cmd[0]):
                p = subprocess.run([os.path.join(copy, "bin", cmd[0])] + cmd[1:], cwd=self.tmp, env=env,
                                   capture_output=True, text=True, timeout=patient(120))
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(snapshot(), before)


if __name__ == "__main__":
    unittest.main()
