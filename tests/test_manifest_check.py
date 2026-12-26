"""The plugin manifest step of both check scripts accepts two known warnings, word for word, and fails on anything else."""
import json, os, re, subprocess

from tests.support import REPO, HermeticCase, patient

BIN = {"path": "bin", "message": "claude.ai refuses a plugin with a bin/ folder.", "code": None}
GUIDE = {"path": "root", "message": "CLAUDE.md at the plugin root is not loaded as project context. To ship context with your plugin, "
                                    "use a skill (skills/<name>/SKILL.md) instead.", "code": None}


class TestManifestStep(HermeticCase):
    def step(self, script, reply, code):
        with open(os.path.join(REPO, "scripts", script), encoding="utf-8") as f:
            validate = re.search(r"(?ms)^validate\(\) \{.*?^\}\n", f.read()).group(0)
        reply_file, claude = os.path.join(self.tmp, "reply.json"), os.path.join(self.tmp, "claude")
        with open(reply_file, "w") as f:
            f.write(reply if isinstance(reply, str) else json.dumps(reply))
        with open(claude, "w") as f:
            f.write('#!/bin/sh\ncat "%s"\nexit %d\n' % (reply_file, code))
        os.chmod(claude, 0o755)
        return subprocess.run(["bash", "-c", validate + "validate"], env=dict(os.environ, PATH=self.tmp + os.pathsep + os.environ["PATH"]),
                              capture_output=True, text=True, timeout=patient(60)).returncode

    def test_only_the_two_known_warnings_pass(self):
        def warn(*problems, **more):
            return {"plugin": {"warnings": list(problems)}, **more}
        cases = [
            ("clean", {}, 0, True), ("bin", warn(BIN), 1, True), ("guide", warn(GUIDE), 1, True), ("both", warn(BIN, GUIDE), 1, True),
            ("another warning", warn({"path": "root", "message": "README.md is missing"}), 1, False),
            ("one known, one not", warn(GUIDE, {"path": "hooks", "message": "unknown event"}), 1, False),
            ("CLAUDE.md is broken in another way", warn(dict(GUIDE, message="CLAUDE.md could not be read")), 1, False),
            ("the same words about another place", warn(dict(GUIDE, path="skills")), 1, False),
            ("as an error", {"plugin": {"errors": [GUIDE]}}, 1, False),
            ("a directory finding", warn(GUIDE, directory={"findings": ["ICON_MISSING"]}), 1, False),
            ("failed and says nothing", {}, 1, False), ("not JSON", "boom", 1, False),
        ]
        for script in ("check.sh", "check-quick.sh"):
            for name, reply, code, passes in cases:
                with self.subTest(script=script, case=name):
                    self.assertEqual(self.step(script, reply, code) == 0, passes)
