"""A slow agent launch must not consume the away scenario's overlap window."""
from unittest import mock

from tests import support, test_queue
from ghost import window


class TestSlowAwayWaiter(test_queue.QueueCase):
    def start(self, project, question):
        if len(self.procs) == 1 and self.opened() == 1:
            # Reproduce a scheduling pause longer than the original away limit.
            released = self.wait_for(lambda: not window.picker_busy(), timeout=3)
            self.assertFalse(released, 'The first picker timed out before the second ask could join it')
        return super().start(project, question)

    def test_both_away_answers_and_late_picks_survive_a_slow_second_launch(self):
        self.env['GHOST_PILL'] = '0'
        with mock.patch.object(support, '_SLOW_OVERRIDE', '1'):
            test_queue.TestAway.test_3_away_answers_at_once_with_an_unsure_guess_and_the_later_pick_comes_back_as_a_change(self)
        self.assertEqual(self.opened(), 4)
        self.assertEqual(self.queue(), [])
        self.assertFalse(self._later_jobs())
