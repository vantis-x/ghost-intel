import unittest
from unittest.mock import patch, mock_open
from scripts import static_check as sc

class Guard(unittest.TestCase):
    def test_hook(self):
        with patch("os.path.isdir", return_value=True), patch("os.listdir", return_value=["x.sh"]), patch("builtins.open", mock_open(read_data='[ "$project" = "$other_project" ] && exit 0')):
            self.assertTrue(sc.shell_keys("fixture"), "Check raw project comparisons in hooks")
