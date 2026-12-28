import errno
import os
import unittest
from unittest.mock import patch
from ghost import gate
from ghost.state import State
from tests.test_damaged_record_asks import SURE


class TestRecordLookup(unittest.TestCase):
    def test_record_lookup_io_error_requires_click(self):
        with patch("os.makedirs"), patch("os.chmod"):
            state = State("/tmp/ghost-practice-lookup")
        record = state.path("record.jsonl")
        real = os.lstat
        failed = []

        def lookup(path, *args, **kwargs):
            if path == record:
                failed.append(path)
                raise OSError(errno.EIO, "Input/output error", path)
            return real(path, *args, **kwargs)

        moment = dict(project="Maple", pick_id="f1", question="Ship this change?", options=["No", "Yes"])
        with patch("os.lstat", lookup), patch("os.listdir", return_value=["record.jsonl"]), \
                patch.object(state, "append_jsonl"), patch.object(state, "read_json", return_value=None):
            result = gate.gate(moment, "Maple", state, prediction=dict(SURE))
        self.assertIn(record, failed)
        self.assertEqual(result["action"], "ask", "Mark record lookup errors as unreadable so a skipped correction requires a click.")


if __name__ == "__main__":
    unittest.main()