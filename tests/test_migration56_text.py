import os
import unittest
from unittest import mock
from tests.support import HermeticCase
from ghost import llm
from ghost.state import State


class TextModel(HermeticCase):
    def test_text_uses_sonnet_56_without_changing_the_prompt_or_cli_isolation(self):
        state = State(os.path.join(self.tmp, 'ghost_state'))
        system = 'Preserve the exact words.\nUse JSON.'
        prompt = 'A choice with café, $HOME and "quotes".\nSecond line.'
        with mock.patch.object(llm, 'call', llm.real_call), mock.patch.object(llm, '_CLEAN', self.tmp), mock.patch.object(llm, 'calls_made', 0), mock.patch.object(llm, '_run', return_value=(0, 'answer', '')) as run, mock.patch.dict(os.environ, {'CLAUDECODE': '1'}):
            self.assertEqual(llm.ask(system, prompt, state, 'predict:fixture'), 'answer')
            run.assert_called_once()
            cmd, sent, cwd, env = run.call_args.args
            self.assertEqual(cmd, ['claude', '-p', '--tools', '', '--model', 'claude-sonnet-5-6', '--no-session-persistence', '--setting-sources', '', '--strict-mcp-config', '--system-prompt', system])
            self.assertEqual(sent, prompt)
            self.assertEqual(cwd, self.tmp)
            self.assertNotIn('CLAUDECODE', env)
            self.assertEqual(llm.calls_made, 1)


if __name__ == '__main__':
    unittest.main()
