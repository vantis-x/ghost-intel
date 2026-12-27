from unittest.mock import patch

from ghost import cards, fork, predict
from tests.support import FakeWindow, ForkBase


class TestDeferredApproval(ForkBase):
    def test_decide_later_never_returns_the_predicted_approval(self):
        question = 'Approve the copy change?'
        card = cards.build('approve', question, 'Maple', old='Sign up', new='Get started')
        prediction = {'pick': 1, 'second': 0, 'sure': 35, 'line': 'none',
                      'reason': 'The new copy is clearer.', 'evidence': 0, 'used': 'guess'}
        window = FakeWindow({'chosen': None, 'later': True})
        with patch.object(predict, 'predict', return_value=prediction):
            out = fork.ask('Maple', question, [], self.state, runner=window, card=card)
        self.assertEqual(window.calls, 1)
        self.assertEqual(out['action'], 'away')
        self.assertEqual(out['later'], out['fork_id'])
        self.assertIsNone(out.get('pick'), out)
        self.assertIsNone(out.get('chosen'), out)
        self.assertIsNone(out.get('chosen_path'), out)
        self.assertFalse(out.get('guess_from'), out)
        self.assertNotIn('go on with option', out['why'].lower())
        self.assertEqual(self.state.read_jsonl('forks.jsonl'), [])
        waiting, = fork.waiting_list(self.state, 'Maple')
        self.assertEqual(waiting['fork_id'], out['fork_id'])
        self.assertIsNone(waiting.get('guess'))
        self.assertIsNone(waiting.get('guess_used'))
