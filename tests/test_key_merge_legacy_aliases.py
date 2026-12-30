import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Upgrade(unittest.TestCase):
    def test_move(self):
        st = MagicMock(root=None)
        st.path.side_effect = lambda *a: "/".join(a)
        st.read_jsonl.return_value = []
        files = {}
        for i,(key,name,status) in enumerate([("ros","Rosé","seeded"),("rose","Rose\u0301","forgotten")],1):
            files["seeds/"+key+".json"] = dict(project=name,status=status,at=i)
            row = memory.new_line("P1", "Keep the logo." if i==1 else "Use a grid.", "layout", "x", 1)
            files["lean/"+key+".json"] = dict(lines=[row],pick_no=1,next=2)
        st.read_json.side_effect = files.get
        st.write_json.side_effect = files.__setitem__
        def ls(s, *a):
            d = "/".join(a) + "/"
            return sorted({p[len(d):].split("/")[0] for p in files if p.startswith(d)})
        with patch.object(memory, "_listed", ls), patch("os.path.lexists", files.__contains__), patch("os.replace", lambda a,b: files.update({b:files.pop(a)})):
            memory._rekey(st)
        rec = files["seeds/"+memory.safe_name("Rosé")+".json"]
        self.assertEqual((rec["status"],len(memory.lean(st,"Rosé").lines)), ("forgotten",2), "Keep the latest choice and both notes")
