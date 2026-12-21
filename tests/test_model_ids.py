import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLOOR = (5, 6)
HISTORY = {"proof/curve-main-6042aa4.md"}       # a dated measurement: it must keep the model it ran on
SKIP = {"__pycache__", "node_modules", "ghost_state", "runs", "worktrees"}
TEXT = {"", ".py", ".sh", ".swift", ".json", ".jsonl", ".md", ".txt", ".toml", ".yml", ".yaml", ".plist", ".js", ".html"}
FORMS = [re.compile(p, re.I) for p in (
    r"claude-(?:opus|sonnet)-(\d+)(?:-(\d{1,2}))?(?!\d)",
    r"claude-(\d+)(?:-(\d{1,2}))?-(?:opus|sonnet)",
    r"\b(?:opus|sonnet) (\d+)(?:\.(\d+))?")]


def old_models(text):
    return [m[0] for form in FORMS for m in form.finditer(text) if (int(m[1]), int(m[2] or 0)) < FLOOR]


def project_files():
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP and (not d.startswith(".") or d in (".claude-plugin", ".github"))]
        for name in files:
            path = Path(folder) / name
            if path.suffix in TEXT and not name.startswith(".env") and not path.is_symlink():
                yield path


class ModelIds(unittest.TestCase):
    def test_every_older_form_is_found(self):
        for form in ("claude-%s-5-5", "claude-%s-5", "claude-%s-4-8", "claude-%s-4-7", "claude-%s-5-5-20261101", "claude-%s-4-20250514",
                     "us.anthropic.claude-%s-4-6-v1:0", "global.anthropic.claude-%s-5-5", "claude-%s-4-6[1m]", "claude-%s-4-5@20250929",
                     "claude-3-5-%s-20241022", "claude-3-%s-20240229", "CLAUDE-%s-5-5", "Claude %s 5.5", "%s 4"):
            for family in ("opus", "sonnet"):
                with self.subTest(form=form, family=family):
                    self.assertTrue(old_models("x '%s' y" % (form % family)), "old_models misses this form: add it to FORMS")

    def test_current_newer_and_other_families_are_left_alone(self):
        for text in ("claude-opus-5-6", "claude-sonnet-5-6", "claude-sonnet-5-6[1m]", "global.anthropic.claude-opus-5-6", "Opus 5.6",
                     "claude-opus-5-10", "claude-opus-6", "claude-sonnet-6-20270101", "claude-haiku-4-5", "claude-3-5-haiku-20241022",
                     "claude-fable-5", "", "claude", "sonnet"):
            with self.subTest(text=text):
                self.assertEqual(old_models(text), [], "old_models flags a model that must stay: tighten FORMS")

    def test_the_project_names_no_older_opus_or_sonnet(self):
        found, seen = [], set()
        for path in project_files():
            rel = path.relative_to(ROOT).as_posix()
            seen.add(rel)
            if rel in HISTORY:
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                found += ["%s:%d %s" % (rel, n, m) for m in old_models(line)]
        self.assertIn("ghost/llm.py", seen, "project_files no longer reaches the model caller: fix its folder filter")
        self.assertEqual(found, [], "Change each one to claude-opus-5-6 or claude-sonnet-5-6. Only a dated measurement goes in HISTORY.")


if __name__ == "__main__":
    unittest.main()
