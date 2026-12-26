"""A failure on the last review write must not turn a person's answer into an error."""
import os

from ghost import builds, fork
from tests.support import FailOnceWrite, FakeWindow, ForkBase


class TestSatisfiedForkAppendFailure(ForkBase):
    def test_final_log_failure_preserves_approval_and_avoids_duplicate_records(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        note = 'Approved. Keep this layout.'
        window = FakeWindow({'chosen': None, 'done': True, 'note': note})
        fault = FailOnceWrite(self.state, 'forks.jsonl')
        answer = fork.satisfied('Shop', self.files[0], self.state, 'layout', runner=window)
        self.assertFalse(fault.armed, 'The final review log append must have been attempted')
        self.assertEqual(window.calls, 1)
        self.assertEqual(answer.get('action'), 'done')
        self.assertEqual(answer.get('note'), note)
        self.assertIs(answer.get('saved'), False)
        self.assertTrue(answer.get('trouble') or answer.get('warning') or self.state.notes)
        checks = builds.load(self.state, 'layout')['checks']
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]['check_id'], answer['check_id'])
        records = [r for r in self.state.read_jsonl('record.jsonl') if r.get('pick_id') == answer['check_id']]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['note'], note)
