from pathlib import Path
from tests.support import HermeticCase

BAD = {
    'ghost/word.py': 'import re\ndef key(project):\n    return re.sub(r"\\W+", "-", project)\n',
    'ghost/dot.py': 'import re\ndef key(project):\n    return re.sub(r"[^a-z0-9.]+", "-", project)\n',
    'ghost/lowered.py': 'def same(row, project):\n    return row["project"].lower() == project.lower()\n',
    'ghost/skipped.py': 'def skipped(project, names):\n    return (project or "").lower() in names\n',
}


class LintCommonForms(HermeticCase):
    def test_common_cleaners_and_lowercased_comparisons_fail_the_rule(self):
        from scripts import static_check
        root = Path(self.tmp, 'fixture')
        (root / 'ghost').mkdir(parents=True)
        for rel, text in BAD.items():
            (root / rel).write_text(text)
        got = {f.file for f in static_check.findings(str(root), static_check.LINT) if f.rule == 'project-key'}
        self.assertEqual(sorted(set(BAD) - got), [], 'scripts/static_check.py one_key_maker misses these forms')
