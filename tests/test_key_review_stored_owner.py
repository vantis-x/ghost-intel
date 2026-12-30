import unittest
from unittest.mock import MagicMock, patch
from ghost import memory, review

class Review(unittest.TestCase):
    def test_owner(self):
        st = MagicMock(root=None)
        st.path.side_effect = lambda *a: "/".join(a)
        st.read_jsonl.return_value = []
        files = {"review/pine/r1.json":{"project":"Pine+","run_id":"r1","steps":[],"answer":{"answer":"needs_work","notes":["Private"]}}}
        st.read_json.side_effect = files.get
        def ls(s,*a):
            d = "/".join(a)+"/"
            return [f[len(d):].split("/")[0] for f in files if f.startswith(d)]
        def move(a,b):
            for f in list(files):
                if f == a or f.startswith(a+"/"):
                    files[b+f[len(a):]] = files.pop(f)
        with patch.object(memory,"_listed",ls), patch("os.path.lexists",lambda f: f in files or bool(ls(st,f))), patch("os.replace",move):
            memory._rekey(st)
        with self.assertRaises(review.ReviewError, msg="Respect the owner saved on the review"):
            review.load_run(st,"r1","Pine")
