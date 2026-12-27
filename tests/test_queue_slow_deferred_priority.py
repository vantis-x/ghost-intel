"""The deferred-card priority check must survive a delayed live arrival."""
from unittest import mock

from tests import support, test_queue
from ghost import window


class TestSlowDeferredPriority(test_queue.QueueCase):
    def start(self, project, question):
        if len(self.procs) == 1 and self.opened() == 1:
            progressed = self.wait_for(lambda: self.opened() > 1 or not window.picker_busy(), timeout=3)
            self.assertFalse(progressed, 'Decide later ran before the live waiter could join the queue')
        return super().start(project, question)

    def test_later_cannot_overtake_a_live_waiter_after_slow_startup(self):
        self.env['GHOST_PILL'] = '0'
        with mock.patch.object(support, '_SLOW_OVERRIDE', '1'):
            test_queue.TestAway.test_a_later_ask_never_jumps_an_agent_that_is_waiting(self)
        self.assertEqual(self.opened(), 3)
        self.assert_one_at_a_time(self.rows())
        self.assertEqual(self.queue(), [])
        self.assertFalse(self._later_jobs())
