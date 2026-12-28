"""The killed-parent regression must actually kill a live ask with its picker open."""
import signal
import subprocess
import unittest
from pathlib import Path
from unittest import mock


class TestDelayedParentKill(unittest.TestCase):
    def test_parent_survives_a_pause_after_the_picker_reports_ready(self):
        from tests import test_power_user_bar as bar

        case = bar.TestTwentySessions()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.env['GHOST_PILL'] = '0'
        original = subprocess.Popen.send_signal
        killed = []

        def delayed_signal(process, sig):
            if sig == signal.SIGKILL and not killed and (Path(case.dir) / 'hold').exists():
                self.assertTrue((Path(case.dir) / 'shown').exists())
                # A descheduled test driver may take longer than one second
                # to send SIGKILL after observing the ready signal.
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
                else:
                    self.fail('The first ask timed itself out before the test could kill it')
                self.assertTrue((Path(case.dir) / 'occupied').is_dir())
                killed.append(process.pid)
            return original(process, sig)

        with mock.patch.object(subprocess.Popen, 'send_signal', delayed_signal):
            case.test_a_killed_ask_with_its_picker_still_open_keeps_the_lock_until_the_picker_closes()
        self.assertEqual(len(killed), 1)
        self.assertFalse((Path(case.dir) / 'violations').exists())
