"""The busy-picker test must not take a picker that is slow to start for a person who left."""
import time
import unittest
from pathlib import Path
from unittest import mock

FIX = ("Fix: in tests/test_power_user_bar.py give the short GHOST_AWAY only to the ask that must go away behind the busy picker "
       "(run_bin(..., GHOST_AWAY=\"1\")). Every ask that must be answered, and `waiting --open`, keep setUp's long wait.")


class TestSlowBusyPicker(unittest.TestCase):
    def test_the_reopened_card_and_the_next_ask_are_answered_by_pickers_slow_to_start(self):
        from tests import test_power_user_bar as bar
        from tests.support import patient

        slow_start = 'echo $$ >> "$GHOST_TEST_DIR/slow-starts"\nsleep 2\n'
        case = bar.TestTwentySessions()
        self.addCleanup(case.doCleanups)
        with mock.patch.object(bar, 'FAKE_WINDOW', slow_start + bar.FAKE_WINDOW):
            case.setUp()
        case.env['GHOST_PILL'] = '0'
        state = bar.State(case.state_dir)

        def replay_finished(timeout=60):
            # A card held again was closed unanswered and has no worker left: that outcome is final, so it is not waited out.
            deadline = time.monotonic() + patient(timeout)
            while time.monotonic() < deadline:
                jobs = [state.read_json('later/' + p.name, None) for p in Path(case.state_dir, 'later').glob('*.json')
                        if not p.name.endswith('.result.json')]
                if not jobs:
                    return True
                if any((job or {}).get('held') for job in jobs):
                    return False
                time.sleep(0.05)
            return False

        try:
            with mock.patch.object(case, 'later_done', replay_finished):
                case.test_a_second_ask_behind_a_busy_picker_goes_away_cleanly()
        except AssertionError as e:
            raise self.failureException('%s\n%s' % (e, FIX)) from None
        directory = Path(case.dir)
        self.assertEqual(len((directory / 'slow-starts').read_text().splitlines()), 2, 'a slow picker was opened again. ' + FIX)
        self.assertFalse((directory / 'violations').exists(), 'two pickers were open at once: every ask must wait for the picker lock')
        rows = [r for r in state.read_jsonl('forks.jsonl') if r.get('event') == 'fork']
        self.assertEqual([(r['project'], r['action'], bool(r.get('late'))) for r in rows],
                         [('busy', 'asked', True), ('busy', 'asked', False)], FIX)
        self.assertEqual(bar.fork.waiting_list(state), [], 'a card is still waiting after both pickers answered. ' + FIX)
