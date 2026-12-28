import json
import unittest

from ghost import gate
from ghost.state import State
from tests.support import Base
from tests.test_damaged_record_asks import SURE

ROW = {"pick_id": "f-old", "project": "Maple", "predicted": 1, "sure": 99, "claim": 99, "n": 2, "chosen": 0, "right": False,
       "used": "dial", "evidence": 100}
FIX = "Fix: half_said in ghost/gate.py must also hold for a correction whose fields read by record_check are lost or impossible."


class TestCorrectionLeftOut(Base):
    def decide(self, name, row):
        state = self.fresh_state(name)
        with open(state.path("record.jsonl"), "w") as f:
            f.write(json.dumps(row) + "\n")
        moment = {"pick_id": "f-new", "project": "Maple", "question": "Ship this change?", "options": ["No", "Yes"]}
        return gate.gate(moment, "Maple", State(state.root), prediction=dict(SURE))

    def test_whole_correction_asks(self):
        self.assertEqual(self.decide("whole", ROW)["action"], "ask")

    def test_correction_that_lost_used_but_kept_evidence_asks(self):
        row = dict(ROW)
        row["usee"] = row.pop("used")
        got = self.decide("used", row)
        self.assertEqual(got["action"], "ask", "%s It said: %s" % (FIX, got["why"]))

    def test_correction_with_an_impossible_claim_asks(self):
        for name, claim in (("over", 9900), ("nan", float("nan"))):
            with self.subTest(claim=name):
                got = self.decide("claim-" + name, dict(ROW, claim=claim))
                self.assertEqual(got["action"], "ask", "%s It said: %s" % (FIX, got["why"]))


if __name__ == "__main__":
    unittest.main()
