"""Repeated save failures must not recycle an earlier review or its note."""
import errno
import os
from unittest.mock import patch

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase


class TestRepeatedUnsavedReview(ForkBase):
    def test_each_answer_is_distinct_and_invalid_notes_are_omitted(self):
        os.environ['GHOST_CARD_CHECK'] = '0'
        previous = {'action': 'refine', 'check_id': 'previous', 'project': 'Shop', 'note': 'Earlier feedback'}
        builds.save(self.state, 'home', {'build': 'home', 'project': 'Shop', 'checks': [previous], 'rounds': []})
        replies = [
            {'chosen': 0, 'note': 'Move the search box.'},
            {'chosen': None, 'none': True, 'note': '  \n\t '},
            {'chosen': 0, 'note': {'text': 'Invalid note type'}},
        ]
        answers = []
        with patch.object(builds, 'record_check', side_effect=OSError(errno.ENOSPC, 'No space left on device')):
            for reply in replies:
                window = FakeWindow(reply)
                answer = fork.satisfied('Shop', self.files[0], self.state, 'home', runner=window)
                self.assertEqual(window.calls, 1)
                self.assertEqual(answer.get('action'), 'refine')
                self.assertIs(answer.get('saved'), False)
                self.assertTrue(answer.get('check_id'))
                answers.append(answer)
        self.assertEqual(answers[0].get('note'), 'Move the search box.')
        self.assertNotIn('note', answers[1])
        self.assertNotIn('note', answers[2])
        self.assertEqual(len({a['check_id'] for a in answers}), 3)
        self.assertEqual(builds.load(self.state, 'home')['checks'], [previous])
