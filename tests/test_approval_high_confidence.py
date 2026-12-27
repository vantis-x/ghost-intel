from unittest.mock import patch

from ghost import cards, fork, predict
from tests.support import FakeWindow, ForkBase, click_at


class TestApprovalAlwaysAsks(ForkBase):
    def test_strong_prediction_cannot_bypass_an_explicit_refusal(self):
        question = 'Approve this migration?'
        card = cards.build('approve', question, 'Cedar', what='Move the saved settings')
        prediction = {'pick': 1, 'second': 0, 'sure': 99, 'line': 'none',
                      'reason': 'Previous approvals', 'used': 'dial', 'evidence': 100,
                      'live_evidence': 100, 'picks': 100, 'probs': [0.01, 0.99]}
        window = FakeWindow(click_at(0, cards=2))
        with patch.object(predict, 'predict', return_value=prediction):
            out = fork.ask('Cedar', question, [], self.state, runner=window, card=card)
        self.assertEqual(window.calls, 1, out)
        self.assertEqual(out['action'], 'asked')
        self.assertEqual(out['chosen'], 0)
        self.assertEqual(out['pick'], 'Hold off')
        row, = self.state.read_jsonl('forks.jsonl')
        self.assertEqual((row['action'], row['chosen']), ('asked', 0))
