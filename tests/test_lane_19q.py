"""Lane 19q: guides, not gates. The person's direct request always wins.

The PreToolUse hook reminds (additionalContext) and never denies unless GHOST_STRICT=1; the reminder fires at most once per
request. The skill, the standing rule and the protocol put the rules in this order: (a) a direct request wins, (b) show options
for intent choices in any kind of work, (c) the plan is a suggested start, not a required list, (d) the speed rules stay.
`ghost-fork show` is documented from the shared interface. Real hooks, temp folders, no window, no network.
"""
import json
from tests.support import patient
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, "hooks")
SKILL = os.path.join(REPO, "skills", "ghost-intel", "SKILL.md")
PROTOCOL = os.path.join(REPO, "docs", "agent-protocol.md")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class HookCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gi19q-")
        self.app = os.path.join(self.tmp, "app")
        os.mkdir(self.app)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith("GHOST_") and k not in ("CLAUDE_PLUGIN_ROOT", "CLAUDE_PROJECT_DIR")}
        self.env.update(TMPDIR=self.tmp, GHOST_STATE=os.path.join(self.tmp, "state"), GHOST_AUTOSEED="0")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def hook(self, name, payload, **env):
        p = subprocess.run(["bash", os.path.join(HOOKS, name)], input=json.dumps(payload), capture_output=True, text=True,
                           env=dict(self.env, **env), timeout=patient(30))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def say(self, session, **env):
        return self.hook("prompt-nudge.sh", {"session_id": session, "cwd": self.app, "prompt": "give me 10 variations"}, **env)

    def write(self, session, name="settings.html", **env):
        return self.hook("fork-nudge.sh", {"session_id": session, "cwd": self.app, "tool_name": "Write",
                                           "tool_input": {"file_path": os.path.join(self.app, name), "content": "<p>x</p>"}}, **env)

    def shell(self, session, command, **env):
        return self.hook("fork-nudge.sh", {"session_id": session, "cwd": self.app, "tool_name": "Bash",
                                           "tool_input": {"command": command}}, **env)

    def edit(self, session, lines=40, **env):
        with open(os.path.join(self.app, "index.html"), "w") as f:
            f.write("old\n")
        return self.hook("fork-nudge.sh", {"session_id": session, "cwd": self.app, "tool_name": "Edit",
                                           "tool_input": {"file_path": os.path.join(self.app, "index.html"), "old_string": "old",
                                                          "new_string": "old\n" + "line\n" * lines}}, **env)


class TestTheHookGuidesAndNeverGates(HookCase):
    def test_a_new_page_with_no_choice_gets_a_reminder_not_a_deny(self):
        self.say("s1")
        out = self.write("s1")
        h = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(set(h), {"hookEventName", "additionalContext"}, out)
        self.assertNotIn("permissionDecision", out)
        self.assertNotIn("\n", h["additionalContext"].strip())      # one line
        self.assertIn("ghost-fork show", h["additionalContext"])

    def test_never_denies_without_ghost_strict_for_any_kind_of_write(self):
        calls = [lambda s, e: self.write(s, **e), lambda s, e: self.edit(s, **e),
                 lambda s, e: self.shell(s, "echo x > x.html", **e), lambda s, e: self.shell(s, "printf hi | tee x.tsx", **e)]
        for i, call in enumerate(calls):
            for strict in ("", "0", "no"):
                session = "n%d%s" % (i, strict or "e")
                env = {"GHOST_STRICT": strict} if strict else {}
                self.say(session, **env)
                for _ in range(3):
                    with self.subTest(call=i, strict=strict):
                        self.assertNotIn("permissionDecision", call(session, env))

    def test_the_reminder_fires_at_most_once_per_request(self):
        self.say("o1")
        self.assertIn("additionalContext", self.write("o1"))
        self.assertEqual(self.write("o1"), "")
        self.assertEqual(self.write("o1", "other.html"), "")
        self.assertEqual(self.edit("o1"), "")
        self.assertEqual(self.shell("o1", "echo x > y.html"), "")
        # a long request: the 10-minute nudge does not come back inside the same request
        mark = os.path.join(self.tmp, "ghost-intel-nudge", "o1")
        with open(mark) as f:
            parts = f.read().split()
        with open(mark, "w") as f:
            f.write(" ".join([str(int(parts[0]) - 3600)] + parts[1:]) + "\n")
        self.assertEqual(self.write("o1", "third.html"), "")

    def test_a_new_message_can_remind_again(self):
        self.say("r1")
        self.assertIn("additionalContext", self.write("r1"))
        marker = os.path.join(self.tmp, "ghost-intel-request", "r1")
        with open(marker) as f:
            t = int(f.read().strip())
        with open(marker, "w") as f:                    # the next message, a second later
            f.write("%d\n" % (t + 1))
        self.assertIn("additionalContext", self.write("r1"))

    def test_ghost_strict_1_keeps_the_old_deny_once(self):
        self.say("x1", GHOST_STRICT="1")
        out = self.write("x1", GHOST_STRICT="1")
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertNotIn("permissionDecision", self.write("x1", GHOST_STRICT="1"))

    def test_off_and_soft_still_work(self):
        self.say("f1", GHOST_TRIGGER="off")
        self.assertEqual(self.write("f1", GHOST_TRIGGER="off"), "")
        self.say("f2")
        self.assertNotIn("permissionDecision", self.write("f2", GHOST_TRIGGER="soft", GHOST_STRICT="1"))

    def test_hooks_json_says_remind_not_stop(self):
        d = json.loads(read(os.path.join(HOOKS, "hooks.json")))
        self.assertIn("GHOST_STRICT=1", d["description"])
        self.assertNotIn("stop the first new UI write", d["description"])


RULE_A = ["What the person asks for directly wins", "give me 10 variations", "ghost-fork show", "No plan needed"]
RULE_B = ["show options instead of guessing", "ANY kind of work", "design", "ads", "copy", "motion", "code structure", "file layout"]
RULE_C = ["suggested starting set", "not a required list", "Applied your intent: <line>"]
RULE_D = ["Use the Edit and Write tools for every file change", "ONE screenshot per change"]   # lane 20a dropped the starving speed rules


class TestTheSkillOrder(unittest.TestCase):
    def test_rules_a_to_d_are_in_the_skill_in_order(self):
        text = read(SKILL)
        firsts = []
        for name, phrases in (("a", RULE_A), ("b", RULE_B), ("c", RULE_C), ("d", RULE_D)):
            for phrase in phrases:
                with self.subTest(rule=name, phrase=phrase):
                    self.assertIn(phrase.lower(), text.lower())
            firsts.append(text.lower().index(phrases[0].lower()))
        self.assertEqual(firsts, sorted(firsts), "rules must come in the order a, b, c, d")

    def test_the_skill_no_longer_forces_a_fixed_plan(self):
        text = read(SKILL)
        self.assertNotIn("every one of which gets a fork", text)
        self.assertNotIn("If a write is stopped with a Ghost Intel reason", text)
        self.assertLess(text.index("What the person asks for directly wins"), text.index("ghost-fork plan"))

    def test_the_skill_documents_show(self):
        text = read(SKILL)
        for phrase in ["ghost-fork show --project", "--question", "--options", "--labels", "--summaries", "--build",
                       '"more"', '"further"', "2 to 12", ".png", ".py", "never refused"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)


class TestTheProtocolDocumentsShow(unittest.TestCase):
    def test_show_is_in_the_protocol(self):
        text = read(PROTOCOL)
        for phrase in ["ghost-fork show --project P --question", "--options FILE [FILE ...]", "[--labels L1 L2 ...]",
                       "[--summaries S1 S2 ...]", "[--build B]", '"action": "picked"|"none"|"later"|"more"|"further"',
                       "2 to 12", "--summaries", "required for text and code options", "more", "further",
                       "calls show again", "What the person asks for directly wins"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_the_protocol_says_the_hook_reminds_and_strict_denies(self):
        text = read(PROTOCOL)
        self.assertIn("GHOST_STRICT=1", text)


class TestTheStandingRule(HookCase):
    def test_the_standing_rule_puts_the_direct_request_first(self):
        fake = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(fake, "bin"))
        for name in ("ghost-fork", "ghost-page"):
            p = os.path.join(fake, "bin", name)
            with open(p, "w") as f:
                f.write("#!/bin/sh\nexit 0\n")
            os.chmod(p, 0o755)
        out = self.hook("session-start.sh", {"session_id": "z", "cwd": self.app}, GHOST_HOME=fake)
        rule = [l for l in out.splitlines() if l.startswith("Ghost Intel standing rule: ")]
        self.assertEqual(len(rule), 1, out)
        rule = rule[0]
        for phrase in ["What the person asks for directly wins", "ghost-fork show", "show options instead of guessing",
                       "suggested starting set", "not a required list"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, rule)
        self.assertLess(rule.index("What the person asks for directly wins"), rule.index("show options instead of guessing"))
        self.assertLess(rule.index("show options instead of guessing"), rule.index("suggested starting set"))
        self.assertNotIn("—", rule)


if __name__ == "__main__":
    unittest.main()
