"""Brain: a leaning per KIND of thing (ghost/dials.py levels), backing off to a learned group of kinds, then to the user in general.
Made-up users only; no model calls."""
import os, random, sys, unittest


from tests.support import HermeticCase
from ghost import dials as D, gate as G, links

P = "p"


class Empty:
    def read_jsonl(self, *a):
        return []

    def read_json(self, rel, default=None):
        return default


def vec(**kw):
    return {n: kw.get(n) for n in D.NAMES}


def row(i, kind, lo, hi, chose_hi, dial="decoration"):
    """One stored pick on one dial: two options at lo and hi, the user took the high one (or the low one)."""
    o = {"v": [lo, hi], "c": 1 if chose_hi else 0, "w": 1.0, "p": P, "id": "r%d" % i}
    if kind:
        o["k"] = kind
    return o


def ask(rows, kind, lo=0, hi=3, dial="decoration"):
    vs = [vec(**{dial: lo}), vec(**{dial: hi})]
    return D.view(vs, {}, {dial: rows}, P, kind=kind)


EXPLAIN = ("empty state", "message", "headline")       # made-up user: decorated where things are explained ...
DENSE = ("table", "button", "list")                    # ... plain where things are dense


def flip_user_rows(rounds):
    rows, i = [], 0
    for _ in range(rounds):
        for k in EXPLAIN + DENSE:
            rows.append(row(i, k, 0, 3, k in EXPLAIN))
            i += 1
    return rows


class KindLevels(HermeticCase):
    def test_flip_user_is_right_on_both_kinds_by_the_third_time_each_appears(self):
        for kind in EXPLAIN + DENSE:
            rows = flip_user_rows(2)                       # each kind has appeared twice (all kinds, interleaved)
            v = ask(rows, kind)
            self.assertTrue(v["opinion"], kind)
            self.assertEqual(v["pick"], 1 if kind in EXPLAIN else 0, kind)

    def test_without_a_kind_the_same_history_averages_to_the_middle(self):
        rows = flip_user_rows(2)
        old = ask(rows, None)
        right = {k: (ask(rows, None)["pick"] == (1 if k in EXPLAIN else 0)) if old["opinion"] else False for k in EXPLAIN + DENSE}
        self.assertFalse(all(right.values()))              # the old way cannot be right on both sides
        self.assertTrue(not old["opinion"] or old["sure"] < 70)

    def test_the_kind_level_earns_a_real_sure_where_the_overall_dial_is_dropped(self):
        rows = flip_user_rows(4)
        self.assertFalse(ask(rows, None)["opinion"] and ask(rows, None)["sure"] >= 70)
        v = ask(rows, "table")
        self.assertGreaterEqual(v["sure"], 70)
        self.assertEqual(v["dials"][0]["level"] in ("kind", "group"), True)

    def test_a_user_who_is_the_same_everywhere_is_not_hurt(self):
        rows = [row(i, k, 0, 3, True) for i, k in enumerate(EXPLAIN + DENSE + EXPLAIN + DENSE + EXPLAIN + DENSE)]
        base = ask(rows, None)
        for kind in EXPLAIN + DENSE:
            v = ask(rows, kind)
            self.assertEqual(v["pick"], base["pick"])
            self.assertGreaterEqual(v["sure"], base["sure"] - 3)

    def test_no_kind_or_untagged_rows_is_exactly_the_old_answer(self):
        untagged = [row(i, None, 0, 3, i % 3 != 0) for i in range(9)]
        a, b = ask(untagged, None), ask(untagged, "table")
        for key in ("pick", "probs", "sure", "raw_sure", "evidence"):
            self.assertEqual(a[key], b[key], key)

    def test_split_evidence_in_the_kind_falls_back_never_to_a_tie(self):
        rows = [row(i, "table", 0, 3, True) for i in range(6)]                       # overall: decorated, 6 of 6
        rows += [row(10, "button", 0, 3, True), row(11, "button", 0, 3, False)]       # this kind: one each way
        v = ask(rows, "button")
        self.assertTrue(v["opinion"])
        self.assertEqual(v["pick"], 1)
        self.assertGreater(v["probs"][1] - v["probs"][0], 0.05)                       # a lean, not a tie
        self.assertEqual(v["pick"], ask(rows, None)["pick"])

    def test_a_kind_with_no_picks_uses_overall(self):
        rows = [row(i, "table", 0, 3, True) for i in range(6)]
        v = ask(rows, "nav")
        self.assertEqual(v["pick"], 1)
        self.assertEqual(v["sure"], ask(rows, None)["sure"])

    def test_one_pick_in_a_kind_cannot_override_five_agreeing_picks_overall(self):
        rows = [row(i, "table", 0, 3, True) for i in range(5)] + [row(9, "button", 0, 3, False)]
        v = ask(rows, "button")
        self.assertEqual(v["pick"], 1)

    def test_groups_are_learned_from_agreement_not_listed(self):
        # kinds the code has never heard of group by what the user does: a, b lean decorated, c leans plain
        rows = []
        for i in range(3):
            rows += [row(10 * i, "alpha", 0, 3, True), row(10 * i + 1, "beta", 0, 3, True), row(10 * i + 2, "gamma", 0, 3, False)]
        names = {l[0] for l in D.levels([(o, 1.0) for o in rows], "alpha")}
        self.assertEqual(names, {"kind", "group", "all"})
        pool = next(r for n, r, _ in D.levels([(o, 1.0) for o in rows], "alpha") if n == "group")
        self.assertEqual({o["k"] for o, _ in pool}, {"alpha", "beta"})                # gamma disagrees: not pooled

    def test_one_pick_in_a_kind_is_never_pooled(self):
        rows = [row(i, "table", 0, 3, True) for i in range(6)] + [row(9, "button", 0, 3, True)]
        names = [l[0] for l in D.levels([(o, 1.0) for o in rows], "button")]
        self.assertNotIn("group", names)

    def test_a_new_kind_with_two_picks_borrows_from_kinds_that_agree(self):
        rows = flip_user_rows(3) + [row(100, "tooltip", 0, 3, True), row(101, "tooltip", 0, 3, True)]
        self.assertEqual(ask(rows, "tooltip")["pick"], 1)


class Bounded(HermeticCase):
    def test_rows_stay_under_the_cap_after_200_picks_and_a_rare_kind_survives(self):
        rows = [row(0, "rare", 0, 3, True), row(1, "rare", 0, 3, True)]
        for i in range(2, 200):
            rows.append(row(i, "table" if i % 2 else "button", 0, 3, i % 3 == 0))
            D.trim_rows(rows, D.LEAN_OBS_MAX)
        self.assertLessEqual(len(rows), D.LEAN_OBS_MAX)
        self.assertEqual(sum(1 for r in rows if r["k"] == "rare"), 2)

    def test_with_one_kind_the_oldest_leaves_first_as_before(self):
        rows = [row(i, "table", 0, 3, True) for i in range(30)]
        D.trim_rows(rows, 20)
        self.assertEqual([r["id"] for r in rows], ["r%d" % i for i in range(10, 30)])

    def test_the_number_of_kinds_is_the_fixed_word_list(self):
        self.assertLessEqual(len(links.THINGS), 16)

    def test_memory_add_dial_click_uses_the_trim(self):
        from ghost import memory
        m = memory.Memory.__new__(memory.Memory)
        m.dials = {}
        for i in range(200):
            m.add_dial_click("decoration", row(i, "table" if i % 7 else "list", 0, 3, True), 20)
        self.assertEqual(len(m.dials["decoration"]), 20)


class RandomClickersStillNeverAct(HermeticCase):
    def test_thirty_random_clickers_over_many_kinds_zero_acts(self):
        kinds = [t[0] for t in links.THINGS][:8]
        acts = 0
        for sd in range(1, 31):
            rng = random.Random(sd)
            rows = []
            for i in range(40):
                kind = rng.choice(kinds)
                a = rng.randint(0, 4)
                b = rng.choice([x for x in range(5) if abs(x - a) >= 2])
                vs = [vec(decoration=a), vec(decoration=b)]
                v = D.view(vs, {}, {"decoration": rows}, P, kind=kind)
                if v["opinion"]:
                    pred = {"pick": v["pick"], "second": None, "sure": v["sure"], "used": "dial", "evidence": v["evidence"],
                            "probs": v["probs"], "live_evidence": v["live_evidence"]}
                    if G.estimate(pred, 2, Empty(), P)["low"] >= G.NEED:
                        acts += 1
                c = rng.randint(0, 1)
                o = {"v": [a, b], "c": c, "w": 1.0, "p": P, "id": "s%d" % i, "k": kind}
                rows.append(o)
                D.trim_rows(rows, D.LEAN_OBS_MAX)
        self.assertEqual(acts, 0)


if __name__ == "__main__":
    unittest.main()
