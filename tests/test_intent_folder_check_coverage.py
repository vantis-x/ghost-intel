import unittest
from unittest.mock import patch
from ghost import fork, intent
from tests import test_intent_move_during_save as move
from tests import test_intent_saved_path_only as retry


class FolderChecks(unittest.TestCase):
    def test_save_starts_with_an_open_directory(self):
        held = []
        real = intent._hold

        def hold(where):
            fd = real(where)
            held.append(fd is not None)
            return fd

        with patch.object(intent, "_hold", hold):
            move.Writer("test_move_after_validation").debug()
        self.assertIn(True, held, "Use a valid directory descriptor before simulating the move.")

    def test_retry_detects_accepting_a_bare_path(self):
        with patch.object(fork, "_saved_folder", side_effect=lambda value: value):
            result = retry.SavedFolder("test_pending_pick_with_only_a_path").run()
        self.assertTrue(result.failures, "Allow directory opens so accepting a bare path fails the retry test.")


if __name__ == "__main__":
    unittest.main()