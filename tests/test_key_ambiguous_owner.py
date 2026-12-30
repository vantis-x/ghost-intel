import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Upgrade(unittest.TestCase):
    def move(self, files, names):
        st = MagicMock(root=None)
        st.read_jsonl.return_value = [{"project": n} for n in names]
        st.read_json.side_effect = files.get
        st.write_json.side_effect = files.__setitem__
        st.path.side_effect = lambda f: f
        def listed(state, folder):
            return [f.split("/")[1] for f in files if f.startswith(folder + "/")]
        with patch.object(memory, "_listed", listed), patch("os.path.lexists", files.__contains__), patch("os.replace", lambda a,b: files.update({b:files.pop(a)})):
            memory._rekey(st)
        return st

    def test_shared(self):
        row = memory.new_line("P1", "Private for Pine+", "layout", "column", 1)
        row["general"] = False
        st = self.move({"lean/pine.json":{"lines":[row],"next":2,"pick_no":1}}, ["Pine+", "Pine!"])
        self.assertEqual(len(memory.lean(st, "Pine").lines), 0, "Isolate ambiguous history from a third project")
