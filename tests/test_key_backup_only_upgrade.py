import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Backup(unittest.TestCase):
    def test_recovery(self):
        st = MagicMock(root=None)
        st.path.side_effect = lambda f: f
        st.read_jsonl.return_value = [{"project":"Rosé"}]
        files = {"lean/ros.json.prev":{"lines":[],"pick_no":3,"next":2}}
        st.read_json.side_effect = lambda f,d: files.get(f, files.get(f+".prev", d))
        def ls(s,d):
            return [f.split("/")[1] for f in files if f.startswith(d+"/")]
        with patch.object(memory,"_listed",ls), patch("os.path.lexists",files.__contains__), patch("os.replace",lambda a,b:files.update({b:files.pop(a)})):
            memory._rekey(st)
        self.assertEqual(memory.lean(st,"Rosé").pick_no, 3, "Move the last good copy even without its primary")
