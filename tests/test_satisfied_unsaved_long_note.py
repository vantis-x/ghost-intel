"""Unsaved feedback follows the same note length and whitespace rules as saved feedback."""
import errno
import os
from unittest.mock import patch

from ghost import builds, fork, learn
from tests.support import FakeWindow, ForkBase


class TestUnsavedLongNote(ForkBase):
    def test_keep_refining_preserves_cleaned_unicode_note_up_to_limit(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        expected = '大' * (learn.NOTE_MAX - 1) + 'é'
        note = '  \n' + expected + 'x' * 100000
        window = FakeWindow({'chosen': None, 'none': True, 'note': note})
        with patch.object(builds, 'record_check', side_effect=OSError(errno.ENOSPC, 'No space left on device')):
            answer = fork.satisfied('Shop', self.files[0], self.state, 'catalog', runner=window)
        self.assertEqual(window.calls, 1)
        self.assertEqual(answer.get('action'), 'refine')
        self.assertEqual(answer.get('note'), expected)
        self.assertNotIn('section', answer)
        self.assertIs(answer.get('saved'), False)
        self.assertTrue(answer.get('trouble') or answer.get('warning') or self.state.notes)
