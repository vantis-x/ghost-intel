"""An update must not lose a look choice the person already answered: the click is in the log, only its publish step was stopped."""
import json
from pathlib import Path
from unittest.mock import patch

from ghost import cardcheck, fork
from ghost.state import State
from tests.support import FakeWindow, ForkBase, click_at

FIX = ("In fork._matches_recorded_choice, also accept a page card (a look choice): corroborate the older waiting file against the "
       "saved fork row (project, question, paths, shown_order, guessed) the way a word card is, so fork._answered publishes the "
       "recorded pick instead of fork._close_damaged telling the agent nothing was picked.")


class WorkerStopped(BaseException):
    pass


class TestLookChoiceRecoveryUpgrade(ForkBase):
    def test_a_recorded_look_choice_reaches_the_agent_across_an_update(self):
        with patch.object(cardcheck, 'check', return_value=None):
            away = fork.ask('Oak', 'Which heading?', self.files[:2], self.state, runner=FakeWindow({'away': True}))
        fid = away['later']
        # the person picks the page the agent did not guess; the worker is stopped after the click is saved, before it is published
        screen = json.loads(Path(self.state.path('later', fid + '.json')).read_bytes())['order'].index(1 - away['chosen'])
        with patch.object(fork, '_publish_late', side_effect=WorkerStopped()), self.assertRaises(WorkerStopped):
            fork.run_later(State(self.state.root), fid, runner=FakeWindow(click_at(screen, cards=2)))
        row, = [r for r in self.state.read_jsonl(fork.FORKS) if r.get('fork_id') == fid]
        self.assertEqual(row['chosen'], 1 - away['chosen'])
        # the update: a card saved by the version before has no fingerprint; nothing else in its file differs
        path = Path(self.state.path('later', fid + '.json'))
        job = json.loads(path.read_bytes())
        job.pop('seal', None)
        path.write_bytes(json.dumps(job, indent=1).encode())

        picks = fork.later_status(State(self.state.root), [fid])['picks']
        self.assertEqual([(p['action'], p['chosen'], p['chosen_path']) for p in picks],
                         [('asked', row['chosen'], self.files[row['chosen']])],
                         'The person picked a look and the agent was told nothing was picked. ' + FIX)


if __name__ == '__main__':
    import unittest
    unittest.main()
