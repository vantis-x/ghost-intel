import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rows():
    doc = (ROOT / 'docs/privacy.md').read_text(encoding='utf-8')
    section = doc.partition('## What is stored, and where')[2].split('\n## ', 1)[0]
    for line in section.splitlines():
        if line.strip().startswith('|'):
            cells = [s.strip() for s in line.strip().strip('|').split('|')]
            if len(cells) == 3:
                yield cells


class PageCopies(unittest.TestCase):
    def test_saved_html_and_its_index(self):
        code = (ROOT / 'ghost/fork.py').read_text(encoding='utf-8')
        limit = re.search(r'(?m)^PAGE_SHOTS_KEEP\s*=\s*(\d+)', code)[1]
        table = list(rows())
        copies = [r for r in table if re.search(r'page-shots/[^`|\s]+\.html\b', r[0])]
        index = [r for r in table if '`page-shots.json`' in r[0]]
        self.assertTrue(copies, 'Show the saved HTML path in the state table')
        self.assertTrue(index, 'Show the page index in the state table')
        for _, _, writer in copies + index:
            self.assertIn('ghost/fork.py', writer)
        body = copies[0][1].lower()
        self.assertIn('html', body)
        self.assertRegex(body, r'\b(full|complete|entire|whole|all|exact|copy|copies|verbatim|as shown)\b')
        self.assertRegex(body + ' ' + index[0][1], rf'\b{limit}\b')
        metadata = index[0][1].lower()
        self.assertIn('project', metadata)
        self.assertRegex(metadata, r'path|file name|location|address|url|where')


if __name__ == '__main__':
    unittest.main()
