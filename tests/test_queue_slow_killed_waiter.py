"""Reproduce the killed-waiter failure on the merged tree with a slow second launch."""
from unittest import mock

from tests import support, test_queue
from ghost import window


class TestSlowKilledWaiter(test_queue.QueueCase):
    def start(self, project, question):
        if len(self.procs) == 1 and self.opened() == 1:
            # The scheduler can leave the second agent waiting to start for longer
            # than the first robot's original 1.2 second answering delay.
            released = self.wait_for(lambda: not window.picker_busy(), timeout=3)
            self.assertFalse(released, 'The first picker closed before the agent to be killed could enqueue')
        return super().start(project, question)

    def test_killed_waiter_still_has_a_real_turn_to_wait_for_after_slow_startup(self):
        self.env['GHOST_PILL'] = '0'
        with mock.patch.object(support, '_SLOW_OVERRIDE', '1'):
            test_queue.TestCleanExits.test_6_a_killed_waiting_agent_leaves_the_queue(self)
        self.assertEqual(self.opened(), 2)
        self.assertEqual(self.queue(), [])
        self.assert_one_at_a_time(self.rows())
