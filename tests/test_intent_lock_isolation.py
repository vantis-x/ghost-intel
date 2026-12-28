import fcntl
import os
import unittest
from unittest.mock import patch

from ghost import intent


class WriterLockIsolation(unittest.TestCase):
    def test_only_the_locks_are_simulated(self):
        checks = unittest.TestLoader().loadTestsFromNames([
            "tests.test_intent_move_during_save.Writer.test_move_after_validation",
            "tests.test_intent_saved_path_only.SavedFolder.test_pending_pick_with_only_a_path",
        ])
        hold, verified = intent._hold, []

        def observe(where):
            fd = hold(where)
            if fd is not None:
                verified.append(os.path.samestat(os.fstat(fd), os.stat(where["dir"])))
            return fd

        with patch.object(intent, "_hold", observe), patch.object(fcntl, "flock", wraps=fcntl.flock) as locks:
            checks.debug()
        self.assertFalse(locks.called, "Keep the lock mock in both checks so neither needs a real file lock.")
        self.assertEqual(verified, [True], "Open the real project directory for the save and reject the path-only retry.")
