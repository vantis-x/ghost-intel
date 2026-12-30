import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Migration(unittest.TestCase):
    def test_retry(self):
        st = MagicMock(root="fixture", _rekeyed=False)
        st.path.side_effect = lambda f: "fixture/" + f
        st.read_jsonl.return_value = []
        st.read_json.return_value = None
        with patch("os.path.exists",return_value=False), patch("os.path.isdir", return_value=True), patch("os.path.islink",return_value=False), patch("os.listdir",side_effect=OSError("unreadable")):
            memory.rekey_once(st)
        self.assertFalse(any(c.args[0] == "keys.json" for c in st.write_json.call_args_list), "Retry an unreadable seeds folder before marking migration complete")
