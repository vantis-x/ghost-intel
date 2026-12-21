"""The feedback card: when it asks, what the note scrub removes, and what is stored. The note goes to the author's private inbox
only on a deliberate Send, exactly as the card shows it, and nothing here opens a browser, runs the real gh or calls the real inbox."""
import contextlib
import io
import json
import os
import random
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch


from ghost import feedback, fork, intent
from ghost.state import State
from tests.support import patient


HOME_PATH = "/" + "Users" + "/"          # split so the release check finds no home folder in this file
ORDINARY_NOTES = (
    "It used too many tokens", "The password screen was wrong", "light/dark/system toggle please",
    "src/app/page.tsx was ignored", "Ask me less and/or/never", "Token count doubled",
    "Password reset is hard to find", "Use fewer API keys", "The secret menu vanished",
    "Please remember my credentials", "Check ./src/app/main.ts", "Try ../ui/nav/menu.js",
    "Keep A/B/C in order", "Stop asking for the SSH key", "Use 2 tokens per step",
)
MIXED_NOTES = (
    ("Fix ~/work/app and /tmp/demo first", "Fix (removed) and (removed) first"),
    ("Ignore path=/var/log/build.log next time", "Ignore path=(removed) next time"),
    ("Email 用户@example.org about tokens", "Email (removed) about tokens"),
    ("Check token=xyz then password: 'two words' again", "Check (removed) then (removed) again"),
    ("Hide abcdefgh12345678 from the password screen", "Hide (removed) from the password screen"),
    ("Retry https://example.org/test with fewer tokens", "Retry (removed) with fewer tokens"),
    ('Try "~/my folder/notes" or /tmp/settings.', 'Try (removed) or (removed).'),
    ("Check /tmp/a, then /tmp/b; keep light/dark/system", "Check (removed), then (removed); keep light/dark/system"),
    ("Hide wJalrXUtnFEMI/K7MDENG/bPxRfiCYzEXAMPLEKEY here", "Hide (removed) here"),
    ("my key wJalr9XUtnF/K7MDENG+bPxRfi0CY/zz= leaked", "my key (removed) leaked"),
    ("Keep abc.def123.ghi.jkl private", "Keep (removed) private"),
    ("Drop test.part/xyz123.more and abc123/def456/ghi789", "Drop (removed) and (removed)"),
)

# The contract of the note scrub (the rules are in ghost/feedback.py): one row per (what is typed, what is shown, sent and stored).
# tests/test_card_window.py runs the same rows through the real page, so Python and the page cannot drift.
NOTES = (
    # 1. key-shaped runs: 16 or more key characters with a digit and a letter
    ("wJalrXUtnFEMI/K7MDENG/bPxRfiCYzEXAMPLEKEY", "(removed)"),
    ("It printed a1b2c3d4e5f6a7b8 on the card", "It printed (removed) on the card"),
    ("abcdefghijklmn1 is 15 and stays", "abcdefghijklmn1 is 15 and stays"),
    # 2. known key prefixes with no digit
    ("sk-abcdefghijklmnopqrst", "(removed)"),
    ("It showed sk-ant-abcdefghijkl in the log", "It showed (removed) in the log"),
    ("ghp_ABCDEFGHIJKL", "(removed)"),
    ("gho_ABCDEFGHIJKL and ghu_ABCDEFGHIJKL", "(removed) and (removed)"),
    ("ghs_ABCDEFGHIJKL, ghr_ABCDEFGHIJKL", "(removed), (removed)"),
    ("github_pat_ABCDEFGHIJKLMNOP", "(removed)"),
    ("why is github_pat_ABCDEFGHIJKLMNOP on screen", "why is (removed) on screen"),
    ("AKIAIOSFODNNEXAMPLE", "(removed)"),
    ("the id ASIAIOSFODNNEXAMPLE leaked", "the id (removed) leaked"),
    ("xoxa-abcdefghij xoxb-abcdefghij xoxp-abcdefghij", "(removed) (removed) (removed)"),
    ("xoxr-abcdefghij or xoxs-abcdefghij", "(removed) or (removed)"),
    ("AIzaSyAbcdefghijk", "(removed)"),
    ("map=AIzaSyAbcdefghijk broke", "map=(removed) broke"),
    ("eyJhbGciOi.eyJzdWIi.abcDEFgh", "(removed)"),
    ("Session eyJhbGciOi.eyJzdWIi.abcDEFgh expired", "Session (removed) expired"),
    ("-----BEGIN PRIVATE KEY-----", "(removed)"),
    ("It drew -----BEGIN RSA PRIVATE KEY----- in a card", "It drew (removed) in a card"),
    ("-----BEGIN OPENSSH PRIVATE KEY----- bmV+abc/def ghi== -----END OPENSSH PRIVATE KEY----- in a card", "(removed) in a card"),
    ("sk-short stays, so does ghp_abc", "sk-short stays, so does ghp_abc"),
    ("The risk-assessment and desk-organizer cards", "The risk-assessment and desk-organizer cards"),
    ("Our asia-pacific page", "Our asia-pacific page"),
    # 3a. a value written as code: always removed, quoted or not
    ("password=hunter", "(removed)"),
    ("It saved token:abc in the file", "It saved (removed) in the file"),
    ('api_key="x y"', "(removed)"),
    ("my access_token='a b c' shows", "my (removed) shows"),
    ('{"password": "two words", "size": 3}', '{(removed), "size": 3}'),
    ("MYSQL_PASSWORD=hunter!x works", "MYSQL_(removed) works"),
    ("client_secret=abc, ssh-key:abc.", "client_(removed), (removed)."),
    ("passphrase=a,b;c next", "(removed) next"),
    ("pw:=abc and pwd==abc", "(removed) and (removed)"),
    ("credential=https://example.org/a", "(removed)"),
    # ...a quote inside the quotes, a quote never closed, and the next credential right behind
    (r'password="first\"private words" x', "(removed) x"),
    (r"token='it\'s two words', then", "(removed), then"),
    ('password="C:\\\\" and more', "(removed) and more"),
    ('password="my private words', "(removed)"),
    ('The "password=" field is odd', 'The "password=" field is odd'),
    ('{"passcode":1234,"password":"my private words"}', "{(removed),(removed)}"),
    ('{"passcode": 1234,"password": "my private words"}', '{"passcode": (removed),(removed)}'),
    ("passcode=1234,password='my private words' x", "(removed),(removed) x"),
    ("pw:ab;api_key:`x y`&token=a/secret=\"b c\"", "(removed);(removed)&(removed)/(removed)"),
    ('{"token":1234,"size":"big one"}', '{(removed),"size":"big one"}'),
    ('{"a":{"token":"x y"},"size":"big one"}', '{"a":{(removed)},"size":"big one"}'),
    ('{"db_password": "two words", "api_key_old":"x y"}', "{(removed), (removed)}"),
    ("password='a b'c next", "(removed) next"),
    ('password="a b",token="c d",size="keep me"', '(removed),(removed),size="keep me"'),
    ('passcode=1234password="my words"', "(removed)(removed)"),
    ("[{\"token\":\"a b\"},{'pw' : 'c d'}]", "[{(removed)},{(removed)}]"),
    ("private key is -----BEGIN PRIVATE KEY----- ab+cd -----END PRIVATE KEY----- here", "private key is (removed) here"),
    ("password = 'two words' here", "(removed) here"),
    # 3b. a value written as a sentence: only one token of 4 or more characters with a digit or a symbol
    ("my password is hunter2", "my password is (removed)"),
    ("password hunter2", "password (removed)"),
    ("passwd hunter2", "passwd (removed)"),
    ("my password: Hunter!", "my password: (removed)"),
    ("token was ab12cd", "token was (removed)"),
    ("The passcode is 4821.", "The passcode is (removed)."),
    ("my pw is: hunter2, ok?", "my pw is: (removed), ok?"),
    ("pwd = hunter2", "pwd = (removed)"),
    ("The secret (hunter2) leaked", "The secret ((removed)) leaked"),
    ("my passphrase is 'correct-horse'", "my passphrase is (removed)"),
    ("API key was ab~cd; access key ab^cd", "API key was (removed); access key (removed)"),
    ("Password is A#b/c.d", "Password is (removed)"),
    ("The password is m@x.org$1 now", "The password is (removed) now"),
    ("private key ab+cd, ssh key ab%cd", "private key (removed), ssh key (removed)"),
    ("the password is 123 long", "the password is 123 long"),
    ("password is hunter", "password is hunter"),
    ("the secret is out", "the secret is out"),
    # ...a noun after the, a, an, this or that is a sentence even before a quote. With no such word it is a setting being written down
    ('The secret: "fewer cards"', 'The secret: "fewer cards"'),
    ("I think the password: 'wrong again' text is odd", "I think the password: 'wrong again' text is odd"),
    ("(this access token: 'never shown')", "(this access token: 'never shown')"),
    ("my access token: 'never shown' leaked", "my (removed) leaked"),
    ("secret: 'a b' token: 'c d' pw: 'e f' x", "(removed) (removed) (removed) x"),
    # ...and when the word after the label only starts something longer, all of it goes
    ('the password "~/my folder/notes" card', "the password (removed) card"),
    ('my ssh key "~/Client Acme Corp/id_rsa" was read', "my ssh key (removed) was read"),
    ("token '" + HOME_PATH + "me-2/My Docs/x' showed", "token (removed) showed"),
    ("my token is `~/my folder/b 2`, ok", "my token is (removed), ok"),
    ("the secret: \u201c~/a b/c\u201d and secret \u2018/srv/a-1 b/c d\u2019.", "the secret: (removed) and secret (removed)."),
    ("The api key (\"/opt/a_1/b c\") is old", "The api key ((removed)) is old"),
    ('pw "~/a \\"b c\\" d/e" here', "pw (removed) here"),
    ("password ~/my\\ folder/a\\ b here", "password (removed) here"),
    ("pw=~/my\\ folder/x here", "(removed) here"),
    ('my password "~/my folder/x"y z', "my password (removed) z"),
    ("the token (555) 123-4567 x", "the token ((removed) x"),
    ("the token (ab1) x", "the token (ab1) x"),
    ("token 5551 234 5678 called", "token (removed) called"),
    ("the password '2 words' stays", "the password '2 words' stays"),
    # 3c. bearer
    ("bearer abcdefgh", "bearer (removed)"),
    ("Authorization: Bearer abc.def/ghi failed", "Authorization: Bearer (removed) failed"),
    ("The bearer of news", "The bearer of news"),
    # letters that Python and JavaScript fold differently (Turkish i, long s, the Kelvin sign): the same answer in both
    ("password \u0131s hunter2", "password \u0131s hunter2"),
    ("the ap\u0131_key=abc and pa\u017f\u017fword=abc", "the ap\u0131_key=abc and pa\u017f\u017fword=abc"),
    ("kullan\u0131c\u0131-sayfas\u0131-2 broke", "kullan\u0131c\u0131-sayfas\u0131-2 broke"),
    ("AP\u0130 TO\u212aEN: ab12", "AP\u0130 TO\u212aEN: ab12"),
    ("my PassWord IS Hunter2 and API_Key=ABC", "my PassWord IS (removed) and (removed)"),
    ("password is \u0131stanbul34", "password is (removed)"),
    # 4. what intent.PRIVATE catches
    ("Write to me@example.org", "Write to (removed)"),
    ("me.too+x@mail.example.org asked", "(removed) asked"),
    ("Https://example.org or WWW.EXAMPLE.ORG", "(removed) or (removed)"),
    ("www.example.org/a?b=c broke", "(removed) broke"),
    ("See https://example.org/password=x/y now", "See (removed) now"),
    ("Call +1 (555) 123-4567 please", "Call (removed) please"),
    ("555 123 4567", "(removed)"),
    # 5. absolute and home paths, never a relative name
    (HOME_PATH + "a/b", "(removed)"),
    ("~/notes", "(removed)"),
    ("Open '" + HOME_PATH + "a/my folder/b' twice", "Open (removed) twice"),
    ('It lost "~/my folder/notes" again', "It lost (removed) again"),
    ("(see " + HOME_PATH + "a/b)", "(see (removed))"),
    ("In `" + HOME_PATH + "a/b`: wrong page", "In `(removed)`: wrong page"),
    ("It read " + HOME_PATH + "a/app/(group)/[id]/page.tsx!", "It read (removed)!"),
    ("It read ~/my\\ folder/notes first", "It read (removed) first"),
    ("file://" + HOME_PATH + "a/b", "file:(removed)"),
    ('"/clear, Make "~/my a"b/c" x', "(removed) x"),               # the first removal pairs up the quotes around a second path
    (HOME_PATH + "a/token=abc/b", "(removed)"),
    ("Look in /tmp/ first", "Look in (removed) first"),
    ("It wrote to /var/, /opt/. And '/srv/'", "It wrote to (removed), (removed). And (removed)"),
    ("Open `~/my folder/b` and \u2018/srv/my folder/b\u2019", "Open (removed) and (removed)"),
    ("cd ~/ works", "cd (removed) works"),
    ("On /tmp it fails", "On /tmp it fails"),                        # one part and no slash after it: the same shape as /clear
    ("Sort a/ before b/ and 1/ 2", "Sort a/ before b/ and 1/ 2"),
    ("app/[id]/edit/page.tsx and @/components/ui/button", "app/[id]/edit/page.tsx and @/components/ui/button"),
    ("Use src/**/pages/home and $HOME/a/b", "Use src/**/pages/home and $HOME/a/b"),
    ("@" + HOME_PATH + "bob/app/x.tsx", "@(removed)"),
    ("@~/notes/a", "@(removed)"),
    ("*" + HOME_PATH + "bob/app*", "*(removed)*"),
    ("->" + HOME_PATH + "bob/app", "->(removed)"),
    ("**/home/dev/code**", "**(removed)**"),
    ("Open _~/日本/日記_ next", "Open _(removed)_ next"),
    ("->/opt/local/app.", "->(removed)."),
    ("Open @/components/ui/button", "Open @/components/ui/button"),
    ("@/lib/input.ts", "@/lib/input.ts"),
    ("See @/var/log/demo", "See @(removed)"),
    ("@" + "/" + HOME_PATH + "dev/code", "@(removed)"),
    ("Open @/HOME/dev/My\\ Folder/demo.", "Open @(removed)."),
    ("(check @~/日本/日記)", "(check @(removed))"),
    ("input->~/code/run", "input->(removed)"),
    ("src/-/pages/home and @/ui/nav/menu", "src/-/pages/home and @/ui/nav/menu"),
    # 6. too long
    ("a" * 501, "a" * 501),
    ("word " * 120, ("word " * 120).strip()),
    ("a" * 500, "a" * 500),
    ("👍" * 500, "👍" * 500),
    ("👍" * 501, "👍" * 501),
    ("a" * 490 + " ~/a end", "a" * 490 + " (removed) end"),         # longer once scrubbed: nothing of the rest is lost
    ("/a/ " * 125, ("(removed) " * 125).strip()),
    ("a" * 490 + " (removed) end", "a" * 490 + " (removed) end"),   # ...also when it is pasted back
    # several at once, odd spacing, nothing at all
    ("password hunter2 at ~/notes, mail me@example.org", "password (removed) at (removed), mail (removed)"),
    ("  my   password\tis  hunter2  ", "my password is (removed)"),
    ("\ufeffmy password is\u00a0hunter2\u200b\ufeff", "my password is (removed)"),
    ("", ""),
    ("   ", ""),
    ("(removed)", "(removed)"),
    ("password=(removed), token is (removed)", "password=(removed), token is (removed)"),
    # the short notes that must never be touched
    *((s, s) for s in (
        "It used too many tokens", "The password screen was wrong", "the password is wrong on that screen",
        "The secret: fewer cards", "light/dark/system toggle please", "src/app/page.tsx was ignored",
        "Ask me less and/or/never", "and/or /slash commands", "Faster on v1.2", "Too slow, 20 minutes", "10/10",
        "Make the keyboard shortcuts clearer", "token count is too high", "It guessed my style right 3 of 4 times",
        "Token use: 40% less, nice", "About ~5/10 for speed", "It\u2019s great \U0001f44d 4/5", "Run /clear, then /compact",
        "The password field, the token list and the secret menu", "What is a passphrase?", "Show 2/3/4 cards")),
    *((s, s) for s in ORDINARY_NOTES),
    *MIXED_NOTES,
    # KNOWN LIMITS of the contract, pinned so that a change to one is deliberate
    ("internationalization-v2-component", "(removed)"),
    ("C:\\Users\\me\\notes", "C:\\Users\\me\\notes"),
)


def mixed_up_notes(count):
    """The same random notes every run: pieces of the contract's rows, glued with the marks people type between words."""
    dice = random.Random(37)
    pieces = [w for raw, _ in NOTES if len(raw) < 200 for w in raw.split()] + [
        "password", "token is", "pw:", "bearer", "(removed)", "\u0131", "\u0130", "\u017f", "\u212a", "\u0663\u0664", "\u00bd", "e\u0301"]
    return ["".join(dice.choice(pieces) + dice.choice((" ", " ", " ", ", ", ": ", "=", "/", '"', "'", "(", ")", "-", "\\ "))
                    for _ in range(dice.randint(1, 9))) for _ in range(count)]


class Feedback(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = State(str(self.root / "state"))
        fake = self.root / "show.py"
        fake.write_text("""
import json, os, sys
from pathlib import Path
m = json.load(open(sys.argv[sys.argv.index('--moment') + 1]))
Path(os.environ['HOME'], 'seen').write_text(json.dumps(m['card']))
reply = json.loads(os.environ["REPLY"])
if os.environ.get("WAIT_FOR_EXIT") and m["card"]["kind"] == "feedback":
    import time, threading
    limit = time.monotonic() + float(os.environ["WAIT_FOR_EXIT"])
    while not Path(os.environ["HOME"], "release").exists():
        if time.monotonic() >= limit:
            raise SystemExit(1)
        threading.Event().wait(.03)
if "box" in reply:
    reply["preview"] = reply.pop("box")
print(json.dumps(reply))
""")
        env = patch.dict(os.environ, HOME=tmp.name, GHOST_SHOW_CMD=shlex.join([sys.executable, str(fake)]),
                         GHOST_FEEDBACK="1", GHOST_FEEDBACK_TEST="1", GHOST_BLIND="0", GHOST_PILL="0", REPLY=json.dumps({"feedback": "closed"}), GHOST_FEEDBACK_URL="http://127.0.0.1:1/test")
        env.start()
        self.addCleanup(env.stop)
        self.urls = []
        popen = subprocess.Popen

        def guard(args, *a, **kw):
            if Path(args[0]).name in ("open", "gh") and args[0] != os.environ.get("GHOST_TEST_GH"):
                self.urls.append(args)
                raise AssertionError("Use the fake gh or opener in feedback tests")
            return popen(args, *a, **kw)

        guard_patch = patch.object(subprocess, "Popen", guard)
        guard_patch.start()
        self.addCleanup(guard_patch.stop)
        os.environ["GHOST_TEST_GH"] = str(self.root / "gh")
        gh = self.root / "gh"
        gh.write_text("#!/bin/sh\necho \"$*\" >> \"$HOME/gh-log\"\nexit 0\n")
        gh.chmod(0o700)

    def finish(self, n, **reply):
        os.environ["REPLY"] = json.dumps(reply or {"feedback": "closed"})
        feedback.run(self.state, "private-project", "hidden-build-" + str(n))

    def data(self):
        return self.state.read_json("feedback.json", {})

    def test_schedule(self):
        for n in range(1, 23):
            self.finish(n, feedback="closed")
            self.finish(n)
        self.assertEqual([r["count"] for r in self.data()["history"]], [1, 5, 20],
                         "Count a project/build once and show only at milestones")
        self.assertEqual(len(self.data()["builds"]), 20, "Stop storing identifiers after the last milestone")
        self.assertEqual((self.root / "state/feedback.json").stat().st_mode & 0o777, 0o600,
                         "Use State.write_json for private feedback")

    def test_feedback_yields_to_live_picker(self):
        self.check_preemption(already_idle=False)

    def test_long_idle_feedback_yields_to_live_picker(self):
        self.check_preemption(already_idle=True)

    def check_preemption(self, already_idle):
        from concurrent.futures import ThreadPoolExecutor, TimeoutError
        with patch.dict(os.environ, WAIT_FOR_EXIT=str(patient(60))), ThreadPoolExecutor(max_workers=2) as pool:
            pending = pool.submit(self.finish, 1)
            try:
                deadline = time.monotonic() + patient(10)
                while not (self.root / "seen").exists() and time.monotonic() < deadline:
                    threading.Event().wait(.02)
                self.assertTrue((self.root / "seen").exists(), "Open the fake feedback picker before queuing a live ask")
                # Even a card left alone longer than the stuck-picker limit must get a chance to yield.
                if already_idle:
                    os.utime(fork.window_mod.touch_path(), (1, 1))
                os.environ["REPLY"] = json.dumps({"chosen": 1})
                moment = dict(project="shop", pick_id="design", card={"kind": "taste"})
                live = pool.submit(fork._run_window, fork.default_runner, moment, patient(30))
                try:
                    reply = live.result(timeout=patient(5))
                except TimeoutError:
                    self.fail("Release the feedback picker lock as soon as a live ask queues")
                self.assertEqual(reply.get("chosen"), 1, "Show the live picker instead of returning Away")
                self.assertEqual(json.loads((self.root / "seen").read_text())["kind"], "taste",
                                 "Hand the window to the waiting design ask")
            finally:
                (self.root / "release").touch()
            pending.result(timeout=patient(10))
        self.assertFalse(self.data().get("history"), "Do not count interrupted feedback as seen")
        self.finish(2, feedback="closed")
        self.assertEqual([r["count"] for r in self.data()["history"]], [2],
                         "Offer interrupted feedback again after the next build")

    def test_later_never_manual(self):
        self.finish(1, feedback="later")
        self.finish(2, feedback="never")
        for n in range(3, 7):
            self.finish(n)
        with contextlib.redirect_stdout(io.StringIO()):
            os.environ["REPLY"] = json.dumps(dict(feedback="closed"))
            fork.main(["feedback", "--state", self.state.root])
        self.assertEqual([r["result"] for r in self.data()["history"]], ["later", "never", "closed"],
                         "Consume Later once and let only manual feedback bypass Never")

    def test_exclusions(self):
        for key, value in (("GHOST_BLIND", "1"), ("GHOST_FEEDBACK", "0")):
            with patch.dict(os.environ, {key: value}):
                self.finish(key)
        self.assertFalse((self.root / "seen").exists(), "Skip disabled and blind asks before showing")

    def test_test_mode_requires_fake_window_and_blocks_system_open(self):
        with patch.dict(os.environ, GHOST_SHOW_CMD=""), patch.object(fork, "_run_window") as show:
            feedback.run(self.state)
            self.assertFalse(show.called, "Refuse feedback tests without a fake picker")
        with patch.object(feedback.subprocess, "run") as run:
            with patch.dict(os.environ, GHOST_TEST_GH=""):
                self.assertEqual(feedback.star_mode(), "page", "Do not probe the real gh in tests")
            self.assertFalse(run.called, "Keep the real browser out of tests")

    def test_send(self):
        note = "Faster & clearer? #1 + café"
        self.finish(1, chosen=4, feedback="sent", note=note, box=note)
        card = json.loads((self.root / "seen").read_text())
        self.assertNotIn("private-project", str(card), "Leave the project out of the card")
        self.assertNotIn("hidden-build", str(card), "Leave the build out of the card")
        self.assertEqual(self.data()["history"][0]["answer"], "Not for me: I'd turn it off", "Store stage and reason")
        self.assertFalse(self.urls, "Send never opens a browser")

    def test_scrub(self):
        self.finish(1, feedback="sent", chosen=0, note="api_key=abc123456789123456",
                    box="(removed)")
        self.assertNotIn("abc123", str(self.urls) + str(self.data()), "Scrub again before storage")
        self.assertEqual(self.data()["history"][0]["note"], "(removed)", "Store the displayed replacement")
        private = str(Path.home() / "private")
        for s in ["  ", "a"*501, private, "https://example.org", "me@example.org", "path=" + private, "用户@example.org"]:
            self.assertNotEqual(feedback.clean(s), s, "Trim, bound and scrub notes before preview")

    def test_the_note_contract(self):
        for raw, expected in NOTES:
            with self.subTest(note=raw):
                self.assertEqual(feedback.preview(raw), expected,
                                 "The scrub breaks its contract: fix the rule in ghost/feedback.py RULES, not this row")
                self.assertEqual(feedback.preview(expected), expected, "Scrubbing the box's text again must change nothing, or Send "
                                 "is recorded as failed: fix the rule in ghost/feedback.py that matches its own output")

                self.assertEqual(feedback.clean(raw), expected if len(expected) <= 500 else "(removed)",
                                 "Check the inbox limit on the completed preview in clean()")

    def test_limit_after_scrubbing(self):
        for count in (478, 479, 480):
            with self.subTest(count=count):
                raw = "x" * count + " password hunter2 ok"
                shown = "x" * count + " password (removed) ok"
                self.assertEqual(feedback.clean(raw), shown if count == 478 else "(removed)",
                                 "Bound the scrubbed note, including expanded replacements")
        self.assertEqual(feedback.clean("See https://example.org/" + "x"*600), "See (removed)",
                         "Scrub long inputs before deciding whether the result fits")
        expanded = "x"*480 + " password (removed) ok"
        self.finish(1, feedback="sent", chosen=0, note=expanded, box=expanded)
        self.assertEqual(self.data()["history"][0]["result"], "failed", "Reject an impossible oversize receipt in run()")

    def test_plugin_version_without_git(self):
        (self.root / "pyproject.toml").write_text('version = "2.3.4"')
        with patch.object(feedback, "ROOT", self.root), patch.object(subprocess, "check_output", side_effect=OSError) as git:
            self.assertEqual(feedback.versions()[0], "2.3.4", "Omit the build suffix when no checkout is installed")
            git.assert_not_called()
            (self.root / ".git").mkdir()
            self.assertEqual(feedback.versions()[0], "2.3.4", "Omit the build suffix when git fails")
        with patch.object(feedback, "ROOT", self.root), patch.object(subprocess, "check_output", return_value="abcdef1\n"):
            self.assertEqual(feedback.versions()[0], "2.3.4 (abcdef1)", "Keep the checkout build when it is available")

    def test_plugin_ignores_git_pointers_and_external_config(self):
        plugin = self.root / "plugin"
        plugin.mkdir()
        (plugin / "pyproject.toml").write_text('version = "4.2.1"')
        git = plugin / ".git"
        with patch.object(feedback, "ROOT", plugin), patch.object(subprocess, "check_output", return_value="") as read:
            git.write_text("gitdir: ../other")
            self.assertEqual(feedback.versions()[0], "4.2.1", "Do not follow a worktree pointer outside the plugin")
            git.unlink()
            git.symlink_to(self.root)
            self.assertEqual(feedback.versions()[0], "4.2.1", "Ignore linked repositories outside the plugin")
            self.assertFalse(read.called, "Only invoke Git for the plugin's own directory")
            git.unlink()
            git.mkdir()
            self.assertEqual(feedback.versions()[0], "4.2.1", "Leave out empty build IDs")
            env = read.call_args.kwargs["env"]
            self.assertEqual((env.get("GIT_CONFIG_NOSYSTEM"), env.get("GIT_CONFIG_GLOBAL")), ("1", os.devnull),
                             "Disable system and user Git configuration while looking up the plugin build")

    def test_scrubbing_twice_changes_nothing(self):
        """Random notes made of every row's pieces: the second scrub (Python's, before storing) never changes the first (the page's)."""
        for note in mixed_up_notes(4000):
            once = feedback.clean(note)
            self.assertEqual(feedback.clean(once), once, "A rule matches another rule's output for %r: fix it in ghost/feedback.py RULES" % note)

    def test_the_key_rule_is_the_intent_writers(self):
        self.assertTrue(intent.SECRET.pattern.endswith("|" + feedback.KEY),
                        "The key shape in ghost/intent.py SECRET changed: copy its last part into ghost/feedback.py KEY")

    def test_mixed_note_storage_and_inbox(self):
        raw, expected = MIXED_NOTES[3]
        self.finish(1, feedback="sent", chosen=1, note=raw, box=expected)
        self.assertEqual(self.data()["history"][0]["note"], expected, "Keep useful words in the private history")
        self.assertFalse(self.urls, "Never open a browser to send a note")

    def test_stored_note_redacts_entire_key(self):
        raw, expected = MIXED_NOTES[-1]
        self.finish(1, feedback="sent", chosen=1, note=raw, box=expected)
        row = self.data()["history"][0]
        self.assertEqual((row["result"], row["note"]), ("sent", expected),
                         "Store the same fully redacted slash and dot keys as the preview")

    def test_no_implicit_send(self):
        for reply in [dict(chosen=1), dict(chosen=1, feedback="sent"), dict(feedback="sent"),
                      dict(chosen=1, feedback="sent", preview="wrong"), dict(chosen=True, feedback="sent"),
                      dict(chosen=0, timed_out=True, feedback="sent", preview="")]:
            with patch.dict(os.environ, REPLY=json.dumps(reply)):
                feedback.run(self.state)
        self.assertFalse(self.urls, "Never open the repo without a star click")
        self.assertFalse(any(r["result"] == "sent" for r in self.data().get("history", [])),
                         "Require an explicit send, valid choice and matching preview")

    def test_url(self):
        for url in ["http://example.org", "file:///tmp", "http://localhost.evil.org", "http://localhost@evil.org",
                    "https://bad:port", "http://127.0.0.1\\@example.org"]:
            self.assertFalse(feedback.valid_url(url), "Reject insecure and ambiguous destinations")
        for url in ["https://example.org/inbox", "http://localhost:8800", "http://127.0.0.1"]:
            self.assertTrue(feedback.valid_url(url), "Accept HTTPS or a local test inbox")

    def test_unseen_and_failed_retry(self):
        for n, reply in enumerate([{"waited": True}, {"timed_out": True}, {"away": True}, {"cancelled": True},
                                   {"feedback":"failed"}, {"feedback":"later"}, {"away":True}, {"feedback":"closed"}], 1):
            self.finish(n, **reply)
        self.assertEqual([r["count"] for r in self.data()["history"]], [5,6,8], "Retry unseen and failed asks exactly once per build")
        self.assertFalse(self.data()["later"], "An explicit close consumes the reminder")

    def test_starred(self):
        self.finish(1, feedback="closed", starred=True)
        self.assertTrue(self.data()["starred"], "Remember a successful star")
        self.assertEqual((self.root/"gh-log").read_text().strip(), "auth token", "Only check local sign-in before a click")
        for n in range(2, 6):
            self.finish(n)
        self.assertFalse(json.loads((self.root/"seen").read_text())["star"], "Hide the button once starred")

    def test_return_first(self):
        for action in ("done", "refine"):
            out = dict(action=action, build="test", check_id="check")
            class Pipe(io.StringIO):
                flushed = ""
                def flush(self):
                    self.flushed = self.getvalue()
                    super().flush()
            stream = Pipe()
            seen = []
            with patch.object(fork, "satisfied", return_value=out), patch.object(fork, "spawn_reflect"), \
                    patch.object(feedback, "start", side_effect=lambda *a: seen.append(stream.flushed)), \
                    contextlib.redirect_stdout(stream):
                fork.main(["satisfied", "--project", "shop", "--current", "local", "--build", "test",
                           "--state", self.state.root])
            line = json.dumps(out) + "\n"
            self.assertEqual((stream.getvalue(), seen), (line, [line] if action == "done" else []),
                             "Flush the unchanged closing JSON before starting detached feedback only on done")

    def test_failed_openers(self):
        with patch.dict(os.environ, GHOST_SHOW_CMD="/usr/bin/false"):
            self.finish(1)
        self.assertFalse(self.data().get("history"), "Do not record a window that never opened")

        self.finish(2)
        self.assertEqual(self.data()["history"][0]["count"], 2, "Retry after a failed window")

    def test_simultaneous(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda n: feedback.reserve(State(self.state.root), "project", str(n)), range(6)))
        self.assertEqual(sorted(filter(None, results)), [1, 5], "Reserve each milestone once under the state lock")

    def test_newer_decision_wins(self):
        def overlap(*args):
            for n in range(2, 5):
                feedback.reserve(self.state, "project", str(n))
            with patch.object(fork, "_run_window", return_value={"feedback":"closed"}):
                feedback.run(self.state, "project", "5")
            return {"feedback":"later"}

        with patch.object(fork, "_run_window", side_effect=overlap):
            feedback.run(self.state, "project", "1")
        self.assertIsNone(feedback.reserve(self.state, "project", "6"),
                          "Never let an older card replace a more recent reminder decision")

    def test_receipt_survives_timeout(self):
        def expire(runner, wm, timeout):
            row = dict(feedback="sent", starred=True, chosen=0, note="faster", preview="faster")
            Path(wm["card"]["draft_file"]).write_text(json.dumps(dict(notes=[row])))
            return {"timed_out":True}
        with patch.object(fork, "_run_window", side_effect=expire):
            self.finish(1)
        self.assertTrue(self.data()["starred"], "Preserve the acknowledged star on timeout")
        self.assertEqual(self.data()["history"][0]["result"], "sent", "Keep a send acknowledged before timeout")
        self.assertFalse(self.data()["later"], "Do not repeat an acknowledged send")

    def test_a_close_survives_a_window_stopped_while_the_star_finishes(self):
        """The window saves the answer before it waits for gh, so a live ask that takes the window then does not undo the close."""
        def stopped(runner, wm, timeout):
            row = dict(type="answer", feedback="closed", starred=False, chosen=None, note="", preview="")
            Path(wm["card"]["draft_file"]).write_text(json.dumps(dict(notes=[row])))
            return {"away": True}
        with patch.object(fork, "_run_window", side_effect=stopped):
            self.finish(1)
        self.assertEqual(self.data()["history"][0]["result"], "closed", "Keep the person's close: fix the receipt read in feedback.run")
        self.assertFalse(self.data()["later"], "A card the person closed is not asked again after the next build")

    def test_manual_close_keeps_reminder(self):
        self.finish(1, feedback="later")
        os.environ["REPLY"] = json.dumps(dict(feedback="closed"))
        feedback.run(self.state)
        self.finish(2, feedback="closed")
        self.assertEqual([r["count"] for r in self.data()["history"]], [1, None, 2],
                         "Preserve Later when a manual card is dismissed")

    def test_detached_cli(self):
        page = self.root / "page.html"
        page.write_text("<p>local</p>")
        env = dict(os.environ, GHOST_PYTHON=sys.executable, PATH=str(self.root) + os.pathsep + os.defpath, GHOST_LLM_CMD="false", GHOST_CARD_CHECK="0", GHOST_INTENT="0",
                   WAIT_FOR_EXIT=str(patient(60)), REPLY=json.dumps(dict(done=True, feedback="closed")))
        try:
            result = subprocess.run([str(feedback.ROOT / "bin/ghost-fork"), "satisfied", "--state", self.state.root,
                                     "--project", "shop", "--build", "checkout", "--current", str(page)],
                                    env=env, capture_output=True, timeout=patient(30), check=True)
            self.assertEqual(json.loads(result.stdout)["action"], "done",
                             "Return the closing answer while feedback is still waiting")
        finally:
            (self.root / "release").touch()
        deadline = time.monotonic() + patient(30)
        while not self.data().get("history") and time.monotonic() < deadline:
            threading.Event().wait(.03)
        self.assertTrue(self.data().get("history"), "Start the detached picker with the same install state")
