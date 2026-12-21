import re
import unittest
from pathlib import Path


class ReplacementProof(unittest.TestCase):
    def test_proof_accounts_for_all_replaced_source_and_test_locations(self):
        root = Path(__file__).resolve().parents[1]
        reports = []
        for folder in (root, root / 'proof', root / 'docs'):
            for path in folder.iterdir():
                if path.is_symlink() or not path.is_file() or path.name.startswith('.env') or path.suffix.lower() not in {'.md', '.txt', '.json', '.log'}:
                    continue
                text = path.read_text(encoding='utf-8')
                if re.search(r'5[.-]6', text) and 'ghost/llm.py' in text:
                    reports.append(text)
        self.assertTrue(reports, 'Missing local 5.6 migration proof with file and line references')
        proof = '\n'.join(reports).replace('`', '')
        original = {'ghost/llm.py': [31], 'docs/privacy.md': [13], 'tests/test_llm.py': [64, 70, 213], 'tests/test_lane_21d.py': [263, 265]}
        missing = []
        for name, old_lines in original.items():
            current = [n for n, line in enumerate((root / name).read_text(encoding='utf-8').splitlines(), 1) if re.search(r'claude-(?:opus|sonnet)-5-6\b', line)]
            cited = set()
            for match in re.finditer(re.escape(name) + r'\s*[:#]\s*L?(\d+(?:\s*[,\-–]\s*L?\d+)*)', proof):
                spec = match[1].replace('L', '')
                for part in spec.split(','):
                    bounds = [int(x) for x in re.split(r'[-–]', part)]
                    cited.update(n for n in old_lines + current if bounds[0] <= n <= bounds[-1])
            for i, old in enumerate(old_lines):
                if old not in cited and (i >= len(current) or current[i] not in cited):
                    missing.append(f'{name}:{old}')
        self.assertEqual(missing, [], 'Replacement proof omits these original or corresponding migrated locations')


if __name__ == '__main__':
    unittest.main()
