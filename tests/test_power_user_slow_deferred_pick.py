"""A busy full-suite run must still collect the deferred click exactly once."""
import json
import shlex
import unittest
from pathlib import Path
from unittest import mock


class TestSlowDeferredPick(unittest.TestCase):
    def test_reopening_the_waiting_card_allows_a_slow_picker_to_finish(self):
        from tests import test_power_user_bar as bar

        case = bar.TestTwentySessions()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.env['GHOST_PILL'] = '0'
        run_bin = case.run_bin
        deferred = []
        original_window = shlex.split(case.env['GHOST_SHOW_CMD'])

        def run_with_slow_replay(name, args, *pos, **kwargs):
            if args[:2] == ['waiting', '--open']:
                case.env['GHOST_SHOW_CMD'] = shlex.join(['sh', '-c', 'sleep 2; exec "$@"', 'slow-replay'] + original_window)
            result = run_bin(name, args, *pos, **kwargs)
            if args[:1] == ['ask'] and result.returncode == 0:
                answer = json.loads(result.stdout)
                if answer.get('action') == 'away':
                    deferred.append(answer['fork_id'])
            return result

        def replay_finished(timeout=60):
            # A held job has already timed out and has no worker left.
            # Detect that terminal outcome without waiting a full minute.
            import time
            from tests.support import patient
            state = bar.State(case.state_dir)
            deadline = time.monotonic() + patient(timeout)
            while time.monotonic() < deadline:
                job = state.read_json('later/%s.json' % deferred[0], None)
                if job is None:
                    return True
                if job.get('held'):
                    return False
                time.sleep(0.05)
            return False

        with mock.patch.object(case, 'run_bin', run_with_slow_replay), mock.patch.object(case, 'later_done', replay_finished):
            case.test_a_killed_ask_with_its_picker_still_open_keeps_the_lock_until_the_picker_closes()
        self.assertEqual(len(deferred), 1)
        state = bar.State(case.state_dir)
        result = state.read_json('later/%s.result.json' % deferred[0], None)
        self.assertIsNotNone(result)
        self.assertEqual((result['project'], result['action']), ('k2', 'asked'))
        rows = [r for r in state.read_jsonl('forks.jsonl') if r.get('event') == 'fork' and r.get('fork_id') == deferred[0]]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]['late'])
        self.assertFalse((Path(case.dir) / 'violations').exists())
