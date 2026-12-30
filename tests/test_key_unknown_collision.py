import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Fallback(unittest.TestCase):
    def test_ambiguous_unknown(self):
        s = MagicMock(root=None)
        s.path.side_effect = lambda f: f
        s.read_jsonl.return_value = [{"project": "Unknown+"}, {"project": "Unknown!"}]
        files = {"lean/unknown.json": {"lines": [], "pick_no": 8, "next": 1}}
        s.read_json.side_effect = files.get
        def ls(st, folder):
            return [f.split("/")[1] for f in files if f.startswith(folder + "/")]
        with patch.object(memory, "_listed", ls), patch("os.path.lexists", files.__contains__), patch("os.replace", lambda a,b: files.update({b: files.pop(a)})):
            memory._rekey(s)
        self.assertEqual(memory.lean(s, "Unknown").pick_no, 0, "Quarantine shared fallback files too")