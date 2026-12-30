"""Lane 36: safe for a stranger to install.
  1. The history seed is OFF unless GHOST_AUTOSEED turns it on. A session start with no setting opens nothing outside the state folder
     and the project folder, starts no seed, and says once per project (in one plain line) that the seed exists and how to try it.
  2. The headless shell keeps its sandbox: no code starts it with the no-sandbox flag, and every kind of drawing still works.
  4. The state folder is private: every folder Ghost Intel makes under it is 700 and every file 600, whatever the umask; a tree made
     before this is tightened once (a link inside it is never followed); a chmod that fails never fails a command.
Real hooks, real bin/ commands, a fake HOME and temp folders. No real model, no window, no real state."""
import json, os, select, shutil, stat, subprocess, sys, tempfile, textwrap, time, unittest
from unittest import mock

from tests.support import REPO, HermeticCase, patient
from ghost import adapters, autoseed, cardcheck, llm, render, see, state as state_mod
from ghost.state import State

HOOK = os.path.join(REPO, "hooks", "session-start.sh")
PROMPT_HOOK = os.path.join(REPO, "hooks", "prompt-nudge.sh")
FORK = os.path.join(REPO, "bin", "ghost-fork")
NO_SANDBOX = "--no-" + "sandbox"          # split so the scan below does not find this file


def git_repo(path, files):
    """A git repo with one commit of `files` ({name: text}), dated now."""
    os.makedirs(path)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "-C", path, "init", "-q"], check=True, env=env)
    for name, text in files.items():
        with open(os.path.join(path, name), "w") as f:
            f.write(text)
    subprocess.run(["git", "-C", path, "add", "--"] + sorted(files), check=True, env=env)
    subprocess.run(["git", "-C", path, "commit", "-qm", "c"], check=True, env=env)
    return path


AUDIT = textwrap.dedent('''
    import os, sys
    _fd = os.open(os.environ["GHOST_TEST_AUDIT"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    def _hook(ev, args):
        if ev in ("open", "os.listdir", "os.scandir"):
            p = args[0] if args else None
            if isinstance(p, bytes):
                p = os.fsdecode(p)
            if isinstance(p, str):
                os.write(_fd, ("%s\\t%s\\n" % (ev, os.path.abspath(p))).encode())
        elif ev == "subprocess.Popen":
            os.write(_fd, ("run\\t%s\\n" % " ".join(map(str, args[1] or []))).encode())
    sys.addaudithook(_hook)
''')


class SessionStart(HermeticCase):
    """A stranger's first session: a fake HOME that holds other projects with UI history, Claude Code session folders for them and a
    user-level CLAUDE.md. Every file a Python step of the hook opens or lists, and every program it starts, is written to a log by an
    audit hook (sitecustomize on PYTHONPATH)."""

    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        self.home = os.path.join(self.tmp, "home")
        cfg = os.path.join(self.home, ".claude")
        os.makedirs(os.path.join(cfg, "projects"))
        with open(os.path.join(cfg, "CLAUDE.md"), "w") as f:
            f.write('- "Always keep the corners square on every card"\n')
        for name in ("billing", "atlas"):
            other = git_repo(os.path.join(self.home, "code", name), {"a.css": ".card{border-radius:2px}\n", "CLAUDE.md": "# notes\n"})
            os.makedirs(os.path.join(cfg, "projects", autoseed._enc(other)))
        self.project = git_repo(os.path.join(self.tmp, "work", "shop"), {"b.css": ".x{color:red}\n"})
        self.state_root = os.path.join(self.home, ".vantis", "ghost_state")       # the default: nothing is set
        aud = os.path.join(self.tmp, "audit")
        os.makedirs(aud)
        with open(os.path.join(aud, "sitecustomize.py"), "w") as f:
            f.write(AUDIT)
        self.log = os.path.join(self.tmp, "audit.log")
        self.env = {k: v for k, v in os.environ.items() if k not in ("GHOST_AUTOSEED", "GHOST_STATE", "CLAUDE_CONFIG_DIR")}
        self.pyc = os.path.realpath(tempfile.mkdtemp(prefix="ghost-test-pyc-"))   # Python's own byte code cache: not the user's files
        self.addCleanup(shutil.rmtree, self.pyc, True)
        self.env.update(HOME=self.home, PYTHONPATH=aud, GHOST_TEST_AUDIT=self.log, PYTHONDONTWRITEBYTECODE="1",
                        GHOST_LLM_CMD="false", PYTHONPYCACHEPREFIX=self.pyc)

    def hook(self, folder=None, **env):
        """Run the SessionStart hook, then wait until it AND every process it started have let go of a pipe they all inherit (a
        background seed start keeps it open while it runs), so the log is complete when this returns. -> stdout."""
        r, w = os.pipe()
        p = subprocess.Popen(["bash", HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env=dict(self.env, **env), pass_fds=(w,), cwd=folder or self.project)
        os.close(w)
        out, err = p.communicate(json.dumps({"cwd": folder or self.project}), timeout=patient(30))
        deadline = time.monotonic() + patient(30)
        try:
            while time.monotonic() < deadline:
                ready, _, _ = select.select([r], [], [], 0.5)
                if ready and not os.read(r, 4096):
                    break
            else:
                self.fail("a process the hook started was still running after %d s" % patient(30))
        finally:
            os.close(r)
        self.assertEqual(p.returncode, 0, err)
        return out

    def logged(self):
        try:
            with open(self.log) as f:
                return [l.rstrip("\n").split("\t", 1) for l in f if "\t" in l]
        except FileNotFoundError:
            return []

    def notice(self, out):
        return [l for l in out.splitlines() if "GHOST_AUTOSEED=1" in l]

    def test_a_fresh_session_with_no_setting_starts_no_seed_and_opens_nothing_outside_the_state_and_the_project(self):
        out = self.hook()
        self.assertIn("Ghost Intel standing rule", out)
        runs = [a for ev, a in self.logged() if ev == "run"]
        self.assertFalse([a for a in runs if "autoseed" in a or "git" in a.split()[:1]],
                         "the history seed must stay off unless GHOST_AUTOSEED=1: fix autoseed.enabled() and seed_on() in "
                         "hooks/session-start.sh so an unset value is off")
        state, inside = os.path.realpath(self.state_root), lambda r, k: r == k or r.startswith(k + os.sep)
        seen = [os.path.realpath(p) for ev, p in self.logged() if ev != "run"]
        self.assertIn(os.path.join(state, "sheet.json"), seen, "the audit log must show the hook reading this fake user's state "
                                                               "(HOME is the fake home): without that this test proves nothing")
        common = subprocess.run(["git", "-C", REPO, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True,
                                text=True).stdout.strip()
        allowed = [state, os.path.realpath(self.project), self.pyc, os.path.realpath(REPO), os.path.realpath(sys.base_prefix), "/dev"]
        allowed += [os.path.realpath(common)] if common else []          # the plugin checkout's own git folder (state.DATA_TREES)
        outside = sorted({r for r in seen if not any(inside(r, k) for k in allowed)})
        self.assertEqual(outside, [], "a session start opened files that are not the state, the project, the plugin or Python: "
                                      "whatever opens them must wait for GHOST_AUTOSEED=1 or a hand-run ghost-fork seed")

    def test_the_seed_is_named_once_per_project_with_the_dry_run_and_how_to_turn_it_on(self):
        first = self.notice(self.hook())
        self.assertEqual(len(first), 1, "the first session in a project with no seed record says the seed exists, in one line")
        self.assertIn("ghost-fork seed --project shop --dry-run", first[0])
        self.assertNotIn("\u2014", first[0])
        self.assertEqual(self.notice(self.hook()), [], "the line is said once per project (recorded in <state>/notices/)")
        other = git_repo(os.path.join(self.tmp, "work", "Blog Site"), {"c.css": ".y{}\n"})
        got = self.notice(self.hook(other))
        self.assertEqual(len(got), 1, "a second project gets its own one line")
        self.assertIn("--project 'Blog Site'", got[0])                       # a name with a space is quoted so it runs as written
        self.assertEqual(self.notice(self.hook(other)), [])
        for name in ("BLOG-SITE", "blog+site", "café", "cafe", "日本", "ünïcode"):   # names an older key lost a character of, or all of
            with self.subTest(project=name):
                folder = git_repo(os.path.join(self.tmp, "work", name), {"d.css": ".z{}\n"})
                self.assertEqual(len(self.notice(self.hook(folder))), 1, "each project has its own mark, even when only a symbol "
                                 "or an accent tells its name from another's: the mark is its key (ghost/memory.safe_name)")
                self.assertEqual(self.notice(self.hook(folder)), [])
        same = git_repo(os.path.join(self.tmp, "work", "blogsite"), {"d.css": ".z{}\n"})
        self.assertEqual(self.notice(self.hook(same)), [], "blogsite is the project Blog Site (one memory), so it was told already")
        mode = stat.S_IMODE(os.stat(os.path.join(self.state_root, "notices")).st_mode)
        self.assertEqual(mode, 0o700)

    def test_a_project_already_seeded_by_hand_hears_nothing(self):
        os.makedirs(os.path.join(self.state_root, "seeds"))
        with open(os.path.join(self.state_root, "seeds", "shop.json"), "w") as f:
            json.dump({"status": "seeded", "by": "hand"}, f)
        self.assertEqual(self.notice(self.hook()), [])

    def test_only_a_clear_yes_turns_the_seed_on_in_the_hook_and_in_python_alike(self):
        stub = os.path.join(self.tmp, "stub-python")                         # bin/ghost-fork runs this instead of Python: it only logs
        with open(stub, "w") as f:
            f.write('#!/bin/sh\nfor a in "$@"; do case "$a" in autoseed) echo "run\tautoseed" >> "%s";; esac; done\nexit 0\n' % self.log)
        os.chmod(stub, 0o755)
        table = {"1": True, " 1 ": True, "true": True, "TRUE": True, "yes": True, "On": True,
                 "": False, "0": False, "false": False, "off": False, "no": False, "2": False, "11": False, "enabled please": False}
        for value, on in table.items():
            with self.subTest(GHOST_AUTOSEED=value):
                open(self.log, "w").close()
                self.hook(GHOST_AUTOSEED=value, GHOST_PYTHON=stub)
                started = any(a == "autoseed" for ev, a in self.logged() if ev == "run")
                self.assertEqual(started, on, "hooks/session-start.sh seed_on() must agree with this table")
                with mock.patch.dict(os.environ, {"GHOST_AUTOSEED": value}):
                    self.assertEqual(autoseed.enabled(), on, "ghost/autoseed.enabled() must agree with this table")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GHOST_AUTOSEED", None)
            self.assertFalse(autoseed.enabled(), "no setting at all = off")


SHELL = see.headless_shell()            # found before a test points HOME at a temp folder


class Sandbox(HermeticCase):
    """The headless shell runs with its sandbox, and every way Ghost Intel draws still works. HOME is a temp folder, so the drawing
    caches (~/Library/Caches/ghost-intel) land there too."""

    def test_no_code_starts_the_headless_shell_without_its_sandbox(self):
        hits = []
        for top in ("ghost", "bin", "hooks", "scripts", "tests", "window", "bench"):
            for base, dirs, files in os.walk(os.path.join(REPO, top)):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", ".build")]
                for name in files:
                    p = os.path.join(base, name)
                    try:
                        with open(p, encoding="utf-8") as f:
                            text = f.read()
                    except (UnicodeDecodeError, OSError):
                        continue
                    hits += ["%s:%d" % (os.path.relpath(p, REPO), i) for i, l in enumerate(text.splitlines(), 1) if NO_SANDBOX in l]
        self.assertEqual(hits, [], "drop the flag: the shell draws the same pictures with its sandbox on (docs/privacy.md)")

    @unittest.skipUnless(SHELL, "no headless shell on this machine")
    def test_every_kind_of_drawing_works_and_none_passes_the_flag(self):
        os.environ["GHOST_SHELL"] = SHELL                                       # HermeticCase puts the environment back after
        seen, real = [], subprocess.run

        def spy(cmd, *a, **k):
            if cmd and cmd[0] == SHELL:
                seen.append(list(cmd))
            return real(cmd, *a, **k)
        page = ('<html><body style="margin:0;background:#1d3b6e"><h1 style="color:#fff;font:64px sans-serif">Pick me</h1>'
                '<div style="height:300px;background:#f2c14e"></div><script>document.documentElement.setAttribute("data-drawn","yes")'
                '</script></body></html>')
        other = page.replace("#1d3b6e", "#0f5a3a").replace("Pick me", "Or me")
        tmp = os.path.realpath(tempfile.mkdtemp(prefix="ghost-test-sb-"))
        try:
            with mock.patch.object(subprocess, "run", spy):
                png = os.path.join(tmp, "a.png")
                see.render_png(page, png)                                       # the See picture
                self.assertGreater(os.path.getsize(png), 500)
                self.assertIn('data-drawn="yes"', see.dump_dom(page))           # its scripts ran
                self.assertIsNotNone(see.motion(page))                          # frames over time (the scroll and motion reading)
                self.assertIsNone(cardcheck.check([page, other]))               # the card check draws both and finds them different
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertGreaterEqual(len(seen), 4)
        self.assertFalse([c for c in seen if NO_SANDBOX in c])


def modes(root):
    """[(path, mode)] of everything under root that is not private: a folder not 700, a file not 600. Links are not looked through."""
    bad = []
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            p = os.path.join(base, name)
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                continue
            want = 0o700 if stat.S_ISDIR(st.st_mode) else 0o600
            if stat.S_IMODE(st.st_mode) != want:
                bad.append((os.path.relpath(p, root), oct(stat.S_IMODE(st.st_mode))))
    return sorted(bad)


class Private(HermeticCase):
    """Run with umask 000 (the loosest there is): a writer that leans on the umask shows up as 666 or 777."""

    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)
        self.root = os.path.join(self.tmp, "ghost_state")
        self.env = dict(os.environ, GHOST_STATE=self.root, GHOST_LLM_CMD="false", PYTHONDONTWRITEBYTECODE="1",
                        GHOST_SHOW_CMD="%s %s show" % (sys.executable, os.path.join(REPO, "scripts", "robot-picker.py")))

    def sh(self, *args, **env):
        p = subprocess.run(list(args), capture_output=True, text=True, env=dict(self.env, **env), cwd=self.tmp, umask=0,
                           stdin=subprocess.DEVNULL, timeout=patient(240))
        return p

    def test_everything_a_real_run_writes_in_the_state_folder_is_private(self):
        p = self.sh(FORK, "tour", "--state", self.root)                     # every card kind once, through the robot picker
        self.assertIn("answers kept in", p.stdout, p.stderr)
        repo = git_repo(os.path.join(self.tmp, "repo"), {"a.css": ".card{border-radius:2px}\n"})
        for cmd in ([FORK, "seed", "--project", "shop", "--repo", repo], [os.path.join(REPO, "bin", "ghost-page"), "write", "--project", "shop"],
                    ["bash", "-c", 'printf \'{"cwd": "%s"}\' | bash "$0"' % repo, HOOK],
                    ["bash", "-c", 'printf \'{"session_id": "s1", "cwd": "%s"}\' | bash "$0"' % repo, PROMPT_HOOK]):
            p = self.sh(*cmd)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        old = os.umask(0)
        try:
            st = State(self.root)
            with mock.patch.dict(os.environ, {"GHOST_LLM_CMD": "echo hello"}):
                self.assertEqual(llm.ask("sys", "a prompt", st, "t:1"), "hello")  # a model reply saved in cache/
        finally:
            os.umask(old)
        for rel in ("sheet.json", "forks.jsonl", "builds", "pending", "cache", "seeds", "pages", "notices", "prompt-times.jsonl"):
            self.assertTrue(os.path.lexists(os.path.join(self.root, rel)), rel)
        self.assertTrue(any(n.endswith(".json") for n in os.listdir(os.path.join(self.root, "cache"))))
        self.maxDiff = None
        self.assertEqual(modes(self.root), [], "every folder under the state root must be made 700 and every file 600: use "
                                               "state.private_dirs / state.private_file (or State.write_json, append_jsonl) in that writer")
        self.assertEqual(stat.S_IMODE(os.stat(self.root).st_mode), 0o700)

    def old_tree(self):
        """A state folder as an older build left it (755 folders, 644 files), with a link to a file and a link to a folder outside."""
        os.makedirs(os.path.join(self.root, "lean"), 0o755)
        os.chmod(self.root, 0o755)
        for rel in ("sheet.json", "lean/shop.json", "forks.jsonl"):
            with open(os.path.join(self.root, rel), "w") as f:
                f.write("{}\n")
            os.chmod(os.path.join(self.root, rel), 0o644)
        out_dir = os.path.join(self.tmp, "elsewhere")
        os.makedirs(out_dir, 0o755)
        os.chmod(out_dir, 0o755)
        out_file = os.path.join(out_dir, "mine.txt")
        with open(out_file, "w") as f:
            f.write("not Ghost Intel's\n")
        os.chmod(out_file, 0o644)
        os.symlink(out_file, os.path.join(self.root, "link-to-file"))
        os.symlink(out_dir, os.path.join(self.root, "lean", "link-to-folder"))
        return out_dir, out_file

    def test_an_old_tree_is_tightened_once_and_a_link_inside_it_is_never_followed(self):
        out_dir, out_file = self.old_tree()
        State(self.root)
        self.assertEqual(modes(self.root), [])
        self.assertEqual(stat.S_IMODE(os.stat(self.root).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(out_file).st_mode), 0o644, "a link inside the state was followed: never chmod through one")
        self.assertEqual(stat.S_IMODE(os.stat(out_dir).st_mode), 0o755, "a link inside the state was followed: never chmod through one")
        self.assertTrue(os.path.exists(os.path.join(self.root, state_mod.TIGHTENED)))
        os.chmod(os.path.join(self.root, "sheet.json"), 0o644)                 # a later change by hand: the pass does not run again
        State(self.root)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.root, "sheet.json")).st_mode), 0o644,
                         "the tightening ran twice: it must check its record (state.TIGHTENED) first")

    def test_a_chmod_that_fails_never_fails_the_command(self):
        self.old_tree()
        stuck = os.path.join(self.root, "forks.jsonl")
        os.chflags(stuck, stat.UF_IMMUTABLE)                                   # a real chmod failure: the file is locked (chflags uchg)
        self.addCleanup(lambda: os.path.lexists(stuck) and os.chflags(stuck, 0))
        st = State(self.root)
        st.write_json("sheet.json", {"ok": 1})
        self.assertEqual(st.read_json("sheet.json", None), {"ok": 1})
        self.assertEqual(stat.S_IMODE(os.stat(stuck).st_mode), 0o644)
        self.assertEqual(st.read_json(state_mod.TIGHTENED, {}).get("failed"), 1, "the failed chmod is counted")
        self.assertEqual(modes(self.root), [("forks.jsonl", "0o644")], "the rest is still made private")

    def outside(self, *parts):
        """A folder or file that is NOT Ghost Intel's, outside the state: 755 / 644 with known bytes."""
        p = os.path.join(self.tmp, "elsewhere-" + "-".join(parts))
        os.makedirs(p, 0o755)
        os.chmod(p, 0o755)
        f = os.path.join(p, "mine.txt")
        with open(f, "w") as fh:
            fh.write("not Ghost Intel's\n")
        os.chmod(f, 0o644)
        return p, f

    def test_a_state_root_that_is_a_link_is_not_tightened_through(self):
        target, mine = self.outside("root")
        os.symlink(target, self.root)
        State(self.root)
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o755, "_tighten followed the root's link: lstat the root first")
        self.assertEqual(stat.S_IMODE(os.stat(mine).st_mode), 0o644, "_tighten followed the root's link: lstat the root first")
        self.assertEqual(State(self.root).read_json(state_mod.TIGHTENED, {}).get("link"), 1)

    def test_no_writer_goes_through_a_link_inside_the_state(self):
        st = State(self.root)
        target, mine = self.outside("in")
        os.symlink(target, os.path.join(self.root, "builds"))                 # a folder of the state that is a link
        os.symlink(mine, os.path.join(self.root, "forks.jsonl"))              # a file of the state that is a link
        os.symlink(mine, os.path.join(self.root, "x.tmp"))
        for what, write in (("write_json into a linked folder", lambda: st.write_json("builds/b.json", {"a": 1})),
                            ("private folder under a linked folder", lambda: st.dirs(st.path("builds", "deeper"))),
                            ("append_jsonl through a linked file", lambda: st.append_jsonl("forks.jsonl", {"a": 1})),
                            ("open_private on a linked file", lambda: st.open_private(st.path("x.tmp")).close()),
                            ("open_private under a linked folder", lambda: st.open_private(st.path("builds", "y.tmp")).close())):
            with self.subTest(what):
                with self.assertRaises(OSError, msg="%s was followed: refuse links (state.private_dirs / O_NOFOLLOW)" % what):
                    write()
        with open(mine) as fh:
            self.assertEqual(fh.read(), "not Ghost Intel's\n", "a file outside the state was cut or written through a link")
        self.assertEqual(sorted(os.listdir(target)), ["mine.txt"], "something was made outside the state through a link")
        os.makedirs(os.path.join(self.tmp, "proj"))
        os.symlink(target, os.path.join(self.root, "notices"))                # the hook's notice mark, through a linked folder
        p = subprocess.run(["bash", HOOK], input=json.dumps({"cwd": os.path.join(self.tmp, "proj")}), capture_output=True,
                           text=True, env=dict(self.env, GHOST_HOME=REPO), timeout=patient(30))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sorted(os.listdir(target)), ["mine.txt"], "hooks/session-start.sh wrote its mark through a linked folder")

    def test_a_file_with_a_name_outside_the_state_is_never_tightened(self):
        out_dir, mine = self.outside("hard")
        self.old_tree()
        os.link(mine, os.path.join(self.root, "shared.json"))                 # the same file, a second name inside the state
        os.link(os.path.join(self.root, "sheet.json"), os.path.join(self.root, "sheet.json.prev"))   # two names, both inside
        st = State(self.root)
        self.assertEqual(stat.S_IMODE(os.stat(mine).st_mode), 0o644, "a hard-linked file with a name outside was changed")
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.root, "sheet.json")).st_mode), 0o600, "both names inside: tighten")
        self.assertEqual(st.read_json(state_mod.TIGHTENED, {}).get("shared"), 1)

    def test_a_new_root_is_private_from_the_start_even_when_chmod_fails(self):
        old = os.umask(0)
        try:
            with mock.patch.object(os, "chmod", side_effect=PermissionError(1, "no")):
                st = State(self.root)
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(os.stat(self.root).st_mode), 0o700, "make the root with mode 700, not chmod it after")
        self.assertEqual(modes(self.root), [])
        rec = st.read_json(state_mod.TIGHTENED, {})
        self.assertEqual((rec.get("changed"), rec.get("failed")), (0, 0), "the record says what really happened")

    def test_files_written_outside_the_state_on_purpose_keep_the_permissions_they_had(self):
        old = os.umask(0o022)
        try:
            st = State(self.root)
            proj = os.path.join(self.tmp, "proj")
            os.makedirs(proj)
            self.assertEqual(adapters.put(proj, "CLAUDE.md", b"", "project-intent", "hello")["status"], "installed")
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(proj, "CLAUDE.md")).st_mode), 0o644)    # a new file: as the umask says
            os.chmod(os.path.join(proj, "CLAUDE.md"), 0o640)
            adapters.put(proj, "CLAUDE.md", b"", "project-intent", "hello again")
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(proj, "CLAUDE.md")).st_mode), 0o640)    # an old file: as it was
        finally:
            os.umask(old)
        self.assertTrue(st.root)


if __name__ == "__main__":
    unittest.main()
