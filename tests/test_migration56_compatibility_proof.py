import re
import unittest
from pathlib import Path


class CompatibilityProof(unittest.TestCase):
    def test_every_compatibility_check_has_a_finding_or_explicit_absence(self):
        root = Path(__file__).resolve().parents[1]
        records = []
        for folder in (root, root / 'docs', root / 'proof'):
            for path in folder.iterdir():
                if path.is_symlink() or not path.is_file() or path.name.startswith('.env') or path.suffix.lower() not in {'.md', '.txt', '.json', '.log'}:
                    continue
                text = path.read_text(encoding='utf-8').lower().replace('`', '')
                if 'between_tools' in text or 'budget_tokens' in text:
                    records.extend(re.split(r'\n\s*\n|\n(?=\s*(?:[-*+] |\d+[.)] |\|))', text))
        checks = {
            'between_tools': r'between_tools',
            'budget_tokens': r'budget_tokens',
            'thinking disabled': r'(?:thinking.{0,55}(?:off|disabl|false)|(?:disabl\w*|turn\w* off|no) thinking)',
            'temperature': r'\btemperature\b',
            'top_p': r'\btop_p\b',
            'top_k': r'\btop_k\b',
            'assistant prefill': r'prefill|last assistant|trailing assistant|final assistant',
            'forced tools': r'tool_choice|forc\w* tool',
            'output_format': r'\boutput_format\b',
            'schema keywords': r'schema',
            'editing earlier thinking blocks': r'(?:edit|modif|rewrit|prior|earlier|previous|history).{0,85}thinking|thinking blocks?.{0,85}(?:edit|modif|rewrit|prior|earlier|previous|history)',
            'stop_reason refusal': r'(?=.*stop_reason)(?=.*refusal)'
        }
        outcome = r'none found|[\w./-]+\.(?:py|js|ts|sh|swift|mjs|tsx):\s*[1-9]\d*'
        missing = [name for name, pattern in checks.items() if not any(re.search(pattern, record, re.S) and re.search(outcome, record) for record in records)]
        self.assertEqual(missing, [], 'Missing compatibility findings or file:line evidence for ' + ', '.join(missing))


if __name__ == '__main__':
    unittest.main()
