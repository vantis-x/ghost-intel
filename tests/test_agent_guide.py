from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class AgentGuide(unittest.TestCase):
    def test_short_root_guide_explains_the_product_map_and_real_commands(self):
        guide = ROOT / 'CLAUDE.md'
        self.assertTrue(guide.is_file(), 'Add CLAUDE.md at the repository root')
        text = guide.read_text(encoding='utf-8')
        self.assertTrue(text.strip(), 'An empty guide cannot orient an agent')
        self.assertLess(len(text.splitlines()), 60, 'The entire guide, including headings, fences and blank lines, must fit in 59 lines')
        visible = re.sub(r'<!--.*?-->', '', text, flags=re.S)
        self.assertRegex(visible, r'(?i)ghost[ -]intel')
        self.assertRegex(visible, r'(?i)\b(?:intent|preferences?|choices?|picks?|options?|decisions?)\b', 'Explain the choice the product helps the user make')
        self.assertRegex(visible, r'(?i)\b(?:learn\w*|remember\w*|memor(?:y|ies)|predict\w*|recall\w*)\b', 'Explain how a choice affects later work')
        for directory in ('ghost', 'window', 'bin'):
            self.assertRegex(visible, rf'(?<![\w-]){directory}/', f'Point agents to the real {directory}/ directory')
        self.assertRegex(visible, r'(?i)\b(?:ghost-(?:fork|page|sleep|score|refs)\b(?:\s+[\w-]+)?|python3?\s+-m\s+ghost\.\w+|(?:bash\s+)?scripts/setup\.sh\b)', 'Give a real way to start or run the product')
        self.assertIn('scripts/check.sh', visible, 'Name the full check')
        self.assertIn('scripts/check-quick.sh', visible, 'Name the quick development check')
        for command in re.findall(r'(?<![\w.-])(?:bin/)?(ghost-(?:fork|page|sleep|score|refs))\b', visible):
            self.assertTrue((ROOT / 'bin' / command).is_file(), f'The guide mentions a missing command: {command}')
