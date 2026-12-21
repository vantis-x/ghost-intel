import os
import unittest
from unittest import mock
from tests.support import HermeticCase
from ghost import llm
from ghost.state import State


class PictureModel(HermeticCase):
    def test_picture_call_uses_sonnet_56_and_retains_read_only_access(self):
        state = State(os.path.join(self.tmp, 'ghost_state'))
        pictures = os.path.join(self.tmp, 'option pictures')
        os.mkdir(pictures)
        with mock.patch.object(llm, 'call', llm.real_call), mock.patch.object(llm, 'calls_made', 0), mock.patch.object(llm, '_run', return_value=(0, '{"a.png":"blue"}', '')) as run:
            reply = llm.ask('Describe the options.', 'Read a.png', state, 'see:fixture', image_dir=pictures)
            self.assertEqual(reply, '{"a.png":"blue"}')
            run.assert_called_once()
            cmd, sent, cwd, _ = run.call_args.args
            self.assertEqual(cmd, ['claude', '-p', '--tools', 'Read', '--allowedTools', 'Read', '--model', 'claude-sonnet-5-6', '--no-session-persistence', '--setting-sources', '', '--strict-mcp-config', '--system-prompt', 'Describe the options.'])
            self.assertEqual((sent, cwd), ('Read a.png', pictures))


if __name__ == '__main__':
    unittest.main()
