import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Erasure(unittest.TestCase):
    def test_external_agent_files_survive_state_removal(self):
        doc = (ROOT / 'docs/privacy.md').read_text(encoding='utf-8').lower()
        erase = doc.partition('## erase everything')[2].split('\n## ', 1)[0]
        self.assertNotIn('nothing is stored anywhere else that persists', ' '.join(erase.split()))
        self.assertIn('ghost_state', erase)
        self.assertIn('logs', erase)
        self.assertIn('--state', erase)
        other = doc.partition('other places')[2].split('\n## ', 1)[0]
        self.assertRegex(other + '\n' + erase, r'agent files|agents.{1,3}files|intent blocks|project files|claude\.md|agents\.md|ghost-page install')
        self.assertRegex(erase, r'agent|intent block|other places|outside|separately|backup|\.bak')


if __name__ == '__main__':
    unittest.main()
