"""The short timeout for a stuck picker must not discard the next live pick."""
import unittest
from unittest import mock
from pathlib import Path


class TestSlowLivePick(unittest.TestCase):
    def test_first_free_picker_can_answer_after_a_scheduling_pause(self):
        from tests import test_power_user_bar as bar

        # Delay only the first picker launched after hold is removed. The
        # original fake window still supplies the click and checks overlap.
        pause = '''
if [ ! -e "$GHOST_TEST_DIR/hold" ] && mkdir "$GHOST_TEST_DIR/delayed-live" 2>/dev/null; then
    sleep 2
fi
'''
        case = bar.TestTwentySessions()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(bar, 'FAKE_WINDOW', pause + bar.FAKE_WINDOW):
            case.setUp()
        case.env['GHOST_PILL'] = '0'
        case.test_a_killed_ask_with_its_picker_still_open_keeps_the_lock_until_the_picker_closes()
        self.assertTrue((Path(case.dir) / 'delayed-live').is_dir())
        rows = [r for r in bar.State(case.state_dir).read_jsonl('forks.jsonl') if r.get('event') == 'fork' and r.get('project') == 'k3']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['action'], 'asked')
        self.assertFalse(rows[0].get('late', False))
        self.assertEqual(rows[0]['ms_to_pick'], 400)
