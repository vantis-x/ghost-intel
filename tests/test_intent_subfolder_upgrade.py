import os
import unittest
from unittest.mock import Mock, patch
from ghost import intent


class RootSelection(unittest.TestCase):
    def test_first_subfolder_pick_after_upgrading(self):
        root = os.getcwd()
        state = Mock()
        state.path.return_value = root
        state.read_json.return_value = {"folder": root}
        with patch.object(os, "listdir", return_value=["cedar.json"]):
            claims = intent._claims(state)
        target = intent._place(intent.here("tests"), "cedar", claims)
        self.assertIn(target and target["dir"], (None, root),
                      "Skip the write until the existing root is verified instead of claiming a subfolder.")


if __name__ == "__main__":
    unittest.main()