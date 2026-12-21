"""One click, one fixed action. Only an explicitly marked click may open GitHub."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ghost import feedback
from tests.support import REPO, patient
from tests import test_card_window


# Forward to a real child process only for the fixture, even on a Mac with a system-wide gh.
PROBE = r"""
@dynamicMemberLookup final class Process {
    private let child = Foundation.Process()
    subscript<T>(dynamicMember key: ReferenceWritableKeyPath<Foundation.Process, T>) -> T {
        get { child[keyPath: key] }
        set { child[keyPath: key] = newValue }
    }
    func run() throws {
        guard child.executableURL?.path == ProcessInfo.processInfo.environment["GHOST_TEST_GH"] else {
            throw CocoaError(.fileReadNoPermission)
        }
        try child.run()
    }
    func terminate() { child.terminate() }
    var isRunning: Bool { child.isRunning }
    var terminationStatus: Int32 { child.terminationStatus }
}
extension FeedbackStar {
    static func probe(_ mode: String) {
        var calls = [[String]]()
        let result = act(mode) { args, seconds in
            calls.append(args + [String(seconds)])
            if args.first == "/usr/bin/open" { return true }
            return execute(args, seconds: seconds)
        }
        let data = try! JSONSerialization.data(withJSONObject: ["result": result, "calls": calls])
        print(String(decoding: data, as: UTF8.self))
    }
}
FeedbackStar.probe(CommandLine.arguments[1])
"""


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc")
class NativeStar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        source = Path(tmp.name, "main.swift")
        source.write_text(Path(REPO, "window/Sources/Core/Card.swift").read_text() + PROBE)
        cls.bin = Path(tmp.name, "probe")
        subprocess.run(["swiftc", "-swift-version", "5", source, "-o", cls.bin], check=True, timeout=patient(120))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="star home ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.gh = self.home / ".local/bin/gh"
        self.gh.parent.mkdir(parents=True)
        self.gh.write_text('#!/bin/sh\necho "$*" >> "$HOME/gh-log"\nexit 0\n')
        self.gh.chmod(0o700)
        self.env = dict(HOME=tmp.name, PATH="/usr/bin:/bin:/usr/sbin:/sbin", GHOST_TEST_GH=str(self.gh))

    def probe(self, mode="direct"):
        return json.loads(subprocess.check_output([self.bin, mode], env=self.env, cwd=self.home, timeout=patient(20)))

    def test_signed_in_with_a_minimal_path(self):
        run = subprocess.run

        def only_fake(args, **kwargs):
            self.assertEqual(args, [str(self.gh), "auth", "token"], "Resolve gh before checking the local login")
            return run(args, **kwargs)

        with patch.dict(os.environ, self.env, clear=True), patch.object(subprocess, "run", only_fake):
            self.assertEqual(feedback.star_mode(), "direct", "Search ~/.local/bin in star_mode too")
            self.gh.write_text("#!/bin/sh\nexit 1\n")
            self.assertEqual(feedback.star_mode(), "page", "Offer the marked page button when gh is signed out")

    def test_window_resolves_the_fake_and_runs_only_the_fixed_put(self):
        bad = self.home / "bad"
        bad.mkdir()
        (bad / "gh").touch()
        (self.home / "gh").mkdir()
        paths = (str(self.gh.parent), str(self.home / "empty"), self.env["PATH"], "", None, f".::{bad}:{self.home}")
        for path in paths:
            with self.subTest(path=path):
                if path is None:
                    self.env.pop("PATH")
                else:
                    self.env["PATH"] = path
                row = self.probe()
                self.assertEqual(row["result"], "starred", "Run the absolute gh in ~/.local/bin even outside PATH")
                self.assertEqual(len(row["calls"]), 1, "Stop after the direct star")
                self.assertEqual(row["calls"][0][-1], "8", "Keep the eight second limit")
        self.assertEqual((self.home / "gh-log").read_text().splitlines(),
                         ["api -X PUT /user/starred/vantis-x/ghost-intel"] * len(paths),
                         "Keep the PUT destination and arguments fixed in Swift")

    def test_absolute_path_precedes_fallback_and_skips_the_project(self):
        tool = self.home / "custom tools/gh"
        tool.parent.mkdir()
        self.gh.rename(tool)
        self.gh.symlink_to(tool)
        (self.home / "gh").symlink_to(tool)
        self.env.update(PATH=f".::{tool.parent}", GHOST_TEST_GH=str(tool))
        self.assertEqual(self.probe()["result"], "starred", "Use absolute PATH entries before the fixed folders")

    def test_failure_does_not_open(self):
        self.gh.write_text("#!/bin/sh\nexit 1\n")
        row = self.probe()
        self.assertEqual((row["result"], len(row["calls"])), ("failed", 1),
                         "Return failed on gh error without calling open")

    def test_only_fixed_modes(self):
        for mode in ("", "page ", "direct; open", "/bin/sh", "https://example.org", "x" * 8192):
            with self.subTest(mode=mode[:24]):
                self.assertEqual(self.probe(mode), dict(result="failed", calls=[]),
                                 "Reject every mode except direct and page before launching a process")
        self.assertEqual(self.probe("page"), dict(result="opened", calls=[
            ["/usr/bin/open", "https://github.com/vantis-x/ghost-intel", "8"]]),
            "Only open the fixed repository URL in page mode")


class StarButton(test_card_window.WindowCase):
    def test_only_a_second_marked_click_can_open(self):
        with patch.object(feedback, "star_mode", return_value="direct"):
            moment = feedback.moment()
        result = self.card_eval(moment, test_card_window.SPY + """
            const b = document.querySelector('[data-star]');
            const click = () => feedbackStarClick({isTrusted:true});
            const modes = () => __posts.filter(p => p.star).map(p => p.star);
            const marked = () => b.getAttribute('aria-label')?.includes('↗') &&
                getComputedStyle(b.querySelector('.w'),'::after').content.includes('↗');
            const timer = window.setTimeout;
            window.setTimeout = (fn,ms) => ms===4000 ? (window.restore=fn) : timer(fn,ms);
            click(); click();
            window.checks = [b.classList.contains('working') && b.disabled, modes()];
            GHOST.starResult('failed',1);
            b.click();
            checks.push(marked(), modes());
            window.restore?.();
            checks.push(marked());
            click(); click(); GHOST.starResult('starred',1);
            checks.push(modes(), b.disabled);
            GHOST.starResult('opened',2);
            checks.push(b.textContent, receipt('closed').starred); 0""", "JSON.stringify(checks)")
        self.assertEqual(result, [True, ["direct"], True, ["direct"], True, ["direct", "page"], True,
                                  "Opened GitHub. Thank you.", False],
                         "Show working immediately, mark the fallback until clicked and ignore stale replies")
