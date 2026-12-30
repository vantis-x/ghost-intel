import unittest
from unittest.mock import MagicMock, patch
from ghost import memory

class Retry(unittest.TestCase):
    def test_failed_scan(self):
        s = MagicMock(root="fixture", _rekeyed=False)
        s.read_jsonl.return_value = [{"project":"Elm+"}]
        s.path.side_effect = lambda *p: "/".join(p)
        s.read_json.side_effect = {"lean/elm.json":{"lines":[],"pick_no":7,"next":1}}.get
        with patch("os.path.exists", side_effect=lambda p: not p.endswith("keys.json")), patch.object(memory,"_listed",side_effect=PermissionError("cannot list seeds")):
            try:
                count = memory.lean(s, "Elm").pick_no
            except OSError:
                return
        self.assertEqual(count, 0, "Do not serve a legacy path until ownership is resolved")