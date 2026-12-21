import hashlib
import json
import os
import unittest
from pathlib import Path
from unittest import mock
from tests.support import HermeticCase
from ghost import llm
from ghost.state import State


class CustomCommandMigration(HermeticCase):
    def test_custom_command_keeps_its_own_arguments_and_separate_migrated_cache_namespace(self):
        state = State(os.path.join(self.tmp, 'ghost_state'))
        custom = ['local-tool', 'run', 'chosen model']
        with mock.patch.dict(os.environ, {'GHOST_LLM_CMD': 'local-tool run "chosen model"'}), mock.patch.object(llm, 'call', llm.real_call), mock.patch.object(llm, '_CLEAN', self.tmp), mock.patch.object(llm, 'calls_made', 0), mock.patch.object(llm, '_run', return_value=(0, 'custom answer', '')) as run:
            for _ in range(2):
                self.assertEqual(llm.ask('system', 'prompt', state, 'custom'), 'custom answer')
            run.assert_called_once()
            self.assertEqual(run.call_args.args[:2], (custom, 'system\n\nprompt'))
            raw = 'claude-sonnet-5-6\ncustom\nsystem\nprompt\ntext\ncmd:' + json.dumps(custom)
            key = hashlib.sha256(raw.encode()).hexdigest()[:24]
            self.assertEqual([p.name for p in Path(state.cache_dir).glob('*.json')], [key + '.json'])


if __name__ == '__main__':
    unittest.main()
