"""An approval without a note is still an answer when storage fails."""
import contextlib
import errno
import io
import json
import os
from unittest.mock import patch

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase


class TestUnsavedApproval(ForkBase):
    def test_approval_survives_disk_full_without_inventing_a_note(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        window = FakeWindow({'chosen': None, 'done': True})
        args = ['satisfied', '--project', 'Shop', '--build', 'checkout',
                '--state', self.state.root, '--current', self.files[0]]
        output = io.StringIO()
        with patch.object(builds, 'record_check', side_effect=OSError(errno.ENOSPC, 'No space left on device')) as save, contextlib.redirect_stdout(output):
            status = fork.main(args, runner=window)
        answer = json.loads(output.getvalue())
        self.assertTrue(save.called)
        self.assertEqual(window.calls, 1)
        self.assertEqual(answer.get('action'), 'done', answer)
        self.assertNotIn('note', answer)
        self.assertNotIn('section', answer)
        self.assertEqual(answer.get('build'), 'checkout')
        self.assertTrue(answer.get('check_id'))
        self.assertIs(answer.get('saved'), False)
        self.assertTrue((answer.get('trouble') or answer.get('warning') or '').strip())
        self.assertEqual(status, 0)
