import unittest
from unittest.mock import MagicMock
from ghost import builds

class Release(unittest.TestCase):
    def test_version(self):
        s = MagicMock(root=None)
        files = {}
        s.path.side_effect = lambda f: "/fixture/" + f
        s.read_json.side_effect = files.get
        s.write_json.side_effect = files.__setitem__
        s.read_jsonl.return_value = []
        passed = []
        for first, second in [("release-2.1","release-2-1"), ("pad-#️⃣","pad-*️⃣")]:
            builds.record_check(s, first, dict(project="Ash", action="done", at=1, fork_id=first), "Ash")
            passed.append(builds.finish(s, "Ash", second, [])["passed"])
        self.assertEqual(passed, [False, False], "Keep distinguishing punctuation and emoji in build keys")