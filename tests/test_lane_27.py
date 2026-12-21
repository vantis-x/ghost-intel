"""Lane 27: the proof replay gives Ghost Intel its own past picks.

The rule: at every pick, the replayed state holds exactly what the live state would have held just before that pick, and never the
pick being guessed or a later one. The live product writes one record.jsonl row per answered pick (ghost/learn.py when its learn had a
guess, fork._after_show_learn for a show card, fork._record_satisfied for the closing card). The replay's learn has no guess, so it
wrote none for most picks, and ghost/recent.py and the diary voter found no earlier picks. Now each pick's real saved row goes in right
after the pick is learned, once; builds that ran at the same time are replayed in the order he made the picks.

No model is called: the fake learner and see of tests/support.py, the fake judge of tests/test_proof.py. The replay state is a temp
folder that is gone after the run, so the tests read it while it runs: at every product guess (predict.predict) and at every coverage
judge call (the end of each build, then the final retention).
"""
import hashlib, json, os, re
from unittest import mock

from tests.support import Base
from tests.test_proof import fake_judge
from ghost import learn as learn_mod, llm, predict as predict_mod, proof


def opts(*d):
    return ["<html><body>%s</body></html>" % ("<div>box</div>" * n) for n in d]


def fork(fid, project, question, options, chosen, ts, card="taste", note=None, build="b1", **kw):
    r = {"event": "fork", "fork_id": fid, "project": project, "question": question, "options": options, "paths": options,
         "action": "none" if chosen is None else "asked", "chosen": chosen, "shown_order": list(range(len(options))), "ms_to_pick": 4000,
         "card": card, "build": build, "prediction": None, "ts": ts}
    if note:
        r["note"] = note
    r.update(kw)
    return r


def saved(fid, project, chosen, note=None, **kw):
    """A record row as the live learn writes it (a guess was made, so it has a jid)."""
    r = {"pick_id": fid, "project": project, "chosen": chosen, "predicted": 0, "sure": 60, "right": chosen == 0, "brain_pick": 0,
         "action": "ask", "source": "click", "line": "none", "used": "guess", "signals": {}, "shown_order": [0, 1], "n": 2,
         "reading": {"how": "torn", "near_miss": 0, "never_looked": [], "pull": None, "split": None}, "ms_to_pick": 4000,
         "jid": fid + "#0"}
    if note:
        r["note"] = note
    r.update(kw)
    return r


SAT = ["<html><body><p>Keep refining</p></body></html>", "<html><body><p>Looks good, ship it</p></body></html>"]
SAT_Q = "card:satisfied Satisfied with this?"


def write_folder(path, forks, record):
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "forks.jsonl"), "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in forks))
    with open(os.path.join(path, "record.jsonl"), "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in record))


class Lane27Base(Base):
    """The fake model for every call the replay makes, and spies that read the replay state while it runs."""

    def setUp(self):
        super().setUp()
        learn_fake = self.fake

        def model(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("proof-"):
                return fake_judge(system, prompt, cache_dir, tag, must_match, image_dir, validate)
            if tag.startswith("dials:"):
                return json.dumps({k: {} for k in re.findall(r"OPTION (\w+):", prompt)})
            if tag.startswith("reflect:"):         # the build writer: nothing to change (a reply that fails is never cached)
                return json.dumps({"actions": []})
            if tag.startswith("diary:"):           # the diary voter: the first option listed
                return json.dumps({"pick": re.findall(r"OPTION (\w+):", prompt)[0], "second": None, "why": "the first one"})
            return learn_fake(system, prompt, cache_dir, tag, must_match, image_dir, validate)
        llm.call = model

    def run_replay(self, key, cache=None):
        """-> (result, [(pick id, record pick ids at its guess)], {coverage tag: record pick ids at that moment})"""
        guesses, at_cover, real_predict, real_cover = [], {}, predict_mod.predict, proof.coverage

        def spy_predict(moment, project, state, descs=None):
            guesses.append((moment["pick_id"], [r.get("pick_id") for r in state.read_jsonl("record.jsonl")]))
            return real_predict(moment, project, state, descs)

        def spy_cover(items, mem_text, st, tag):
            at_cover[tag] = st.read_jsonl("record.jsonl")
            return real_cover(items, mem_text, st, tag)
        with mock.patch.object(predict_mod, "predict", spy_predict), mock.patch.object(proof, "coverage", spy_cover):
            res = proof.run_proof(key, cache_dir=cache or os.path.join(self.tmp, "cache"), log=lambda *a: None)
        return res, guesses, at_cover

    def learn_prompts_with(self, note):
        """The learn calls that read this note as his note (not a memory line that quotes it)."""
        return [t for t, p in self.fake.prompts if t.startswith("learn:") and 'THE USER\'S NOTE: "%s"' % note in p]


class TwoBuilds(Lane27Base):
    """Build one (project alpha): two taste picks, a show card, the closing card. Build two (project beta), whose folder also holds a
    copy of build one's picks (as his real folders do): a taste pick, a 'none of these', a pick with no saved row, one more taste pick."""

    def setUp(self):
        super().setUp()
        self.s1, self.s2 = os.path.join(self.tmp, "b1", "ghost_state"), os.path.join(self.tmp, "b2", "ghost_state")
        f1 = [fork("F1", "alpha", "How dense?", opts(2, 9), 1, 1000, note="denser please"),
              fork("F2", "alpha", "How dense again?", opts(3, 8), 1, 1060),
              fork("F3", "alpha", "Which hero?", opts(4, 6), 0, 1120, card="show", note="keep it airy"),
              fork("F4", "alpha", SAT_Q, SAT, 1, 1180, card="satisfied", note="ship it, love the spacing", satisfied="done")]
        self.r1 = [saved("F1", "alpha", 1, note="denser please"), saved("F2", "alpha", 1),
                   {"pick_id": "F3", "project": "alpha", "predicted": None, "sure": None, "chosen": 0, "action": "ask", "source": "click",
                    "n": 2, "card": "show", "labels": ["Calm", "Loud"], "kinds": ["hero", "hero"], "note": "keep it airy", "ts": 1121},
                   {"pick_id": "F4", "project": "alpha", "chosen": 1, "action": "ask", "source": "click", "n": 2, "card": "satisfied",
                    "satisfied": "done", "build": "b1", "signals": {}, "shown_order": [0, 1], "note": "ship it, love the spacing", "ts": 1180}]
        f2 = [fork("G1", "beta", "How dense here?", opts(1, 7), 1, 2000, build="b2"),
              fork("G2", "beta", "Which one, if any?", opts(2, 5), None, 2060, build="b2"),
              fork("G3", "beta", "How dense now?", opts(3, 6), 1, 2120, build="b2"),
              fork("G4", "beta", "How dense at last?", opts(2, 9), 1, 2180, build="b2")]
        self.r2 = [saved("G1", "beta", 1), saved("G2", "beta", None, action="none"), saved("G4", "beta", 1)]     # G3: no saved row
        write_folder(self.s1, f1, self.r1)
        write_folder(self.s2, f1 + f2, self.r1 + self.r2)
        self.key = {"version": 1, "builds": [
            {"order": 1, "build": "one", "state_dir": self.s1, "items": [
                {"id": "A-01", "says": "Dense.", "his_words": "dense", "lasting": True, "why": None, "must_match_any": ["densest"]}]},
            {"order": 2, "build": "two", "state_dir": self.s2, "items": [
                {"id": "B-01", "says": "Purple.", "his_words": "purple", "lasting": False, "why": None, "must_match_any": ["purple"]}]}]}

    def final_record(self):
        res, guesses, at_cover = self.run_replay(self.key)
        return res, guesses, at_cover, at_cover["final"]

    # the brief's cases
    def test_row_present_after_its_pick_is_learned(self):
        res, guesses, at_cover, rec = self.final_record()
        ids = [r.get("pick_id") for r in rec]
        for fid in ("F1", "F2", "G1", "G2", "G4"):
            self.assertIn(fid, ids, "the saved row of %s is in the replayed record after it was learned" % fid)
        at = dict(guesses)
        self.assertIn("F1", at["F2"], "the first pick's row is there when the next pick is guessed")
        self.assertIn("G1", at["G3"])

    def test_row_absent_before_its_own_guess_and_never_a_later_one(self):
        res, guesses, at_cover, rec = self.final_record()
        order = [g[0] for g in guesses]
        self.assertEqual(order, ["F1", "F2", "F3", "F4", "G1", "G3", "G4"], "one guess per answered pick, in order (G2 chose none)")
        final = [r.get("pick_id") for r in rec]
        for fid, held in guesses:
            self.assertNotIn(fid, held, "%s's own row was in the record when it was guessed" % fid)
            earlier = final[:final.index(fid)] if fid in final else None
            if earlier is not None:
                self.assertEqual(held, earlier, "at %s the record holds exactly the picks before it, nothing later" % fid)

    def test_no_duplicates_for_closing_and_show_cards(self):
        res, guesses, at_cover, rec = self.final_record()
        ids = [r.get("pick_id") for r in rec]
        self.assertEqual(ids, ["F1", "F2", "F3", "F4", "G1", "G2", "G4"], "one row per pick, in the order he made them")
        show = [r for r in rec if r.get("pick_id") == "F3"]
        self.assertEqual(show[0].get("card"), "show")
        sat = [r for r in rec if r.get("pick_id") == "F4"]
        self.assertEqual((sat[0].get("card"), sat[0].get("note")), ("satisfied", "ship it, love the spacing"))

    def test_a_pick_with_no_saved_row(self):
        res, guesses, at_cover, rec = self.final_record()
        self.assertNotIn("G3", [r.get("pick_id") for r in rec], "nothing is made up for a pick the live product saved no row for")
        self.assertEqual(res["builds"][1]["picks"], 4, "the pick is still replayed")
        g3 = next(e for e in res["picks"] if e["pick_id"] == "G3")
        self.assertIn("product", g3, "and still guessed")
        self.assertIn("G4", [r.get("pick_id") for r in rec], "and the replay goes on to the next pick's row")

    def test_notes_are_not_learned_twice(self):
        self.final_record()
        self.assertEqual(len(self.learn_prompts_with("denser please")), 1, "a taste pick's note: read by its own learn only")
        self.assertEqual(len(self.learn_prompts_with("keep it airy")), 1, "a show card's note: read by its own learn only")
        sat = self.learn_prompts_with("ship it, love the spacing")
        self.assertEqual(len(sat), 1, "the closing card's note: learned once, as a waiting note")
        self.assertTrue(sat[0].startswith("learn:note:F4"))

    # cases of the same rule the brief does not name
    def test_the_row_is_the_saved_row_field_for_field(self):
        res, guesses, at_cover, rec = self.final_record()
        got = {r["pick_id"]: r for r in rec}
        for want in (self.r1[0], self.r1[1], self.r2[0], self.r2[1], self.r2[2]):
            self.assertEqual(got[want["pick_id"]], want, "the live row as saved (reading, jid, note), never one rebuilt by the replay")

    def test_the_earlier_picks_reach_the_product_guess(self):
        self.final_record()
        prompts = dict((t, p) for t, p in self.fake.prompts if t.startswith("predict:"))
        self.assertNotIn("YOUR LAST PICKS", prompts.get("predict:F1", ""), "the first pick of a project has no earlier picks")
        p2 = prompts.get("predict:F2", "")
        self.assertIn("YOUR LAST PICKS", p2, "ghost/recent.py reads the first pick when the second is guessed")
        self.assertIn("How dense?", p2)
        block = p2.split("YOUR LAST PICKS", 1)[1].split("\n\n", 1)[0]
        self.assertIn("Fast or torn: torn", block, "with the mouse reading the live row saved")
        self.assertNotIn("How dense again?", block, "never the pick being guessed")

    def test_a_none_of_these_pick_gets_its_row_and_is_never_guessed(self):
        res, guesses, at_cover, rec = self.final_record()
        self.assertNotIn("G2", [g[0] for g in guesses])
        self.assertIn("G2", dict(guesses)["G3"], "its row is there for the next pick, as live")
        self.assertIsNone(next(r for r in rec if r["pick_id"] == "G2")["chosen"])

    def test_a_pick_copied_into_a_later_folder_is_recorded_once(self):
        res, guesses, at_cover, rec = self.final_record()
        ids = [r.get("pick_id") for r in rec]
        for fid in ("F1", "F2", "F3", "F4"):
            self.assertEqual(ids.count(fid), 1, "%s is in both folders and is replayed and recorded once" % fid)
        self.assertEqual([r.get("pick_id") for r in at_cover["b1"]], ["F1", "F2", "F3", "F4"], "build one ends with its own four rows")

    def test_two_saved_rows_for_one_pick_write_one(self):
        with open(os.path.join(self.s1, "record.jsonl"), "a") as f:
            f.write(json.dumps(dict(self.r1[1], labels=["Two", "Eight"])) + "\n")     # a later row for F2 (labels added after)
        res, guesses, at_cover, rec = self.final_record()
        f2 = [r for r in rec if r.get("pick_id") == "F2"]
        self.assertEqual(len(f2), 1)
        self.assertEqual(f2[0].get("labels"), ["Two", "Eight"], "the last saved row of the pick, as the replay reads it everywhere")

    def test_the_note_in_the_row_is_the_note_the_replay_learned(self):
        self.r1[0]["note"] = "   denser please   "
        self.r1[1]["note"] = "   "                         # blank: no note at all
        write_folder(self.s1, proof._rows(os.path.join(self.s1, "forks.jsonl")), self.r1)
        res, guesses, at_cover, rec = self.final_record()
        got = {r["pick_id"]: r for r in rec}
        self.assertEqual(got["F1"]["note"], "denser please")
        self.assertNotIn("note", got["F2"], "a blank note is no note")
        self.assertNotIn("note", got["G1"], "a row with no note stays without one")
        self.assertEqual(len(self.learn_prompts_with("denser please")), 1, "and it is still learned once")

    def test_the_source_folders_are_never_written(self):
        digest = lambda d: hashlib.sha256(b"".join(open(os.path.join(d, n), "rb").read() for n in sorted(os.listdir(d)))).hexdigest()
        before = (digest(self.s1), digest(self.s2))
        self.final_record()
        self.assertEqual(before, (digest(self.s1), digest(self.s2)))

    def test_a_second_run_from_the_cache_pays_nothing_and_writes_the_same_rows(self):
        cache = os.path.join(self.tmp, "c")
        a = self.run_replay(self.key, cache)
        b = self.run_replay(self.key, cache)
        self.assertEqual(b[0]["calls"]["paid"], 0)
        self.assertEqual([r.get("pick_id") for r in a[2]["final"]], [r.get("pick_id") for r in b[2]["final"]])
        self.assertEqual(a[1], b[1])


class BuildsRunAtOnce(Lane27Base):
    """Three terminals at once, each with its own folder and project (as Test D ran): their picks interleave in time."""

    def setUp(self):
        super().setUp()
        self.dirs = [os.path.join(self.tmp, n, "ghost_state") for n in ("x", "y", "z")]
        plan = [("alpha", [("A1", 100), ("A2", 300), ("A3", 500)]), ("beta", [("B1", 200), ("B2", 400)]), ("gamma", [("C1", 250)])]
        self.builds = []
        for i, (d, (project, picks)) in enumerate(zip(self.dirs, plan)):
            forks = [fork(fid, project, "How dense %s?" % fid, opts(2, 9), 1, ts, build="t%d" % i) for fid, ts in picks]
            write_folder(d, forks, [saved(fid, project, 1) for fid, _ in picks])
            self.builds.append({"order": i + 1, "build": "terminal %d" % (i + 1), "state_dir": d, "items": [
                {"id": "T%d-01" % i, "says": "Dense.", "his_words": "dense", "lasting": False, "why": None, "must_match_any": ["densest"]}]})
        self.key = {"version": 1, "builds": self.builds}

    def test_order_by_time_across_builds_run_at_once(self):
        res, guesses, at_cover = self.run_replay(self.key)
        self.assertEqual([g[0] for g in guesses], ["A1", "B1", "C1", "A2", "B2", "A3"], "picks replayed in the order he made them")
        self.assertEqual([r["pick_id"] for r in at_cover["final"]], ["A1", "B1", "C1", "A2", "B2", "A3"])
        for fid, held in guesses:
            self.assertEqual(held, [g[0] for g in guesses][:[g[0] for g in guesses].index(fid)], "at %s: only the picks before it" % fid)

    def test_each_build_is_measured_when_it_ended_and_listed_in_key_order(self):
        res, guesses, at_cover = self.run_replay(self.key)
        self.assertEqual([b["order"] for b in res["builds"]], [1, 2, 3])
        self.assertEqual([b["picks"] for b in res["builds"]], [3, 2, 1])
        self.assertEqual([r["pick_id"] for r in at_cover["b3"]], ["A1", "B1", "C1"], "terminal 3 ended after its pick at 250")
        self.assertEqual([r["pick_id"] for r in at_cover["b2"]], ["A1", "B1", "C1", "A2", "B2"])
        self.assertEqual([r["pick_id"] for r in at_cover["b1"]], ["A1", "B1", "C1", "A2", "B2", "A3"])
        self.assertEqual({e["pick_id"]: e["build"] for e in res["picks"]}, {"A1": 1, "A2": 1, "A3": 1, "B1": 2, "B2": 2, "C1": 3})

    def test_builds_that_did_not_overlap_keep_the_key_order(self):
        for b, shift in zip(self.builds, (0, 1000, 2000)):          # one after the other: terminal 2 starts after terminal 1 ended
            rows = proof._rows(os.path.join(b["state_dir"], "forks.jsonl"))
            write_folder(b["state_dir"], [dict(r, ts=r["ts"] + shift) for r in rows], proof._rows(os.path.join(b["state_dir"], "record.jsonl")))
        res, guesses, at_cover = self.run_replay(self.key)
        self.assertEqual([g[0] for g in guesses], ["A1", "A2", "A3", "B1", "B2", "C1"])

    def test_a_build_without_times_is_never_merged(self):
        rows = proof._rows(os.path.join(self.dirs[1], "forks.jsonl"))
        write_folder(self.dirs[1], [{k: v for k, v in r.items() if k != "ts"} for r in rows], proof._rows(os.path.join(self.dirs[1], "record.jsonl")))
        res, guesses, at_cover = self.run_replay(self.key)
        order = [g[0] for g in guesses]
        self.assertEqual(order[:3], ["A1", "A2", "A3"], "no time to order by: terminal 2 keeps its place in the key")
        self.assertEqual(order[3:5], ["B1", "B2"])
