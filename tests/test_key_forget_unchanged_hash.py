import unittest
from unittest.mock import MagicMock, patch
from ghost import memory, seed

class History(unittest.TestCase):
    def test_old_history(self):
        import hashlib
        name = "京都"
        old = "id~" + hashlib.sha256(name.encode()).hexdigest()[:24]
        files = {"sheet.json":{"lines":[],"next":1,"pick_no":0,"ctx":[{"id":"c1","text":"Only here","project":old,"kind":"notes"}]}}
        st = MagicMock(root=None)
        st.read_jsonl.return_value = [{"project": name}]
        st.read_json.side_effect = files.get
        st.write_json.side_effect = files.__setitem__
        with patch.object(memory, "_listed", return_value=[]):
            memory._rekey(st)
        with patch.object(seed, "read_record", return_value={}), patch.object(seed, "records", return_value=[]), patch.object(seed, "write_record"):
            seed.forget(name, st)
        self.assertEqual(len(memory.sheet(st).ctx), 0, "Resolve history tagged by the old filename before forgetting")
