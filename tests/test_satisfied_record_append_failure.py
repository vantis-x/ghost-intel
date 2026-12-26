"""The agent still needs the review if the disk fills after the build check was written."""
import os

from ghost import builds, fork
from tests.support import FailOnceWrite, FakeWindow, ForkBase


class TestSatisfiedRecordAppendFailure(ForkBase):
    def test_record_log_failure_returns_the_answer_without_repeating_the_check(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        note = 'Keep the filters visible while scrolling.'
        window = FakeWindow({'chosen': 0, 'none': False, 'note': note})
        fault = FailOnceWrite(self.state, 'record.jsonl')
        answer = fork.satisfied('Shop', self.files[0], self.state, 'filters', runner=window)
        self.assertFalse(fault.armed, 'The review record append must have been attempted')
        self.assertEqual(window.calls, 1)
        self.assertEqual(answer.get('action'), 'refine')
        self.assertEqual(answer.get('note'), note)
        self.assertIs(answer.get('saved'), False)
        self.assertTrue(answer.get('trouble') or answer.get('warning') or self.state.notes)
        checks = builds.load(self.state, 'filters')['checks']
        self.assertEqual(len(checks), 1)
        self.assertEqual(answer.get('check_id'), checks[0]['check_id'])
        self.assertEqual(checks[0]['note'], note)
