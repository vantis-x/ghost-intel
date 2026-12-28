"""Exercise the failing merged-tree scenario with a slow picker shutdown."""
import unittest
from unittest import mock


class TestSlowPickerRelease(unittest.TestCase):
    def test_next_ask_survives_a_delay_between_release_and_picker_exit(self):
        from tests import test_power_user_bar as bar

        # Removing hold requests shutdown. The inherited descriptor is still
        # locked while the fake picker finishes closing its window.
        delay_close = '''
if [ -e "$GHOST_TEST_DIR/hold" ]; then
    rmdir() {
        sleep 2
        command rmdir "$@"
    }
fi
'''
        case = bar.TestTwentySessions()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(bar, 'FAKE_WINDOW', delay_close + bar.FAKE_WINDOW):
            case.setUp()
        case.env['GHOST_PILL'] = '0'
        case.test_a_killed_ask_with_its_picker_still_open_keeps_the_lock_until_the_picker_closes()
        rows = [r for r in bar.State(case.state_dir).read_jsonl('forks.jsonl') if r.get('event') == 'fork']
        self.assertEqual([(r['project'], r['action']) for r in rows], [('k3', 'asked'), ('k2', 'asked')])
        self.assertTrue(rows[1]['late'])
