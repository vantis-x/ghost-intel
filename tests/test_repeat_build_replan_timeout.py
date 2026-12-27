"""A second timeout and an updated plan must leave the current card available."""
import os
import unittest

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase, click_at


class RepeatBuildReplanTimeout(ForkBase):
    def test_replanning_an_active_change_keeps_its_timed_out_card(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        project, name = 'Harbor', 'Harbor Friday'
        builds.plan(self.state, project, name)
        fork.satisfied(project, self.files[0], self.state, name,
                       runner=FakeWindow({'done': True}))
        self.assertTrue(builds.finish(self.state, project, name,
                                      self.state.read_jsonl(fork.FORKS))['passed'])

        builds.plan(self.state, project, name, new=False, sections=['header'])
        away = fork.ask(project, 'Which header?', self.files[:2], self.state,
                        build=name, runner=FakeWindow({'timed_out': True}))
        fid = away['later']
        builds.plan(self.state, project, name, new=False, sections=['header', 'footer'])
        self.assertEqual(fork.later_status(self.state, [fid])['waiting'], [fid])

        untouched = FakeWindow({'timed_out': True})
        result = fork.waiting_open(self.state, project=project, runner=untouched)
        self.assertEqual(result, [{'fork_id': fid, 'result': 'held'}],
                         'A second timeout should keep this build’s card waiting.')
        self.assertEqual(untouched.calls, 1)
        status = fork.later_status(self.state, [fid])
        self.assertEqual(status['waiting'], [fid])
        self.assertEqual(status['picks'], [])

        answer = FakeWindow(click_at(0, cards=2))
        self.assertEqual(fork.run_later(self.state, fid, runner=answer), 'picked')
        self.assertEqual(answer.calls, 1)
        self.assertEqual(fork.later_status(self.state, [fid])['picks'][0]['action'], 'asked')
        self.assertEqual(fork.waiting_list(self.state), [])


if __name__ == '__main__':
    unittest.main()
