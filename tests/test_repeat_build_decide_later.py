"""Finishing the old build closes its cards without closing the next build's cards."""
import os
import unittest

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase, click_at


class RepeatBuildDecideLater(ForkBase):
    def test_old_unanswered_card_and_new_decide_later_card_stay_separate(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        project, name = 'Orchard', 'orchard-2026-12-26'
        builds.plan(self.state, project, name)
        old = fork.ask(project, 'Which opening?', self.files[:2], self.state,
                       build=name, runner=FakeWindow({'away': True}))['later']
        fork.satisfied(project, self.files[0], self.state, name,
                       runner=FakeWindow({'done': True}))
        finished = builds.finish(self.state, project, name, self.state.read_jsonl(fork.FORKS))
        self.assertTrue(finished['passed'])
        closed = fork.close_build_later(self.state, project, name)
        self.assertEqual([row['fork_id'] for row in closed], [old])
        self.assertEqual(fork.waiting_list(self.state), [])

        builds.plan(self.state, project, name)
        new = fork.ask(project, 'Which opening?', self.files[:2], self.state,
                       build=name, runner=FakeWindow({'later': True}))['later']
        self.assertNotEqual(old, new)
        self.assertEqual([r['fork_id'] for r in fork.waiting_list(self.state)], [new])
        window = FakeWindow(click_at(0, cards=2))
        self.assertEqual(fork.run_later(self.state, new, runner=window), 'picked',
                         'Decide later on the second build inherited the first build’s finish.')
        self.assertEqual(window.calls, 1)
        results = fork.later_status(self.state, [old, new])
        self.assertEqual(results['waiting'], [])
        by_id = {row['fork_id']: row for row in results['picks']}
        self.assertEqual(by_id[old]['action'], 'unanswered')
        self.assertIsNone(by_id[old]['chosen'])
        self.assertEqual(by_id[new]['action'], 'asked')
        self.assertIsNotNone(by_id[new]['chosen'])
        self.assertFalse(by_id[new].get('after_build'))
        self.assertEqual(fork.waiting_list(self.state), [])


if __name__ == '__main__':
    unittest.main()
