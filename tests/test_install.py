"""A stranger can install it: no path to one person's computer, scripts/setup.sh behaves, every command starts through a link.
No window, no model call, no browser. Everything it writes goes into a temp folder."""
import ast, base64, hashlib, importlib.util, json, os, re, shutil, subprocess, sys, unittest
from tests.support import patient
from unittest import mock


from tests.support import REPO, HermeticCase
from tests.test_wake import away_line
from ghost import seed, state as state_mod

INSTALL = os.path.join(REPO, "scripts", "setup.sh")
BIN = os.path.join(REPO, "bin")
HOME_PATH = "/" + "Users" + "/"          # split so this file does not match itself


def release_files():
    """Every file git ships from this checkout (build output such as window/ghost is not one); a plain walk when git is not there."""
    try:
        out = subprocess.run(["git", "-C", REPO, "ls-files"], capture_output=True, text=True, check=True).stdout
        yield from (rel for rel in out.splitlines() if os.path.isfile(os.path.join(REPO, rel)))
        return
    except (OSError, subprocess.CalledProcessError):
        pass
    for base, dirs, files in os.walk(REPO):
        dirs[:] = [d for d in dirs if d not in (".git", ".venv", "__pycache__", "cache", ".build")]     # made on this machine
        for f in files:
            if not f.endswith(".pyc"):
                yield os.path.relpath(os.path.join(base, f), REPO)


class Temp(HermeticCase):
    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        self.home = self.folder("home")

    def folder(self, *parts):
        p = os.path.join(self.tmp, *parts)
        os.makedirs(p, exist_ok=True)
        return p

    def write(self, path, text, mode=0o644):
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, mode)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GHOST_") and k != "PYTHONPATH"}
        env.update(HOME=self.home, BRAINWIN_HOME=os.path.join(self.tmp, "brain"), WARMER_CHROME="/usr/bin/false",
                   PYTHONDONTWRITEBYTECODE="1", GHOST_AUTOSEED="0")    # a hook run here must not start the background seed (it writes into HOME while the test folder is deleted)
        env.update(extra)
        return env

    def sh(self, args, cwd=None, **extra):
        # stdin is closed on purpose: session-start.sh reads its JSON from stdin, so a runner whose stdin stays open (a pipe, a terminal
        # wrapper) made it wait for 180 s. That was the flaky test.
        return subprocess.run(args, cwd=cwd or self.tmp, env=self.env(**extra), capture_output=True, text=True, timeout=patient(180),
                              stdin=subprocess.DEVNULL)


class TestNoPersonalPaths(unittest.TestCase):
    def test_no_release_file_names_a_home_folder(self):
        seen, bad = [], []
        for rel in release_files():
            seen.append(rel)
            with open(os.path.join(REPO, rel), "rb") as f:
                text = f.read().decode("utf-8", "replace")
            bad += ["%s:%d" % (rel, n) for n, line in enumerate(text.splitlines(), 1) if HOME_PATH in line]
        for must in (os.path.join("scripts", "setup.sh"), "README.md", os.path.join("docs", "agent-protocol.md"), os.path.join("bin", "ghost-fork"), os.path.join("ghost", "state.py"),
                     os.path.join("tests", "support.py")):
            self.assertIn(must, seen)
        self.assertEqual(bad, [])


class TestRequirements(unittest.TestCase):
    def test_ghost_imports_nothing_that_needs_installing(self):
        files = [os.path.join(REPO, "ghost", f) for f in os.listdir(os.path.join(REPO, "ghost")) if f.endswith(".py")]
        names = set()
        for path in files:
            with open(path) as f:
                for node in ast.walk(ast.parse(f.read())):
                    if isinstance(node, ast.Import):
                        names |= {a.name.split(".")[0] for a in node.names}
                    elif isinstance(node, ast.ImportFrom) and not node.level:
                        names.add(node.module.split(".")[0])
        third_party = []
        for n in sorted(names - {"ghost"}):
            origin = getattr(importlib.util.find_spec(n), "origin", None)
            if origin is None or "site-packages" in origin or "dist-packages" in origin:
                third_party.append(n)
        with open(os.path.join(REPO, "pyproject.toml")) as f:
            listed = re.findall(r"(?m)^dependencies = (.*)$", f.read())
        with open(os.path.join(REPO, "requirements.txt")) as f:
            listed += [l.strip() for l in f if l.strip() and not l.startswith("#")]
        self.assertEqual((third_party, listed), ([], ["[]"]))


class TestInstallScript(Temp):
    def test_check_reports_and_changes_nothing(self):
        def snapshot():
            return [os.path.exists(p) for p in (os.path.join(REPO, ".venv"), os.path.join(REPO, "window", "ghost"),
                                                 os.path.join(self.home, "Library", "Caches"))]
        before = snapshot()
        p = self.sh([INSTALL, "--check"])
        self.assertIn(p.returncode, (0, 1), p.stdout + p.stderr)
        self.assertRegex(p.stdout, r"(?m)^(ok|MISSING) +\S")
        self.assertRegex(p.stdout, "Nothing is missing" if p.returncode == 0 else "Nothing was changed")
        self.assertEqual(snapshot(), before)
        for name in (".zshrc", ".zprofile", ".bash_profile", ".profile", ".claude", ".vantis"):
            self.assertFalse(os.path.exists(os.path.join(self.home, name)), name)

    def test_missing_command_line_tools_is_said_plainly_and_python_is_not_woken(self):
        fake = self.folder("fakebin")
        self.write(os.path.join(fake, "xcode-select"), "#!/bin/sh\nexit 2\n", 0o755)
        for args in ([INSTALL, "--check"], [INSTALL]):
            tree = self.copy_tree()
            args = [os.path.join(tree, "scripts", "setup.sh")] + args[1:]
            p = self.sh(args, PATH=fake + ":/usr/bin:/bin:/usr/sbin:/sbin")
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("MISSING  Xcode command line tools", p.stdout)
            self.assertIn("xcode-select --install", p.stdout)
            self.assertIn("MISSING  python3", p.stdout)                 # /usr/bin/python3 would open a dialog, so it is not run
            self.assertFalse(os.path.exists(os.path.join(self.home, "Library")))
            self.assertFalse(os.path.exists(os.path.join(tree, ".venv")))

    def test_an_unknown_flag_changes_nothing(self):
        tree = self.copy_tree()
        p = self.sh([os.path.join(tree, "scripts", "setup.sh"), "--chek"])
        self.assertEqual(p.returncode, 2)
        self.assertFalse(os.path.exists(os.path.join(self.home, "Library")))
        self.assertFalse(os.path.exists(os.path.join(tree, ".venv")))

    def copy_tree(self):
        """scripts/setup.sh and the code it runs, with a stand-in window build (it writes a stub program where it is told),
        in a folder whose name has a space and a quote."""
        tree = os.path.join(self.tmp, "it's a clone")
        os.makedirs(os.path.join(tree, "scripts"), exist_ok=True)
        os.makedirs(os.path.join(tree, "window", "Sources"), exist_ok=True)
        shutil.copy(os.path.join(REPO, "scripts", "setup.sh"), os.path.join(tree, "scripts", "setup.sh"))
        shutil.copy(os.path.join(REPO, "requirements.txt"), os.path.join(tree, "requirements.txt"))
        shutil.copytree(os.path.join(REPO, "ghost"), os.path.join(tree, "ghost"), ignore=shutil.ignore_patterns("__pycache__"),
                        dirs_exist_ok=True)
        self.write(os.path.join(tree, "window", "build.sh"),
                   'touch "$(dirname "$0")/built"\nprintf "#!/bin/sh\\n" >"$1" && chmod +x "$1"\n')
        return tree

    def test_setup_builds_the_window_into_the_cache_and_prints_the_two_plugin_lines(self):
        if self.sh([INSTALL, "--check"]).stdout.count("MISSING") and not shutil.which("swiftc"):
            self.skipTest("this machine cannot install it")
        tree = self.copy_tree()
        tools = self.folder("tools")
        self.write(os.path.join(tools, "claude"), "#!/bin/sh\nexit 1\n", 0o755)
        for _ in range(2):                                              # a second run finds the window already built and ends the same way
            p = self.sh([os.path.join(tree, "scripts", "setup.sh")], PATH=tools + ":" + os.environ["PATH"])
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        os.remove(os.path.join(tree, "window", "built"))
        p = self.sh([os.path.join(tree, "scripts", "setup.sh")], PATH=tools + ":" + os.environ["PATH"])
        self.assertFalse(os.path.exists(os.path.join(tree, "window", "built")))      # the cached program is used, not rebuilt
        self.assertIn("Keeping the .venv", p.stdout)
        self.assertTrue(os.path.exists(os.path.join(tree, ".venv", "bin", "python")))
        built = p.stdout.splitlines()[[l.startswith("Building") for l in p.stdout.splitlines()].index(True) + 1]
        self.assertTrue(built.startswith(os.path.join(self.home, "Library", "Caches", "ghost-intel", "window-")), built)
        self.assertTrue(os.access(built, os.X_OK))
        self.assertEqual(self.sh([os.path.join(tree, "scripts", "setup.sh"), "--check"]).returncode, 0)
        add = next(l for l in p.stdout.splitlines() if l.startswith("claude plugin marketplace add "))
        got = subprocess.run(["/bin/sh", "-c", 'set -- ' + add[len("claude plugin marketplace add "):] + '; printf %s "$1"'],
                             capture_output=True, text=True).stdout
        self.assertEqual(got, tree)
        self.assertIn("claude plugin install ghost-intel@ghost-intel", p.stdout.splitlines())
        self.assertNotIn("GHOST_HOME", p.stdout)
        for name in (".zshrc", ".zprofile", ".bash_profile", ".profile", ".claude", ".vantis"):
            self.assertFalse(os.path.exists(os.path.join(self.home, name)), name)


class TestWrappersThroughASymlink(Temp):
    def setUp(self):
        super().setUp()
        self.links, self.work = self.folder("links"), self.folder("work")
        self.decoy(self.work, "ghost")                                  # same-named folders where the person is working

    def decoy(self, where, pkg):
        os.makedirs(os.path.join(where, pkg), exist_ok=True)
        self.write(os.path.join(where, pkg, "__init__.py"), "raise SystemExit('decoy imported')\n")

    def linked(self, name):
        os.symlink(os.path.join(BIN, name), os.path.join(self.links, name + ".direct"))
        os.symlink(name + ".direct", os.path.join(self.links, name))   # a relative link to a link
        return os.path.join(self.links, name)

    def run_linked(self, name, *args, cwd=None):
        env = self.env()
        env.pop("GHOST_PYTHON", None)
        return subprocess.run([self.linked(name)] + list(args), cwd=cwd or self.work, env=env, capture_output=True, text=True, timeout=patient(60))

    def commands(self):
        state = os.path.join(self.tmp, "ghost_state")
        return {"ghost-fork": (["stats", "--project", "x", "--state", state], 0, '"forks"'),
                "ghost-page": (["print", "--project", "x", "--state", state], 0, "No intent lines yet."),
                "ghost-refs": (["list", "--project", "x", "--state", state], 0, '"refs"'),
                "ghost-sleep": (["run", "--dry-run", "--state", state], 0, "{"),
                "ghost-score": (["--project", "x", "--state", state, "--sessions", os.path.join(self.tmp, "sessions")], 0, "No builds yet.")}

    def test_every_wrapper_starts(self):
        self.assertEqual(sorted(os.listdir(BIN)), sorted(self.commands()))      # a new command must be added here
        clean = self.folder("clean")
        for name, (args, code, text) in self.commands().items():
            with self.subTest(name=name):
                p = self.run_linked(name, *args, cwd=clean)
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)
                self.assertIn(text, p.stdout + p.stderr)

    def test_a_same_named_folder_where_you_work_does_not_take_over(self):
        for pkg in ("live", "bench", "lab"):
            self.decoy(self.work, pkg)
        for name in ("ghost-fork", "ghost-page"):
            args, code, text = self.commands()[name]
            with self.subTest(name=name):
                p = self.run_linked(name, *args)
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)
                self.assertIn(text, p.stdout)
                self.assertNotIn("decoy", p.stdout + p.stderr)


class TestNotesFolderHasNoDefault(Temp):
    def test_nothing_is_read_unless_a_folder_is_given(self):
        notes = self.folder("notes")
        self.write(os.path.join(notes, "feedback-design-x.md"), '"make it much quieter than that"\n')
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GHOST_NOTES", None)
            self.assertEqual(seed.note_files(), [])
            self.assertEqual(len(seed.note_files(notes)), 1)
            for argv in (["seed", "--notes", notes, "--dry-run"], ["seed", "--notes=" + notes, "--dry-run"]):
                os.environ.pop("GHOST_NOTES", None)
                self.assertEqual(seed.take_notes_flag(argv), ["seed", "--dry-run"])
                self.assertEqual(len(seed.note_files()), 1)
            for argv in (["seed", "--notes"], ["seed", "--notes", "--dry-run"], ["seed", "--notes="]):
                with self.assertRaises(ValueError):
                    seed.take_notes_flag(argv)

    def test_seed_runs_from_git_history_alone_and_the_flag_reaches_it(self):
        repo = self.folder("repo")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t", "-C", repo]
        self.assertEqual(self.sh(git + ["init", "-q"]).returncode, 0)
        self.write(os.path.join(repo, "a.css"), ".a{border-radius:2px}\n")
        self.sh(git + ["add", "a.css"])
        self.assertEqual(self.sh(git + ["commit", "-qm", "a"]).returncode, 0)
        base = [os.path.join(BIN, "ghost-fork"), "seed", "--project", "x", "--repo", repo, "--dry-run"]
        p = self.sh(base)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("0 quotes, 0 model calls", p.stdout)
        p = self.sh(base + ["--notes", "nowhere"])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("notes folder not found: " + os.path.join(self.tmp, "nowhere"), p.stdout)


class TestDataTrees(Temp):
    def test_a_plain_clone_protects_its_own_data_only(self):
        repo = self.folder("clone")
        self.folder("clone", ".git")
        self.assertEqual(state_mod._data_trees(repo), (os.path.join(repo, "data"),))

    def test_a_linked_worktree_also_protects_the_main_checkout(self):
        main, tree = self.folder("main"), self.folder("tree")
        gitdir = self.folder("main", ".git", "worktrees", "tree")
        self.write(os.path.join(gitdir, "commondir"), "../..\n")
        self.write(os.path.join(tree, ".git"), "gitdir: %s\n" % gitdir)
        self.assertEqual(state_mod._data_trees(tree), (os.path.join(tree, "data"), os.path.join(main, "data")))
        with mock.patch.object(state_mod, "DATA_TREES", state_mod._data_trees(tree)), self.assertRaises(ValueError):
            state_mod.State(os.path.join(main, "data", "ghost_state"))


INSTALL_HOOKS = os.path.join(REPO, "scripts", "install-hooks.sh")
UNINSTALL_HOOKS = os.path.join(REPO, "scripts", "uninstall-hooks.sh")
HOOKS_INSTALL_PY = os.path.join(REPO, "scripts", "hooks_install.py")


def _load_hooks_install():
    spec = importlib.util.spec_from_file_location("hooks_install", HOOKS_INSTALL_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _snapshot(folder):
    if not os.path.exists(folder):
        return None
    out = []
    for base, dirs, files in os.walk(folder):
        dirs.sort()
        files.sort()
        rel_base = os.path.relpath(base, folder)
        for d in dirs:
            out.append(("d", os.path.normpath(os.path.join(rel_base, d))))
        for f in files:
            p = os.path.join(base, f)
            if os.path.islink(p):                                  # a link is its own thing (it may point at nothing)
                out.append(("l", os.path.normpath(os.path.join(rel_base, f)), os.readlink(p)))
                continue
            with open(p, "rb") as fh:
                data = fh.read()
            out.append(("f", os.path.normpath(os.path.join(rel_base, f)), os.stat(p).st_mode & 0o7777, data))
    return out


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class TestSafeHookInstall(Temp):
    def _sample_settings_bytes(self):
        return (
            '{\n'
            '    "model": "sonnet",  "note": "caf\u00e9",\n'
            '    "hooks": {\n'
            '      "SessionStart": [ {"hooks": [{"type": "command", "command": "their-start.sh", "timeout": 12}]} ],\n'
            '      "PreToolUse": [ {"matcher": "Write|Edit|Bash", "hooks": [{"type": "command", "command": "their-guard.sh", "statusMessage": "keep"}]} ],\n'
            '      "Stop": [ {"hooks": [{"type": "command", "command": "their-stop.sh", "async": true}]} ]\n'
            '    }\n'
            '}'
        ).encode("utf-8")

    def _make_target(self, name="it's a config", settings_bytes=None, mode=0o640):
        target = self.folder(name)
        if settings_bytes is not None:
            path = os.path.join(target, "settings.json")
            with open(path, "wb") as f:
                f.write(settings_bytes)
            os.chmod(path, mode)
        return target

    def test_install_writes_journal_and_uninstall_restores_exact_original_bytes(self):
        orig = self._sample_settings_bytes()
        target = self._make_target(settings_bytes=orig, mode=0o640)
        before = _snapshot(target)

        p = self.sh(["bash", INSTALL_HOOKS, "--target", target])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

        journal_path = os.path.join(target, "ghost-intel-hooks", "journal.json")
        pending_path = os.path.join(target, "ghost-intel-hooks", "pending.json")
        self.assertTrue(os.path.isfile(journal_path))
        self.assertFalse(os.path.exists(pending_path))
        journal = _read_json(journal_path)
        self.assertEqual(base64.b64decode(journal["settings"]["original_b64"]), orig)
        self.assertEqual(journal["settings"]["original_sha256"], hashlib.sha256(orig).hexdigest())

        settings_path = os.path.join(target, "settings.json")
        self.assertEqual(os.stat(settings_path).st_mode & 0o7777, 0o640)
        after = _read_json(settings_path)
        for ev, script in (("SessionStart", "session-start.sh"), ("UserPromptSubmit", "prompt-nudge.sh"), ("PreToolUse", "fork-nudge.sh"), ("Stop", "stop-wake.sh")):
            cmds = [h.get("command", "") for g in after["hooks"][ev] for h in g.get("hooks") or []]
            self.assertEqual(sum(1 for c in cmds if script in c), 1, (ev, cmds))

        # Reinstall is idempotent and never duplicates hooks or clobbers original bytes.
        once = _read_bytes(settings_path)
        p2 = self.sh(["bash", INSTALL_HOOKS, "--target", target])
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
        self.assertEqual(_read_bytes(settings_path), once)

        # Installed hook command runs cleanly from a folder with spaces and quotes.
        our_cmd = next(
            h["command"] for g in after["hooks"]["SessionStart"] for h in g.get("hooks") or []
            if "session-start.sh" in h.get("command", "")
        )
        run_cmd = self.sh(["sh", "-c", our_cmd], GHOST_AUTOSEED="0")
        self.assertEqual(run_cmd.returncode, 0, run_cmd.stdout + run_cmd.stderr)

        # Uninstall restores exact original bytes (whitespace, UTF-8, no trailing newline, mode) and cleans up.
        u = self.sh(["bash", UNINSTALL_HOOKS, "--target", target])
        self.assertEqual(u.returncode, 0, u.stdout + u.stderr)
        self.assertEqual(_read_bytes(settings_path), orig)
        self.assertEqual(os.stat(settings_path).st_mode & 0o7777, 0o640)
        self.assertEqual(_snapshot(target), before)
        # Removed hook command still never blocks.
        self.assertEqual(self.sh(["sh", "-c", our_cmd]).returncode, 0)

    def test_uninstall_after_user_edit_removes_only_our_entries_and_keeps_edits(self):
        orig = self._sample_settings_bytes()
        target = self._make_target("edited", settings_bytes=orig, mode=0o600)
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)

        settings_path = os.path.join(target, "settings.json")
        obj = _read_json(settings_path)
        obj["theme"] = "warm"
        obj["disableAllHooks"] = True
        obj["hooks"]["SessionStart"].append({"hooks": [{"type": "command", "command": "their-later.sh"}]})
        obj["hooks"]["PreToolUse"].append({"matcher": "Write", "hooks": [{"type": "command", "command": "their-pre.sh"}]})
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)

        u = self.sh(["bash", UNINSTALL_HOOKS, "--target", target])
        self.assertEqual(u.returncode, 0, u.stdout + u.stderr)
        final = _read_json(settings_path)
        self.assertEqual(final["theme"], "warm")
        self.assertIs(final["disableAllHooks"], True)
        self.assertEqual(final["model"], "sonnet")
        all_cmds = [h.get("command", "") for groups in final["hooks"].values() for g in groups for h in g.get("hooks") or []]
        for theirs in ("their-start.sh", "their-guard.sh", "their-stop.sh", "their-later.sh", "their-pre.sh"):
            self.assertIn(theirs, all_cmds)
        for ours in ("session-start.sh", "prompt-nudge.sh", "fork-nudge.sh"):
            self.assertFalse(any(ours in c for c in all_cmds), all_cmds)
        self.assertFalse(os.path.exists(os.path.join(target, "ghost-intel-hooks")))

    def test_reinstall_after_user_edit_still_preserves_edit_on_uninstall(self):
        orig = self._sample_settings_bytes()
        target = self._make_target("reinstall-edit", settings_bytes=orig)
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)

        settings_path = os.path.join(target, "settings.json")
        obj = _read_json(settings_path)
        obj["custom_key"] = 42
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)

        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target]).returncode, 0)
        final = _read_json(settings_path)
        self.assertEqual(final["custom_key"], 42)
        all_cmds = [h.get("command", "") for groups in final.get("hooks", {}).values() for g in groups for h in g.get("hooks") or []]
        self.assertFalse(any("ghost-intel-hooks" in c for c in all_cmds))

    def test_install_without_prior_settings_file_uninstalls_cleanly(self):
        # Unchanged: settings.json is removed completely.
        target1 = os.path.join(self.tmp, "fresh-unchanged")
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target1]).returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(target1, "settings.json")))
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target1]).returncode, 0)
        self.assertFalse(os.path.exists(target1))

        # Edited: settings.json stays with user keys and no hooks key.
        target2 = os.path.join(self.tmp, "fresh-edited")
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target2]).returncode, 0)
        sp = os.path.join(target2, "settings.json")
        obj = _read_json(sp)
        obj["model"] = "opus"
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2)
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target2]).returncode, 0)
        self.assertEqual(_read_json(sp), {"model": "opus"})

    def test_pending_written_before_any_file_change_and_atomic_write_fsync_rename_reread(self):
        mod = _load_hooks_install()
        orig = self._sample_settings_bytes()
        target = self._make_target("pending-first", settings_bytes=orig)

        # Crash right after pending record is written: pending exists with original bytes, no target file changed.
        with self.assertRaises(mod.InstallCrash):
            mod.install(target, failpoint="after_pending")
        pending_path = os.path.join(target, "ghost-intel-hooks", "pending.json")
        self.assertTrue(os.path.isfile(pending_path))
        self.assertEqual(_read_bytes(os.path.join(target, "settings.json")), orig)
        self.assertFalse(os.path.exists(os.path.join(target, "ghost-intel-hooks", "hooks")))
        pending = _read_json(pending_path)
        settings_entry = next(e for e in pending["files"] if e["path"] == "settings.json")
        self.assertEqual(base64.b64decode(settings_entry["original_b64"]), orig)

        # Verify atomic_write performs temp file -> fsync -> rename -> re-read.
        calls = []
        real_fsync, real_replace = os.fsync, os.replace

        def spy_fsync(fd):
            calls.append("fsync")
            return real_fsync(fd)

        def spy_replace(src, dst):
            calls.append(("replace", os.path.dirname(src) == os.path.dirname(dst), os.path.basename(src).startswith(".ghost-tmp-")))
            return real_replace(src, dst)

        probe = os.path.join(self.tmp, "atomic.bin")
        with mock.patch("os.fsync", side_effect=spy_fsync), mock.patch("os.replace", side_effect=spy_replace):
            mod.atomic_write(probe, b"hello atomic\n", 0o600)
        self.assertIn("fsync", calls)
        replace_calls = [c for c in calls if isinstance(c, tuple) and c[0] == "replace"]
        self.assertEqual(replace_calls, [("replace", True, True)])
        self.assertLess(calls.index("fsync"), calls.index(replace_calls[0]))
        self.assertEqual(_read_bytes(probe), b"hello atomic\n")
        self.assertFalse(any(n.startswith(".ghost-tmp-") for n in os.listdir(self.tmp)))

        # Re-read mismatch is caught and raises OSError.
        with mock.patch.object(mod, "_read_bytes", return_value=b"corrupted"):
            with self.assertRaises(OSError):
                mod.atomic_write(probe, b"expected", 0o600)

    def test_crash_at_every_failpoint_is_rolled_back_by_next_run(self):
        orig = self._sample_settings_bytes()
        for fp in ("after_pending", "after_first_hook", "after_hooks", "after_settings", "after_journal"):
            with self.subTest(failpoint=fp):
                target = self._make_target("crash-" + fp, settings_bytes=orig, mode=0o640)
                before = _snapshot(target)
                crash = self.sh(["bash", INSTALL_HOOKS, "--target", target], GHOST_INSTALL_FAILPOINT=fp)
                self.assertNotEqual(crash.returncode, 0, fp)
                self.assertTrue(os.path.isfile(os.path.join(target, "ghost-intel-hooks", "pending.json")), fp)

                # Next run with --recover-only rolls back completely to exact pre-crash bytes and directory state.
                rec = self.sh(["bash", INSTALL_HOOKS, "--target", target, "--recover-only"])
                self.assertEqual(rec.returncode, 0, rec.stdout + rec.stderr)
                self.assertEqual(_read_bytes(os.path.join(target, "settings.json")), orig)
                self.assertEqual(os.stat(os.path.join(target, "settings.json")).st_mode & 0o7777, 0o640)
                self.assertEqual(_snapshot(target), before)

        # Crash mid-install -> next normal install rolls back first, installs cleanly, and uninstall still restores TRUE original bytes.
        target = self._make_target("crash-then-install", settings_bytes=orig, mode=0o640)
        before = _snapshot(target)
        crash = self.sh(["bash", INSTALL_HOOKS, "--target", target], GHOST_INSTALL_FAILPOINT="after_settings")
        self.assertNotEqual(crash.returncode, 0)
        self.assertNotEqual(_read_bytes(os.path.join(target, "settings.json")), orig)
        rerun = self.sh(["bash", INSTALL_HOOKS, "--target", target])
        self.assertEqual(rerun.returncode, 0, rerun.stdout + rerun.stderr)
        self.assertIn("Rolled back", rerun.stdout)
        u = self.sh(["bash", UNINSTALL_HOOKS, "--target", target])
        self.assertEqual(u.returncode, 0, u.stdout + u.stderr)
        self.assertEqual(_read_bytes(os.path.join(target, "settings.json")), orig)
        self.assertEqual(_snapshot(target), before)

        # Crash mid-install -> next uninstall rolls back completely to exact pre-crash state.
        target_u = self._make_target("crash-then-uninstall", settings_bytes=orig, mode=0o640)
        before_u = _snapshot(target_u)
        self.assertNotEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target_u], GHOST_INSTALL_FAILPOINT="after_settings").returncode, 0)
        u2 = self.sh(["bash", UNINSTALL_HOOKS, "--target", target_u])
        self.assertEqual(u2.returncode, 0, u2.stdout + u2.stderr)
        self.assertEqual(_read_bytes(os.path.join(target_u, "settings.json")), orig)
        self.assertEqual(_snapshot(target_u), before_u)

        # Crash mid-reinstall -> next recover restores the prior committed install, and uninstall restores the very first original.
        target2 = self._make_target("crash-reinstall", settings_bytes=orig)
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target2]).returncode, 0)
        committed = _snapshot(target2)
        crash2 = self.sh(["bash", INSTALL_HOOKS, "--target", target2], GHOST_INSTALL_FAILPOINT="after_journal")
        self.assertNotEqual(crash2.returncode, 0)
        rec2 = self.sh(["bash", INSTALL_HOOKS, "--target", target2, "--recover-only"])
        self.assertEqual(rec2.returncode, 0, rec2.stdout + rec2.stderr)
        self.assertEqual(_snapshot(target2), committed)
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target2]).returncode, 0)
        self.assertEqual(_read_bytes(os.path.join(target2, "settings.json")), orig)

    def test_install_never_flips_global_hook_switch_and_never_touches_other_hooks(self):
        # 1. disableAllHooks: true stays true; allowManagedHooksOnly stays true; all other hooks stay intact.
        initial = {
            "disableAllHooks": True,
            "allowManagedHooksOnly": True,
            "model": "sonnet",
            "hooks": {
                "SessionStart": [{"hooks": [{"type": "command", "command": "their-start.sh", "timeout": 12}]}],
                "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "their-prompt.sh"}]}],
                "PreToolUse": [{"matcher": "Write|Edit|Bash", "hooks": [{"type": "command", "command": "their-guard.sh", "statusMessage": "keep"}]}],
                "PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "their-post.sh"}]}],
                "Stop": [{"hooks": [{"type": "command", "command": "their-stop.sh", "async": True}]}],
            },
        }
        orig_bytes = (json.dumps(initial, indent=2) + "\n").encode("utf-8")
        target = self._make_target("switch-true", settings_bytes=orig_bytes)
        p = self.sh(["bash", INSTALL_HOOKS, "--target", target])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        after = _read_json(os.path.join(target, "settings.json"))
        self.assertIs(after["disableAllHooks"], True)
        self.assertIs(after["allowManagedHooksOnly"], True)
        for ev, orig_groups in initial["hooks"].items():
            self.assertEqual(after["hooks"][ev][:len(orig_groups)], orig_groups, ev)
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertEqual(_read_bytes(os.path.join(target, "settings.json")), orig_bytes)

        # 2. disableAllHooks: false stays false.
        target_f = self._make_target("switch-false", settings_bytes=b'{"disableAllHooks": false}\n')
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target_f]).returncode, 0)
        after_f = _read_json(os.path.join(target_f, "settings.json"))
        self.assertIs(after_f["disableAllHooks"], False)

        # 3. No disableAllHooks key: never added.
        target_none = self._make_target("switch-none", settings_bytes=b'{"model": "x"}\n')
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target_none]).returncode, 0)
        after_none = _read_json(os.path.join(target_none, "settings.json"))
        self.assertNotIn("disableAllHooks", after_none)

    def test_symlinked_settings_stays_symlink_through_install_and_uninstall(self):
        real_dir = self.folder("dotfiles")
        real_file = os.path.join(real_dir, "settings.json")
        orig = self._sample_settings_bytes()
        with open(real_file, "wb") as f:
            f.write(orig)
        target = self.folder("symlink-target")
        link_path = os.path.join(target, "settings.json")
        os.symlink(real_file, link_path)

        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertTrue(os.path.islink(link_path))
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertTrue(os.path.islink(link_path))
        self.assertEqual(_read_bytes(real_file), orig)

    def test_refuses_missing_target_and_broken_json_and_dry_run_writes_nothing(self):
        self.assertNotEqual(self.sh(["bash", INSTALL_HOOKS]).returncode, 0)
        self.assertNotEqual(self.sh(["bash", INSTALL_HOOKS, "--target", ""]).returncode, 0)
        self.assertNotEqual(self.sh(["bash", UNINSTALL_HOOKS]).returncode, 0)
        self.assertEqual(os.listdir(self.home), [])

        broken = self._make_target("broken", settings_bytes=b"{ not valid json")
        before = _snapshot(broken)
        self.assertNotEqual(self.sh(["bash", INSTALL_HOOKS, "--target", broken]).returncode, 0)
        self.assertEqual(_snapshot(broken), before)

        dry_target = self._make_target("dry", settings_bytes=self._sample_settings_bytes())
        before_dry = _snapshot(dry_target)
        dry = self.sh(["bash", INSTALL_HOOKS, "--target", dry_target, "--dry-run"])
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertIn("DRY RUN", dry.stdout)
        self.assertEqual(_snapshot(dry_target), before_dry)

    # ---- lane 17b: the outside review's scenarios, each in a temp HOME

    def _hooks_source(self, name):
        """A stand-in Ghost Intel folder (only the hook scripts the installer copies), so two 'clones' can differ."""
        src = self.folder(name)
        shutil.copytree(os.path.join(REPO, "hooks"), os.path.join(src, "hooks"), dirs_exist_ok=True)
        return src

    def _our_commands(self, settings_path):
        obj = _read_json(settings_path)
        return [h["command"] for groups in obj.get("hooks", {}).values() for g in groups for h in g.get("hooks") or []
                if "ghost-intel-hooks" in h.get("command", "")]

    def test_recovery_after_install_never_overwrites_an_edit_made_after_the_failure(self):
        target = self._make_target("edit-after-fail", settings_bytes=b'{"model": "sonnet"}')
        crash = self.sh(["bash", INSTALL_HOOKS, "--target", target], GHOST_INSTALL_FAILPOINT="after_hooks")
        self.assertEqual(crash.returncode, 99)
        sp = os.path.join(target, "settings.json")
        mine = b'{"model": "opus", "permissions": {"allow": ["Bash(ls)"]}}'
        with open(sp, "wb") as f:
            f.write(mine)
        pending = os.path.join(target, "ghost-intel-hooks", "pending.json")
        # the next install, a recover-only run and an uninstall must each stop, name the file, and keep the record
        for args in (["bash", INSTALL_HOOKS, "--target", target], ["bash", INSTALL_HOOKS, "--target", target, "--recover-only"],
                     ["bash", UNINSTALL_HOOKS, "--target", target]):
            with self.subTest(args=args[1:]):
                p = self.sh(args)
                self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertIn("settings.json", p.stderr)
                self.assertEqual(_read_bytes(sp), mine)
                self.assertTrue(os.path.isfile(pending))

    def test_recovery_after_a_crashed_install_then_edit_is_also_safe_for_uninstall(self):
        target = self._make_target("edit-after-fail-u", settings_bytes=b'{"model": "sonnet"}')
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target], GHOST_INSTALL_FAILPOINT="after_settings").returncode, 99)
        sp = os.path.join(target, "settings.json")
        mine = json.dumps(dict(_read_json(sp), model="opus", permissions={"allow": ["Bash(ls)"]})).encode()
        with open(sp, "wb") as f:
            f.write(mine)
        p = self.sh(["bash", UNINSTALL_HOOKS, "--target", target])
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(_read_bytes(sp), mine)
        self.assertTrue(os.path.isfile(os.path.join(target, "ghost-intel-hooks", "pending.json")))

    def test_recovery_still_restores_when_the_file_is_exactly_what_the_crash_left(self):
        orig = b'{"model": "sonnet"}'
        for fp in ("after_hooks", "after_settings", "after_journal"):
            with self.subTest(failpoint=fp):
                target = self._make_target("same-" + fp, settings_bytes=orig)
                before = _snapshot(target)
                self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target], GHOST_INSTALL_FAILPOINT=fp).returncode, 99)
                self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target, "--recover-only"]).returncode, 0)
                self.assertEqual(_snapshot(target), before)

    def test_a_real_install_error_rolls_back_right_away(self):
        if os.geteuid() == 0:
            self.skipTest("root ignores folder permissions")
        orig = b'{"model": "sonnet"}'
        target = self._make_target("readonly-hooks", settings_bytes=orig)
        hooks_dir = os.path.join(target, "ghost-intel-hooks", "hooks")
        os.makedirs(hooks_dir)
        before = _snapshot(target)
        os.chmod(hooks_dir, 0o500)
        self.addCleanup(os.chmod, hooks_dir, 0o700)
        p = self.sh(["bash", INSTALL_HOOKS, "--target", target])
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("ermission", p.stderr)
        self.assertFalse(os.path.exists(os.path.join(target, "ghost-intel-hooks", "pending.json")))
        self.assertEqual(_read_bytes(os.path.join(target, "settings.json")), orig)
        self.assertEqual(_snapshot(target), before)

    def test_reinstall_from_a_moved_clone_swaps_our_commands_in_place_and_updates_the_journal(self):
        orig = self._sample_settings_bytes()
        target = self._make_target("moved", settings_bytes=orig)
        a, b = self._hooks_source("clone A"), self._hooks_source("clone B")
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target, "--source", a]).returncode, 0)
        sp = os.path.join(target, "settings.json")
        first = _read_json(sp)
        p = self.sh(["bash", INSTALL_HOOKS, "--target", target, "--source", b])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        cmds = self._our_commands(sp)
        self.assertEqual(len(cmds), 4, cmds)
        self.assertTrue(all("clone B" in c and "clone A" not in c for c in cmds), cmds)
        # in place: same groups, same order, nothing else moved
        second = _read_json(sp)
        for ev in first["hooks"]:
            self.assertEqual([len(g["hooks"]) for g in first["hooks"][ev]], [len(g["hooks"]) for g in second["hooks"][ev]], ev)
        self.assertEqual(sorted(_read_json(os.path.join(target, "ghost-intel-hooks", "journal.json"))["commands"].values()), sorted(cmds))
        # the old path is gone, so the swap is what keeps the hooks working: run one
        shutil.rmtree(a)
        ss = next(c for c in cmds if "session-start.sh" in c)
        self.assertIn("clone B", ss)
        # uninstall removes exactly what is there now and restores the first original bytes
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertEqual(_read_bytes(sp), orig)
        self.assertFalse(os.path.exists(os.path.join(target, "ghost-intel-hooks")))

    def test_a_dangling_settings_symlink_is_undone_exactly(self):
        real_dir = self.folder("dot")
        real_file = os.path.join(real_dir, "settings.json")
        target = self.folder("dangling-target")
        link = os.path.join(target, "settings.json")
        os.symlink(real_file, link)
        before_dot = _snapshot(real_dir)
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertTrue(os.path.islink(link))
        self.assertTrue(os.path.isfile(real_file))
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertTrue(os.path.islink(link))
        self.assertEqual(os.readlink(link), real_file)
        self.assertFalse(os.path.exists(real_file))
        self.assertEqual(_snapshot(real_dir), before_dot)

    def test_a_crash_with_a_dangling_symlink_rolls_back_and_keeps_the_link(self):
        real_dir = self.folder("dot2")
        real_file = os.path.join(real_dir, "settings.json")
        target = self.folder("dangling-crash")
        link = os.path.join(target, "settings.json")
        os.symlink(real_file, link)
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target], GHOST_INSTALL_FAILPOINT="after_settings").returncode, 99)
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target, "--recover-only"]).returncode, 0)
        self.assertTrue(os.path.islink(link))
        self.assertFalse(os.path.exists(real_file))

    def test_a_symlink_into_a_folder_that_does_not_exist_is_refused_and_creates_nothing(self):
        target = self.folder("dangling-deep")
        os.symlink(os.path.join(self.tmp, "nowhere", "settings.json"), os.path.join(target, "settings.json"))
        before = _snapshot(target)
        p = self.sh(["bash", INSTALL_HOOKS, "--target", target])
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "nowhere")))
        self.assertEqual(_snapshot(target), before)

    def test_a_target_starting_with_a_tilde_is_expanded_and_nothing_lands_in_the_repo_or_the_folder_you_are_in(self):
        where = self.folder("cwd")
        p = self.sh(["bash", INSTALL_HOOKS, "--target", "~/cfg"], cwd=where)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.home, "cfg", "settings.json")))
        self.assertEqual(os.listdir(where), [])
        self.assertFalse(os.path.exists(os.path.join(REPO, "~")))
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", "~/cfg"], cwd=where).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.home, "cfg")))
        # a ~name that cannot be expanded is refused, not made into a folder called "~name"
        bad = self.sh(["bash", INSTALL_HOOKS, "--target", "~no-such-user-xyz/cfg"], cwd=where)
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(os.listdir(where), [])

    def test_a_target_inside_the_repository_is_refused(self):
        for sub in ("sandbox-cfg", os.path.join("docs", "x")):
            inside = os.path.join(REPO, sub)
            self.assertFalse(os.path.exists(inside))
            for script in (INSTALL_HOOKS, UNINSTALL_HOOKS):
                p = self.sh(["bash", script, "--target", inside])
                self.assertNotEqual(p.returncode, 0, p.stdout)
                self.assertIn("repository", p.stderr)
            self.assertFalse(os.path.exists(inside))

    def test_planning_happens_under_the_lock_and_the_lock_file_is_never_swapped(self):
        import fcntl
        mod = _load_hooks_install()
        target = self._make_target("locked", settings_bytes=b"{}")
        real_plan = mod._plan
        seen = []

        def spy(*a, **k):
            fd = os.open(mod._lock_path(os.path.abspath(target)), os.O_RDWR)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    seen.append("free")
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except BlockingIOError:
                    seen.append("held")
            finally:
                os.close(fd)
            return real_plan(*a, **k)

        with mock.patch.object(mod, "_plan", spy):
            mod.install(target)
        self.assertEqual(seen, ["held"])
        lock = mod._lock_path(os.path.abspath(target))
        ino = os.stat(lock).st_ino
        mod.install(target)                                    # a reinstall and a recovery leave the same lock file in place
        mod.recover(target)
        self.assertEqual(os.stat(lock).st_ino, ino)

    def test_install_and_uninstall_racing_each_other_never_fail_or_corrupt(self):
        orig = b'{"model": "sonnet"}'
        target = self._make_target("race", settings_bytes=orig)
        procs = []
        for i in range(8):
            script = INSTALL_HOOKS if i % 2 == 0 else UNINSTALL_HOOKS
            procs.append(subprocess.Popen(["bash", script, "--target", target], env=self.env(), cwd=self.tmp, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        results = [(p.wait(timeout=patient(120)), p.stderr.read()) for p in procs]
        for code, err in results:
            self.assertEqual((code, err), (0, ""), results)
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertEqual(_read_bytes(os.path.join(target, "settings.json")), orig)
        self.assertFalse(os.path.exists(os.path.join(target, "ghost-intel-hooks")))

    def test_recovery_never_recreates_a_settings_file_the_person_removed_after_the_failure(self):
        target = self._make_target("removed-after-fail", settings_bytes=b'{"model": "sonnet"}')
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target], GHOST_INSTALL_FAILPOINT="after_hooks").returncode, 99)
        sp = os.path.join(target, "settings.json")
        os.remove(sp)                                           # neither the original nor what the install planned
        p = self.sh(["bash", INSTALL_HOOKS, "--target", target, "--recover-only"])
        self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("settings.json", p.stderr)
        self.assertFalse(os.path.exists(sp))
        self.assertTrue(os.path.isfile(os.path.join(target, "ghost-intel-hooks", "pending.json")))

    def test_the_lock_file_is_dropped_once_and_only_after_the_folders_inside_are_gone(self):
        """A second drop could remove the lock file of the run that came next; a folder removed after the drop could be one
        that run is already using."""
        mod = _load_hooks_install()
        real_drop = mod._drop_lock_file

        def run(label, action, expect_error=None):
            target = self._make_target(label, settings_bytes=b"{}")
            inner = os.path.join(target, "ghost-intel-hooks", "hooks")
            drops = []

            def spy(t):
                drops.append(os.path.isdir(inner))
                real_drop(t)

            with self.subTest(label):
                with mock.patch.object(mod, "_drop_lock_file", spy):
                    action(target)
                self.assertEqual(drops, [False])

        def failed_install(target):
            def boom(*a, **k):
                os.makedirs(os.path.join(target, "ghost-intel-hooks", "hooks"))
                raise OSError("disk full")
            with mock.patch.object(mod, "_apply", boom):
                with self.assertRaises(OSError):
                    mod.install(target)

        def failed_after_writing(target):
            real_write = mod.atomic_write

            def write(path, data, mode=None):
                if path.endswith("journal.json"):
                    raise OSError("disk full")
                real_write(path, data, mode)
            with mock.patch.object(mod, "atomic_write", write):
                with self.assertRaises(OSError):
                    mod.install(target)

        def uninstall_after_crash(target):
            with self.assertRaises(mod.InstallCrash):
                mod.install(target, failpoint="after_hooks")
            mod.uninstall(target)

        def plain_uninstall(target):
            mod.install(target)
            mod.uninstall(target)

        run("drop-failed-early", failed_install)
        run("drop-failed-late", failed_after_writing)
        run("drop-crash-uninstall", uninstall_after_crash)
        run("drop-uninstall", plain_uninstall)

    def _installed_stop_command(self, target):
        groups = _read_json(os.path.join(target, "settings.json"))["hooks"].get("Stop", [])
        ours = [h for g in groups for h in g["hooks"] if "stop-wake.sh" in h.get("command", "")]
        self.assertEqual(len(ours), 1, groups)
        return ours[0]

    def test_the_direct_install_registers_every_hook_the_plugin_does(self):
        target = self._make_target("parity", settings_bytes=b"{}")
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)
        mine = _read_json(os.path.join(target, "settings.json"))["hooks"]
        plugin = _read_json(os.path.join(REPO, "hooks", "hooks.json"))["hooks"]
        self.assertEqual(sorted(mine), sorted(plugin))
        for event, groups in plugin.items():
            want, got = groups[0]["hooks"][0], mine[event][0]["hooks"][0]
            for key in ("async", "asyncRewake", "timeout"):
                self.assertEqual(got.get(key), want.get(key), (event, key))
            script = re.search(r"[a-z-]+\.sh", want["command"]).group(0)
            self.assertIn(script, got["command"])
            self.assertTrue(os.path.isfile(os.path.join(target, "ghost-intel-hooks", "hooks", script)), script)

    def test_the_installed_stop_hook_wakes_the_agent_for_a_late_pick(self):
        target = self._make_target("wakes", settings_bytes=self._sample_settings_bytes())
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)
        command = self._installed_stop_command(target)["command"]
        state = self.folder("wake-state")
        os.makedirs(os.path.join(state, "later"))
        fork_id = "f20261212-abcdef"
        with open(os.path.join(state, "later", fork_id + ".result.json"), "w") as f:
            json.dump({"fork_id": fork_id, "project": "alpha", "question": "Which hero?", "change": True, "chosen": 0,
                       "chosen_path": "/w/a.html"}, f)
        transcript = os.path.join(self.tmp, "session.jsonl")

        def stop(lines):
            with open(transcript, "w") as f:
                f.write(lines + "\n")
            return subprocess.run(["sh", "-c", command], input=json.dumps({"session_id": "s-direct", "transcript_path": transcript}),
                                  capture_output=True, text=True, timeout=patient(60),
                                  env=self.env(GHOST_STATE=state, GHOST_PYTHON=sys.executable, GHOST_WAKE_POLL="0.1",
                                               TMPDIR=self.tmp))

        quiet = stop('{"type": "user"}')
        self.assertEqual((quiet.returncode, quiet.stderr), (0, ""))
        woke = stop(away_line(fork_id))
        self.assertEqual(woke.returncode, 2, woke.stdout + woke.stderr)
        self.assertIn(fork_id, woke.stderr)
        os.remove(os.path.join(target, "ghost-intel-hooks", "hooks", "stop-wake.sh"))
        self.assertEqual(stop(away_line(fork_id)).returncode, 0)        # a removed script never wakes or blocks

    def test_a_link_that_leads_into_the_repository_is_refused_and_nothing_is_written_there(self):
        for label, name in (("link-settings", "settings.json"), ("link-folder", "ghost-intel-hooks")):
            with self.subTest(name):
                target = self.folder(label)
                inside = os.path.join(REPO, "sandbox-" + label)
                self.assertFalse(os.path.lexists(inside))
                self.addCleanup(lambda p=inside: shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p)
                                else os.path.lexists(p) and os.remove(p))
                os.symlink(inside, os.path.join(target, name))
                for script in (INSTALL_HOOKS, UNINSTALL_HOOKS):
                    p = self.sh(["bash", script, "--target", target])
                    if script == INSTALL_HOOKS or name == "settings.json":
                        self.assertNotEqual(p.returncode, 0, p.stdout)
                    self.assertFalse(os.path.lexists(inside), p.stdout + p.stderr)

    def test_the_privacy_page_says_a_linked_file_is_written_outside_the_target(self):
        with open(os.path.join(REPO, "docs", "privacy.md"), encoding="utf-8") as f:
            line = next(l for l in f if "scripts/install-hooks.sh --target" in l)
        self.assertNotIn("everything it writes stays inside `<dir>`:", line)
        self.assertIn("link", line)
        self.assertIn("outside `<dir>`", line)

    def test_recovery_restores_the_previous_journal(self):
        orig = self._sample_settings_bytes()
        target = self._make_target("prev-journal", settings_bytes=orig)
        a, b = self._hooks_source("src one"), self._hooks_source("src two")
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target, "--source", a]).returncode, 0)
        jpath = os.path.join(target, "ghost-intel-hooks", "journal.json")
        committed_journal = _read_bytes(jpath)
        committed = _snapshot(target)
        crash = self.sh(["bash", INSTALL_HOOKS, "--target", target, "--source", b], GHOST_INSTALL_FAILPOINT="after_journal")
        self.assertEqual(crash.returncode, 99)
        self.assertNotEqual(_read_bytes(jpath), committed_journal)      # the crash really did write a new journal
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target, "--recover-only"]).returncode, 0)
        self.assertEqual(_read_bytes(jpath), committed_journal)
        self.assertEqual(_snapshot(target), committed)

    def test_reinstall_keeps_a_hook_script_the_person_edited(self):
        orig = self._sample_settings_bytes()
        target = self._make_target("edited-script", settings_bytes=orig)
        self.assertEqual(self.sh(["bash", INSTALL_HOOKS, "--target", target]).returncode, 0)
        script = os.path.join(target, "ghost-intel-hooks", "hooks", "prompt-nudge.sh")
        with open(script, "ab") as f:
            f.write(b"\n# my own change\n")
        mine = _read_bytes(script)
        p = self.sh(["bash", INSTALL_HOOKS, "--target", target])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(_read_bytes(script), mine)
        self.assertIn("edited after install", p.stdout)
        self.assertEqual(self.sh(["bash", UNINSTALL_HOOKS, "--target", target]).returncode, 0)
        self.assertEqual(_read_bytes(script), mine)                    # uninstall keeps it too
        self.assertEqual(_read_bytes(os.path.join(target, "settings.json")), orig)


if __name__ == "__main__":
    unittest.main()
