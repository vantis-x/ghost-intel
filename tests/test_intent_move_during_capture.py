import os
import unittest
from unittest.mock import patch
from ghost import intent


class CaptureFolder(unittest.TestCase):
    def test_move_while_capturing_the_pick(self):
        here = os.stat(".")
        old = os.path.abspath("tests")
        self.assertFalse(os.path.samestat(here, os.stat(old)))
        # getcwd returned the old path just before a rename. The process still stands in the original directory.
        with patch.object(os, "getcwd", return_value=old):
            saved = intent.here()
        self.assertTrue(saved is None or (saved["dev"], saved["ino"]) == (here.st_dev, here.st_ino),
                        "Capture the identity from '.' and reject a path that no longer refers to it.")


if __name__ == "__main__":
    unittest.main()
