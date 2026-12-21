"""Brain wounds, read side: the replay sees recent picks, a line only overrules the dials on its own calls, same-kind picks come first,
empty-state questions are filed right. No real model: llm.call is a fake."""
import os, re, shutil, sys, unittest


from tests.support import Base, DialBase, FakeWindow, HermeticCase, click_at, seed_pick

from ghost import compare as compare_mod, fork, links, memory, predict as predict_mod, recent, see as see_mod
from ghost.state import State


class TestReplaySeesRecentPicks(DialBase):
    def test_at_replay_fork_60_the_recent_block_is_not_empty_and_holds_nothing_from_fork_60_or_later(self):
        src = os.path.join(self.tmp, "practice_state")
        os.makedirs(src)
        st = State(src)
        for i in range(60):
            files = []
            for j, h in enumerate(self.opts("c%d" % i, {"color": 0}, {"color": 4})):
                p = os.path.join(self.tmp, "c%d-%d.html" % (i, j))
                with open(p, "w") as fh:
                    fh.write(h)
                files.append(p)
            fork.ask("alpha", "a button number %d" % i, files, st, runner=FakeWindow(click_at(0, cards=2)))
        shutil.copy(self.state.path("see.json"), st.path("see.json"))
        shutil.copy(self.state.path(see_mod.DIALS_FILE), st.path(see_mod.DIALS_FILE))
        seen = []
        real = recent.block

        def spy(state, project, question=None, exclude=None, **kw):
            out = real(state, project, question, exclude=exclude, **kw)
            seen.append((question, out[0]))
            return out
        recent.block = spy
        try:
            compare_mod.compare(src, max_calls=500)
        finally:
            recent.block = real
        q60, text60 = seen[59]
        self.assertEqual(q60, "a button number 59")
        self.assertNotEqual(text60, "")
        self.assertNotIn("number 59\"", text60)                  # not itself (nothing later exists to leak in a 60-fork run)
        self.assertIn("number 58\"", text60)                     # the one just before it
        for k in range(1, 60):                                    # at every fork, no pick from that fork or later
            self.assertTrue(all("number %d\"" % j not in seen[k][1] for j in range(k, 60)))
        self.assertEqual(seen[0][1], "")                          # the first fork has no past


class TestLineVsDialsSameScale(DialBase):
    def _line(self, mem, text, topic, stance, held, broke):
        res = mem.add(text, topic, stance)
        lid = res.split(":")[-1].split("->")[-1]
        mem.get(lid).update(held=float(held), broke=float(broke), n_held=int(held), n_broke=int(broke))
        mem.save()
        return lid

    def _setup(self, own_rows):
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        for i in range(6):
            self.click("q%d" % i, [{"color": 0}, {"color": 4}], 1)             # the dials: loud color
        lid = self._line(memory.lean(self.state, "alpha"), "You go for muted color.", "color", "muted", 40, 0)   # click WEIGHTS only
        for k in range(own_rows):
            self.state.append_jsonl("record.jsonl", {"pick_id": "own%d" % k, "project": "alpha", "chosen": 0, "right": True, "line": lid})
        self.fake.predict = lambda prompt: {"pick": re.findall(r"OPTION ([A-Z]): [^\n]*density 1", prompt)[0], "second": None,
                                            "line": lid, "reason": "You go for muted color (%s)." % lid, "sure": 90}
        m = {"pick_id": "cf", "project": "alpha", "options": self.opts("cf", {"color": 0}, {"color": 4})}
        return predict_mod.predict(m, "alpha", self.state)

    def test_a_line_with_big_click_weights_but_no_calls_of_its_own_does_not_overrule_the_dials(self):
        p = self._setup(0)
        self.assertIn("conflict", p)
        self.assertEqual((p["used"], p["pick"]), ("dial", 1))

    def test_a_line_whose_own_calls_earned_it_still_overrules(self):
        p = self._setup(60)
        self.assertEqual((p["used"], p["pick"]), ("line", 0))


class TestSameKindFirstFromTheWholeRecord(Base):
    def test_nine_same_kind_picks_among_six_kinds_all_reach_the_block(self):
        kinds = ["the pricing table", "the sidebar menu", "the hero headline", "the empty state", "the signup form", "the big button"]
        for i in range(60):
            seed_pick(self.state, i, "%s v%d" % (kinds[i % 6], i))
        text, info = recent.block(self.state, "alpha", "the pricing table again")
        self.assertGreaterEqual(info["same"], 9)                  # the 5000-char budget keeps 9 of the 10 tables; a last-12 window held ~2
        self.assertEqual(info["n"], info["same"])                 # same-kind first: when the budget bites, no other kind is left in
        self.assertIn("v6\"", text)                               # an old table the last-12 window never reached
        self.assertLessEqual(len(text), recent.RECENT_CHARS)

    def test_the_cap_stays_12_and_the_rest_fill_with_the_newest_other_kinds(self):
        for i in range(30):
            seed_pick(self.state, i, "the sidebar menu v%d" % i if i % 3 else "the pricing table v%d" % i)
        text, info = recent.block(self.state, "alpha", "the pricing table", chars=100000)   # budget out of the way: this checks the cap
        self.assertEqual(info["n"], 12)
        self.assertEqual(info["same"], 10)
        self.assertIn("menu v29\"", text)                          # the newest other-kind picks fill the 2 left slots
        self.assertNotIn("menu v1\"", text)

    def test_a_same_kind_question_is_not_cut_to_90_characters(self):
        q = "the pricing table with a very long question " + "that keeps going and going " * 4 + "ENDMARK"
        seed_pick(self.state, 1, q)
        text, _ = recent.block(self.state, "alpha", "the pricing table")
        self.assertIn("ENDMARK", text)


class TestEmptyStateWords(HermeticCase):
    def test_before_anything_and_nothing_is_on_are_empty_states(self):
        self.assertEqual(links.thing_of("how the screen looks before anything is on it"), "empty state")
        self.assertEqual(links.thing_of("the page when nothing is on it"), "empty state")

    def test_whole_word_matching_is_kept(self):
        self.assertNotEqual(links.thing_of("the anything goes layout"), "empty state")


if __name__ == "__main__":
    unittest.main()
