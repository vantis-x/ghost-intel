"""A finish closes the cards asked before it, and only those: a build name used again keeps the cards asked after it."""
import contextlib
import io
import json
import os

from ghost import builds, fork
from tests.support import FakeWindow, ForkBase, click_at

FIX = ("Fix: a waiting card must keep builds.finishes() from the moment it was asked (fork._show_and_learn, before the window "
       "opens), and fork._build_finished must close it only when the build record's count has grown since.")
AWAY = {"away": True}


class FinishCount(ForkBase):
    def setUp(self):
        super().setUp()
        os.environ["GHOST_CARD_CHECK"] = "0"

    def card(self, build, answer=AWAY, project="Maple", question="Which heading?"):
        return fork.ask(project, question, self.files[:2], self.state, build=build, runner=FakeWindow(answer))["later"]

    def finish(self, build, project="Maple"):
        return builds.finish(self.state, project, build, self.state.read_jsonl(fork.FORKS))

    def open(self, fid, answer=None):
        window = FakeWindow(click_at(0, cards=2) if answer is None else answer)
        return fork.run_later(self.state, fid, runner=window), window.calls

    def pick(self, fid):
        return fork.later_status(self.state, [fid])["picks"][0]

    def test_a_change_asked_after_the_finish_with_no_new_plan_keeps_its_card(self):
        builds.plan(self.state, "Maple", "maple-2026-12-26")
        self.finish("maple-2026-12-26")
        fid = self.card("Maple 2026-12-26")                  # a small change later that day: the skill asks for no plan here
        self.assertEqual([r["fork_id"] for r in fork.waiting_list(self.state)], [fid])
        self.assertEqual(self.open(fid), ("picked", 1), "A card asked after the finish was thrown away unseen. " + FIX)
        self.assertEqual(self.pick(fid)["action"], "asked")
        self.assertFalse(self.pick(fid).get("after_build"))

    def test_a_card_asked_before_the_finish_stays_closed_when_the_name_is_used_again(self):
        builds.plan(self.state, "Maple", "home")
        old = self.card("home", question="Which opening?")
        self.finish("home")                                  # the record alone says it ended: nothing collected the old card
        builds.plan(self.state, "Maple", "home")
        new = self.card("home")
        self.assertEqual(self.open(old), ("build-finished", 0),
                         "Using the name again brought back a card of the build that had ended. " + FIX)
        self.assertEqual(self.pick(old)["action"], "unanswered")
        self.assertEqual(self.open(new), ("picked", 1), "The second build's card was closed by the first build's finish. " + FIX)
        self.assertEqual(self.pick(new)["question"], "Which heading?")

    def test_a_finish_while_the_card_is_on_screen_closes_it_and_the_next_card_stays(self):
        def finish_then_decide_later(_shown):
            self.finish("home")
            return {"later": True}
        during = self.card("home", finish_then_decide_later)
        self.assertEqual(self.open(during), ("build-finished", 0),
                         "A card that was already up when its build finished came back after the build. " + FIX)
        after = self.card("home", {"later": True})
        self.assertEqual(self.open(after), ("picked", 1), "A card asked after that finish was closed by it. " + FIX)

    def test_every_use_of_a_name_keeps_its_own_cards_until_its_own_finish(self):
        for use in range(1, 5):
            fid = self.card("Maple Friday" if use % 2 else "maple-friday", {"timed_out": True})
            self.assertEqual(self.open(fid, {"timed_out": True}), ("held", 1),
                             "Use %d of the name lost its card to the finish before it. %s" % (use, FIX))
            self.assertEqual(fork.later_status(self.state, [fid])["waiting"], [fid])
            self.finish("maple-friday")
            self.finish("maple-friday")                      # said twice by the agent: still only cards asked before it close
            self.assertEqual(builds.load(self.state, "maple-friday")["finished"].get("n"), 2 * use,
                             "Each finish must add one to the count on the build record. " + FIX)
            self.assertEqual(self.open(fid), ("build-finished", 0), "Its own finish no longer closes a card. " + FIX)
        self.assertEqual(fork.waiting_list(self.state), [])

    def test_the_finish_command_leaves_a_card_another_terminal_asked_right_after_it(self):
        builds.plan(self.state, "Maple", "home")
        before = self.card("home", question="Which opening?")
        real, asked = builds.finish, []

        def finish_then_another_terminal_asks(*a, **k):
            out = real(*a, **k)
            asked.append(self.card("home", {"later": True}))
            return out
        builds.finish = finish_then_another_terminal_asks
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                fork.main(["finish", "--project", "Maple", "--build", "home", "--state", self.state.root])
        finally:
            builds.finish = real
        out = json.loads(buf.getvalue())
        self.assertEqual([c["fork_id"] for c in out["unanswered"]], [before],
                         "finish collected a card asked after it. Fix: the finish command must call fork.close_build_later with "
                         "ended=True, so only cards asked before the finish are collected.")
        self.assertEqual([r["fork_id"] for r in fork.waiting_list(self.state)], asked)
        self.assertEqual(self.open(asked[0]), ("picked", 1), FIX)
        again = self.card("home")                            # with no finish in between, collecting by hand still takes every card
        self.assertEqual([c["fork_id"] for c in fork.close_build_later(self.state, "Maple", "home")], [again])

    def test_records_and_cards_saved_before_the_count_existed(self):
        shapes = [True, 1, "yes", [1], {"at": 5.0, "line": "done"}, {"n": None}, {"n": "2"}, {"n": -3}, {"n": 0}, {"n": True},
                  {"n": 2.5}]
        for i, shape in enumerate(shapes):
            with self.subTest(finished=shape):
                name = "old-%d" % i
                before = self.card(name)
                job = self.state.read_json(fork._later_rel(before), None)
                job.pop("finishes", None)                    # as a version before the count wrote it
                self.state.write_json(fork._later_rel(before), job)
                rec = builds.load(self.state, name)
                rec["finished"] = shape
                builds.save(self.state, name, rec)
                self.assertEqual(self.open(before), ("build-finished", 0), "An old card of an ended build must stay closed. " + FIX)
                after = self.card(name)
                self.assertEqual(self.open(after), ("picked", 1),
                                 "A finish saved by an older version (%r) closed a card asked after it. %s" % (shape, FIX))
                self.finish(name)
                self.assertEqual(builds.load(self.state, name)["finished"]["n"], 2, "An older finish counts as one. " + FIX)

    def test_a_count_on_a_card_that_is_not_a_whole_number_counts_as_asked_before_any_finish(self):
        self.finish("home")
        for odd in (None, "1", -1, True, 1.0, [1], {}):
            with self.subTest(finishes=odd):
                fid = self.card("home")
                job = self.state.read_json(fork._later_rel(fid), None)
                self.assertEqual(job["finishes"], 1, "The card did not keep the count from when it was asked. " + FIX)
                job["finishes"] = odd
                self.state.write_json(fork._later_rel(fid), job)
                self.assertEqual(self.open(fid), ("build-finished", 0))

    def test_the_count_itself(self):
        huge = 10 ** 30
        for rec, n in ((None, 0), ({}, 0), ([], 0), ("finished", 0), ({"finished": None}, 0), ({"finished": {}}, 0),
                       ({"finished": False}, 0), ({"finished": True}, 1), ({"finished": {"at": 1.0}}, 1),
                       ({"finished": {"n": 3}}, 3), ({"finished": {"n": huge}}, huge)):
            with self.subTest(rec=rec):
                self.assertEqual(builds.finishes(rec), n, FIX)
        builds.save(self.state, "big", {"build": "big", "finished": {"n": huge}})
        fid = self.card("big")
        self.assertEqual(self.open(fid, {"timed_out": True}), ("held", 1), FIX)
        self.assertEqual(self.finish("big")["action"], "finish")
        self.assertEqual(builds.finishes(builds.load(self.state, "big")), huge + 1)
        self.assertEqual(self.open(fid), ("build-finished", 0), FIX)

    def test_a_build_record_that_cannot_be_read_still_opens_the_card(self):
        self.finish("home")
        real = builds.load

        def broken(state, build):
            raise OSError(5, "Input/output error", state.path("builds/home.json"))
        builds.load = broken
        try:
            fid = self.card("home")
        finally:
            builds.load = real
        self.assertEqual(self.state.read_json(fork._later_rel(fid), None)["finishes"], 0,
                         "A card whose build record did not read must count as asked before any finish. " + FIX)
        self.assertTrue(any("skipped" in n for n in self.state.notes), self.state.notes)


if __name__ == "__main__":
    import unittest
    unittest.main()
