import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PrivateWork(unittest.TestCase):
    def test_warning_after_table_covers_actual_pages_and_options(self):
        doc = (ROOT / 'docs/privacy.md').read_text(encoding='utf-8')
        section = doc.partition('## What is stored, and where')[2].split('\n## ', 1)[0]
        prose = section.rpartition('\n|')[2].partition('\n')[2].split('Other places')[0]
        warnings = [' '.join(p.lower().split()) for p in re.split(r'\n\s*\n', prose)
                    if 'forks.jsonl' in p and 'page-shots/' in p]
        self.assertTrue(warnings, 'Warn about both stores together after the table')
        self.assertRegex(warnings[0], r'private|sensitive|confidential')
        self.assertRegex(warnings[0], r'\b(real|actual|own|live|original|working|your own|your project)\b.{0,50}\b(pages?|site|website|html|source)\b')


if __name__ == '__main__':
    unittest.main()
