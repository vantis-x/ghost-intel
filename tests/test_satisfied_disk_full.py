"""A full disk must not make the agent lose a submitted change request."""
import contextlib
import errno
import io
import json
import os
from unittest.mock import patch

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase


class TestSatisfiedDiskFull(ForkBase):
    def test_submitted_review_reaches_agent_when_build_file_creation_fails(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        builds.save(self.state, 'home', {'project': 'Maple', 'build': 'home', 'checks': [], 'rounds': []})
        note = 'Make the heading bigger.'
        window = FakeWindow({'chosen': 0, 'none': False, 'note': note})
        original_open = os.open
        failed = []
        prefix = self.state.path('builds/home.json.')

        def disk_full(path, flags, *args, **kwargs):
            if str(path).startswith(prefix) and flags & os.O_CREAT:
                failed.append(str(path))
                raise OSError(errno.ENOSPC, 'No space left on device')
            return original_open(path, flags, *args, **kwargs)

        output = io.StringIO()
        args = ['satisfied', '--project', 'Maple', '--build', 'home',
                '--current', self.files[0], '--state', self.state.root]
        with patch.object(os, 'open', disk_full), contextlib.redirect_stdout(output):
            status = fork.main(args, runner=window)
        answer = json.loads(output.getvalue())
        self.assertEqual(window.calls, 1)
        self.assertTrue(failed, 'The disk-full fault must occur during the build save')
        self.assertEqual(builds.load(self.state, 'home')['checks'], [])
        self.assertEqual(answer.get('action'), 'refine', answer)
        self.assertEqual(answer.get('note'), note)
        self.assertEqual(answer.get('build'), 'home')
        self.assertTrue(answer.get('check_id'))
        self.assertIs(answer.get('saved'), False)
        self.assertTrue((answer.get('trouble') or answer.get('warning') or '').strip())
        self.assertEqual(status, 0)
