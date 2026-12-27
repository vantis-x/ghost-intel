from unittest.mock import patch

from ghost import builds, cardcheck, fork
from tests.support import FakeWindow, ForkBase, click_at


class TestPendingRoundScope(ForkBase):
    def test_finishing_a_namesake_build_does_not_close_another_projects_pending_round(self):
        build = 'homepage'
        builds.plan(self.state, 'Cedar', build)
        with patch.object(cardcheck, 'check', return_value=None):
            pending = fork.refine('Cedar', self.files[0], self.files[1:3], ['Heading', 'Footer'],
                                  self.state, build, runner=FakeWindow({'away': True}))
        fid = pending['later']
        builds.plan(self.state, 'Maple', build)
        builds.finish(self.state, 'Maple', build, self.state.read_jsonl('forks.jsonl'))
        self.assertEqual(fork.close_build_later(self.state, 'Maple', build), [])
        window = FakeWindow(click_at(0, cards=2))
        self.assertEqual(fork.run_later(self.state, fid, runner=window), 'picked')
        self.assertEqual(window.calls, 1)
        answer, = fork.later_status(self.state, [fid])['picks']
        self.assertEqual(answer['action'], 'asked')
        self.assertFalse(answer.get('after_build'))
        rows = self.state.read_jsonl('forks.jsonl')
        self.assertEqual(builds.finish(self.state, 'Cedar', build, rows)['rounds'], 1)
        self.assertEqual(builds.finish(self.state, 'Maple', build, rows)['rounds'], 0)
