"""The public copy: no product file names its first owner or a home folder, and every command starts its own code from any folder.
No window, no model call, no browser. Everything it writes goes into a temp folder."""
import os, subprocess, sys, unittest
from tests.support import patient


from tests.support import REPO, HermeticCase

BIN = os.path.join(REPO, "bin")
SCANNED = ("bin", "ghost", "window/Sources", "hooks", "skills", ".claude-plugin", "bench", "launchd", "docs", "scripts", "tests",
           "README.md", "pyproject.toml", "nightly.sh")
NOT_SCANNED = ("LICENSE",)        # the copyright line names the author, as a license must
HOME_PATH = "/" + "Users" + "/"        # joined here so this file does not hold it itself


def name_lists():
    """The files that call themselves a private name list. A public clone has none, and then only home folders are looked for."""
    p = subprocess.run(["git", "-C", REPO, "grep", "-l", "-z", "-I", "^# Private name list"], capture_output=True, timeout=patient(30))
    if p.returncode > 1:
        raise RuntimeError("git grep failed, so the private names are unknown: " + p.stderr.decode("utf-8", "replace"))
    return [f for f in p.stdout.decode().split("\0") if f]


def names():
    found = []
    for rel in name_lists():
        with open(os.path.join(REPO, rel), encoding="utf-8") as f:
            found += [line.strip().lower() for line in f if line.strip() and not line.startswith("#")]
    return found


NEEDLES = (HOME_PATH, "-" + "Users" + "-", *names())


def tracked():
    """Every file git ships (tracked). Build output such as window/ghost is not scanned."""
    out = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], capture_output=True, check=True).stdout
    skip = (*NOT_SCANNED, *name_lists())
    return [p for p in out.decode().split("\0") if p and p not in skip and os.path.isfile(os.path.join(REPO, p))]


def hits(paths):
    found = []
    for rel in paths:
        with open(os.path.join(REPO, rel), "rb") as f:
            text = f.read().decode("utf-8", "replace")
        for n, line in enumerate(text.split("\n"), 1):
            if any(w.lower() in line.lower() for w in NEEDLES):
                found.append((rel, n))
    return found


class TestNoOwnerInProductFiles(unittest.TestCase):
    def test_the_scan_sees_every_listed_place(self):
        files = tracked()
        for top in SCANNED:
            self.assertTrue(any(p == top or p.startswith(top + "/") for p in files), "nothing scanned under " + top)

    def test_no_file_names_the_owner_a_client_or_a_home_folder(self):
        bad = hits(tracked())
        self.assertEqual(["%s:%d" % h for h in bad], [])


class Temp(HermeticCase):
    def setUp(self):
        super().setUp()
        self.tmp = os.path.realpath(self.tmp)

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
        env.update(HOME=self.folder("home"), BRAINWIN_HOME=os.path.join(self.tmp, "brain"), WARMER_CHROME="/usr/bin/false",
                   PYTHONDONTWRITEBYTECODE="1")
        env.update(extra)
        return env

    def linked(self, target):
        links = self.folder("links")
        name = os.path.basename(target)
        os.symlink(target, os.path.join(links, name + ".direct"))
        os.symlink(name + ".direct", os.path.join(links, name))          # a relative link to a link
        return os.path.join(links, name)


class TestWrappersInAFolderWithDecoys(Temp):
    def setUp(self):
        super().setUp()
        self.work = self.folder("work")
        for pkg in ("ghost", "live", "bench", "lab"):
            os.makedirs(os.path.join(self.work, pkg))
            self.write(os.path.join(self.work, pkg, "__init__.py"), "raise SystemExit('decoy imported')\n")

    def commands(self):
        state = os.path.join(self.tmp, "ghost_state")
        return {"ghost-fork": (["stats", "--project", "x", "--state", state], '"forks"'),
                "ghost-page": (["print", "--project", "x", "--state", state], "No intent lines yet."),
                "ghost-refs": (["list", "--project", "x", "--state", state], '"refs"'),
                "ghost-sleep": (["run", "--dry-run", "--state", state], "{"),
                "ghost-score": (["--project", "x", "--state", state, "--sessions", os.path.join(self.tmp, "sessions")], "No builds yet.")}

    def run_linked(self, name, args):
        return subprocess.run([self.linked(os.path.join(BIN, name))] + args, cwd=self.work, env=self.env(),
                              capture_output=True, text=True, timeout=patient(60))

    def test_every_wrapper_is_covered(self):
        self.assertEqual(sorted(os.listdir(BIN)), sorted(self.commands()))

    def test_python_wrappers_start_our_code(self):
        for name, (args, text) in self.commands().items():
            with self.subTest(name=name):
                p = self.run_linked(name, args)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertIn(text, p.stdout)
                self.assertNotIn("decoy", p.stdout + p.stderr)

    def test_ghost_sleep_ignores_a_json_file_where_you_work(self):
        self.write(os.path.join(self.work, "json.py"), "raise SystemExit('decoy imported')\n")
        p = self.run_linked("ghost-sleep", self.commands()["ghost-sleep"][0])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("decoy", p.stdout + p.stderr)


class TestExtraNoteNames(Temp):
    def extra(self, **env):
        p = subprocess.run([sys.executable, "-c", "from ghost import seed; print(repr(seed.NOTES_EXTRA))"], cwd=REPO,
                           env=self.env(**env), capture_output=True, text=True, timeout=patient(60))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def test_empty_unless_the_environment_names_some(self):
        self.assertEqual(self.extra(), "()")
        self.assertEqual(self.extra(GHOST_NOTES_EXTRA=""), "()")
        self.assertEqual(self.extra(GHOST_NOTES_EXTRA="a.md, b.md,"), "('a.md', 'b.md')")

    def test_a_named_file_is_read_from_the_notes_folder(self):
        notes = self.folder("notes")
        self.write(os.path.join(notes, "my-window.md"), "x\n")
        code = "import sys; from ghost import seed; print(len(seed.note_files(sys.argv[1])))"
        for env, want in (({}, "0"), ({"GHOST_NOTES_EXTRA": "my-window.md"}, "1")):
            p = subprocess.run([sys.executable, "-c", code, notes], cwd=REPO, env=self.env(**env), capture_output=True,
                               text=True, timeout=patient(60))
            self.assertEqual(p.stdout.strip(), want, p.stderr)


if __name__ == "__main__":
    unittest.main()
