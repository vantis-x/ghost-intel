"""Lane 31: blind test builds (GHOST_BLIND=1). In test E all 4 guesses matched, but each card had drawn its guess selected ("MY PICK") and
three showed 2 of 3 options, so a match proved nothing. The rule: with the flag on, a pick card is drawn before any guess exists, with
every option, no "Your usual" mark and no act alone; its pick is marked `blind` in both records. Off, every card is as on main.

Each test forces the full path first (EARLY_WINDOW off), the path that showed the guess, so it fails on main's code.
"""
import json, os
from unittest import mock

from ghost import fork, gate, predict
from tests.support import click_at
from tests.test_cards import CardBase


class TestBlind(CardBase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(fork, "EARLY_WINDOW", False)
        p.start()
        self.addCleanup(p.stop)

    def blind(self, value="1"):
        p = mock.patch.dict(os.environ, {"GHOST_BLIND": value})
        p.start()
        self.addCleanup(p.stop)

    def ask(self, *extra, answer=None, card=("--card", "taste")):
        answer = answer or (lambda m: click_at(len(m["options"]) - 1, cards=len(m["options"])))
        _, out, win = self.run_cli(*card, "--project", "shop", "--question", "Which hero?", "--options", *self.pages, *extra, answer=answer)
        row = ([r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"] or [None])[-1]
        rec = (self.state.read_jsonl("record.jsonl") or [None])[-1]
        return out, win.moments, row, rec

    def test_the_card_holds_no_trace_of_the_guess_and_the_pick_is_still_scored(self):
        self.blind()
        out, moments, row, rec = self.ask()
        c = moments[-1]["card"]
        self.assertIsNone(c["guess"])
        self.assertIsNone(c["sure"])
        self.assertNotIn("return", c["keys"])
        self.assertIsNone(c["action"])
        self.assertNotIn("preselected", row)
        self.assertEqual(len(moments[-1]["options"]), 3)
        self.assertEqual(sorted(row["shown_order"]), [0, 1, 2])
        self.assertIsInstance(row["prediction"]["pick"], int)           # it did guess, after the card was drawn
        self.assertEqual((row["blind"], rec["blind"]), (True, True))
        self.assertEqual(rec["predicted"] == rec["chosen"], rec["right"])

    def test_the_guess_is_made_only_after_the_card_is_handed_over(self):
        self.blind()
        import threading
        opened, real, early = threading.Event(), predict.predict, []

        def slow(*a, **k):
            early.append(not opened.wait(20))                            # never finishes before the window is open
            return real(*a, **k)

        def answer(m):
            opened.set()
            return click_at(0, cards=len(m["options"]))
        with mock.patch.object(fork.predict_mod, "predict", slow):
            self.ask(answer=answer)
        self.assertEqual(early, [False])

    def test_a_torn_guess_still_shows_every_option(self):
        real = gate.estimate

        def torn(*a, **k):
            return dict(real(*a, **k), torn_expected=True, why_torn="test", wanted_n=3)
        with mock.patch.object(gate, "estimate", torn):
            _, shown, _, _ = self.ask()
            self.assertEqual(len(shown[-1]["options"]), 2)               # main: torn between two, only two are drawn
            self.blind()
            _, shown, _, _ = self.ask()
            self.assertEqual(len(shown[-1]["options"]), 3)

    def test_it_never_acts_alone(self):
        real = gate.estimate

        def sure(*a, **k):
            return dict(real(*a, **k), chance=.99, low=.98, torn_expected=False, wanted_n=1)
        with mock.patch.object(gate, "estimate", sure), mock.patch.object(gate, "NEED", .5):
            self.blind()
            out, moments, row, _ = self.ask()
        self.assertEqual((out["action"], row["action"], len(moments)), ("asked", "asked", 1))

    def test_your_usual_is_not_marked_but_still_counted(self):
        out, moments, row, _ = self.ask("--usual", "1")
        self.assertIn(fork.USUAL_LABEL, json.dumps(moments[-1]))          # main marks it
        self.blind()
        out, moments, row, _ = self.ask("--usual", "1")
        self.assertNotIn(fork.USUAL_LABEL, json.dumps(moments[-1]))
        self.assertEqual(row["usual"], 1)
        self.assertIn("usual_picked", out)

    def test_a_plain_ask_without_a_card_is_blind_too(self):
        self.blind()
        _, moments, row, rec = self.ask(card=())
        self.assertEqual((len(moments[-1]["options"]), row["blind"], rec["blind"]), (3, True, True))

    def test_a_late_answer_is_never_marked_blind(self):
        self.blind()                                                      # the agent built its guess before he answered
        out, _, _, _ = self.ask(answer={"chosen": None, "none": True, "timed_out": True})
        self.assertEqual(out["action"], "away")
        self.assertEqual(fork.run_later(self.state, out["fork_id"], runner=lambda p, t: click_at(0, cards=3)), "picked")
        late = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertTrue(late["late"])
        self.assertNotIn("blind", late)
        self.assertNotIn("blind", self.state.read_jsonl("record.jsonl")[-1])

    def test_off_and_other_cards_are_as_before(self):
        for value in (None, "", "0", "off", "no"):
            if value is not None:
                self.blind(value)
            _, moments, row, rec = self.ask()
            self.assertIsNotNone(moments[-1]["card"]["guess"], value)
            self.assertIn("preselected", row)
            self.assertNotIn("blind", row)
            self.assertNotIn("blind", rec)
        self.blind()
        _, out, win = self.run_cli("--card", "ship", "--project", "shop", "--question", "Ship it?")
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertNotIn("blind", row)                                    # a word card is no design pick

    def test_the_plan_tells_the_agent_not_to_give_it_away(self):
        import contextlib, io

        def plan():
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                fork.main(["plan", "--state", self.state.root, "--project", "shop", "--build", "b1", "--sections", "orders"])
            return json.loads(buf.getvalue().splitlines()[-1])
        off = plan()
        self.assertNotIn("blind", off)
        self.blind()
        on = plan()
        self.assertEqual(on.pop("blind"), fork.BLIND_NOTE)
        self.assertEqual(on, off)
