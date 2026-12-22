import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleaseNote(unittest.TestCase):
    def test_privacy_inventory_is_a_changelog_bullet(self):
        log = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        bullets = re.findall(r'(?m)^- .+(?:\n[ \t]+[^\n]+)*', log)
        found = [b for b in bullets if re.search(r'privacy', b, re.I)
                 and re.search(r'page|html|state|stor|sav|kept|files|folder|disk|retain', b, re.I)]
        self.assertTrue(found, 'Add a changelog bullet about the privacy documentation for saved data')
        self.assertNotRegex(found[0], r'[\u2013\u2014]|\s-\s')


if __name__ == '__main__':
    unittest.main()
