"""Tests for ghost/recent.py (the last dozen picks, word for word) and how ghost/predict.py uses them. No real model: llm.call is a fake."""
import json, os, re, sys, unittest


from tests.support import Base, FakeModel, moment, seed_pick           # the shared fake model and fake picture-drawer

from ghost import learn as learn_mod, llm, predict as predict_mod, recent, signals as sig_mod


class TestBlock(Base):
    def test_budget_holds_after_200_picks_and_only_the_newest_dozen_stay(self):
        for i in range(200):
            seed_pick(self.state, i, "the headline number %d" % i)
        text, info = recent.block(self.state, "alpha", "the headline")
        self.assertLessEqual(len(text), recent.RECENT_CHARS)
        self.assertLessEqual(info["n"], recent.RECENT_N)
        self.assertIn("number 199", text)
        self.assertNotIn("number 187", text)          # 13th newest: left

    def test_a_tight_budget_drops_the_oldest_and_keeps_the_text_under_it(self):
        for i in range(12):
            seed_pick(self.state, i, "the headline number %d" % i)
        text, info = recent.block(self.state, "alpha", "the headline", chars=1500)
        self.assertLessEqual(len(text), 1500)
        self.assertLess(info["n"], 12)
        self.assertIn("number 11", text)
        self.assertNotIn("number 0\"", text)

    def test_same_kind_picks_come_first_and_other_kinds_leave_first_under_pressure(self):
        seed_pick(self.state, 1, "the sidebar menu")                  # nav: other kind, oldest
        seed_pick(self.state, 2, "the headline of the hero")          # headline: same kind
        seed_pick(self.state, 3, "the pricing table")                 # table: other kind, newest
        text, _ = recent.block(self.state, "alpha", "the email subject line headline")
        self.assertLess(text.index("hero"), text.index("sidebar"))
        self.assertLess(text.index("hero"), text.index("pricing"))
        tight, info = recent.block(self.state, "alpha", "the email subject line headline", chars=len(text) - 10)
        self.assertIn("hero", tight)                                  # the same-kind pick survived
        self.assertNotIn("sidebar", tight)                            # the oldest other-kind pick went
        self.assertEqual(info["same"], 1)

    def test_unknown_signals_are_said_not_guessed(self):
        seed_pick(self.state, 1, "the headline", reading="none")
        text, _ = recent.block(self.state, "alpha", "the headline")
        self.assertIn("Fast or torn: unknown", text)
        self.assertIn("unknown (no mouse readings", text)
        self.assertNotIn("Near miss: none stood out", text)

    def test_a_saved_reading_names_the_near_miss_the_unseen_and_torn(self):
        seed_pick(self.state, 1, "the headline", divs=(2, 5, 8, 3), chosen=1,
                  reading={"near_miss": 2, "never_looked": [3], "how": "torn"})
        text, _ = recent.block(self.state, "alpha", "the headline")
        self.assertIn("The user picked: A light page with density 5", text)
        self.assertIn("Near miss: A light page with density 8", text)
        self.assertIn("Never looked at: A light page with density 3", text)
        self.assertIn("Fast or torn: torn", text)

    def test_other_projects_and_unanswered_forks_are_left_out(self):
        seed_pick(self.state, 1, "the headline", project="beta")
        seed_pick(self.state, 2, "the headline", chosen=None)
        self.assertEqual(recent.block(self.state, "alpha", "the headline"), ("", {"n": 0, "same": 0}))

    def test_a_pick_being_predicted_is_not_its_own_memory(self):
        fid = seed_pick(self.state, 1, "the headline")
        self.assertEqual(recent.block(self.state, "alpha", "the headline", exclude=fid)[1]["n"], 0)

    def test_nothing_is_written_while_reading(self):
        seed_pick(self.state, 1, "the headline")
        def read(n):
            with open(self.state.path(n)) as f:
                return f.read()
        before = {n: read(n) for n in ("forks.jsonl", "record.jsonl", "see.json")}
        recent.block(self.state, "alpha", "the headline")
        self.assertEqual(before, {n: read(n) for n in before})


class TestRealRecordShape(Base):
    """The record row is what ghost/learn.py really writes, and the reading is what ghost/signals.reading() really returns."""

    def test_a_row_written_by_the_real_learn_step_is_read_back_with_its_near_miss_and_unseen(self):
        m = dict(moment(1, [2, 9, 4, 1]), question="the headline")
        p = predict_mod.predict(m, "alpha", self.state)
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "M001", "project": "alpha", "question": "the headline",
                                                "options": m["options"]})
        sig = {"dwell_ms": [100, 900, 3000, 50], "visits": [1, 1, 1, 1], "first_hover": 2, "hover_order": [2, 1, 2, 1]}
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 5000, "signals": sig, "action": "ask", "shown_order": [0, 1, 2, 3]}, "alpha", self.state)
        row = self.state.read_jsonl("record.jsonl")[-1]
        self.assertIn("reading", row)                                  # the field name live rows really use
        self.assertEqual(row["reading"]["near_miss"], 2)
        text, info = recent.block(self.state, "alpha", "the headline", exclude="none-such")
        self.assertEqual(info["n"], 1)
        self.assertIn("The user picked: A light page with density 9", text)
        self.assertIn("Near miss: A light page with density 4", text)
        self.assertIn("Never looked at: A light page with density 2", text)
        self.assertNotIn("Fast or torn: unknown", text)

    def test_every_how_value_signals_can_emit_is_worded_and_none_is_unknown(self):
        cases = {
            "direct": dict(sig={"dwell_ms": [100, 1500, 100, 100], "visits": [1, 1, 1, 1], "first_hover": 1, "hover_order": [1]}, ms=2000),
            "torn": dict(sig={"dwell_ms": [100, 3000, 2800, 100], "visits": [1, 2, 2, 1], "first_hover": 1, "hover_order": [1, 2, 1, 2, 1]}, ms=25000),
            "plain": dict(sig={"dwell_ms": [100, 1500, 400, 100], "visits": [1, 1, 1, 1], "first_hover": 1, "hover_order": [1, 2]}, ms=9000),
        }
        want = {"direct": "Fast or torn: fast.", "torn": "Fast or torn: torn.", "plain": "Fast or torn: neither fast nor torn."}
        for i, (how, c) in enumerate(cases.items()):
            r = sig_mod.reading(4, 1, c["sig"], c["ms"], [0, 1, 2, 3])
            self.assertEqual(r["how"], how)
            fid = seed_pick(self.state, i, "the headline", chosen=1, reading={k: r.get(k) for k in ("near_miss", "never_looked", "how", "pull", "split")})
        text, _ = recent.block(self.state, "alpha", "the headline")
        for how in cases:
            self.assertIn(want[how], text)

    def test_a_row_with_only_the_raw_signals_is_read_with_signals_reading(self):
        fid = seed_pick(self.state, 1, "the headline", chosen=1)
        rows = self.state.read_jsonl("record.jsonl")
        rows[-1].update({"signals": {"dwell_ms": [100, 3000, 2800, 100], "visits": [1, 2, 2, 1], "first_hover": 1, "hover_order": [1, 2, 1, 2, 1]},
                         "ms_to_pick": 25000})
        os.remove(self.state.path("record.jsonl"))
        for r in rows:
            self.state.append_jsonl("record.jsonl", r)
        text, _ = recent.block(self.state, "alpha", "the headline")
        self.assertIn("Fast or torn: torn.", text)
        self.assertIn("Near miss: A light page with density 8", text)


class RecentModel(FakeModel):
    """Answers a predict call from the user's recent picks when they are in the prompt (and says so with line 'recent')."""
    systems = []

    def __call__(self, system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
        if tag.startswith("predict"):
            RecentModel.systems.append(system)
        return super().__call__(system, prompt, cache_dir, tag, must_match, image_dir, validate)

    def predict(self, prompt):
        if "YOUR LAST PICKS" in prompt:
            d = self.dens(prompt)
            best = max(d, key=lambda x: x[1])[0]
            return {"pick": best, "second": None, "line": "recent", "reason": "You lately take the busiest option for this kind of thing.", "sure": 95}
        return super().predict(prompt)


class TestPredict(Base):
    def setUp(self):
        super().setUp()
        self.fake = RecentModel()
        llm.call = self.fake
        RecentModel.systems = []

    def test_with_no_picks_the_call_is_what_it_always_was(self):
        m = dict(moment(1, [2, 5, 8, 3]), question="the headline")
        p = predict_mod.predict(m, "alpha", self.state)
        prompt = next(pr for t, pr in self.fake.prompts if t.startswith("predict"))
        self.assertNotIn("YOUR LAST PICKS", prompt)
        self.assertTrue(prompt.startswith("THIS PROJECT (alpha):"))
        self.assertEqual(RecentModel.systems, [predict_mod.PREDICT_SYS])
        self.assertEqual(p["used"], "guess")
        self.assertNotIn("recent", p["reason"].lower())

    def test_recent_picks_come_first_then_lines_then_dials_then_the_options(self):
        seed_pick(self.state, 1, "the headline")
        m = dict(moment(2, [2, 5, 8, 3]), question="the email headline")
        predict_mod.predict(m, "alpha", self.state)
        prompt = next(pr for t, pr in self.fake.prompts if t.startswith("predict"))
        self.assertLess(prompt.index("YOUR LAST PICKS"), prompt.index("THIS PROJECT (alpha):"))
        self.assertLess(prompt.index("THIS PROJECT (alpha):"), prompt.index("WHAT EACH OPTION LOOKS LIKE"))
        self.assertIn(predict_mod.RECENT_RULES, RecentModel.systems[0])

    def test_a_call_that_rests_on_recent_picks_says_so_in_used_and_in_the_reason(self):
        seed_pick(self.state, 1, "the headline")
        seed_pick(self.state, 2, "the headline of the hero")
        m = dict(moment(3, [2, 5, 8, 3]), question="the email headline")
        p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual(p["used"], "recent")
        self.assertIn("recent", p["reason"].lower())
        self.assertEqual(p["line"], "none")
        self.assertEqual(p["recent_same"], 2)
        self.assertLessEqual(p["sure"], 56)               # 40 + 8 * 2 same-kind picks, not the model's 95
        self.assertEqual(p["evidence"], 2.0)

    def test_recent_picks_of_a_different_kind_alone_do_not_make_it_a_recent_call(self):
        seed_pick(self.state, 1, "the sidebar menu")
        m = dict(moment(2, [2, 5, 8, 3]), question="the email headline")
        p = predict_mod.predict(m, "alpha", self.state)
        self.assertNotEqual(p["used"], "recent")

    def test_a_pick_in_another_project_changes_nothing(self):
        seed_pick(self.state, 1, "the headline", project="beta")
        p = predict_mod.predict(dict(moment(2, [2, 5, 8, 3]), question="the headline"), "alpha", self.state)
        self.assertEqual(p["used"], "guess")
        self.assertEqual(RecentModel.systems, [predict_mod.PREDICT_SYS])

    def _dials_see(self):
        """a picture call that also rates every option on the 'amount' dial (= its density), and lean dials that favor the LOWEST amount"""
        inner = self.fake

        def model(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("see"):
                out = {}
                for name in sorted(os.listdir(image_dir)):
                    with open(os.path.join(image_dir, name), "rb") as fh:
                        n = int(re.search(rb"DIVS=(\d+)", fh.read()).group(1))
                    out[name] = {"text": "A light page with density %d, a single column, short copy." % n, "dials": {"amount": min(4, n)}}
                return json.dumps(out)
            if tag.startswith("dials"):                       # the options were described before: a text call rates them side by side
                rows = re.findall(r"OPTION (\w+): [^\n]*?density (\d+)", prompt)
                return json.dumps({k: {"amount": min(4, int(n))} for k, n in rows})
            return inner(system, prompt, cache_dir, tag, must_match, image_dir=image_dir, validate=validate)
        llm.call = model

    def _lean_dials(self, n, sheet_n=40):
        self.state.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 30, "learned": [], "dials": {"amount": [
            {"v": [0, 4], "c": 0, "w": 1.0, "p": "beta", "id": "b%d" % i} for i in range(sheet_n)]}})
        obs = {"v": [0, 4], "c": 0, "w": 1.0, "p": "alpha"}
        self.state.write_json("lean/alpha.json", {"lines": [], "next": 1, "pick_no": n, "learned": [],
                                                  "dials": {"amount": [dict(obs, id="w%d" % i) for i in range(n)]}})

    def test_recent_picks_of_another_kind_keep_the_dial_shortcut_no_extra_model_call(self):
        self._dials_see()
        self._lean_dials(3)
        seed_pick(self.state, 1, "the sidebar menu")
        m = dict(moment(2, [2, 5, 8, 3]), question="the email headline")
        p = predict_mod.predict(m, "alpha", self.state)
        self.assertEqual(p["used"], "dial")
        self.assertFalse([t for t in self.fake.calls if t.startswith("predict")])

    def test_a_same_kind_recent_pick_does_ask_even_when_the_dials_have_a_view(self):
        self._dials_see()
        self._lean_dials(3)
        seed_pick(self.state, 1, "the headline")
        p = predict_mod.predict(dict(moment(2, [2, 5, 8, 3]), question="the email headline"), "alpha", self.state)
        self.assertTrue([t for t in self.fake.calls if t.startswith("predict")])
        self.assertIn(p["used"], ("recent", "dial"))
        self.assertIn("conflict", p)                        # recent says the densest, the dials say the lowest

    def test_recent_against_dials_the_side_with_more_behind_it_makes_the_guess(self):
        self._dials_see()
        self._lean_dials(30)                                # lots of dial evidence
        seed_pick(self.state, 1, "the headline")
        p = predict_mod.predict(dict(moment(2, [2, 5, 8, 3]), question="the email headline"), "alpha", self.state)
        self.assertEqual(p["used"], "dial")
        self.assertEqual(p["conflict"]["line"], "recent")
        self.assertIn("recent picks say otherwise", p["reason"])
        self.state = type(self.state)(os.path.join(self.tmp, "ghost_state2"))
        self._lean_dials(1, sheet_n=2)                      # almost no dial evidence, 12 same-kind picks
        for i in range(12):
            seed_pick(self.state, i, "the headline %d" % i)
        p2 = predict_mod.predict(dict(moment(9, [2, 5, 8, 3]), question="the email headline"), "alpha", self.state)
        self.assertEqual(p2["used"], "recent")
        self.assertIn("dials say otherwise", p2["reason"])

    def test_a_recent_call_never_claims_more_than_the_cap_whatever_the_model_says(self):
        seed_pick(self.state, 1, "the headline")
        p = predict_mod.predict(dict(moment(2, [2, 5, 8, 3]), question="the email headline"), "alpha", self.state)
        self.assertEqual(p["sure"], recent_cap(1))          # the model said 95
        self.state2 = None
        for i in range(2, 14):
            seed_pick(self.state, i, "the headline %d" % i)
        p2 = predict_mod.predict(dict(moment(3, [2, 5, 8, 3]), question="the email headline"), "alpha", self.state)
        self.assertEqual(p2["sure"], predict_mod.RECENT_SURE_MAX)


def recent_cap(same):
    return min(predict_mod.RECENT_SURE_BASE + predict_mod.RECENT_SURE_PER_SAME * same, predict_mod.RECENT_SURE_MAX)


if __name__ == "__main__":
    unittest.main()
