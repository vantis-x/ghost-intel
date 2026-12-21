import os
import unittest
from unittest import mock
from tests.support import HermeticCase
from ghost import llm
from ghost.state import State


class BlankOverride(HermeticCase):
    def test_whitespace_custom_command_and_empty_model_keep_large_input_on_the_new_default(self):
        state = State(os.path.join(self.tmp, 'ghost_state'))
        prompt = ('A long line with Unicode π and quoted "text".\n' * 5000) + 'final marker'
        with mock.patch.dict(os.environ, {'GHOST_LLM_CMD': '  \t\n  '}), mock.patch.object(llm, 'call', llm.real_call), mock.patch.object(llm, '_CLEAN', self.tmp), mock.patch.object(llm, 'calls_made', 0), mock.patch.object(llm, '_run', return_value=(0, 'ok', '')) as run:
            self.assertEqual(llm.ask('System', prompt, state, 'learn:large', model=''), 'ok')
            run.assert_called_once()
            cmd, sent, _, _ = run.call_args.args
            self.assertEqual(cmd[0], 'claude')
            self.assertEqual(cmd[cmd.index('--model') + 1], 'claude-sonnet-5-6')
            self.assertEqual(sent, prompt)
            self.assertNotIn(prompt, cmd)


if __name__ == '__main__':
    unittest.main()
