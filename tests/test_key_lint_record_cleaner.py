import ast, unittest
from unittest.mock import MagicMock, patch
from scripts import static_check as sc

class Check(unittest.TestCase):
    def test_record_cleaner(self):
        m = MagicMock(path="ghost/more.py")
        m.at.return_value.name = "key"
        code = r're.sub(r"[^a-z0-9]+", "", row["project"])'
        m.nodes = {ast.Call: [ast.parse(code).body[0].value], ast.Compare: []}
        with patch.object(sc,"dotted",return_value="re.sub"):
            sc.one_key_maker(m)
        self.assertTrue(m.report.called, "Recognize project fields in cleaners as well as comparisons")