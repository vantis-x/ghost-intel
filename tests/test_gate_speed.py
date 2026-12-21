"""Gate speed and safety: act sooner for a consistent person, never for a random clicker. Made-up users only: PRACTICE, NOT A RESULT.
Run: python3 -m unittest tests.test_gate_speed -q   (no window, no model, temp state only)"""
import os, random, shutil, subprocess, sys, tempfile, unittest


from tests.support import HermeticCase
from tests import seed_sim as sim
from ghost import dials, fork, gate, memory, seed as seed_mod
from ghost.state import State


def vec(**kw):
    return dict({n: None for n in dials.NAMES}, **kw)


def obs(v, c, i, p="p"):
    return {"v": v, "c": c, "w": 1.0, "p": p, "id": "x%s" % i}


class Tmp(HermeticCase):
    def setUp(self):
        super().setUp()
        self.state = State(os.path.join(self.tmp, "ghost_state"))

    def put(self, project, per_dial):
        ln = memory.lean(self.state, project)
        ln.dials = per_dial
        ln.save()


class TestCalibrate(HermeticCase):
    def test_a_low_skill_never_lets_the_runner_up_win(self):
        post = [0.0] * len(dials.GRID)
        post[dials.GRID.index(3.0)] = 1.0
        values = [0, 4, 1, 4]
        pr = dials._predictive(post, values, lapse=0.0)
        out = dials.calibrate(pr, values, 0.26)
        self.assertIn(max(range(4), key=lambda i: out[i]), (1, 3))

    def test_b_one_click_at_four_picks_the_four(self):
        ev = [(obs([4, 0], 0, 1), 1.0)]
        post = dials.belief(ev)
        pr = dials._predictive(post, [4, 2, 0], lapse=0.0)
        out = dials.calibrate(pr, [4, 2, 0], 0.3)
        self.assertEqual(max(range(3), key=lambda i: out[i]), 0)

    def test_c_calibrate_never_changes_which_option_ranks_first(self):
        rng = random.Random(3)
        for _ in range(300):
            n = rng.choice((2, 3, 4))
            values = [rng.randint(0, 4) for _ in range(n)]
            if len(set(values)) < 2:
                continue
            pr = [rng.random() + 0.01 for _ in range(n)]
            t = sum(pr)
            pr = [x / t for x in pr]
            sk = rng.uniform(0.01, 1.0)
            out = dials.calibrate(pr, values, sk)
            self.assertEqual(max(range(n), key=lambda i: pr[i]), max(range(n), key=lambda i: out[i]))
            self.assertAlmostEqual(sum(out), 1.0, places=6)

    def test_an_option_with_no_place_on_the_dial_does_not_crash(self):
        out = dials.calibrate([0.5, 0.3, 0.2], [None, 1, 3], 0.5)
        self.assertEqual(len(out), 3)


class TestPicksCountOnce(HermeticCase):
    def test_three_dials_on_the_same_twelve_picks_say_what_one_dial_says(self):
        rng = random.Random(5)
        o = []
        for i in range(12):
            a = rng.randint(0, 4)
            b = rng.choice([x for x in range(5) if x != a])
            o.append(obs([a, b], rng.randint(0, 1), i))
        one = dials.view([vec(roundness=0), vec(roundness=4)], {}, {"roundness": o}, "p")
        three = dials.view([vec(roundness=0, color=0, roominess=0), vec(roundness=4, color=4, roominess=4)], {},
                           {d: o for d in ("roundness", "color", "roominess")}, "p")
        if one["opinion"] and three["opinion"]:
            self.assertEqual(one["sure"], three["sure"])
        self.assertEqual(three.get("dials") and three["dials"][0]["picks_all"], 12.0 if three["opinion"] else None)


class TestTie(HermeticCase):
    def test_a_tie_is_reported_and_not_decided_by_file_position(self):
        picks = set()
        # two options with the same rating on the dial that decides, a third far away
        for k in range(20):
            far = 0 if k % 2 else 4
            v = [vec(roundness=far, color=k % 5), vec(roundness=2, color=(k * 3) % 5), vec(roundness=2, color=(k * 3) % 5)]
            r = dials.view(v, {}, {"roundness": [obs([0, 2, 4], 1, i) for i in range(6)] + [obs([4, 2, 0], 1, 9)]}, "p")
            if r["opinion"] and r.get("tie"):
                picks.add(r["pick"])
                self.assertIn(r["pick"], (1, 2))
        self.assertTrue(picks, "the set-up never produced a tie")
        self.assertEqual(picks, {1, 2}, "ties must not always go to the lowest file index")


class TestPreCheckIsAnUpperBound(Tmp):
    def test_best_case_never_below_the_full_gate(self):
        rng = random.Random(11)
        worse = 0
        for trial in range(60):
            project = "p%d" % trial
            n = rng.choice((2, 3, 4))
            per = {}
            for d in rng.sample(sorted(dials.NAMES)[:6], rng.randint(1, 3)):
                per[d] = []
                for i in range(rng.randint(2, 14)):
                    a = rng.randint(0, 4)
                    b = rng.choice([x for x in range(5) if x != a])
                    per[d].append(obs([a, b], rng.randint(0, 1) if trial % 2 else 0, "%s%d" % (d, i), project))
            self.put(project, per)
            ln, sh = memory.lean(self.state, project), memory.sheet(self.state)
            on = rng.sample(sorted(per), 1)
            vecs = [vec(**{d: rng.randint(0, 4) for d in on}) for _ in range(n)]
            dv = dials.view(vecs, sh.dials, ln.dials, project)
            bc = dials.best_case(sh.dials, ln.dials, project, n)
            if not dv["opinion"]:
                continue
            self.assertIsNotNone(bc)
            full = gate.estimate({"used": "dial", "pick": dv["pick"], "second": None, "probs": dv["probs"], "sure": dv["sure"],
                                  "evidence": dv["evidence"], "dial_view": {"dials": dv["dials"]}}, n, self.state, project)
            top = gate.estimate({"used": "dial", "pick": 0, "second": None, "probs": None, "sure": bc["sure"], "evidence": bc["evidence"],
                                 "picks": bc["picks"], "upper_bound": True}, n, self.state, project)
            if top["low"] + 1e-9 < full["low"]:
                worse += 1
        self.assertEqual(worse, 0)

    def test_a_strong_dial_that_is_out_of_play_does_not_hide_a_pair_that_is_in_play(self):
        # every click moved color; half also moved roundness, the other half roominess (4 clicks each). The fork differs on roundness and
        # roominess only: color is out of play. On the old code the real gate said chance 99, low 71 and the pre-check said best case 96, low 69.
        # (Since the picks count at most their evidence, the real low is lower now; the pre-check must still never be under it.)
        per = {"color": [], "roundness": [], "roominess": []}
        for i in range(8):
            per["color"].append(obs([0, 4], 0, i))
            per["roundness" if i < 4 else "roominess"].append(obs([0, 4], 0, i))
        self.put("p", per)
        ln, sh = memory.lean(self.state, "p"), memory.sheet(self.state)
        dv = dials.view([vec(roundness=0, roominess=0), vec(roundness=4, roominess=4)], sh.dials, ln.dials, "p")
        full = gate.estimate(_pred_from_view(dv, 2), 2, self.state, "p")
        bc = dials.best_case(sh.dials, ln.dials, "p", 2)
        top = gate.estimate({"used": "dial", "pick": 0, "second": None, "probs": None, "sure": bc["sure"], "evidence": bc["evidence"],
                             "picks": bc["picks"], "upper_bound": True}, 2, self.state, "p")
        self.assertEqual(round(100 * full["chance"]), 99)
        self.assertGreaterEqual(top["chance"], full["chance"])
        self.assertGreaterEqual(top["low"], full["low"])
        m = {"pick_id": "q", "project": "p", "options": ["<html>a</html>", "<html>b</html>"], "question": "which card"}
        self.assertTrue(fork.might_act(m, "p", self.state)[0])

    def test_five_thousand_random_cases_the_pre_check_is_never_below_the_gate(self):
        rng = random.Random(11)
        names = sorted(dials.NAMES)[:6]
        worse, tried = [], 0
        for t in range(5000):
            n = rng.choice((2, 3, 4))
            ds = rng.sample(names, rng.randint(1, 4))
            per = {d: [] for d in ds}
            ideal = {d: rng.uniform(0, 4) for d in ds}
            cons = rng.uniform(0.75, 1.0)
            for i in range(rng.randint(8, 60)):
                k = rng.randint(2, 4)
                sub = rng.sample(ds, rng.randint(1, len(ds)))
                vs = {d: [rng.randint(0, 4) for _ in range(k)] for d in sub}
                if rng.random() < cons:
                    c = min(range(k), key=lambda j: sum((vs[d][j] - ideal[d]) ** 2 for d in sub))
                else:
                    c = rng.randrange(k)
                w = rng.choice([1.0, 1.0, 0.5, 0.2])
                for d in sub:
                    if len(set(vs[d])) > 1:
                        per[d].append({"v": vs[d], "c": c, "w": w, "p": "p", "id": "c%d" % i})
            per = {d: o for d, o in per.items() if o}
            if not per:
                continue
            on = rng.sample(sorted(per), rng.randint(1, len(per)))
            vecs = [vec(**{d: rng.randint(0, 4) for d in on}) for _ in range(n)]
            dv = dials.view(vecs, {}, per, "p")
            if not dv["opinion"] or not dv.get("live_evidence"):
                continue
            bc = dials.best_case({}, per, "p", n)
            tried += 1
            full = gate.estimate(_pred_from_view(dv, n), n, self.state, "p")
            if bc is None:
                worse.append((t, "no best case", full["low"]))
                continue
            top = gate.estimate({"used": "dial", "pick": 0, "second": None, "probs": None, "sure": bc["sure"], "evidence": bc["evidence"],
                                 "picks": bc["picks"], "upper_bound": True}, n, self.state, "p")
            if top["low"] + 1e-9 < full["low"] or top["chance"] + 1e-9 < full["chance"]:
                worse.append((t, n, sorted(per), on, round(full["low"], 3), round(top["low"], 3)))
        self.assertGreater(tried, 2000)
        self.assertEqual(worse, [], "pre-check below the gate in %d of %d: %s" % (len(worse), tried, worse[:3]))

    def test_unrated_options_with_strong_evidence_are_not_called_cannot_clear(self):
        per = {"roundness": [obs([0, 4], 0, i) for i in range(30)]}
        self.put("p", per)
        m = {"pick_id": "q1", "project": "p", "options": ["<html>a</html>", "<html>b</html>"], "question": "which card"}
        might, best, why = fork.might_act(m, "p", self.state)
        self.assertTrue(might, why)


def _pred_from_view(dv, n):
    """The prediction the gate sees for a dial call, built from dials.view the way ghost/predict.py builds it."""
    order = sorted(range(n), key=lambda i: -dv["probs"][i])
    return {"used": "dial", "pick": dv["pick"], "second": next(i for i in order if i != dv["pick"]), "probs": dv["probs"], "sure": dv["sure"],
            "evidence": dv["evidence"], "live_evidence": dv["live_evidence"], "tie": dv.get("tie"), "dial_view": {"dials": dv["dials"]}}


def light_random_user(seed, n, forks, state):
    """A made-up user who clicks at random, run straight through dials.view and the gate's estimate (no window, no fork.ask, no disk
    beyond the empty record). -> how many of the forks the gate would ACT on. The record is empty here: it can only pull a claim down."""
    rng = random.Random(seed)
    per = {}
    acts = 0
    for f in range(forks):
        on = rng.sample(["color", "roundness", "roominess"], rng.choice((1, 2, 3)))
        vecs = [vec(**dict({d: rng.randint(0, 4) for d in on}, decoration=rng.randint(0, 4))) for _ in range(n)]
        dv = dials.view(vecs, {}, per, "p")
        if dv["opinion"] and dv.get("live_evidence"):
            pred = _pred_from_view(dv, n)
            e = gate.estimate(pred, n, state, "p")
            if e["low"] >= gate.NEED and not (e["torn_expected"] and e["low"] < gate.TORN_NEED):
                acts += 1
        chosen = rng.randrange(n)
        for d, o in dials.observations(vecs, None, chosen, 1.0, "p", "f%d" % f).items():
            rows = per.setdefault(d, [])
            rows.append(o)
            dials.trim_rows(rows, dials.LEAN_OBS_MAX)
    return acts


class TestRandomClickersCannotAct(Tmp):
    """Defect 1: the picks behind a claim were the largest count of ANY dial in play, so a dial that carries almost none of the call
    propped up a lucky run on another. The picks now count by how much each dial carries the call."""

    def _lucky_run_with_a_useless_dial(self):
        # color: 8 picks the user always put on the calmer option (skill near the top, from 8 picks only); decoration: 20 picks, close to random.
        rng = random.Random(3)
        color = [obs([rng.choice([0, 1]), rng.choice([3, 4])], 0, "c%d" % i) for i in range(8)]
        deco = [obs([rng.randint(0, 4), rng.randint(0, 4)], rng.randint(0, 1), "d%d" % i) for i in range(20)]
        return {"color": color, "decoration": deco}

    def test_a_lucky_run_on_one_dial_is_not_propped_up_by_another_dials_useless_picks(self):
        per = self._lucky_run_with_a_useless_dial()
        v = [vec(color=0, decoration=1), vec(color=4, decoration=3)]
        dv = dials.view(v, {}, per, "p")
        self.assertTrue(dv["opinion"])
        alone = dials.view([vec(color=0), vec(color=4)], {}, {"color": per["color"]}, "p")
        both = gate.estimate(_pred_from_view(dv, 2), 2, self.state, "p")
        only = gate.estimate(_pred_from_view(alone, 2), 2, self.state, "p")
        self.assertLessEqual(both["low"], only["low"] + 0.02, "a useless dial must not lift the bound above color's own 8 picks")
        self.assertLess(both["low"], gate.NEED)
        self.assertLessEqual(dv["dials"][0]["picks_claim"], 8 + 0.25 * 20)        # about color's own 8, never the 28 of both
        self.assertEqual(dv["dials"][0]["picks_all"], 28.0)                       # the union is still reported

    def test_a_save_without_the_new_count_is_not_trusted_with_every_dials_picks(self):
        dv = dials.view([vec(color=0, decoration=1), vec(color=4, decoration=3)], {}, self._lucky_run_with_a_useless_dial(), "p")
        old = _pred_from_view(dv, 2)
        old["dial_view"] = {"dials": [{k: v for k, v in d.items() if k != "picks_claim"} for d in dv["dials"]]}
        self.assertLessEqual(gate._claim_picks(old, 5.0), max(d["picks"] for d in dv["dials"]))

    def test_six_hundred_random_users_at_two_options_never_act(self):
        acts = [sd for sd in range(1, 601) if light_random_user(sd, 2, 60, self.state)]
        self.assertEqual(acts, [], "random clickers acted (user seeds): %s" % acts[:10])

    def test_random_users_at_three_and_four_options_never_act(self):
        for n in (3, 4):
            acts = [sd for sd in range(1, 201) if light_random_user(sd, n, 60, self.state)]
            self.assertEqual(acts, [], "n=%d random clickers acted (user seeds): %s" % (n, acts[:10]))

    def test_a_consistent_user_still_gets_the_same_weight_on_the_dials_that_carry_the_call(self):
        # three dials built on the same 12 clicks, all agreeing: the weighted count is the 12 picks, not less
        rng = random.Random(5)
        o = []
        for i in range(12):
            a = rng.randint(0, 4)
            o.append(obs([a, rng.choice([x for x in range(5) if x != a])], rng.randint(0, 1), i))
        v = dials.view([vec(roundness=0, color=0, roominess=0), vec(roundness=4, color=4, roominess=4)], {},
                       {d: o for d in ("roundness", "color", "roominess")}, "p")
        if v["opinion"]:
            self.assertAlmostEqual(v["dials"][0]["picks_claim"], 12.0, places=1)


class TestSeedPicksCountOnce(HermeticCase):
    def test_one_change_that_moved_three_dials_is_one_change(self):
        tmp = tempfile.mkdtemp(prefix="seed-once-", dir=self.tmp)
        try:
            run = lambda *a: subprocess.run(["git", "-C", tmp] + list(a), check=True, capture_output=True,
                                            env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
            run("init", "-q")
            for text, msg in ((".card { border-radius: 16px; padding: 8px; color: #ff0000; }\n", "start"),
                              (".card { border-radius: 2px; padding: 40px; color: #888888; }\n", "quieter, squarer, airier")):
                with open(os.path.join(tmp, "a.css"), "w") as f:
                    f.write(text)
                run("add", "a.css")
                run("commit", "-qm", msg)
            items, _ = seed_mod.git_items(tmp, 100)
            moved = {it["dial"] for it in items}
            self.assertGreaterEqual(len(moved), 3, "the set-up must move at least three dials: %s" % moved)
            self.assertEqual(len({it["id"] for it in items}), 1, "one commit in one file is one pick, whatever number of dials it moved")
            lines = seed_mod.history_lines(items, "p")                     # and it is never a vote: at most a plain context line
            self.assertTrue(all("w" not in it for it in items) and all(set(l) >= {"text", "src", "project"} for l in lines))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestReasonText(HermeticCase):
    def test_reason_names_a_dial_only_when_the_pick_holds_its_top_share(self):
        rng = random.Random(2)
        for _ in range(200):
            n = rng.choice((2, 3))
            names = rng.sample(["roundness", "color", "roominess"], 2)
            per = {d: [obs([rng.randint(0, 4), rng.randint(0, 4)], rng.randint(0, 1), "%s%d" % (d, i)) for i in range(6)] for d in names}
            v = [vec(**{d: rng.randint(0, 4) for d in names}) for _ in range(n)]
            r = dials.view(v, {}, per, "p")
            if not r["opinion"]:
                continue
            if not r.get("together"):
                d = next(x for x in r["dials"] if x["dial"] == r["dial"])
                self.assertGreaterEqual(d["probs"][r["pick"]], max(d["probs"]) - 1e-9)


class TestConflictLowersChance(Tmp):
    def test_a_line_and_the_dials_pulling_apart_lowers_the_chance(self):
        pred = {"used": "dial", "pick": 0, "second": 1, "probs": [0.9, 0.1], "sure": 90, "evidence": 10.0, "picks": 10}
        a = gate.estimate(pred, 2, self.state, "p")
        b = gate.estimate(dict(pred, conflict={"line": "P1"}), 2, self.state, "p")
        self.assertLess(b["chance"], a["chance"])
        # gate.estimate reads pred["conflict"]: halfway back to a coin flip (CONFLICT), exactly
        self.assertAlmostEqual(b["claim"], 0.5 + (a["claim"] - 0.5) * gate.CONFLICT, places=6)


class TestEarnedCountsClicks(HermeticCase):
    def test_earned_and_can_replace_agree_on_clicks(self):
        from ghost import predict
        half_weight_breaks = {"held": 1.0, "broke": 0.5, "n_held": 1, "n_broke": 2}      # more breaking clicks than held, but less broke WEIGHT
        self.assertFalse(predict.earned(half_weight_breaks))
        self.assertTrue(memory.can_replace(dict(half_weight_breaks, n_broke=memory.REPLACE_MIN_BREAKS + 1)))
        self.assertTrue(predict.earned({"held": 0.5, "broke": 1.0, "n_held": 3, "n_broke": 1}))


class TestSims(HermeticCase):
    """Made-up users through the real fork.ask with a stubbed model (tests/seed_sim.py). Repeatable: ids are injected."""

    def _run(self, **kw):
        counter = iter(range(10 ** 7))
        saved = fork.new_fork_id
        fork.new_fork_id = lambda: "t-%d" % next(counter)
        try:
            return sim.run(root=self.tmp, **kw)[0]
        finally:
            fork.new_fork_id = saved

    def test_thirty_random_clickers_mixed_option_counts_never_act(self):
        saved = sim.make_fork

        def mixed(rng, i, lopsided=False, two=False):
            n = rng.choice((2, 3, 4))
            on = rng.sample(sorted(sim.HABITS), rng.choice((1, 2, 3)))
            if rng.random() < 0.4:                      # correlated: every dial moves together
                xs = [rng.randint(0, 4) for _ in range(n)]
                return [dict({d: x for d in on}, **{sim.NOISE_DIAL: rng.randint(0, 4)}) for x in xs]
            return [dict({d: rng.randint(0, 4) for d in on}, **{sim.NOISE_DIAL: rng.randint(0, 4)}) for _ in range(n)]
        sim.make_fork = mixed
        try:
            acts = 0
            for sd in range(1, 31):
                rows = self._run(forks=60, random_user=True, rng_seed=sd)
                acts += sum(1 for r in rows if r["action"] == "act")
            self.assertEqual(acts, 0)
        finally:
            sim.make_fork = saved

    def test_a_consistent_user_gets_acts_by_fork_50_and_they_are_mostly_right(self):
        firsts, acts, right = [], 0, 0
        for sd in range(1, 11):
            rows = self._run(forks=60, rng_seed=sd)
            a = [r for r in rows if r["action"] == "act"]
            acts += len(a)
            right += sum(1 for r in a if r["right"])
            if a:
                firsts.append(a[0]["fork"])
        self.assertGreaterEqual(len(firsts), 7, "at least 7 of 10 consistent users must act within 60 forks (old code: about half never act)")
        self.assertLessEqual(sorted(firsts)[len(firsts) // 2], 46)       # old code: 45 to 51; 36 before the pick count was weighted by what carries the call (the fix for random clickers costs a few forks)
        self.assertGreaterEqual(right, 0.9 * acts)

    def test_a_history_seed_alone_never_acts(self):
        rows = self._run(forks=40, seeded=True, random_user=True, rng_seed=11)
        self.assertEqual(sum(1 for r in rows if r["action"] == "act"), 0)

    def test_the_least_sure_call_still_shows_the_most_options(self):
        tmp = tempfile.mkdtemp(prefix="gs-", dir=self.tmp)
        st = State(os.path.join(tmp, "ghost_state"))
        try:
            lo = gate.estimate({"used": "guess", "pick": 0, "second": 1, "sure": 30, "evidence": 0.0, "probs": None}, 4, st, "p")
            hi = gate.estimate({"used": "dial", "pick": 0, "second": 1, "sure": 90, "evidence": 12.0, "picks": 12,
                                "probs": [0.9, 0.04, 0.03, 0.03]}, 4, st, "p")
            self.assertGreaterEqual(lo["wanted_n"], hi["wanted_n"])
            self.assertGreaterEqual(lo["wanted_n"], 4)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestWoundsGateSide(Tmp):
    """Four wounds, gate side. Made-up numbers only: PRACTICE, NOT A RESULT."""

    def _record(self, rows):
        for r in rows:
            self.state.append_jsonl("record.jsonl", dict({"project": "p", "n": 2}, **r))

    def test_2_rows_with_no_used_do_not_count_in_the_record(self):
        self._record([{"pick_id": "o%d" % i, "sure": 85, "right": False} for i in range(14)])      # from before the dials existed
        kw, real, calls, right = gate.record_check(self.state, "p", gate.lift(0.85, 2))
        self.assertEqual(kw, 0.0)

    def test_2b_old_failures_fade_the_newest_calls_count_most(self):
        old_bad = [{"pick_id": "b%d" % i, "sure": 85, "right": False, "used": "dial", "evidence": 5.0} for i in range(19)]
        new_good = [{"pick_id": "g%d" % i, "sure": 85, "right": True, "used": "dial", "evidence": 5.0} for i in range(19)]
        self._record(old_bad + new_good)
        recent_good = gate.record_check(self.state, "p", gate.lift(0.85, 2))[1]
        os.remove(self.state.path("record.jsonl"))
        self._record(new_good + old_bad)
        recent_bad = gate.record_check(self.state, "p", gate.lift(0.85, 2))[1]
        self.assertGreater(recent_good, recent_bad + 0.2, "the same calls, newest last, must weigh more than the same calls, newest first")

    def test_2c_the_record_still_only_pulls_a_claim_down(self):
        self._record([{"pick_id": "g%d" % i, "sure": 85, "right": True, "used": "dial", "evidence": 5.0} for i in range(40)])
        pred = {"used": "dial", "pick": 0, "second": 1, "sure": 85, "evidence": 5.0, "picks": 20, "probs": [0.85, 0.15]}
        with_record = gate.estimate(pred, 2, self.state, "p")
        empty = gate.estimate(pred, 2, State(os.path.join(self.tmp, "empty")), "p")
        self.assertLessEqual(with_record["chance"], empty["chance"] + 1e-9)

    def test_3_the_recent_route_is_shrunk_once(self):
        # 12 of 12 same-kind picks: predict.py already capped sure at 85 by that count. The gate must not shrink by the count again.
        pred = {"used": "recent", "pick": 0, "second": 1, "sure": 85, "evidence": 12.0, "recent_same": 12, "probs": None}
        e = gate.estimate(pred, 2, self.state, "p")
        self.assertAlmostEqual(e["chance"], 0.85, places=2)
        self.assertAlmostEqual(e["low"], gate.wilson_lower(e["chance"] * 12, 12), places=6)


if __name__ == "__main__":
    unittest.main()
