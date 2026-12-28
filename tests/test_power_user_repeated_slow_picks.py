"""Repeated scheduling delays must not turn real answers into extra deferred jobs."""
import unittest
from pathlib import Path
from unittest import mock


class TestRepeatedSlowPicks(unittest.TestCase):
    def test_live_and_deferred_pickers_can_both_start_slowly_without_duplicate_answers(self):
        from tests import support, test_power_user_bar as bar

        delayed = '''
if [ ! -e "$GHOST_TEST_DIR/hold" ]; then
    echo $$ >> "$GHOST_TEST_DIR/slow-starts"
    sleep 2
fi
'''
        case = bar.TestTwentySessions()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(bar, 'FAKE_WINDOW', delayed + bar.FAKE_WINDOW):
            case.setUp()
        case.env['GHOST_PILL'] = '0'
        # A transient scheduling stall can happen even when load averages
        # have not yet risen enough to stretch the ordinary test deadlines.
        with mock.patch.object(support, '_SLOW_OVERRIDE', '1'):
            case.test_a_killed_ask_with_its_picker_still_open_keeps_the_lock_until_the_picker_closes()
        directory = Path(case.dir)
        self.assertEqual(len((directory / 'slow-starts').read_text().splitlines()), 2)
        self.assertEqual(len((directory / 'shown').read_text().splitlines()), 3)
        self.assertFalse((directory / 'violations').exists())
        state = bar.State(case.state_dir)
        rows = [r for r in state.read_jsonl('forks.jsonl') if r.get('event') == 'fork']
        self.assertEqual([(r['project'], r['action'], bool(r.get('late'))) for r in rows], [('k3', 'asked', False), ('k2', 'asked', True)])
        self.assertEqual(len({r['fork_id'] for r in rows}), 2)
        self.assertEqual(bar.fork.waiting_list(state), [])
