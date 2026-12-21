import re
import unittest
from pathlib import Path


class LiveProof(unittest.TestCase):
    def test_local_proof_records_each_live_shape_or_explains_why_no_call_was_made(self):
        root = Path(__file__).resolve().parents[1]
        reports = []
        for folder in (root, root / 'proof', root / 'docs'):
            for path in folder.iterdir():
                if path.is_symlink() or not path.is_file() or path.name.startswith('.env') or path.suffix.lower() not in {'.md', '.txt', '.json', '.log'}:
                    continue
                text = path.read_text(encoding='utf-8').lower().replace('`', '')
                if 'no live call made' in text or ('stop_reason' in text and re.search(r'5[.-]6', text)):
                    reports.append(text)
        self.assertTrue(reports, 'No local live-call migration evidence found')
        proof = '\n'.join(reports)
        skipped = re.search(r'no live call made([^\n]*(?:\n[^\n]+)?)', proof)
        if skipped:
            reason = skipped[1]
            self.assertRegex(reason, r'(?i)\b(?:no|missing|absent|unavailable|without|cannot|could not|does not|not installed|not configured|not authenticated|not logged in|lacks?)\b', 'Explain the missing local live-call capability')
            self.assertRegex(reason, r'(?i)\b(?:cli|claude|script|route|smoke|setup|credential\w*|auth\w*|login|key|api|command|executable|entrypoint|harness|runner|path|access)\b', 'Name the unavailable dependency or call path')
            return
        reasons = r'\b(?:end_turn|max_tokens|stop_sequence|tool_use|pause_turn|refusal|model_context_window_exceeded)\b'
        for shape, pattern in [('text', r'\b(?:text|plain|non-image)\b'), ('picture', r'\b(?:pictures?|images?|vision|multimodal)\b')]:
            matches = []
            for block in re.split(r'\n\s*\n|\n(?=\s*(?:[-*+] |\|))', proof):
                if re.search(pattern, block) and 'claude-sonnet-5-6' in block and re.search(reasons, block):
                    matches.append(block)
            self.assertTrue(matches, f'Missing returned 5.6 model and stop_reason for the {shape} call')


if __name__ == '__main__':
    unittest.main()
