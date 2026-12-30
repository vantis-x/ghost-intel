import unittest
from unittest.mock import MagicMock, patch
from ghost import memory, review

class Backup(unittest.TestCase):
    def test_review(self):
        s = MagicMock(root=None)
        s.path.side_effect = lambda *p: "/".join(p)
        s.read_jsonl.return_value = []
        files = {"review/ash/r1.json.prev": {"project": "Ash+", "run_id": "r1", "steps": []}}
        s.read_json.side_effect = lambda k,d: files.get(k, files.get(k+".prev",d))
        def ls(st,*a):
            p = "/".join(a)+"/"
            return [k[len(p):].split("/")[0] for k in files if k.startswith(p)]
        with patch.object(memory,"_listed",ls), patch("os.path.lexists",files.__contains__), patch("os.replace",lambda a,b: files.update({b:files.pop(a)})), patch("os.rmdir"):
            memory._rekey(s)
        self.assertEqual(review.load_run(s, "r1", "Ash+")["project"], "Ash+", "Discover reviews from their backup alone")