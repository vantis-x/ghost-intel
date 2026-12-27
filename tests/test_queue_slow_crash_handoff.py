"""Exercise the adjacent clean-exit scenario under the nightly scheduling delay."""
from unittest import mock

from tests import support, test_queue
from ghost import window


class TestSlowCrashHandoff(test_queue.QueueCase):
    def start(self, project, question):
        if len(self.procs) == 1 and self.opened() == 1:
            released = self.wait_for(lambda: not window.picker_busy(), timeout=3)
            self.assertFalse(released, 'The robot crashed before a waiting agent could be established')
        return super().start(project, question)

    def test_crash_releases_a_genuinely_waiting_agent_even_after_slow_startup(self):
        self.env['GHOST_PILL'] = '0'
        with mock.patch.object(support, '_SLOW_OVERRIDE', '1'):
            test_queue.TestCleanExits.test_6_a_crashed_picker_frees_the_next_one(self)
        self.assertEqual(self.opened(), 2)
        self.assertEqual([row['question'] for row in self.rows()], ['blog 1'])
        self.assertEqual(self.queue(), [])
