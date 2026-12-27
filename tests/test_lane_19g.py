"""Lane 19g: the later-card race at the reopen cap, and one review card. Fake window (Capture): nothing is ever put on screen."""
import os, threading
from tests.support import patient
from unittest import mock

from tests.test_cards import Capture
from tests.test_wire_every_popup import WireBase
from ghost import builds, cards, fork

LATER = {"chosen": None, "later": True}


class TestRestAtTheCapClosesOnce(WireBase):
    """1. `_rest` at the reopen cap and `finish` collecting the same job at that moment: one close, one unanswered entry."""

    def test_finish_racing_the_last_rest_leaves_one_unanswered_entry(self):
        out = fork.loopback("shop", "Made it wider", self.state, self.png, build="b30", runner=Capture(LATER))
        fid = out["fork_id"]
        job = self.state.read_json(fork._later_rel(fid), None)
        job["reopens"] = fork.LATER_MAX_REOPENS - 1                 # the next unanswered show is the last one
        self.state.write_json(fork._later_rel(fid), job)
        real_load, armed, other = builds.load, [0], {}

        def finish_now():
            other["closed"] = fork.close_build_later(self.state, "shop", "b30")

        def load(state, build, project=None):                       # `finish` runs right as the cap closes the card
            armed[0] -= 1
            if armed[0] != 0:                                       # the 1st read after the show asks "did the build end?"; the 2nd is the close
                return real_load(state, build, project)
            stale = real_load(state, build, project)
            t = other["t"] = threading.Thread(target=finish_now)
            t.start()
            t.join(patient(0.5))                                            # with the lock held it cannot get in: it waits
            return stale

        def later(m):
            armed[0] = 2
            return LATER
        with mock.patch.object(fork.builds_mod, "load", load):
            self.assertEqual(fork.run_later(self.state, fid, runner=Capture(later)), "gave-up")
            other["t"].join(patient(5))
        loops = [l for l in builds.load(self.state, "b30").get("loops") or [] if l.get("fork_id") == fid]
        self.assertEqual(len(loops), 1, "the card was closed twice: %r" % loops)
        self.assertEqual(other["closed"], [], "finish closed a card the cap had already closed")
        res = self.state.read_json(fork._later_rel(fid, "result.json"), None)
        self.assertEqual(res["action"], "unanswered")
        self.assertIn("came back", res["why"])
        self.assertFalse(os.path.exists(self.state.path(fork._later_rel(fid))))


class TestOneReviewCard(WireBase):
    """2. `ask --card review --shot` opens the step-through review-a-run card (one step), never the old one-picture card."""

    def test_a_review_card_with_one_shot_is_the_step_through_card_with_one_step(self):
        code, out, win = self.run_cli("--card", "review", "--project", "plotline", "--question", "Approve the new onboarding?",
                                      "--shot", self.png, "--steps", "Sign up|Name the workspace")
        self.assertEqual(code, 0, out)
        c = win.moments[-1]["card"]
        self.assertEqual((c["kind"], c["size"]), ("review", "medium"))
        run = c["details"].get("run")
        self.assertIsNotNone(run, "the old one-picture review card opened")
        self.assertEqual(len(run["steps"]), 1)
        self.assertEqual(run["steps"][0]["title"], "Sign up")
        self.assertNotIn("shot", c["details"])
        self.assertEqual((out["card"], out["action"], out["pick"]), ("review", "asked", fork.REVIEW_CHOICES[1]))
        self.assertEqual(out["answer"], "approve")

    def test_the_agents_notes_come_onto_the_one_step_as_pins(self):
        _, out, win = self.run_cli("--card", "review", "--project", "plotline", "--question", "q", "--shot", self.png,
                                   "--notes", "Continue sits too low: under the keyboard @87,90 #1|Just a thought")
        draft = win.moments[-1]["card"]["details"]["run"]["draft"]
        self.assertEqual([(n["step"], n["text"]) for n in draft],
                         [(1, "Continue sits too low: under the keyboard"), (1, "Just a thought")])
        self.assertEqual((draft[0]["x"], draft[0]["y"]), (0.87, 0.9))

    def test_a_bad_picture_is_still_a_plain_error_and_nothing_opens(self):
        p = self.file("id_rsa", "not a picture")
        code, out, win = self.run_cli("--card", "review", "--project", "p", "--question", "q", "--shot", p)
        self.assertEqual((code, win.moments), (1, []))
        self.assertIn("picture", out["error"])

