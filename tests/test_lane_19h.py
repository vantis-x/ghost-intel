"""Lane 19h: a "None of these" row (c = -1, none: True) is not a pick. Picks and nones are counted apart everywhere."""
import types, unittest
from unittest import mock

from ghost import dials, gate, predict


def pick(i, c=1):
    return {"v": [1, 3], "c": c, "w": 1.0, "p": "p", "id": "a%d" % i}


def none(i):
    return {"v": [1, 3], "c": -1, "none": True, "w": 0.5, "p": "p", "id": "n%d" % i}


def vec(r):
    return dict({n: None for n in dials.NAMES}, roominess=r)


class TestNonesAreNotPicks(unittest.TestCase):
    def test_lean_of_counts_only_picks(self):
        rows = [(pick(1), 1.0), (pick(2), 1.0)] + [(none(i), 1.0) for i in range(3)]
        lean, n = dials._lean_of(rows)
        self.assertEqual(n, 2)
        self.assertEqual(lean, 1.0)

    def test_nones_alone_never_reach_the_kind_minimum(self):
        rows = [(dict(none(i), k="button"), 1.0) for i in range(5)] + [(dict(pick(9), k="button"), 1.0)]
        self.assertEqual(dials._lean_of(rows)[1], 1)

    def view(self):
        rows = [pick(1), pick(2), none(3), none(4), none(5)]
        return dials.view([vec(1), vec(3)], {}, {"roominess": rows}, "p")

    def test_view_counts_picks_and_nones_apart(self):
        d = next(x for x in self.view()["dials"] if x["dial"] == "roominess")
        self.assertEqual(d["picks"], 2)
        self.assertEqual(d["nones"], 3)

    def test_the_reason_and_the_prompt_say_picks_and_nones_apart(self):
        v = self.view()
        v["dial"] = "roominess"
        for text in (dials.reason(v), predict.dials_block(v)):
            self.assertIn("2 picks", text)
            self.assertIn("3 none of these", text)
            self.assertNotIn("5 pick", text)


class TestCloseCallsSkipNones(unittest.TestCase):
    def test_nones_do_not_water_down_the_close_call_share(self):
        rows = [dict(pick(1), close=True), pick(2)] + [none(i) for i in range(10)]
        mem = types.SimpleNamespace(dials={"roominess": rows})
        empty = types.SimpleNamespace(dials={})
        with mock.patch.object(gate.memory, "lean", return_value=mem), mock.patch.object(gate.memory, "sheet", return_value=empty):
            self.assertEqual(gate._close_calls({}, "p", "roominess"), 0.5)

    def test_the_last_twenty_are_twenty_picks(self):
        rows = [dict(pick(i), close=True) for i in range(20)] + [none(i) for i in range(20)]
        mem = types.SimpleNamespace(dials={"roominess": rows})
        empty = types.SimpleNamespace(dials={})
        with mock.patch.object(gate.memory, "lean", return_value=mem), mock.patch.object(gate.memory, "sheet", return_value=empty):
            self.assertEqual(gate._close_calls({}, "p", "roominess"), 1.0)


if __name__ == "__main__":
    unittest.main()
