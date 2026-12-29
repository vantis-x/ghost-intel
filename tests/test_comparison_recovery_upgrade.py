import unittest
from unittest.mock import MagicMock, patch
from ghost import cards, fork


class TestComparisonRecovery(unittest.TestCase):
    def test_recover_saved_click_across_update(self):
        for old in (False, True):
            with self.subTest(before_update=old):
                files = {}
                state = MagicMock()
                state.path.side_effect = lambda rel: rel
                state.read_json.side_effect = files.get
                state.write_json.side_effect = files.__setitem__
                card = cards.build('compare', 'Keep edit?', 'Oak', what='Title')
                row = dict(event='fork', fork_id='a', card='compare', project='Oak')
                with patch.dict('os.environ', {}, clear=True), patch('os.path.lexists', files.__contains__), \
                        patch('os.remove', lambda key: files.pop(key, None)), patch.object(fork, '_waiting_changed'):
                    fork._go_away({'later': True}, {'card': cards.window_card(card, [0, 1])},
                                  [0, 1], lambda: None, {'question': 'Keep edit?'}, row, {},
                                  card['choices'], 2, 'Oak', 'a', state, {'card': card}, None)
                    if old:
                        files['later/a.json'].pop('seal', None)
                    state.read_jsonl.return_value = [dict(row, action='asked', late=True, chosen=1,
                                                          guessed=0, shown_order=[0, 1])]
                    answer, = fork.take_later(state, ['a'])
                    self.assertEqual(answer.get('pick'), 'Looks good',
                                     'Recover the recorded comparison choice across an update.')


if __name__ == '__main__':
    unittest.main()
