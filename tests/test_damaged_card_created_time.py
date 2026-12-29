import unittest
from unittest.mock import MagicMock, patch
from ghost import cards, fork


class TestDamagedDate(unittest.TestCase):
    def test_waiting_list(self):
        state = MagicMock()
        files = {}
        state.path.side_effect = lambda rel: rel
        state.write_json.side_effect = files.__setitem__
        state.read_json.side_effect = files.get
        card = cards.build('approve', 'Export?', 'Oak', what='Export list')
        with patch.object(fork, '_later_ids', return_value=['a', 'b']), \
                patch.object(fork, '_asking_session', return_value=None), \
                patch('os.path.lexists', files.__contains__), patch.object(fork, '_drop_later'), \
                patch.object(fork, '_waiting_changed'):
            for fid in ('a', 'b'):
                fork._go_away({'later': True}, {'card': cards.window_card(card, [0, 1])},
                              [0, 1], lambda: None, {'question': 'Export?'}, {}, {},
                              card['choices'], 2, 'Oak', fid, state, {'card': card}, None)
            files['later/a.json']['created'] = 'invalid'
            rows = fork.waiting_list(state)
        self.assertEqual([r['fork_id'] for r in rows], ['b'],
                         'Validate the saved time before computing the age of a waiting card.')


if __name__ == '__main__':
    unittest.main()
