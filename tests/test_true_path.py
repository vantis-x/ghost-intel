"""true_path (ghost/state.py) and the copies the two installers keep (_true_path in scripts/hooks_install.py and
scripts/old-plug/remove_plug.py): a typed path names the folder the Mac itself reaches. A folder link is followed before a ".."
after it is applied; with no such link the answer is abspath's; a link in the last place stays a link; a link that leads to no
folder is refused by the system; a look that fails stops the command. Never a guess. No window, no model."""
import errno, importlib.util, os, random
from pathlib import Path
from unittest import mock

from tests.support import REPO, HermeticCase

FIX = ("Clean typed paths with true_path (ghost/state.py) and keep _true_path in scripts/hooks_install.py and "
       "scripts/old-plug/remove_plug.py the same code: follow a folder link with os.path.realpath before taking the parent for a "
       "\"..\" that comes after it, and let an lstat or stat error that is not \"no such name\" stop the command.")


def old_remover():
    spec = importlib.util.spec_from_file_location("remove_plug", os.path.join(REPO, "scripts", "old-plug", "remove_plug.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TruePath(HermeticCase):
    def setUp(self):
        super().setUp()
        from ghost.state import true_path
        from scripts.hooks_install import _true_path
        self.copies = (("ghost/state.py true_path", true_path), ("scripts/hooks_install.py _true_path", _true_path),
                       ("scripts/old-plug/remove_plug.py _true_path", old_remover()._true_path))
        self.home = Path(os.path.realpath(self.tmp)) / "home"          # the real folder: no link above it changes an answer
        cedar, maple = self.home / "Cedar", self.home / "Maple"
        (cedar / "deep").mkdir(parents=True)
        (maple / "src" / "inner").mkdir(parents=True)
        (cedar / "A.html").write_text("Cedar")
        (cedar / "current").symlink_to("../Maple/src", target_is_directory=True)
        (cedar / "hop").symlink_to("current", target_is_directory=True)                 # a link to a link
        (maple / "back").symlink_to(cedar / "deep", target_is_directory=True)           # a link back into the first project
        (self.home / "gone").symlink_to("nowhere/at/all")
        (self.home / "flink").symlink_to("Cedar/A.html")
        (self.home / "loop").symlink_to("loop")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(cedar)

    def test_without_a_link_before_the_parent_step_the_answer_is_abspath(self):
        odd = ["", ".", "..", "deep/../deep", "deep//./x/", "/", "//x/../y", "///x", "deep/../../..", "x" * 300, "~", "~/x",
               "/".join(["d"] * 5000), "/".join([".."] * 5000), " spaced name/../x", "caf\u00e9/../e\u0301", "line\nbreak/..",
               "a\x00b/../c", "missing/../A.html", "deep/../missing/../deep", str(self.home / "Maple" / "src" / ".." / "src")]
        for name, clean in self.copies:
            for p in odd + [Path("deep") / ".." / "A.html"]:
                with self.subTest(copy=name, path=str(p)[:60]):
                    self.assertEqual(clean(p), os.path.abspath(p), FIX)

    def test_any_mix_of_links_and_parent_steps_reaches_the_folder_the_mac_reaches(self):
        names = ["Cedar", "Maple", "current", "hop", "deep", "src", "inner", "back", "..", "..", ".", ""]
        rng, reached = random.Random(0), 0
        for _ in range(6000):
            parts = [rng.choice(names) for _ in range(rng.randint(1, 8))]
            typed = os.path.join(rng.choice([str(self.home), "", "..", "current"]), *parts)
            if not os.path.isdir(typed):
                continue                      # the Mac cannot walk it (a name is missing on the way): nothing to compare with
            reached += 1
            for name, clean in self.copies:
                got = clean(typed)
                where = "%s gave %r for %r. %s" % (name, got, typed, FIX)
                self.assertTrue(os.path.isabs(got) and ".." not in got.split(os.sep), where)
                self.assertTrue(os.path.samefile(got, typed), where)
                self.assertEqual(clean(got), got, where)                                 # asked again: the same answer
                new = clean(os.path.join(typed, "new file.txt"))                         # a file that is not there yet
                self.assertEqual(os.path.basename(new), "new file.txt", where)
                self.assertTrue(os.path.samefile(os.path.dirname(new), typed), where)
        self.assertGreater(reached, 500, "too few of the made-up paths exist: the folders this test builds changed")

    def test_a_link_in_the_last_place_stays_a_link(self):
        maple = self.home / "Maple"
        for name, clean in self.copies:
            for typed, link in (("current", self.home / "Cedar" / "current"), ("current/", self.home / "Cedar" / "current"),
                                ("current/../back", maple / "back"), ("hop/../back/.", maple / "back"),
                                ("../Maple/src/../back", maple / "back")):
                with self.subTest(copy=name, path=typed):
                    got = clean(typed)
                    self.assertEqual(got, str(link), FIX)
                    self.assertTrue(os.path.islink(got), FIX)

    def test_a_link_to_no_folder_is_refused_by_the_system_and_nothing_is_made(self):
        from ghost.state import State
        from scripts import hooks_install

        before = sorted(str(p) for p in self.home.rglob("*"))
        for link in ("gone", "flink", "loop"):
            for name, clean in self.copies:
                with self.subTest(copy=name, link=link):
                    got = clean(str(self.home / link / ".." / "ghost_state"))
                    self.assertEqual(got, str(self.home / link) + "/../ghost_state", FIX)
                    self.assertFalse(os.path.exists(os.path.dirname(got)), FIX)
            with self.subTest(link=link):
                with self.assertRaises(OSError, msg=FIX):
                    State(str(self.home / link / ".." / "ghost_state"))
                with self.assertRaises(OSError, msg=FIX):
                    hooks_install.install(str(self.home / link / ".." / ".claude"))
                hooks_install.uninstall(str(self.home / link / ".." / ".claude"))        # nothing there to remove: no error, no change
                with mock.patch("sys.stderr"):                                           # its refusal line: nothing to remove, or the system's error
                    self.assertIn(old_remover().main(["uninstall", "--target", str(self.home / link / ".." / ".claude")]), (0, 1))
        self.assertEqual(sorted(str(p) for p in self.home.rglob("*")), before, "a refused path still made or changed a file. " + FIX)

    def test_a_look_that_fails_stops_the_command_and_never_falls_back_to_the_text(self):
        from ghost.state import State

        typed = str(self.home / "Cedar" / "current" / ".." / "ghost_state")
        for look in ("lstat", "stat"):
            real, stopped = getattr(os, look), 0
            for nth in range(1, 40):                   # the 1st, 2nd, 3rd ... look at the disk fails once, with a passing I/O error
                for name, clean in self.copies + (("State", lambda p: State(p).root),):
                    seen = []

                    def flaky(path, *a, **kw):
                        seen.append(path)
                        if len(seen) == nth:
                            raise OSError(errno.EIO, "Input/output error", str(path))
                        return real(path, *a, **kw)
                    with self.subTest(copy=name, look=look, nth=nth), mock.patch.object(os, look, flaky):
                        try:
                            got = clean(typed)
                        except OSError:
                            stopped += 1
                        else:
                            self.assertEqual(got, str(self.home / "Maple" / "ghost_state"), FIX)
                    self.assertFalse((self.home / "Cedar" / "ghost_state").exists(), "a failed look sent it to the wrong project. " + FIX)
            self.assertGreater(stopped, 0, "no os.%s call was reached: the helper no longer looks at the disk this way" % look)

    def test_a_name_that_cannot_be_there_is_no_link_so_the_text_decides_as_before(self):
        for name, clean in self.copies:
            for typed in ("missing/../A.html", "A.html/inside/../../deep", "x" * 300 + "/../deep", "a\x00b/../deep"):
                with self.subTest(copy=name, path=typed[:30]):
                    self.assertEqual(clean(typed), os.path.abspath(typed), FIX)
