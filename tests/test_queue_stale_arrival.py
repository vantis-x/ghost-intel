"""An abandoned ticket cannot stand in for the replacement agent's arrival."""
import fcntl
import json
import os
from pathlib import Path
from unittest import mock

from ghost import window
from tests import test_queue


class TestStaleArrival(test_queue.QueueCase):
    def test_replacement_waits_for_its_own_ticket_after_a_killed_agent(self):
        directory = Path(window.queue_dir())
        directory.mkdir(parents=True, exist_ok=True)
        abandoned = directory / '000000000001.json'
        abandoned.write_text(json.dumps({'seq': 1, 'pid': os.getppid(), 'project': 'blog',
                                          'fork_id': 'abandoned', 'kind': 'live'}), encoding='utf-8')
        # The killed process no longer owns a lock, but its file is still visible.
        child = mock.Mock(pid=os.getpid())
        child.poll.return_value = None
        observed = []

        def advance(condition, timeout=30):
            observed.append(condition())
            self.assertFalse(observed[-1], 'An abandoned ticket was counted as the new arrival')
            fresh = directory / '000000000002.json'
            with fresh.open('w', encoding='utf-8') as ticket:
                fcntl.flock(ticket, fcntl.LOCK_EX)
                json.dump({'seq': 2, 'pid': child.pid, 'project': 'docs', 'fork_id': 'replacement',
                           'kind': 'live'}, ticket)
                ticket.flush()
                observed.append(condition())
                return observed[-1]

        with mock.patch.object(self, 'start', return_value=child), mock.patch.object(self, 'wait_for', side_effect=advance):
            self.assertIs(self.arrive('docs', 'replacement question', 1), child)
        self.assertEqual(observed, [False, True])
