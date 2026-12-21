"""Lane 17: 'Applied your intent' audit line, gate act-alone one-line report, and SessionStart wake guidance.
No real Claude login, no network, no window: uses temp state, real hooks/session-start.sh, real bin/ghost-page,
and robot/fake picker sessions."""
import json, os, subprocess, sys, unittest
from tests.support import patient

from tests.support import REPO, ForkBase, FakeWindow, HermeticCase, PROJECT, click_at
from ghost import fork, memory, page

SESSION_START = os.path.join(REPO, "hooks", "session-start.sh")
AWAY_WAKE_LINE = "If you got an away answer, a late pick will wake you when it lands; do not poll."


def _make_line(i, text, topic="other", held=5, broke=0):
    row = memory.new_line("S%d" % i, "x", topic, "s%d" % i, 1)
    row.update(text=text, held=float(held), broke=float(broke))
    return row


class TestSessionStartInstructions(HermeticCase):
    def setUp(self):
        super().setUp()
        self.state_dir = os.path.join(self.tmp, "ghost_state")
        from ghost.state import State
        self.state = State(self.state_dir)
        self.state.write_json(
            "sheet.json",
            {"lines": [_make_line(1, "Square corners", "corners", held=8),
                       _make_line(2, "Warm off-white ground", "color", held=6)],
             "next": 3, "pick_no": 10, "learned": []},
        )

    def run_hook(self, **extra_env):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GHOST_")}
        env.update(
            GHOST_HOME=REPO,
            GHOST_STATE=self.state_dir,
            GHOST_AUTOSEED="0",
            GHOST_PYTHON=sys.executable,
            PYTHONDONTWRITEBYTECODE="1",
            HOME=os.path.join(self.tmp, "home"),
        )
        os.makedirs(env["HOME"], exist_ok=True)
        env.update(extra_env)
        payload = json.dumps({"session_id": "s-audit", "cwd": "/work/alpha", "hook_event_name": "SessionStart"})
        return subprocess.run(
            ["bash", SESSION_START],
            input=payload,
            capture_output=True,
            text=True,
            env=env,
            timeout=patient(30),
        )

    def test_session_start_tells_agent_audit_line_act_alone_and_away_wake(self):
        p = self.run_hook()
        self.assertEqual(p.returncode, 0, p.stderr)
        out = p.stdout
        # 1. Intent page header and SessionStart standing rule both explain "Applied your intent: <line>"
        self.assertIn("Applied your intent: <line>", out)
        self.assertIn("Square corners", out)
        # 2. Standing rule stays one single line starting with "Ghost Intel standing rule: "
        rule_lines = [l for l in out.splitlines() if l.startswith("Ghost Intel standing rule: ")]
        self.assertEqual(len(rule_lines), 1, out)
        rule = rule_lines[0]
        self.assertIn("Applied your intent: <line>", rule)
        self.assertIn("once", rule.lower())
        # 3. Gate acts alone: tell agent to say what it chose and that it can be undone in one line
        self.assertIn("act", rule.lower())
        self.assertIn("undone", rule.lower())
        self.assertIn("one line", rule.lower())
        # 4. Exact away/wake instruction line (finish line #6)
        self.assertIn(AWAY_WAKE_LINE, rule)
        # 5. No em dashes in any text a person reads
        self.assertNotIn("\u2014", out)

    def test_session_start_does_not_promise_a_wake_with_ghost_wake_0(self):
        p = self.run_hook(GHOST_WAKE="0")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Ghost Intel standing rule:", p.stdout)
        self.assertNotIn("will wake you", p.stdout)
        self.assertIn("ghost-fork later", p.stdout)
        self.assertIn("ghost-fork finish line", p.stdout)

    def test_page_header_carries_audit_instruction_even_when_trigger_is_off(self):
        p = self.run_hook(GHOST_TRIGGER="off")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Applied your intent: <line>", p.stdout)
        self.assertNotIn("Ghost Intel standing rule:", p.stdout)
        self.assertEqual(len(page.HEADER.splitlines()), 2)


class TestTheProductSaysItOnce(HermeticCase):
    """The 'Applied your intent' line is something the agent says, so the product's part is the words it hands the agent.
    These check those words (the page header and the standing rule) name the exact line, once per line per task, and agree."""

    def test_the_header_and_the_standing_rule_use_the_same_line_and_say_once_per_task(self):
        header = page.HEADER
        self.assertIn('say once in chat: "Applied your intent: <line>"', header)
        with open(SESSION_START, encoding="utf-8") as f:
            hook = f.read()
        self.assertIn('say once in chat (never twice for the same line in one task): "Applied your intent: <line>"', hook)
        self.assertEqual(hook.count("Applied your intent: <line>"), 1)


class TestGateActsAloneGivesTheAgentWhatItNeedsToSayOneLine(ForkBase):
    def test_act_alone_answer_names_what_was_chosen_and_the_undo_that_works(self):
        self.set_sure(99, evidence=20)
        self.seed_record(99, 8)
        w = FakeWindow(click_at(0))
        out = self.ask(w)
        self.assertEqual(w.calls, 0)                      # no card shown
        self.assertEqual(out["action"], "act")
        self.assertTrue(out["fork_id"])
        self.assertTrue(out["chosen_path"])                # the agent names this file in its one line
        u = fork.undo(out["fork_id"], None, self.state)    # and the undo it promises really works
        self.assertFalse(u["already_undone"])


if __name__ == "__main__":
    unittest.main()
