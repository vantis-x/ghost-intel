import os
import unittest
from pathlib import Path
from unittest import mock
from tests.support import HermeticCase
from ghost import llm
from ghost.state import State


class MissingCLI(HermeticCase):
    def test_missing_claude_fails_once_without_falling_back_to_an_older_model_or_caching(self):
        state = State(os.path.join(self.tmp, 'ghost_state'))
        with mock.patch.object(llm, 'call', llm.real_call), mock.patch.object(llm, '_CLEAN', self.tmp), mock.patch.object(llm, 'calls_made', 0), mock.patch.object(llm, '_run', side_effect=FileNotFoundError('claude')) as run:
            with self.assertRaises(FileNotFoundError):
                llm.ask('System', 'Prompt', state, 'learn:offline')
            run.assert_called_once()
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[cmd.index('--model') + 1], 'claude-sonnet-5-6')
            self.assertEqual(llm.calls_made, 1)
            self.assertEqual(list(Path(state.cache_dir).glob('*.json')), [])


if __name__ == '__main__':
    unittest.main()
