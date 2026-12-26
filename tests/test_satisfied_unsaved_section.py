"""A failed review save must preserve which part of the page needs work."""
import contextlib
import errno
import io
import json
import os
from pathlib import Path
from unittest.mock import patch

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase


class TestUnsavedSection(ForkBase):
    def test_read_only_storage_preserves_section_selector_and_note(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        Path(self.files[0]).write_text('<html><body><header>Shop</header><section id="prices">Prices</section></body></html>', encoding='utf-8')
        window = FakeWindow({'chosen': 2, 'none': False, 'note': '  Show the monthly price first.  '})
        args = ['satisfied', '--project', 'Shop', '--build', 'pricing',
                '--state', self.state.root, '--current', self.files[0],
                '--section', 'Header=header', '--section', 'Prices=#prices']
        output = io.StringIO()
        with patch.object(builds, 'record_check', side_effect=OSError(errno.EROFS, 'Read-only file system')) as save, contextlib.redirect_stdout(output):
            status = fork.main(args, runner=window)
        answer = json.loads(output.getvalue())
        self.assertTrue(save.called)
        self.assertEqual(window.calls, 1)
        self.assertEqual(answer.get('action'), 'refine', answer)
        self.assertEqual(answer.get('section'), 'Prices')
        self.assertEqual(answer.get('section_selector'), '#prices')
        self.assertEqual(answer.get('note'), 'Show the monthly price first.')
        self.assertEqual(answer.get('check_id'), save.call_args.args[2]['check_id'])
        self.assertEqual(answer.get('build'), 'pricing')
        self.assertIs(answer.get('saved'), False)
        self.assertTrue((answer.get('trouble') or answer.get('warning') or '').strip())
        self.assertEqual(status, 0)
