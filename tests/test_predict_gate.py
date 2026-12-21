"""Predicting a pick (ghost/predict.py) and the gate that decides ask or act and the shown order (ghost/gate.py). Fake model only."""
import collections, inspect, json, os, re, sys, threading, time, unittest
from tests.support import patient


from tests.support import Base, FakeModel, ANY_LINE, page, moment, fake_render, mock_fork_id
from ghost import blind, dials, gate as gate_mod, learn as learn_mod, llm, memory, predict as predict_mod, see
from ghost.state import State


class TestPredictAndGate(Base):
    def test_reason_is_one_plain_sentence_without_dashes_or_position(self):
        self.assertEqual(predict_mod.clean_reason("You like tight spacing — always. And more."), "You like tight spacing , always.")
        p = predict_mod.predict(moment(1, [1, 2, 3, 4]), "alpha", self.state)
        self.assertIn(p["line"], ("none",))
        self.assertLessEqual(p["sure"], 40)        # nothing on the sheet = never confident

    def test_a_reason_about_position_is_replaced(self):
        self.fake.predict = lambda prompt: {"pick": "K", "second": "R", "line": "none", "reason": "The user always takes the first option.", "sure": 80}
        p = predict_mod.predict(moment(1, [1, 2, 3, 4]), "alpha", self.state)
        self.assertNotIn("first", p["reason"])
        self.assertLessEqual(p["sure"], 40)

    def _record(self, project, rows):
        for i, (sure, right) in enumerate(rows):
            self.state.append_jsonl("record.jsonl", {"project": project, "sure": sure, "right": right, "pick_id": "R%d" % i,
                                                          "used": "line"})   # real rows always say what the call rested on; rows without it are skipped

    def _pred(self, sure, evidence=0.0):
        return {"pick": 0, "second": 1, "reason": "r", "sure": sure, "line": "none", "pick_id": "x", "project": "alpha", "descs": [],
                "evidence": evidence, "used": "line"}

    def test_no_fixed_count_constant_is_left(self):
        self.assertFalse(hasattr(gate_mod, "MIN_CALLS"))
        self.assertFalse(hasattr(dials, "MIN_PICKS") or hasattr(dials, "NO_FREE_CAP"))

    def test_with_no_evidence_it_never_acts_however_sure_the_model_says_it_is(self):
        self._record("alpha", [(95, True)] * 30)            # even a perfect record cannot make a call with nothing behind it act
        g = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(99, evidence=0))
        self.assertEqual((g["action"], g["show_n"], g["chance"]), ("ask", 4, 25))
        self.assertEqual(g["wanted_n"], gate_mod.WANT_MAX)  # it would like to show more than the window holds

    def test_acts_as_soon_as_the_evidence_is_enough_with_no_record_at_all(self):
        g = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(99, evidence=20))
        self.assertEqual((g["action"], g["show_n"], g["show"], g["wanted_n"]), ("act", 1, [0], 1))
        self.assertGreaterEqual(g["chance_low"], 70)

    def test_a_poor_record_holds_it_back(self):
        self._record("alpha", [(90, True), (90, False)] * 6)
        g = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(99, evidence=20))
        self.assertEqual(g["action"], "ask")
        self.assertIn("under 70", g["why"])

    def test_another_projects_record_does_not_count(self):
        self._record("beta", [(90, False)] * 12)
        g = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(99, evidence=20))
        self.assertEqual(g["action"], "act")

    def test_the_chance_rises_and_the_options_shown_fall_as_evidence_grows(self):
        seen = []
        for ev in (0, 0.5, 1, 2, 4, 8, 16, 32):
            g = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(95, evidence=ev))
            seen.append((g["chance"], g["show_n"], g["wanted_n"], g["action"]))
        chances = [c for c, _, _, _ in seen]
        self.assertEqual(chances, sorted(chances))
        self.assertEqual(len(set(chances)), len(chances))               # it moves every time
        shown = [k for _, k, _, _ in seen]
        self.assertEqual(shown, sorted(shown, reverse=True))
        self.assertEqual((shown[0], shown[-1]), (4, 1))
        self.assertIn(3, shown)
        self.assertIn(2, shown)

    def test_ask_shows_the_expected_pick_and_runner_up_among_the_options(self):
        p = self._pred(99, evidence=8)
        p.update(pick=2, second=3)
        g = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=p)
        self.assertEqual((g["action"], g["show"]), ("ask", [2, 3]))      # which two, not in what order
        self.assertEqual(sorted(g["display_order"]), [2, 3])

    def test_when_it_expects_him_torn_it_asks_with_the_top_two_even_when_it_could_act(self):
        p = dict(self._pred(90, evidence=40), used="dial", probs=[0.47, 0.45, 0.04, 0.04])
        g = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=p)
        self.assertTrue(g["torn_expected"])
        self.assertEqual((g["action"], g["show"]), ("ask", [0, 1]))


class TestPositionIsHiddenFromTheModel(Base):
    def test_options_are_listed_in_an_order_unrelated_to_the_shown_order(self):
        seen = set()
        for i in range(12):
            predict_mod.predict(moment(i, [1, 2, 3, 4]), "alpha", self.state)
            prompt = [pr for t, pr in self.fake.prompts if t == "predict:M%03d" % i][0]
            seen.add(tuple(d for _, d in FakeModel.dens(prompt)))
            self.assertNotIn("OPTION 1", prompt)                  # no shown-order numbers
        self.assertNotEqual(seen, {(1, 2, 3, 4)})
        self.assertGreater(len(seen), 3)

    def test_the_letters_mean_nothing_and_are_not_a_to_d(self):
        self.assertNotEqual(list(blind.LABELS), sorted(blind.LABELS))
        self.assertNotEqual(set(blind.LABELS), set("ABCD"))

    @ANY_LINE    # tests another mechanic; a fresh line may override here (the earned-record rule has its own tests)
    def test_answers_map_back_to_the_shown_index_whatever_the_letters(self):
        sh = memory.sheet(self.state)
        sh.add("You always go for the densest option.", "density", "dense")
        sh.save()
        for i in range(12):
            densities = [9, 1, 2, 3] if i % 2 else [1, 2, 3, 9]
            p = predict_mod.predict(moment(i, densities), "alpha", self.state)
            self.assertEqual(p["pick"], densities.index(9))

    def test_learn_uses_the_same_letters_as_predict_of_that_pick(self):
        m = moment(5, [2, 9, 4, 1])
        p = predict_mod.predict(m, "alpha", self.state)
        learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 15000, "signals": {"dwell_ms": [1, 1, 1, 1]}}, "alpha", self.state)
        lp = [pr for t, pr in self.fake.prompts if t.startswith("learn")][0]
        self.assertIn("OPTION %s" % blind.label_of(p["order"], 1), lp)
        self.assertNotIn("OPTION 2", lp)


class TestGateDisplayOrder(Base):
    def _pred(self, i, sure=80):
        return {"pick": 0, "second": 1, "reason": "r", "sure": sure, "line": "none", "pick_id": "G%d" % i, "project": "alpha", "descs": [],
                "evidence": 4}

    def test_expected_option_lands_on_every_position_equally_often(self):
        pos = collections.Counter()
        for i in range(39):
            g = gate_mod.gate(moment(i, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(i))
            self.assertEqual(g["show_n"], 3)
            self.assertEqual(sorted(g["display_order"]), g["show"])
            pos[g["display_order"].index(0)] += 1
        self.assertEqual(sorted(pos.values()), [13, 13, 13])

    def test_the_same_pick_gets_the_same_order_again_and_it_is_saved(self):
        a = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(1))["display_order"]
        b = gate_mod.gate(moment(1, [1, 2, 3, 4]), "alpha", self.state, prediction=self._pred(1))["display_order"]
        self.assertEqual(a, b)
        self.assertEqual(len(self.state.read_jsonl("shown.jsonl")), 1)

    def test_the_shown_order_is_recorded_with_the_pick(self):
        m = moment(1, [2, 9, 4, 1])
        g = gate_mod.gate(m, "alpha", self.state)
        learn_mod.learn(m, g["prediction"], {"chosen": 1, "ms_to_pick": 9000, "action": g["action"], "shown_order": g["display_order"]},
                        "alpha", self.state)
        self.assertEqual(self.state.read_jsonl("record.jsonl")[0]["shown_order"], g["display_order"])


class TestRotationIsPerProject(Base):
    def test_two_projects_taking_turns_each_get_an_even_spread(self):
        pos = {"alpha": collections.Counter(), "beta": collections.Counter()}
        for i in range(40):
            proj = "alpha" if i % 2 == 0 else "beta"
            pred = {"pick": 0, "second": 1, "reason": "r", "sure": 99, "line": "none", "pick_id": "R%d" % i, "project": proj, "descs": [], "evidence": 8}
            g = gate_mod.gate(moment(i, [1, 2, 3, 4], proj), proj, self.state, prediction=pred)
            self.assertEqual(g["show_n"], 2)
            pos[proj][g["display_order"].index(0)] += 1
        self.assertEqual(pos["alpha"], collections.Counter({0: 10, 1: 10}))
        self.assertEqual(pos["beta"], collections.Counter({0: 10, 1: 10}))

    def test_a_prediction_without_a_project_still_rotates_for_the_gate_project(self):
        pos = collections.Counter()
        for i in range(10):
            pred = {"pick": 0, "second": 1, "reason": "r", "sure": 99, "line": "none", "pick_id": "Q%d" % i, "descs": [], "evidence": 8}
            gate_mod.gate(moment(i, [1, 2, 3, 4]), "alpha", self.state, prediction=pred)
        for r in self.state.read_jsonl("shown.jsonl"):
            pos[r["predicted_position"]] += 1
        self.assertEqual(pos, collections.Counter({0: 5, 1: 5}))


class TestRotationWithNoProjectOnThePrediction(Base):
    def test_two_projects_taking_turns_with_no_project_on_the_prediction_each_get_an_even_spread(self):
        pos = {"alpha": collections.Counter(), "beta": collections.Counter()}
        for i in range(40):
            proj = "alpha" if i % 2 == 0 else "beta"
            pred = {"pick": 0, "second": 1, "reason": "r", "sure": 99, "line": "none", "pick_id": "N%d" % i, "descs": [], "evidence": 8}   # no "project"
            g = gate_mod.gate(moment(i, [1, 2, 3, 4], proj), proj, self.state, prediction=pred)
            pos[proj][g["display_order"].index(0)] += 1
        self.assertEqual(pos["alpha"], collections.Counter({0: 10, 1: 10}))
        self.assertEqual(pos["beta"], collections.Counter({0: 10, 1: 10}))


class TestLockAndSignatures(Base):
    def test_learn_inside_a_held_state_lock_does_not_deadlock(self):
        """undo calls learn while holding state.lock(); the lock is re-entrant inside one State, so learn's own lock must not wait on it."""
        m = moment(1, [2, 9, 4, 1])
        done = []

        def run():
            with self.state.lock():
                p = predict_mod.predict(m, "alpha", self.state)
                learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 9000, "action": "ask"}, "alpha", self.state)
                done.append(True)
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(patient(15))
        self.assertEqual(done, [True])
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 1)

    def test_predict_takes_the_pictures_it_is_handed_as_a_fourth_argument(self):
        self.assertEqual(list(inspect.signature(predict_mod.predict).parameters), ["moment", "project", "state", "descs"])
        m = moment(1, [2, 9, 4, 1])
        descs = ["A light page with density %d, a single column." % d for d in (2, 9, 4, 1)]
        p = predict_mod.predict(m, "alpha", self.state, descs)
        self.assertEqual(p["descs"], descs)
        self.assertNotIn("see", self.fake.calls)                                         # handed pictures: it never describes them again


class TestWaitBeforeTheWindow(Base):
    """The wait claims, proven by the ORDER of recorded events (start and end stamps), never by how long something took.
    Every fake records ("name", "start"|"end", stamp); stamps come from one counter, so the order is exact."""

    def setUp(self):
        super().setUp()
        from ghost import fork
        self.fork = fork
        self._early = fork.EARLY_WINDOW
        self.events = []
        self._n = 0
        self._lock = threading.Lock()

    def tearDown(self):
        self.fork.EARLY_WINDOW = self._early
        super().tearDown()

    def stamp(self, name, edge):
        with self._lock:
            self._n += 1
            self.events.append((name, edge, self._n))

    def at(self, name, edge, nth=0):
        return [e[2] for e in self.events if e[0] == name and e[1] == edge][nth]

    def wire(self, window_open=None):
        """Fakes that stamp their start and end. Drawing waits a moment so overlap (or its absence) is visible in the order."""
        def model(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            kind = tag.split(":")[0]
            self.stamp(kind, "start")
            try:
                if kind == "predict" and window_open is not None:
                    self.assertTrue(window_open.wait(patient(5)), "the prediction ran before the window opened")
                if kind == "see":
                    out = {}
                    for name in sorted(os.listdir(image_dir)):
                        with open(os.path.join(image_dir, name), "rb") as fh:
                            n = int(re.search(rb"DIVS=(\d+)", fh.read()).group(1))
                        out[name] = {"text": "A light page with density %d, a single column, short copy." % n, "dials": {"amount": min(4, n)}}
                    return json.dumps(out)
                return self.fake(system, prompt, cache_dir, tag, must_match, image_dir=image_dir, validate=validate)
            finally:
                self.stamp(kind, "end")
        llm.call = model

        def render(html_text, out_path):
            self.stamp("draw", "start")
            time.sleep(0.05)
            fake_render(html_text, out_path)
            self.stamp("draw", "end")
        see.render_png = render

    def files(self):
        paths = []
        for i, d in enumerate((1, 2, 3, 4)):
            p = os.path.join(self.tmp, "o%d.html" % i)
            with open(p, "w") as f:
                f.write(page(d))
            paths.append(p)
        return paths

    def window(self, opened=None):
        def run(mpath, timeout):
            self.stamp("window", "start")
            if opened is not None:
                opened.set()
            with open(mpath) as f:
                n = len(json.load(f)["options"])
            self.stamp("window", "end")
            return {"chosen": 0, "ms_to_pick": 900, "signals": {"dwell_ms": [1] * n}}
        return run

    def seed_acting_band(self):
        """Enough steady dial evidence on file (30 clicks from another project) that the cheap check's best case could act, so the full
        path runs. (A record alone no longer can: the record only ever pulls a claim down.)"""
        obs = [{"v": [0, 4], "c": 0, "w": 1.0, "p": "beta", "id": "b%d" % i} for i in range(40)]
        self.state.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 30, "learned": [], "dials": {"amount": obs}})

    def test_full_path_draws_every_option_at_once_then_one_picture_call_then_at_most_one_text_call_then_the_window(self):
        self.fork.EARLY_WINDOW = True
        self.seed_acting_band()
        ln = memory.lean(self.state, "alpha")
        ln.add("You go for airy pages on this project.", "density", "airy")       # a line in play: the model is asked once
        ln.get("P1").update(held=5.0, n_held=5)                                  # with a record that earns it the right to override
        ln.save()
        self.wire()
        self.fork.ask("alpha", "how dense", self.files(), self.state, runner=self.window(), spawner=lambda s, fid: None)
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertEqual(row["path"], "full")
        starts = [e[2] for e in self.events if e[:2] == ("draw", "start")]
        ends = [e[2] for e in self.events if e[:2] == ("draw", "end")]
        self.assertEqual(len(starts), 4)
        self.assertLess(max(starts), min(ends))                            # all 4 drawings were running at the same time
        self.assertEqual([e[0] for e in self.events if e[0] not in ("draw",) and e[1] == "start"], ["see", "predict", "window"])
        self.assertLess(self.at("see", "end"), self.at("predict", "start"))
        self.assertLess(self.at("predict", "end"), self.at("window", "start"))

    def test_full_path_when_the_dials_decide_makes_no_text_call_before_the_window(self):
        self.fork.EARLY_WINDOW = True
        self.seed_acting_band()
        obs = {"v": [0, 4], "c": 0, "w": 1.0, "p": "alpha"}
        self.state.write_json("lean/alpha.json", {"lines": [], "next": 1, "pick_no": 3, "learned": [],
                                                  "dials": {"amount": [dict(obs, id="w%d" % i) for i in range(3)]}})
        self.wire()
        self.fork.ask("alpha", "how dense", self.files(), self.state, runner=self.window(), spawner=lambda s, fid: None)
        starts = [e[0] for e in self.events if e[0] != "draw" and e[1] == "start"]
        self.assertEqual(starts[0], "see")
        self.assertNotIn("predict", starts)                     # the dials decided: no text call (it may act or ask: no window either way first)

    def test_early_path_opens_the_window_before_any_model_call_and_the_prediction_is_done_before_the_learn(self):
        self.fork.EARLY_WINDOW = True                         # no record: no level of sure can act, so it asks at once
        opened = threading.Event()
        self.wire(window_open=opened)                         # the predict call blocks until the window has opened
        out = self.fork.ask("alpha", "how dense", self.files(), self.state, runner=self.window(opened))   # learn inline
        row = [r for r in self.state.read_jsonl("forks.jsonl") if r.get("event") == "fork"][-1]
        self.assertEqual(row["path"], "early")
        self.assertLess(self.at("window", "start"), self.at("see", "end"))  # the user was looking before the brain had even seen the options
        self.assertLess(self.at("predict", "end"), self.at("learn", "start"))   # the prediction was finished before the user's click was learned
        self.assertIsNotNone(row["prediction"])
        self.assertIsInstance(out["sure"], int)
        rec = self.state.read_jsonl("record.jsonl")[-1]
        self.assertEqual(rec["predicted"], row["prediction"]["pick"])      # the click is scored against the prediction made while the user looked
        shown = self.state.read_jsonl("shown.jsonl")
        self.assertEqual(len(shown), 1)                                    # the gate found the early order and did not draw another
        self.assertEqual(shown[0]["display_order"], row["shown_order"])

    def test_early_path_order_is_drawn_before_the_prediction_and_does_not_depend_on_it(self):
        self.fork.EARLY_WINDOW = True
        self.wire()
        orders = []
        for guess in (0, 3):
            def p(moment, project, state, descs=None, guess=guess):
                return {"pick": guess, "second": None, "reason": "x", "sure": 30, "line": "none", "used": "guess", "dial": None,
                        "pick_id": moment["pick_id"], "project": project, "descs": descs, "order": [0, 1, 2, 3]}
            real, predict_mod.predict = predict_mod.predict, p
            try:
                with mock_fork_id(self.fork, "fSAME"):
                    st = State(os.path.join(self.tmp, "s%d" % guess, "ghost_state"))
                    self.fork.ask("alpha", "q", self.files(), st, runner=self.window(), spawner=lambda s, fid: None)
                orders.append(st.read_jsonl("shown.jsonl")[0]["display_order"])
            finally:
                predict_mod.predict = real
        self.assertEqual(orders[0], orders[1])                             # a different guess never moves the cards

    def test_a_failed_background_prediction_still_saves_his_pick(self):
        self.fork.EARLY_WINDOW = True
        self.wire()

        def boom(*a, **k):
            raise RuntimeError("model down")
        real, predict_mod.predict = predict_mod.predict, boom
        try:
            out = self.fork.ask("alpha", "q", self.files(), self.state, runner=self.window(), spawner=lambda s, fid: None)
        finally:
            predict_mod.predict = real
        self.assertIn("prediction failed", out["why"])
        self.assertEqual(len(os.listdir(self.state.path("pending"))), 1)   # the user's click is saved for the learn


if __name__ == "__main__":
    unittest.main()
