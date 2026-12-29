import unittest
from unittest.mock import MagicMock, patch
from ghost import fork


class TestCopiedCard(unittest.TestCase):
    def test_other_question(self):
        other = dict(fork_id='maple', project='Maple', question='Export Maple list?')
        other['seal'] = fork._seal(other)
        files = {'later/oak.json': other}
        state = MagicMock()
        state.path.side_effect = lambda rel: rel
        state.read_json.side_effect = files.get
        state.write_json.side_effect = files.__setitem__
        with patch.dict('os.environ', {fork.WAKE_SESSION_ENV: 'oak_session'}), \
                patch.object(fork, '_owner', return_value='oak_session'), \
                patch('os.path.lexists', files.__contains__), patch.object(fork, '_drop_later'), \
                patch.object(fork, '_waiting_changed'):
            reply, = fork.take_later(state, ['oak'])
        self.assertEqual(reply['action'], 'unanswered')
        self.assertNotEqual(reply.get('question'), other['question'],
                            'Omit the other project and question when closing a mismatched file.')


if __name__ == '__main__':
    unittest.main()
