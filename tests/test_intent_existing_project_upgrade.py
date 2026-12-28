import os
import unittest
from unittest.mock import Mock, patch
from ghost import intent


class ExistingProjects(unittest.TestCase):
    def test_first_pick_after_upgrading(self):
        home, other = os.path.abspath("tests"), os.path.abspath("ghost")
        records = {"intent/cedar.json": {"folder": home},
                   "intent/pine.json": {"folder": other}}
        state = Mock()
        state.path.return_value = os.getcwd()
        state.read_json.side_effect = records.get
        with patch.object(os, "listdir", return_value=["cedar.json", "pine.json"]):
            claims = intent._claims(state)
        target = intent._place(intent.here(other), "cedar", claims)
        self.assertNotEqual(target, intent.here(other),
                            "Treat a pre-upgrade record for a different project as a reason to skip this destination.")


if __name__ == "__main__":
    unittest.main()