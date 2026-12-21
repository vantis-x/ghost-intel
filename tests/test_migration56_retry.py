import os
import unittest
from unittest import mock
from tests.support import HermeticCase
from ghost import llm
from ghost.state import State


class RetryMigration(HermeticCase):
    def test_empty_and_wrong_shaped_replies_retry_on_56_and_only_valid_reply_is_cached(self):
        state = State(os.path.join(self.tmp, 'ghost_state'))
        attempts = [(0, '', ''), (0, '[1, 2]', ''), (0, '{"pick":"A"}', '')]
        def validate(text):
            value = llm.parse_json(text)
            if not isinstance(value, dict) or 'pick' not in value:
                raise ValueError('expected an object with pick')
        with mock.patch.object(llm, 'call', llm.real_call), mock.patch.object(llm, '_CLEAN', self.tmp), mock.patch.object(llm, 'calls_made', 0), mock.patch.object(llm, '_run', side_effect=attempts) as run, mock.patch.object(llm, '_sleep'):
            for _ in range(2):
                self.assertEqual(llm.ask('Choose', 'A or B?', state, 'predict:test', validate=validate), '{"pick":"A"}')
            self.assertEqual((run.call_count, llm.calls_made), (3, 3))
            models = [c.args[0][c.args[0].index('--model') + 1] for c in run.call_args_list]
            self.assertEqual(models, ['claude-sonnet-5-6'] * 3)


if __name__ == '__main__':
    unittest.main()
