"""Repeated use of a normalized build name must preserve every new waiting card."""
import os
import unittest

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase, click_at


class RepeatBuildMultipleCards(ForkBase):
    def test_third_run_opens_each_new_card_once_across_build_name_spellings(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        project = 'Studio'
        for name in ('Studio Build #1', 'studio-build-1'):
            builds.plan(self.state, project, name)
            fork.satisfied(project, self.files[0], self.state, name,
                           runner=FakeWindow({'done': True}))
            finished = builds.finish(self.state, project, name, self.state.read_jsonl(fork.FORKS))
            self.assertTrue(finished['passed'])
            self.assertEqual(fork.close_build_later(self.state, project, name), [])

        builds.plan(self.state, project, 'STUDIO BUILD 1')
        questions = ['Which heading?', 'Which navigation?', 'Which footer?']
        ids = []
        for question in questions:
            out = fork.ask(project, question, self.files[:2], self.state,
                           build='studio-build-1', runner=FakeWindow({'away': True}))
            ids.append(out['later'])
        self.assertEqual(len(set(ids)), len(questions))
        self.assertCountEqual([r['fork_id'] for r in fork.waiting_list(self.state, project)], ids)

        window = FakeWindow(click_at(0, cards=2))
        opened = fork.waiting_open(self.state, project=project, runner=window)
        self.assertCountEqual(opened, [{'fork_id': fid, 'result': 'picked'} for fid in ids],
                              'An earlier finish must not discard the third build’s waiting cards.')
        self.assertEqual(window.calls, len(ids))
        status = fork.later_status(self.state, ids)
        self.assertEqual(status['waiting'], [])
        self.assertEqual(len(status['picks']), len(ids))
        self.assertEqual({p['fork_id']: p['question'] for p in status['picks']}, dict(zip(ids, questions)))
        for pick in status['picks']:
            self.assertEqual(pick['action'], 'asked')
            self.assertFalse(pick.get('after_build'))
        self.assertEqual(fork.waiting_open(self.state, project=project, runner=window), [])
        self.assertEqual(window.calls, len(ids))


if __name__ == '__main__':
    unittest.main()
