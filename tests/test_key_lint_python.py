"""The lint rule behind the one key maker: a second cleaner or a raw comparison of project names fails scripts/static_check.py."""
from pathlib import Path

from tests.support import HermeticCase, REPO

BAD = {
    "a project cleaner": 'import re\ndef key(project):\n    return re.sub(r"[^a-z0-9_-]", "", project.lower())\n',
    "a build cleaner": 'import re\ndef key(name):\n    return re.sub(r"[^a-z0-9_-]+", "-", str(name or "").lower())[:80]\n',
    "a kept cleaner": 'import re\nCLEAN = re.compile(r"[^A-Za-z0-9]")\n',
    "rows by ==": 'def mine(rows, project):\n    return [r for r in rows if r.get("project") == project]\n',
    "rows by !=": 'def others(rows, project):\n    return [r for r in rows if r["project"] != project]\n',
    "a list of names": 'def new(names, project):\n    return project not in names\n',
    "two records": 'def same(job, args):\n    return job.project == args.project\n',
}
GOOD = {
    "the helper": 'from ghost import memory\ndef mine(rows, project):\n    return [r for r in rows if memory.same_project(r.get("project"), project)]\n',
    "no project given": 'def all_of(rows, project):\n    return rows if project is None else []\n',
    "a fixed word": 'def plain(c):\n    return c.get("project") in (None, "", "(user notes)")\n',
    "a field's name": 'def has(rec, k):\n    return "project" in rec and k == "project"\n',
    "another text": 'import re\ndef topic(t):\n    return re.sub(r"[^a-z_]", "", t.lower())\n',
}
SHELL_BAD = ['safe="${name//[^a-z0-9_-]/}"', "key=$(printf '%s' \"$name\" | tr -dc '[:alnum:]_-')"]
SHELL_GOOD = ["# safe=$(printf '%s' \"$name\" | tr -cd 'a-z0-9_-')", "on=$(printf '%s' \"$v\" | tr -d '[:space:]')",
              "IFS= read -r -d '' key"]


class PythonKeyLint(HermeticCase):
    def flagged(self, files):
        from scripts import static_check
        root = Path(self.tmp, "fixture")
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
        return {f.file for f in static_check.findings(str(root), static_check.LINT) if f.rule == "project-key"}

    def test_a_second_cleaner_or_a_raw_comparison_fails_and_the_one_helper_passes(self):
        files = {"ghost/bad%d.py" % i: code for i, code in enumerate(BAD.values())}
        files.update({"ghost/good%d.py" % i: code for i, code in enumerate(GOOD.values())})
        files.update({"hooks/bad%d.sh" % i: "#!/bin/bash\n%s\n" % line for i, line in enumerate(SHELL_BAD)})
        files.update({"hooks/good%d.sh" % i: "#!/bin/bash\n%s\n" % line for i, line in enumerate(SHELL_GOOD)})
        files["tests/test_x.py"] = BAD["rows by =="]             # a test may compare what it wrote
        got = self.flagged(files)
        want = {f for f in files if "/bad" in f}
        self.assertEqual(got, want, "scripts/static_check.py one_key_maker / shell_keys: missed %s, wrongly caught %s"
                         % (sorted(want - got), sorted(got - want)))

    def test_keys_from_record_fields_are_checked_in_python_hooks_too(self):
        files = {
            "ghost/read.py": 'import re\ndef f(row):\n    return re.sub(r"\\W", "", row.get("project", "").lower())',
            "ghost/tag.py": 'import re\ndef f(r):\n    return "".join(re.findall("[a-z0-9]+", r["build"]))',
            "hooks/start.py": 'def f(a, b):\n    return a.get("project") == b["project"]',
            "hooks/write.py": 'from re import sub\ndef f(r):\n    return sub("[^a-z]+", "-", r.get("build"))',
        }
        self.assertEqual(self.flagged(files), set(files), "Check record fields in both hooks and ghost before a key is made")

    def test_literal_project_names_and_named_regex_inputs_use_the_same_rule(self):
        files = {
            "ghost/mine.py": 'def f(row):\n    return row["project"] == "Maple"',
            "ghost/match.py": 'def f(first_project, second_project):\n    return first_project != second_project',
            "ghost/slug.py": 'import re\ndef f(project_name):\n    return re.sub(pattern=r"\\W+", repl="", string=project_name)',
            "hooks/hook.sh": 'key="${project//[!a-z0-9_-]/}"',
        }
        self.assertEqual(self.flagged(files), set(files), "Use the shared key maker for all project spellings")

    def test_a_local_variable_or_nested_hook_cannot_hide_a_second_key_rule(self):
        files = {
            "ghost/filter.py": 'def f(row):\n    owner = row["project"]\n    return owner == "Maple"',
            "ghost/slug.py": 'import re\ndef f(r):\n    return re.sub(r"\\s+", "", r["project"])',
            "hooks/keys.py": 'import re\nstrip = re.compile(r"\\W+")\ndef key(row):\n    return strip.sub("-", row["build"])',
            "hooks/lib/start.sh": 'if [ "$project" = "$other" ]; then exit 0; fi',
        }
        valid = {"ghost/text.py": 'import re\npattern = r"(^|[^A-Za-z0-9])word"\nwords = re.compile(pattern)'}
        self.assertEqual(self.flagged({**files, **valid}), set(files), "Follow project and build fields back to the shared key helpers")

    def test_the_rule_says_how_to_fix_it(self):
        from scripts import static_check
        fix = static_check.LINT["project-key"]
        for word in ("memory.safe_name", "memory.same_project", "builds.safe", "ghost-page session"):
            self.assertIn(word, fix)

    def test_this_repo_has_one_key_maker(self):
        from scripts import static_check
        found = [f for f in static_check.findings(REPO, {"project-key": ""})]
        self.assertEqual(found, [], "name the file with memory.safe_name and compare with memory.same_project (ghost/memory.py)")
