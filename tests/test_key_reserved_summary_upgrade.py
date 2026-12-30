import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class General(unittest.TestCase):
    def test_reserved(self):
        st = MagicMock()
        st.read_jsonl.return_value = [{"project":"General"}]
        st.read_json.side_effect = {"intent/general.json":{"lines":[],"not_general":[],"how":"Shared"}}.get
        with patch.object(memory,"_listed",side_effect=lambda s,d: ["general.json"] if d=="intent" else []), patch.object(memory,"_move") as move:
            memory._rekey(st)
        self.assertFalse(any(c.args[1]=="intent/general.json" for c in move.call_args_list), "Leave the summary at its reserved path")
