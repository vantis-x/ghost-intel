"""A ticket filename can appear before its owner has finished writing the record."""
import fcntl
import json
import os
from pathlib import Path
from unittest import mock

from ghost import window
from tests import test_queue


class TestIncompleteArrival(test_queue.QueueCase):
    def test_arrival_waits_through_empty_and_partial_ticket_contents(self):
        directory = Path(window.queue_dir())
        directory.mkdir(parents=True, exist_ok=True)
        child = mock.Mock(pid=os.getpid())
        child.poll.return_value = None
        observed = []

        def advance(condition, timeout=30):
            with (directory / '000000000007.json').open('w', encoding='utf-8') as stream:
                fcntl.flock(stream, fcntl.LOCK_EX)
                observed.append(condition())
                record = json.dumps({'seq': 7, 'pid': child.pid, 'project': 'archive',
                                     'fork_id': 'seven', 'kind': 'live'})
                stream.write(record[:-1])
                stream.flush()
                observed.append(condition())
                stream.write(record[-1])
                stream.flush()
                observed.append(condition())
                return observed[-1]

        with mock.patch.object(self, 'start', return_value=child), mock.patch.object(self, 'wait_for', side_effect=advance):
            self.assertIs(self.arrive('archive', 'Which layout?', 1), child)
        self.assertEqual(observed, [False, False, True], 'Arrival requires a complete ticket belonging to the new process')
