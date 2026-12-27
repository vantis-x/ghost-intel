from unittest.mock import patch

from ghost import builds, cardcheck, fork
from ghost.state import State
from tests.support import FakeWindow, ForkBase, click_at


class WorkerStopped(BaseException):
    pass


class TestInterruptedPublish(ForkBase):
    def test_finish_preserves_a_changed_pick_published_immediately_before_worker_exit(self):
        builds.plan(self.state, 'Maple', 'home')
        with patch.object(cardcheck, 'check', return_value=None):
            out = fork.ask('Maple', 'Which heading?', self.files[:2], self.state,
                           runner=FakeWindow({'away': True}), build='home')
        fid = out['later']
        job = self.state.read_json('later/' + fid + '.json', None)
        chosen = 1 - out['chosen']
        click = click_at(job['order'].index(chosen), cards=2, note='Use the other heading.')
        result_path = 'later/' + fid + '.result.json'
        write = self.state.write_json

        def publish_then_stop(rel, value):
            write(rel, value)
            if rel == result_path:
                raise WorkerStopped()

        with patch.object(self.state, 'write_json', side_effect=publish_then_stop):
            with self.assertRaises(WorkerStopped):
                fork.run_later(self.state, fid, runner=FakeWindow(click))
        reopened = State(self.state.root)
        before = reopened.read_json(result_path, None)
        self.assertEqual(before['chosen'], chosen)
        self.assertTrue(before['change'])
        self.assertEqual(before['note'], 'Use the other heading.')
        rows = reopened.read_jsonl('forks.jsonl')
        self.assertEqual(rows[-1]['chosen'], chosen)
        builds.finish(reopened, 'Maple', 'home', rows)
        closed = fork.close_build_later(reopened, 'Maple', 'home')
        after, = fork.later_status(reopened, [fid])['picks']
        self.assertEqual(after['action'], before['action'])
        self.assertEqual(after['chosen'], chosen)
        self.assertEqual(after['chosen_path'], self.files[chosen])
        self.assertEqual(after['note'], before['note'])
        self.assertTrue(after['change'])
        self.assertFalse(any(row['fork_id'] == fid for row in closed))
        self.assertFalse(any(row['fork_id'] == fid for row in fork.waiting_list(reopened)))
