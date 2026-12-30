import unittest
from unittest.mock import MagicMock
from ghost import builds

class Approval(unittest.TestCase):
    def test_separate(self):
        files = {}
        st = MagicMock(root=None)
        st.read_json.side_effect = files.get
        st.write_json.side_effect = files.__setitem__
        st.read_jsonl.return_value = []
        st.path.side_effect = lambda f: "/no-fixture/" + f
        builds.record_check(st, "launch-🟢", dict(project="Pine", action="done", at=1, fork_id="a"), "Pine")
        self.assertFalse(builds.finish(st, "Pine", "launch-🔴", [])["passed"], "Keep build symbols in the key")
