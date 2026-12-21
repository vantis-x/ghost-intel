"""scripts/check-quick.sh keeps the fixed checks plus each changed test and direct importer, or runs everything if scope is uncertain."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import run_tests as runner


class QuickCheck(unittest.TestCase):
    sources = {
        "tests/test_one.py": "import os, ghost.ink as tone\nimport ghost.shared",
        "tests/test_two.py": "from ghost import (\n ink as ink2, paper,\n)\nimport ghost.shared",
        "tests/test_three.py": "def f():\n from ghost.ink import draw\nimport ghost.shared",
        "tests/test_four.py": "from ghost import inkpad\nimport ghost.shared",
        "tests/test_five.py": "# import ghost.ink\n'import ghost.ink'\nimport ghost.shared",
        "tests/test_six.py": "from .test_two import helper",
    }

    def test_exact_imports_and_changed_tests(self):
        for paths, names in [
            (["ghost/ink.py"], "one two three"),
            (["ghost/inkpad.py"], "four"),
            (["ghost/paper.py", "ghost/paper.py"], "two"),
            (["ghost/paper.py", "tests/test_four.py"], "two four"),
            (["tests/test_two.py"], "two six"),
            (["ghost/ink.py", "ghost/inkpad.py"], "one two three four"),
            (["docs/a b.md"], ""),
            (["docs/%d.md" % i for i in range(5000)], ""),
        ]:
            with self.subTest(paths=paths[:2]):
                self.assertEqual(runner.affected(paths, self.sources), {"tests.test_" + n for n in names.split()},
                                 "Match complete import paths, count each module separately and include edited tests")

    def test_full_when_uncertain_or_shared(self):
        for paths in [[], None, [""], ["../ghost/ink.py"], ["/bad"], ["tests/support.py"], ["tests/fixtures/x.json"],
                      ["tests/__init__.py"], ["tests/test_deleted.py"], ["scripts/run_tests.py"], ["docs/a", "scripts/nested/a"],
                      ["ghost/shared.py"], ["ghost/__init__.py"]]:
            with self.subTest(paths=paths):
                self.assertIsNone(runner.affected(paths, self.sources), "Run the full check when a shared input can affect other tests")

    def test_changed_input(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(runner.subprocess, "check_output", return_value="a\nb\n") as diff:
            self.assertEqual(runner.changed_files(), ["a", "b"], "Read each path in the branch diff")
            self.assertIn("origin/main...HEAD", diff.call_args.args[0], "Compare against the merge base")
            diff.side_effect = OSError
            self.assertIsNone(runner.changed_files(), "Treat a failed git command as unknown")
            os.environ["HARNESS_CHANGED_FILES"] = "a b\nc\n"
            self.assertEqual(runner.changed_files(), ["a b", "c"], "Split harness paths on newlines only")
            os.environ["HARNESS_CHANGED_FILES"] = ""
            self.assertFalse(runner.changed_files(), "An explicit empty list must trigger the full check")

    def test_lists_exist_in_discovery(self):
        found, _ = runner.discover()
        known = {name for mod, cls, methods, _ in found for name in [mod, cls] + methods}
        for name in ("drive", "always"):
            entries = (Path(runner.ROOT) / "tests" / (name + ".txt")).read_text().split()
            self.assertFalse(set(entries) - known, "Replace renamed tests in tests/%s.txt" % name)
            selected, count = runner.subset(found, entries)
            self.assertTrue(selected and count, "Restore the required tests in tests/%s.txt" % name)

    def test_quick_list_combines_checks(self):
        for paths, steps in [(["docs/readme.md"], []), (["hooks/example.sh"], ["hooks"]),
                             (["ghost/learn.py", "bin/example"], ["proof", "hooks"])]:
            with self.subTest(paths=paths), tempfile.TemporaryDirectory() as folder, \
                    patch.object(runner, "changed_files", return_value=paths), redirect_stdout(StringIO()) as out:
                target = Path(folder) / "only"
                runner.quick_list(target)
                self.assertCountEqual(out.getvalue().splitlines(), steps, "Match the proof inputs and plugin files to their checks")
                names = set(target.read_text().splitlines())
                for name in ("drive", "always"):
                    fixed = (Path(runner.ROOT) / "tests" / (name + ".txt")).read_text().split()
                    self.assertTrue(set(fixed) <= names, "Include every entry from tests/%s.txt in the quick run" % name)
                if "ghost/learn.py" in paths:
                    self.assertIn("tests.test_note", names, "Include direct imports alongside the fixed methods")

    def test_subset_counts_only_unique_selected_methods(self):
        mod = "tests.test_example"
        cls = mod + ".Case"
        a, b = cls + ".test_a", cls + ".test_b"
        other = "tests.test_other"
        found = [(mod, cls, [a, b], False), (other, other + ".Case", [other + ".Case.test_b"], False)]
        for names, expected in [([a, a], [a]), ([a, mod], [a, b]), ([cls], [a, b])]:
            selected, count = runner.subset(found, names)
            self.assertEqual(count, len(expected), "Count each selected method once even when lists overlap")
            pool, alone = runner.plan(selected, {}, set(), 1, only=True)
            self.assertEqual([name for _, group, _ in pool + alone for name in group], expected,
                             "A method selection must never schedule the entire class")
        for names in ([], [mod, b + "_renamed"]):
            with self.assertRaises(ValueError, msg="Reject empty lists and stale names even inside selected modules"):
                runner.subset(found, names)
