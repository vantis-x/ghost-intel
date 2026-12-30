import unittest
from unittest.mock import MagicMock, patch
from ghost import learn, memory

class Recovery(unittest.TestCase):
    def test_interrupted_upgrade(self):
        s = MagicMock(root="fixture", _rekeyed=False)
        s.path.side_effect = lambda f: f
        s.read_jsonl.return_value = [{"project": "Thé"}, {"project": "The\u0301"}]
        def snapshot(text):
            return dict(lines=[memory.new_line("P1", text, "layout", "grid", 1)], pick_no=1, next=2)
        files = {"lean/th.json":snapshot("First")}
        s.read_json.side_effect = files.get
        s.write_json.side_effect = files.__setitem__
        journal = dict(jid="j", archive=[], record=[dict(project="The\u0301", pick_id="j")], files=[["lean/the.json",snapshot("Second")]])
        def ls(st, folder):
            return [f.split("/")[1] for f in files if f.startswith(folder+"/")]
        with patch.object(memory, "_listed", ls), patch("os.path.exists",return_value=False), patch("os.path.lexists",files.__contains__), patch("os.replace",lambda a,b: files.update({b:files.pop(a)})), patch("os.remove",lambda k:files.pop(k,None)):
            learn._commit(s, journal)
        rows = files["lean/"+memory.safe_name("Thé")+".json"]["lines"]
        self.assertEqual(sorted(r["text"] for r in rows), ["First","Second"], "Recover pending snapshots before joining project histories")