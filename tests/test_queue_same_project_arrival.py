"""Overlapping identical asks must be distinguished by their actual owners."""
import fcntl
import json
import os
from pathlib import Path
from unittest import mock

from ghost import window
from tests import test_queue


class TestSameProjectArrival(test_queue.QueueCase):
    def test_another_live_agent_with_the_same_question_cannot_satisfy_arrive(self):
        directory = Path(window.queue_dir())
        directory.mkdir(parents=True, exist_ok=True)
        child = mock.Mock(pid=os.getpid())
        child.poll.return_value = None
        observed = []

        def publish(stream, seq, pid):
            fcntl.flock(stream, fcntl.LOCK_EX)
            json.dump({'seq': seq, 'pid': pid, 'project': 'catalog', 'fork_id': 'fork-%d' % seq,
                       'kind': 'live', 'about': {'title': 'Choose the layout'}}, stream)
            stream.flush()

        def advance(condition, timeout=30):
            # Another agent reaches the same project first, after start returned.
            with (directory / '000000000041.json').open('w', encoding='utf-8') as other:
                publish(other, 41, os.getppid())
                observed.append(condition())
                self.assertFalse(observed[-1], 'A different agent satisfied the arrival check')
                with (directory / '000000000042.json').open('w', encoding='utf-8') as mine:
                    publish(mine, 42, child.pid)
                    observed.append(condition())
                    return observed[-1]

        with mock.patch.object(self, 'start', return_value=child), mock.patch.object(self, 'wait_for', side_effect=advance):
            self.assertIs(self.arrive('catalog', 'Choose the layout', 1), child)
        self.assertEqual(observed, [False, True])
