"""A correction that lost only its `claim` key must still get a card.

record_check weighs a past call by its `claim`. When that key is gone the row is weighed by `sure` instead, which for a call
that rested on a memory line is a different number, so the correction slides away from the calls it should count against."""
import json
import unittest

from ghost import gate
from ghost.state import State
from tests.support import Base

LINE_CALL = {"pick": 1, "second": 0, "sure": 99, "line": "L1", "reason": "Earlier picks", "used": "line", "evidence": 20,
             "line_strength": 0.95, "probs": None}
FIX = ("Fix: _intact in ghost/gate.py must treat a judged row that carries the gate's other estimates (chance, chance_low, "
       "wanted_n, torn_expected) but has no `claim` key as damaged, so record_gap asks. ghost/gate.py and ghost/learn.py always "
       "write `claim` together with those keys, so a row that has them without `claim` has lost it.")


class TestCorrectionThatLostItsClaim(Base):
    def decide(self, name, rows):
        state = self.fresh_state(name)
        with open(state.path("record.jsonl"), "w") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        moment = {"pick_id": "f-new", "project": "Maple", "question": "Ship this change?", "options": ["No", "Yes"]}
        return gate.gate(moment, "Maple", State(state.root), prediction=dict(LINE_CALL))

    def correction(self):
        """The row ghost/learn.py writes when the person picks the other option on a call like LINE_CALL."""
        first = self.decide("empty", [])
        self.assertEqual(first["action"], "act", "with no record this call must act, or the test proves nothing: %s" % first["why"])
        said = first["prediction"]
        self.assertNotEqual(said["claim"], said["sure"], "the claim must differ from sure, or losing it changes nothing")
        return {"pick_id": "f-old", "project": "Maple", "predicted": 1, "sure": said["sure"], "chosen": 0, "right": False,
                "action": "ask", "source": "click", "overrode": False, "blind_order": [1, 0], "used": "line", "n": 2,
                "chance": said["chance"], "claim": said["claim"], "chance_low": said["chance_low"], "wanted_n": said["wanted_n"],
                "evidence": 20, "torn_expected": said["torn_expected"]}

    def test_a_correction_that_lost_its_claim_key_still_asks(self):
        row = self.correction()
        whole = self.decide("whole", [row])
        self.assertEqual(whole["action"], "ask", "the whole correction must make it ask: %s" % whole["why"])
        torn = dict(row)
        torn["claim_"] = torn.pop("claim")            # one damaged key name: still a line that reads, so nothing is set aside
        got = self.decide("lost-claim", [torn])
        self.assertEqual(got["action"], "ask",
                         "a correction that lost its `claim` key let the call act alone (floor %s with the whole row, %s without). "
                         "%s It said: %s" % (whole["chance_low"], got["chance_low"], FIX, got["why"]))


if __name__ == "__main__":
    unittest.main()
