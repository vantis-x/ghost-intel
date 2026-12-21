import hashlib
import json
import os
import unittest
from pathlib import Path
from unittest import mock
from tests.support import HermeticCase
from ghost import llm
from ghost.state import State


class OldCache(HermeticCase):
    def test_prior_model_cache_is_preserved_but_cannot_answer_a_new_default_call(self):
        state = State(os.path.join(self.tmp, 'ghost_state'))
        cache = Path(state.cache_dir)
        cache.mkdir(parents=True, exist_ok=True)
        old_model = '-'.join(('claude', 'sonnet', '5', '5'))
        old_key = hashlib.sha256((old_model + '\nlearn:one\nsystem\nprompt\ntext').encode()).hexdigest()[:24]
        old_file = cache / (old_key + '.json')
        old_file.write_text(json.dumps({'tag': 'learn:one', 'out': 'old answer'}), encoding='utf-8')
        original = old_file.read_bytes()
        with mock.patch.object(llm, 'call', llm.real_call), mock.patch.object(llm, '_CLEAN', self.tmp), mock.patch.object(llm, 'calls_made', 0), mock.patch.object(llm, '_run', return_value=(0, 'fresh answer', '')) as run:
            replies = [llm.ask('system', 'prompt', state, 'learn:one') for _ in range(3)]
            self.assertEqual(replies, ['fresh answer'] * 3, 'A cached older model reply must not satisfy the migrated request')
            run.assert_called_once()
            self.assertEqual(llm.calls_made, 1)
            self.assertEqual(old_file.read_bytes(), original)
            self.assertEqual(len(list(cache.glob('*.json'))), 2)


if __name__ == '__main__':
    unittest.main()
