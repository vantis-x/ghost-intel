import unittest
from unittest.mock import MagicMock, patch
from ghost import fork


class TestPartialCard(unittest.TestCase):
    def test_partial(self):
        state = MagicMock()
        files = {'later/a.json': {'order': [0, 1]}}
        state.path.side_effect = lambda rel: rel
        state.read_json.side_effect = files.get
        state.write_json.side_effect = files.__setitem__
        with patch.dict('os.environ', {}, clear=True), patch('os.path.lexists', files.__contains__), \
                patch.object(fork, '_drop_later'), patch.object(fork, '_waiting_changed'):
            result = fork.later_status(state, ['a'])
        self.assertEqual([p['action'] for p in result['picks']], ['unanswered'],
                         'Reject a partial object before looking up saved clicks.')


if __name__ == '__main__':
    unittest.main()
