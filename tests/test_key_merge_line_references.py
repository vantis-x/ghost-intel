import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Merge(unittest.TestCase):
    def test_link(self):
        s = MagicMock(root=None)
        s.path.side_effect = lambda f: f
        s.read_jsonl.return_value = [{"project": "Thé"}, {"project": "The\u0301"}]
        files = {"sheet.json":{"candidates":[{"lean":"lean/the.json:P1"}]}}
        for key,text in [("th", "First"), ("the", "Second")]:
            row = memory.new_line("P1", text, "layout", "grid", 1)
            files["lean/"+key+".json"] = dict(lines=[row], pick_no=1, next=2)
        s.read_json.side_effect = files.get
        s.write_json.side_effect = files.__setitem__
        def ls(st, folder):
            return [f.split("/")[1] for f in files if f.startswith(folder+"/")]
        with patch.object(memory, "_listed", ls), patch("os.path.lexists",files.__contains__), patch("os.replace",lambda a,b: files.update({b:files.pop(a)})), patch("os.remove",lambda k: files.pop(k,None)):
            memory._rekey(s)
        path, lid = files["sheet.json"]["candidates"][0]["lean"].split(":")
        self.assertEqual(next(l["text"] for l in files[path]["lines"] if l["id"] == lid), "Second", "Remap line ids when merging histories")