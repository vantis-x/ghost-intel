import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Merge(unittest.TestCase):
    def test_backup_alias(self):
        s = MagicMock(root=None)
        s.path.side_effect = lambda f: f
        s.read_jsonl.return_value = [{"project": "Thé"}, {"project": "The\u0301"}]
        files = {}
        for key,text in [("th.json", "First"), ("the.json.prev", "Second")]:
            row = memory.new_line("P1", text, "layout", "grid", 1)
            files["lean/"+key] = dict(lines=[row], pick_no=1, next=2)
        s.read_json.side_effect = lambda k,d: files.get(k, files.get(k+".prev",d))
        s.write_json.side_effect = files.__setitem__
        def ls(st, folder):
            return [f.split("/")[1] for f in files if f.startswith(folder+"/")]
        with patch.object(memory, "_listed", ls), patch("os.path.lexists",files.__contains__), patch("os.replace",lambda a,b: files.update({b:files.pop(a)})), patch("os.remove",files.pop):
            memory._rekey(s)
        self.assertEqual(sorted(l["text"] for l in memory.lean(s, "Thé").lines), ["First","Second"], "Merge both recoverable histories before moving their copies")