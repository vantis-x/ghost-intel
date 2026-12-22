import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class WindowCache(unittest.TestCase):
    def test_other_places_mentions_persistent_window_data(self):
        doc = (ROOT / 'docs/privacy.md').read_text(encoding='utf-8')
        other = doc.partition('Other places')[2].split('\n## ', 1)[0].lower()
        self.assertIn('caches/ghost-intel', other)
        self.assertRegex(other, r'queue|last\.json')
        self.assertIn('project', other)


if __name__ == '__main__':
    unittest.main()
