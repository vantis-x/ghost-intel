import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Intent(unittest.TestCase):
    def test_alias_rules(self):
        st = MagicMock(root=None)
        st.path.side_effect = lambda f: f
        st.read_jsonl.return_value = [{"project":"Thé"}, {"project":"The\u0301"}]
        files = {"intent/th.json":{"lines":[{"what":"Keep the logo"}]}, "intent/the.json":{"lines":[{"what":"Show the price"}]}}
        st.read_json.side_effect = files.get
        st.write_json.side_effect = files.__setitem__
        def ls(s,d):
            return [f.split("/")[1] for f in files if f.startswith(d+"/")]
        with patch.object(memory,"_listed",ls), patch("os.path.lexists",files.__contains__), patch("os.replace",lambda a,b:files.update({b:files.pop(a)})):
            memory._rekey(st)
        own = files[memory.project_rel(st,"intent","Thé")]
        self.assertEqual(sorted(l["what"] for l in own["lines"]), ["Keep the logo","Show the price"], "Merge intent for aliases of one known owner")