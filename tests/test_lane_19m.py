"""Lane 19m: a build with Ghost Intel is faster and never stalls on a shell question.
Evidence: a one-page tracker took 17 minutes (5 before the first card, 3.5 of unasked polish after the last pick), and Claude
Code stopped the build to ask about a long python heredoc. The skill must keep telling the builder, so a later edit cannot drop:
  1. file changes go through the Edit and Write tools, never long shell scripts (heredocs, sed -i); shell commands stay short.
  2. options are ONE page plus a switch (a data attribute, or a small build script written once), differing only in the part asked.
  3. the overall look is asked as soon as a first working page with the sample data exists, within 2 minutes, before polish.
  4. nothing unasked: no README, no phone-width checks (desktop only), no extra features; after the last pick one self check,
     then the finish card at once.
  5. work in the project folder, not a staging copy in a scratch folder.
Lane 20a (2026-12-13) removed rules 2, 3 and most of 4: they made a thin first draft and near-identical options. 1, 5, desktop
only and the screenshot limit stay.
And everything the skill already required (plan, sections, loop-backs, finish card) stays."""
import os, re, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return re.sub(r"\s+", " ", f.read())   # line breaks never split a rule


SKILL = "skills/ghost-intel/SKILL.md"
PROTOCOL = "docs/agent-protocol.md"

RULES = {
    "edit-tools": ["Use the Edit and Write tools for every file change",
                   "Never edit files with long shell scripts",
                   "heredoc", "sed -i",
                   "Do you want to proceed?"],
    # lane 20a removed "one page plus a switch", "first card within 2 minutes", "add nothing unasked" and "no polish pass": they
    # starved the first draft (tests/test_refs.py checks they stay gone). Desktop only and the one self check stay.
    "desktop-only": ["Desktop only", "no phone-width work unless", "One self check"],
    "project-folder": ["Work in the project folder", "not a staging copy"],
    # the build log: Chrome launched about 55 times in 21 commands to screenshot options and checks
    "few-screenshots": ["Do NOT screenshot each option yourself before asking",
                        "refuses blank or identical ones", "trust its error",
                        "at most ONE screenshot per change you made", "--after",
                        "ONE for the final self check", "always headless",
                        "one Chrome launch per command", "never a loop of launches"],
}

KEPT = ["ghost-fork plan", "--sections", "ghost-fork loopback", "ghost-fork satisfied", "ghost-fork refine",
        "ghost-fork finish", "At most 8 forks", "--usual", "--choices", "--section"]


class TestSkillKeepsTheSpeedRules(unittest.TestCase):
    def test_every_rule_is_in_the_skill(self):
        text = read(SKILL)
        for rule, phrases in RULES.items():
            for phrase in phrases:
                with self.subTest(rule=rule, phrase=phrase):
                    self.assertIn(phrase, text)

    def test_the_speed_rules_come_before_the_first_fork(self):
        text = read(SKILL)
        self.assertLess(text.index("Use the Edit and Write tools for every file change"), text.index("ghost-fork plan"))

    def test_the_protocol_repeats_the_rules(self):
        text = read(PROTOCOL)
        for phrase in ["Use the Edit and Write tools for every file change", "Work in the project folder",
                       "no phone-width work unless", "ghost-refs list"]:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_no_example_tells_the_builder_to_stage_the_page_in_tmp(self):
        # option files may live in a scratch folder; the page itself and its switch live in the project
        for rel in (SKILL, PROTOCOL):
            with self.subTest(rel):
                self.assertNotIn("Save them anywhere", read(rel))


class TestSkillKeepsWhatItHad(unittest.TestCase):
    def test_plan_sections_loopback_finish_stay(self):
        text = read(SKILL)
        for phrase in KEPT:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
