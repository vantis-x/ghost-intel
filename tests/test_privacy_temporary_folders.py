import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TemporaryFolders(unittest.TestCase):
    def test_user_commands_list_each_temporary_prefix(self):
        doc = (ROOT / 'docs/privacy.md').read_text(encoding='utf-8')
        other = doc.partition('Other places')[2].split('\n## ', 1)[0]
        prefixes = set()
        for path in (ROOT / 'ghost').glob('*.py'):
            if path.stem in {'proof', 'render'}:
                continue  # The proof runner and unused trait renderer are outside user commands.
            for call in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if not isinstance(call, ast.Call) or getattr(call.func, 'attr', '') not in {'mkdtemp', 'TemporaryDirectory'}:
                    continue
                for kw in call.keywords:
                    if kw.arg == 'prefix' and isinstance(kw.value, ast.Constant):
                        prefixes.add(kw.value.value)
        self.assertTrue(prefixes)
        missing = [p for p in sorted(prefixes) if not re.search(r'(?<![\w.-])' + re.escape(p) + r'(?![\w-])', other)]
        self.assertEqual(missing, [], 'Missing temporary folders in Other places')


if __name__ == '__main__':
    unittest.main()
