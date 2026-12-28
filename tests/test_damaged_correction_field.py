import json
import os
import unittest
from unittest.mock import patch
from ghost import gate
from ghost.state import State
from tests.test_damaged_record_asks import SURE


class TestDamagedField(unittest.TestCase):
    def decide(self, row):
        with patch("os.makedirs"), patch("os.chmod"):
            state = State("/tmp/ghost-practice-field")
        data = (json.dumps(row) + "\n").encode()
        meta = os.stat_result((0o100600, 1, 1, 1, 0, 0, len(data), 0, 0, 0))

        def lookup(path):
            if path == state.path("record.jsonl"):
                return meta
            raise FileNotFoundError(path)

        def opened(path, flags, *args, **kwargs):
            lookup(path)
            r, w = os.pipe()
            os.write(w, data)
            os.close(w)
            return r

        moment = dict(project="Maple", pick_id="f1", question="Ship this change?", options=["No", "Yes"])
        with patch("os.lstat", lookup), patch("os.open", opened), patch("os.fstat", return_value=meta), \
                patch("os.listdir", return_value=["record.jsonl"]), patch.object(state, "append_jsonl"):
            return gate.gate(moment, "Maple", state, prediction=dict(SURE))

    def test_damaged_sure_key_cannot_erase_correction(self):
        row = dict(project="Maple", pick_id="old", sure=99, claim=99, n=2, right=False, used="dial", evidence=100)
        self.assertEqual(self.decide(row)["action"], "ask")
        row["surd"] = row.pop("sure")
        result = self.decide(row)
        self.assertEqual(result["action"], "ask", "Hold when a correction with a claim has lost its sure field.")


if __name__ == "__main__":
    unittest.main()