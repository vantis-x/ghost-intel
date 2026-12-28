import unittest
from tests import test_damaged_correction_field as field


class TestUnreadableScore(unittest.TestCase):
    def test_invalid_score_still_returns_a_card(self):
        decide = field.TestDamagedField().decide
        row = dict(project="Maple", pick_id="old", predicted=1, chosen=0,
                   n=2, sure=99, right=False, used="dial", evidence=100)
        self.assertEqual(decide(row)["action"], "ask")
        try:
            result = decide(dict(row, sure=[99]))
        except (TypeError, ValueError) as exc:
            self.fail(f"Validate sure before scoring so the card can open. Got {exc}")
        self.assertEqual(result["action"], "ask", "Require a click for an unreadable score.")


if __name__ == "__main__":
    unittest.main()
