"""Every other place a person or agent types a path (show, collect, the page to open or read, a card's picture and text, review
screenshots, the seed repo and notes, the intent folder, the installer's --source and recover): "link/.." leads to the parent of
where the link points, the folder the Mac itself reaches, never to the folder the link sits in. No window, no model."""
import json, os
from pathlib import Path

from tests.support import FakeWindow, ForkBase, HermeticCase, click_at

FIX = ("This command read or wrote the folder the link sits in. Clean its typed path with true_path (ghost/state.py), or _true_path "
       "in scripts/hooks_install.py, not os.path.abspath or os.path.normpath: those drop \"link/..\" as text.")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24


class Seen(FakeWindow):
    """A fake window that keeps everything it was handed (the options, and the card page `show` draws them on)."""

    def __call__(self, moment_path, timeout):
        with open(moment_path, encoding="utf-8") as f:
            self.handed = f.read()
        return super().__call__(moment_path, timeout)


def two_projects():
    """Cedar holds the link (Cedar/current -> Maple/src), so Cedar/current/.. is Maple. -> (Cedar, Maple, Cedar/current/..)."""
    home = Path(os.path.realpath(Path.home()))
    cedar, maple = home / "Cedar", home / "Maple"
    cedar.mkdir(parents=True)
    (maple / "src").mkdir(parents=True)
    (cedar / "current").symlink_to("../Maple/src", target_is_directory=True)
    return cedar, maple, cedar / "current" / ".."


class LinkedOptionCommands(ForkBase):
    def setUp(self):
        super().setUp()
        os.environ.update(GHOST_CARD_CHECK="0", GHOST_MOTION="0")
        self.cedar, self.maple, self.typed = two_projects()
        for project in (self.cedar, self.maple):
            for name in ("A", "B"):
                (project / (name + ".html")).write_text("<html><body><h1>%s-%s</h1><p>%s</p></body></html>"
                                                        % (project.name, name, name * 40))
            (project / "notes.txt").write_text("%s notes" % project.name)
            (project / "shot.png").write_bytes(PNG + project.name.encode())
        self.pages = [str(self.typed / "A.html"), str(self.typed / "B.html")]

    def shown_is_maple(self, window, answer):
        self.assertEqual(window.calls, 1)
        self.assertIn("Maple-A", window.handed, FIX)
        self.assertIn("Maple-B", window.handed, FIX)
        self.assertNotIn("Cedar-", window.handed, FIX)
        self.assertTrue(os.path.samefile(os.path.dirname(answer["chosen_path"]), self.maple), FIX)

    def test_show_draws_and_returns_the_requested_files(self):
        from ghost import fork

        window = Seen(click_at(0, cards=2))
        self.shown_is_maple(window, fork.show("Maple", "which background", self.pages, self.state, runner=window))

    def test_collect_draws_and_returns_the_requested_files(self):
        from ghost import fork

        window = Seen(click_at(0, cards=2))
        self.shown_is_maple(window, fork.collect("Maple", "which look", self.pages, self.state, runner=window))

    def test_the_page_to_open_read_and_remember_is_the_requested_one(self):
        from ghost import fork

        page = self.maple / "A.html"
        self.assertTrue(page.samefile(fork._open_target(self.pages[0])), FIX)
        self.assertIn("Maple-A", fork.read_page(self.pages[0])[0], FIX)
        key, kept = fork._page_id("Maple", self.pages[0])
        self.assertTrue(page.samefile(kept), FIX)
        self.assertEqual(key, fork._page_id("Maple", str(page))[0], FIX)
        self.assertNotEqual(key, fork._page_id("Maple", str(self.cedar / "A.html"))[0], FIX)

    def test_a_card_picture_and_text_come_from_the_requested_folder(self):
        from ghost import cards

        self.assertEqual(cards._text(str(self.typed / "notes.txt")), "Maple notes", FIX)
        self.assertEqual(cards._image(str(self.typed / "shot.png")), cards._image(str(self.maple / "shot.png")), FIX)
        self.assertNotEqual(cards._image(str(self.typed / "shot.png")), cards._image(str(self.cedar / "shot.png")), FIX)


class LinkedFolders(HermeticCase):
    def setUp(self):
        super().setUp()
        self.cedar, self.maple, self.typed = two_projects()

    def test_review_screenshots_come_from_the_requested_folder(self):
        from ghost import review

        for project in (self.cedar, self.maple):
            (project / "shots").mkdir()
            (project / "shots" / ("1-%s.png" % project.name.lower())).write_bytes(PNG)
        steps = review.steps_from_folder(str(self.typed / "shots"))
        self.assertEqual([s["title"] for s in steps], ["maple"], FIX)
        self.assertTrue((self.maple / "shots" / "1-maple.png").samefile(steps[0]["image"]), FIX)

    def test_seed_reads_the_requested_repo_and_notes(self):
        from ghost import autoseed, seed

        for project in (self.cedar, self.maple):
            (project / ".git").mkdir()
            (project / "web").mkdir()
            (project / "notes").mkdir()
            (project / "CLAUDE.md").write_text("%s rules" % project.name)
        self.assertEqual(seed.repo_notes(str(self.typed)), [str(self.maple / "CLAUDE.md")], FIX)
        self.assertEqual(seed.repo_key(str(self.typed)), seed.repo_key(str(self.maple)), FIX)
        self.assertNotEqual(seed.repo_key(str(self.typed)), seed.repo_key(str(self.cedar)), FIX)
        self.assertEqual(autoseed.repo_root(str(self.typed / "web")), str(self.maple), FIX)
        self.assertEqual(seed.take_notes_flag(["--notes", str(self.typed / "notes"), "--days", "3"]), ["--days", "3"])
        self.assertEqual(os.environ["GHOST_NOTES"], str(self.maple / "notes"), FIX)

    def test_the_repo_search_walks_up_from_where_each_link_leads(self):
        from ghost import autoseed

        oak = self.cedar.parent / "Oak"
        for project in (self.cedar, self.maple, oak):
            (project / ".git").mkdir(parents=True)
        (oak / "frontend" / "pages").mkdir(parents=True)
        (self.cedar / "web").mkdir()
        (self.maple / "web").symlink_to("../Oak/frontend", target_is_directory=True)      # a second link, in the last place
        (self.cedar / "stale").symlink_to("gone/for/good")
        for typed in (self.typed / "web", self.maple / "web", self.typed / "web" / "pages", self.maple / "web" / "pages" / ".."):
            self.assertEqual(autoseed.repo_root(str(typed)), str(oak), "%s is inside Oak. %s" % (typed, FIX))
        self.assertIsNone(autoseed.repo_root(str(self.cedar / "stale" / ".." / "web")), FIX)
        self.assertEqual(autoseed.repo_root(str(self.maple / "src" / "new" / "deeper")), str(self.maple))   # not made yet: by its name
        self.assertEqual(autoseed.repo_root(str(self.cedar / "web")), str(self.cedar))
        (self.cedar.parent / "Plain" / "sub").mkdir(parents=True)
        self.assertIsNone(autoseed.repo_root(str(self.cedar.parent / "Plain" / "sub")))
        self.assertEqual(autoseed.repo_root(""), autoseed.repo_root(os.getcwd()))

    def test_the_intent_folder_is_the_requested_one(self):
        from ghost import intent

        for project in (self.cedar, self.maple):
            (project / "app").mkdir()
        got, want = intent.here(str(self.typed / "app")), os.stat(self.maple / "app")
        self.assertEqual((got["dir"], got["dev"], got["ino"]), (str(self.maple / "app"), want.st_dev, want.st_ino), FIX)

    def test_install_copies_hooks_from_the_requested_source(self):
        from scripts import hooks_install

        for project in (self.cedar, self.maple):
            (project / "plugin" / "hooks").mkdir(parents=True)
            for src, _ in hooks_install.HOOK_FILES:
                (project / "plugin" / src).write_text("#!/bin/sh\n# %s\n" % project.name)
        target = Path.home() / "config"
        hooks_install.install(str(target), source=str(self.typed / "plugin"))
        for _, dst in hooks_install.HOOK_FILES:
            self.assertEqual((target / dst).read_text(), "#!/bin/sh\n# Maple\n", FIX)
        with open(target / "settings.json", encoding="utf-8") as f:
            commands = json.dumps(json.load(f)["hooks"])
        self.assertIn(str(self.maple / "plugin"), commands, FIX)
        self.assertNotIn(str(self.cedar), commands, FIX)

    def test_recover_rolls_back_the_requested_config_only(self):
        from scripts import hooks_install

        original = b'{"model":"local"}\n'
        for project in (self.cedar, self.maple):
            (project / ".claude").mkdir()
            (project / ".claude" / "settings.json").write_bytes(original)
            with self.assertRaises(hooks_install.InstallCrash):
                hooks_install.install(str(project / ".claude"), failpoint="after_settings")
        left = (self.cedar / ".claude" / "settings.json").read_bytes()
        self.assertNotEqual(left, original)
        self.assertTrue(hooks_install.recover(str(self.typed / ".claude")), FIX)
        self.assertEqual((self.maple / ".claude" / "settings.json").read_bytes(), original, FIX)
        self.assertFalse((self.maple / ".claude" / "ghost-intel-hooks").exists(), FIX)
        self.assertEqual((self.cedar / ".claude" / "settings.json").read_bytes(), left, FIX)
        self.assertTrue((self.cedar / ".claude" / "ghost-intel-hooks" / "pending.json").is_file(), FIX)
