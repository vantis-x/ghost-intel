"""A saved click must still accept its reason after the model recovers."""
import contextlib
import io
import json
from unittest import mock

from ghost import decisions, fork, llm, see
from tests.support import FakeWindow, ForkBase, PROJECT, click_at, memory_sheet_learned


class DecidedAfterRecovery(ForkBase):
    def test_recovered_pick_accepts_the_decision_and_reason(self):
        with mock.patch.object(see, 'headless_shell', return_value=None):
            with mock.patch.object(llm, 'call', side_effect=RuntimeError('model unavailable')):
                answer = fork.ask(PROJECT, 'How should recent orders appear?', self.files,
                                  self.state, runner=FakeWindow(click_at(1)), build='orders')
            fid = answer['fork_id']
            self.assertEqual(answer['action'], 'asked')
            row, = self.state.read_jsonl('forks.jsonl')
            self.assertEqual(row['fork_id'], fid)
            self.assertEqual(row['chosen'], answer['chosen'])
            self.assertEqual(answer['chosen_path'], self.files[row['chosen']])
            self.assertIsNone(row['prediction'])
            self.assertNotIn(fid, memory_sheet_learned(self.state))
            self.assertEqual(fork.run_pending(self.state, fid), 'learned')
            self.assertIn(fid, memory_sheet_learned(self.state))

        what = 'Show recent orders in a single column'
        why = 'Customers can find previous orders faster'
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = fork.main(['decided', '--card', fid, '--what', what,
                              '--why', why, '--state', self.state.root])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0, result)
        self.assertEqual((result['action'], result['id'], result['project']),
                         ('decided', fid, PROJECT))
        saved, = self.state.read_jsonl('decided.jsonl')
        self.assertEqual((saved['card'], saved['chosen'], saved['what'], saved['why']),
                         (fid, answer['chosen'], what, why))
        listed, total = decisions.listing(self.state, PROJECT, build='returns')
        self.assertEqual(total, 1)
        self.assertEqual((listed[0]['id'], listed[0]['decided'], listed[0]['why']),
                         (fid, what, why))
        self.assertNotIn('picture', listed[0])
