"""A waiting card must still open when a finished build name is used again."""
import contextlib
import io
import json
import os
import unittest

from ghost import fork
from tests.support import FakeWindow, ForkBase, click_at


class RepeatBuildWaiting(ForkBase):
    def command(self, *args, runner=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main([*args, '--state', self.state.root], runner=runner)
        self.assertEqual(code, 0, buf.getvalue())
        return json.loads(buf.getvalue())

    def test_second_build_opens_and_delivers_its_waiting_card(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        build = ['--project', 'Maple', '--build', 'Maple-Friday']
        self.assertEqual(self.command('plan', *build)['action'], 'plan')
        review = self.command('satisfied', *build, '--current', self.files[0],
                              runner=FakeWindow({'done': True}))
        self.assertEqual(review['action'], 'done')
        self.assertTrue(self.command('finish', *build)['passed'])

        self.assertEqual(self.command('plan', *build)['action'], 'plan')
        away = self.command('ask', *build, '--question', 'Which heading?',
                            '--options', *self.files[:2], runner=FakeWindow({'away': True}))
        self.assertEqual(away['action'], 'away')
        fid = away['later']
        waiting = self.command('waiting')['waiting']
        self.assertEqual([row['fork_id'] for row in waiting], [fid])

        window = FakeWindow(click_at(1, cards=2, note='Keep this heading.'))
        opened = self.command('waiting', '--open', runner=window)
        status = self.command('later', '--fork-id', fid)
        self.assertEqual(window.calls, 1,
                         'Opening the new card discarded it without showing the question: %r' % status)
        self.assertEqual(window.question, 'Which heading?')
        self.assertEqual(opened['opened'], [{'fork_id': fid, 'result': 'picked'}])
        self.assertEqual(len(status['picks']), 1)
        pick = status['picks'][0]
        self.assertEqual(pick['fork_id'], fid)
        self.assertEqual(pick['action'], 'asked')
        self.assertIn(pick['chosen'], (0, 1))
        self.assertEqual(pick['chosen_path'], self.files[pick['chosen']])
        self.assertEqual(pick['note'], 'Keep this heading.')
        self.assertFalse(pick.get('after_build'))
        self.assertEqual(self.command('waiting')['waiting'], [])


if __name__ == '__main__':
    unittest.main()
