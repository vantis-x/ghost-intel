"""Lane 21e: the proof gate. Memory must predict the author, and the score can only go up.

These tests never call a model: a fake judge stands in (it says an item is in the memory when one of its must_match_any words is
there, and predicts a pick by the first memory word it finds in an option). They check the GATE LOGIC, which must hold whatever
model is behind it:
  1. a memory that drops an answer-key item scores lower, and the gate FAILS against the bar the full memory set
  2. the bar never goes down: `bar` raises a number or keeps it, never lowers it
  3. the margin is the measured spread of the noise runs, never a guess
  4. the gate does not re-run when the learning files are unchanged, and fails when the frozen answer key changed
  5. the replay works on a temp copy (the source state is never written) and each pick is predicted from the memory BEFORE it
"""
import hashlib, io, json, os, re, shutil, subprocess, sys, unittest
from unittest import mock

from tests.support import Base, HermeticCase
from ghost import llm, memory, predict as predict_mod, proof
from ghost.state import State

ITEMS = [
    {"id": "X-01", "says": "Category boxes sit right of a pie chart.", "his_words": "add a pie chart to the left", "lasting": False,
     "why": None, "must_match_any": ["pie chart"]},
    {"id": "X-02", "says": "Cards in a row must look even.", "his_words": "boxes dont look even", "lasting": True,
     "why": "a lone card left dead space", "must_match_any": ["even"]},
    {"id": "X-W1", "says": "Open the page in Chrome.", "his_words": "open it", "lasting": False, "why": None, "must_match_any": ["chrome"]},
]


def fake_judge(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
    """Coverage: an item is held when one of its hint words is in the memory part of the prompt (on the sheet when it is in the sheet
    part), its why kept when the word 'because' is on that line. Prediction: the option whose text shares a word with the memory."""
    mem = prompt.split("MEMORY:", 1)[1].split("\nITEMS", 1)[0].split("\nTHE CHOICE", 1)[0] if "MEMORY:" in prompt else ""
    if tag.startswith("proof-cover"):
        items = json.loads(prompt.split("ITEMS (JSON):", 1)[1].split("\n\n", 1)[0])
        sheet_part = mem.split("THIS PROJECT", 1)[0]
        out = []
        for it in items:
            hit = [l for l in mem.splitlines() if any(w.lower() in l.lower() for w in it["must_match_any"])]
            out.append({"id": it["id"], "in_memory": bool(hit), "line_ids": [],
                        "on_sheet_or_rising": any(l in sheet_part for l in hit),
                        "why_kept": (any("because" in l for l in hit) if it.get("why") else None),
                        "intent_ok": (bool(hit) if not it.get("why") else None), "note": ""})
        out_text = json.dumps({"items": out})
    else:
        opts = re.findall(r"OPTION ([A-Z]): ([^\n]*)", prompt)
        words = set(re.findall(r"[a-z]{4,}", mem.lower()))
        best = next((l for l, t in opts if words & set(re.findall(r"[a-z]{4,}", t.lower()))), opts[0][0])
        out_text = json.dumps({"pick": best, "line": "none"})
    if validate:
        validate(out_text)
    return out_text


def write_mem(st, project, sheet_lines, lean_lines):
    st.write_json("sheet.json", {"lines": [memory.new_line("S%d" % (i + 1), t, "layout", "x", 1, general=True)
                                           for i, t in enumerate(sheet_lines)], "next": len(sheet_lines) + 1, "pick_no": 1, "learned": []})
    st.write_json("lean/%s.json" % memory.safe_name(project), {"lines": [memory.new_line("P%d" % (i + 1), t, "layout", "x", 1)
                                                                       for i, t in enumerate(lean_lines)],
                                                             "next": len(lean_lines) + 1, "pick_no": 1, "learned": []})


class JudgeBase(Base):
    def setUp(self):
        super().setUp()
        llm.call = fake_judge


class TestDroppedItemFailsTheGate(JudgeBase):
    def totals_for(self, sheet_lines, lean_lines):
        write_mem(self.state, "alpha", sheet_lines, lean_lines)
        res = proof.coverage(ITEMS, proof.render_memory(self.state, ["alpha"]), self.state, "t")
        return {"coverage_pct": proof.pct(sum(r["passed"] for r in res), len(res)), "taste_pct": 50.0, "check_pct": 50.0,
                "retention_pct": 100.0}, res

    def test_workflow_items_are_skipped(self):
        _, res = self.totals_for(["Cards in a row look even, because a lone card leaves dead space."], ["A pie chart left of the boxes."])
        self.assertEqual([r["id"] for r in res], ["X-01", "X-02"])

    def test_full_memory_passes_and_a_dropped_item_fails(self):
        full, res = self.totals_for(["Cards in a row look even, because a lone card leaves dead space."], ["A pie chart left of the boxes."])
        self.assertEqual(full["coverage_pct"], 100.0, res)
        bar = proof.new_bar(full, {"coverage_pct": 0, "taste_pct": 0, "check_pct": 0, "retention_pct": 0}, code_hash="h", key_hash="k")
        ok, lines = proof.compare(full, bar)
        self.assertTrue(ok, lines)
        dropped, res = self.totals_for(["Cards in a row look even, because a lone card leaves dead space."], [])   # the pie line is gone
        self.assertEqual(dropped["coverage_pct"], 50.0)
        self.assertEqual([r["id"] for r in res if not r["passed"]], ["X-01"])
        ok, lines = proof.compare(dropped, bar)
        self.assertFalse(ok)
        self.assertTrue(any("coverage_pct" in l and "FAIL" in l for l in lines), lines)

    def test_a_lasting_item_only_on_the_lean_does_not_pass(self):
        _, res = self.totals_for([], ["Cards in a row look even, because a lone card leaves dead space.", "A pie chart left of the boxes."])
        r = {x["id"]: x for x in res}
        self.assertTrue(r["X-02"]["in_memory"])
        self.assertFalse(r["X-02"]["passed"])
        self.assertIn("not on the sheet", r["X-02"]["fail"])

    def test_a_lost_why_does_not_pass(self):
        _, res = self.totals_for(["Cards in a row look even."], ["A pie chart left of the boxes."])
        r = {x["id"]: x for x in res}
        self.assertFalse(r["X-02"]["passed"])
        self.assertIn("why", r["X-02"]["fail"])


class TestBarAndNoise(unittest.TestCase):
    T = {"coverage_pct": 40.0, "taste_pct": 50.0, "check_pct": 60.0, "retention_pct": 30.0}

    def test_bar_never_goes_down(self):
        bar = proof.new_bar(self.T, None, code_hash="a", key_hash="k")
        worse = {k: v - 10 for k, v in self.T.items()}
        bar2 = proof.new_bar(worse, bar, code_hash="b", key_hash="k")
        for k in proof.GATED:
            self.assertEqual(bar2["scores"][k], self.T[k])
        better = dict(self.T, taste_pct=70.0)
        bar3 = proof.new_bar(better, bar2, code_hash="c", key_hash="k")
        self.assertEqual(bar3["scores"]["taste_pct"], 70.0)
        self.assertEqual(bar3["scores"]["coverage_pct"], 40.0)
        self.assertEqual(bar3["code_hash"], "c")

    def test_a_gain_inside_the_noise_does_not_raise_the_bar(self):
        bar = proof.new_bar(self.T, None, code_hash="a", key_hash="k", margin={k: 4.0 for k in proof.GATED})
        bar2 = proof.new_bar(dict(self.T, taste_pct=53.0, check_pct=64.5), bar, code_hash="b", key_hash="k")
        self.assertEqual(bar2["scores"]["taste_pct"], 50.0)          # +3 is inside the noise of 4
        self.assertEqual(bar2["scores"]["check_pct"], 64.5)          # +4.5 is a real gain
        self.assertEqual(bar2["margin"]["taste_pct"], 4.0)
        self.assertEqual(bar2["code_hash"], "b")

    def test_margin_is_the_measured_spread(self):
        runs = [dict(self.T), dict(self.T, taste_pct=44.0), dict(self.T, taste_pct=52.0, coverage_pct=46.0)]
        n = proof.noise(runs)
        self.assertEqual(n["margin"]["taste_pct"], 8.0)
        self.assertEqual(n["margin"]["coverage_pct"], 6.0)
        self.assertEqual(n["margin"]["check_pct"], 0.0)
        self.assertEqual(n["mean"]["taste_pct"], round((50 + 44 + 52) / 3.0, 1))
        bar = proof.new_bar(n["mean"], None, code_hash="a", key_hash="k", margin=n["margin"])
        ok, _ = proof.compare(dict(n["mean"], taste_pct=n["mean"]["taste_pct"] - 7.9), bar)
        self.assertTrue(ok)
        ok, lines = proof.compare(dict(n["mean"], taste_pct=n["mean"]["taste_pct"] - 8.1), bar)
        self.assertFalse(ok)

    def test_noise_needs_three_runs(self):
        with self.assertRaises(ValueError):
            proof.noise([self.T, self.T])


class TestDefaultKey(HermeticCase):
    """Where the answer key is looked for. Read at import, so each case is a fresh Python."""

    def default_key(self, value):
        env = {k: v for k, v in os.environ.items() if k != "GHOST_PROOF_KEY"}
        env["HOME"] = self.tmp
        if value is not None:
            env["GHOST_PROOF_KEY"] = value
        return subprocess.check_output([sys.executable, "-c", "from ghost import proof; print(proof.DEFAULT_KEY)"],
                                       cwd=proof.REPO, env=env, text=True).strip()

    def test_the_default_is_under_the_users_own_home(self):
        new = os.path.join(self.tmp, ".vantis", "proof", "answer-key.json")
        self.assertEqual(self.default_key(None), new)
        self.assertEqual(self.default_key(""), new)

    def test_the_variable_wins(self):
        self.assertEqual(self.default_key("/elsewhere/key.json"), "/elsewhere/key.json")
        self.assertEqual(self.default_key("~/key.json"), os.path.join(self.tmp, "key.json"))


class TestGateSkipsAndRefuses(HermeticCase):
    def setUp(self):
        super().setUp()
        self.key = os.path.join(self.tmp, "answer-key.json")
        with open(self.key, "w") as f:
            json.dump({"version": 1, "builds": []}, f)
        self.bar = os.path.join(self.tmp, "bar.json")

    def write_bar(self, code_hash, key_hash):
        with open(self.bar, "w") as f:
            json.dump(proof.new_bar(TestBarAndNoise.T, None, code_hash=code_hash, key_hash=key_hash), f)

    def test_unchanged_learning_files_skip_the_run(self):
        self.write_bar(proof.code_hash(), proof.file_hash(self.key))
        ran = []
        code, lines = proof.gate(bar_path=self.bar, key_path=self.key, runner=lambda **kw: ran.append(kw))
        self.assertEqual(code, 0, lines)
        self.assertEqual(ran, [])
        self.assertTrue(any("unchanged" in l for l in lines))

    def test_changed_answer_key_fails(self):
        self.write_bar(proof.code_hash(), "not-the-key")
        code, lines = proof.gate(bar_path=self.bar, key_path=self.key, runner=lambda **kw: None)
        self.assertEqual(code, 1)
        self.assertTrue(any("answer key" in l for l in lines))

    def test_changed_learning_files_run_and_a_drop_fails(self):
        self.write_bar("an-older-hash", proof.file_hash(self.key))
        worse = dict(TestBarAndNoise.T, coverage_pct=10.0)
        code, lines = proof.gate(bar_path=self.bar, key_path=self.key, runner=lambda **kw: {"totals": worse, "builds": []})
        self.assertEqual(code, 1, lines)
        code, lines = proof.gate(bar_path=self.bar, key_path=self.key, runner=lambda **kw: {"totals": dict(TestBarAndNoise.T), "builds": []})
        self.assertEqual(code, 0, lines)

    def test_bar_command_refuses_a_run_below_the_bar(self):
        self.write_bar("old", proof.file_hash(self.key))
        run = os.path.join(self.tmp, "run.json")
        for totals, code in ((dict(TestBarAndNoise.T, coverage_pct=1.0), 1), (dict(TestBarAndNoise.T), 0)):
            with open(run, "w") as f:
                json.dump({"totals": totals, "code_hash": proof.code_hash()}, f)
            with mock.patch("sys.stdout", io.StringIO()):
                self.assertEqual(proof.main(["bar", "--from", run, "--key", self.key, "--bar", self.bar]), code)
        with open(self.bar) as f:
            b = json.load(f)
        self.assertEqual(b["code_hash"], proof.code_hash())
        self.assertEqual(b["scores"]["coverage_pct"], TestBarAndNoise.T["coverage_pct"])

    def test_no_bar_fails(self):
        code, lines = proof.gate(bar_path=os.path.join(self.tmp, "none.json"), key_path=self.key, runner=lambda **kw: None)
        self.assertEqual(code, 1)

    def test_the_hash_covers_the_named_learning_files(self):
        names = {os.path.basename(p) for p in proof.learning_files()}
        for n in ("learn.py", "memory.py", "lessons.py", "signals.py", "sleep.py", "page.py", "builds.py", "see.py", "predict.py", "proof.py"):
            self.assertIn(n, names)


def fork_row(fid, project, question, options, chosen, card="taste", note=None, build="b1"):
    r = {"event": "fork", "fork_id": fid, "project": project, "question": question, "options": options, "paths": options,
         "action": "asked", "chosen": chosen, "shown_order": list(range(len(options))), "ms_to_pick": 4000, "card": card, "build": build,
         "prediction": None}
    if note:
        r["note"] = note
    return r


class ReplayBase(Base):
    """A two-build answer key over two tiny state folders, the fake model for learn and see, the fake judge for the proof."""

    def setUp(self):
        super().setUp()
        learn_fake = self.fake

        def model(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("proof-"):
                return fake_judge(system, prompt, cache_dir, tag, must_match, image_dir, validate)
            if tag.startswith("dials:"):           # the product guesser rates the options' dials once (lane 21g): no position on any dial
                return json.dumps({k: {} for k in re.findall(r"OPTION (\w+):", prompt)})
            return learn_fake(system, prompt, cache_dir, tag, must_match, image_dir, validate)
        llm.call = model
        self.src1 = os.path.join(self.tmp, "b1", "ghost_state")
        self.src2 = os.path.join(self.tmp, "b2", "ghost_state")
        opts = lambda *d: ["<html><body>%s</body></html>" % ("<div>box</div>" * n) for n in d]
        r1 = [fork_row("F1", "alpha", "How dense?", opts(2, 9), 1), fork_row("F2", "alpha", "How dense again?", opts(3, 8), 1)]
        r2 = r1 + [fork_row("F3", "beta", "Which one?", opts(1, 7), 1, note="denser please")]
        for src, rows in ((self.src1, r1), (self.src2, r2)):
            os.makedirs(src)
            with open(os.path.join(src, "forks.jsonl"), "w") as f:
                f.write("".join(json.dumps(r) + "\n" for r in rows))
            with open(os.path.join(src, "record.jsonl"), "w") as f:
                f.write("".join(json.dumps({"pick_id": r["fork_id"], "signals": {}, "source": "click"}) + "\n" for r in rows))
        self.key = {"version": 1, "builds": [
            {"order": 1, "build": "one", "state_dir": self.src1, "items": [
                {"id": "A-01", "says": "Dense pages.", "his_words": "dense", "lasting": True, "why": None, "must_match_any": ["densest"]}]},
            {"order": 2, "build": "two", "state_dir": self.src2, "items": [
                {"id": "B-01", "says": "Purple.", "his_words": "purple", "lasting": False, "why": None, "must_match_any": ["purple"]}]}]}

    def digest(self, d):
        h = hashlib.sha256()
        for root, _, files in sorted(os.walk(d)):
            for n in sorted(files):
                with open(os.path.join(root, n), "rb") as f:
                    h.update(n.encode() + f.read())
        return h.hexdigest()


class TestReplay(ReplayBase):
    def test_replay_in_order_on_a_copy(self):
        before = (self.digest(self.src1), self.digest(self.src2))
        res = proof.run_proof(self.key, cache_dir=os.path.join(self.tmp, "cache"), log=lambda *a: None)
        self.assertEqual(before, (self.digest(self.src1), self.digest(self.src2)), "the source state was written")
        b1, b2 = res["builds"]
        self.assertEqual(b1["picks"], 2)
        self.assertEqual(b2["picks"], 1, "build 2 is credited only with its new pick")
        self.assertEqual(b1["coverage"]["passed"], 1)       # "You always go for the densest option." is learned on the sheet
        self.assertEqual(b2["coverage"]["passed"], 0)
        self.assertEqual(b2["missed"][0]["id"], "B-01")
        # the first pick was predicted from an EMPTY memory, never from what it taught
        first = res["picks"][0]
        self.assertIn("(nothing learned yet)", first["memory_before"])
        self.assertNotIn("densest", first["memory_before"])
        self.assertIn("densest", res["picks"][1]["memory_before"])
        self.assertIn("retention_pct", res["totals"])
        self.assertGreater(res["calls"]["asked"], 0)

    def test_the_cache_makes_a_second_run_free(self):
        cache = os.path.join(self.tmp, "cache")
        proof.run_proof(self.key, cache_dir=cache, log=lambda *a: None)
        res = proof.run_proof(self.key, cache_dir=cache, log=lambda *a: None)
        self.assertEqual(res["calls"]["paid"], 0)

    # lane 21g: the proof scores what ships, the product's own guesser, beside the judge
    def test_the_product_guesser_is_scored_on_each_pick_from_the_memory_before_it(self):
        seen, real = [], predict_mod.predict

        def spy(moment, project, state, descs=None):
            seen.append((moment["pick_id"], [l["text"] for l in memory.sheet(state).lines]))
            return real(moment, project, state, descs)
        with mock.patch.object(predict_mod, "predict", spy):
            res = proof.run_proof(self.key, cache_dir=os.path.join(self.tmp, "cache"), log=lambda *a: None)
        self.assertEqual([s[0] for s in seen], ["F1", "F2", "F3"], "predict.py's real path runs once per replayed pick, in order")
        self.assertEqual(seen[0][1], [], "the first pick is guessed from an empty memory")
        self.assertTrue(any("densest" in t for t in seen[1][1]), "the second pick is guessed from the memory the first one taught")
        t = res["totals"]
        self.assertIn("product_taste_pct", t)
        self.assertIn("product_check_pct", t)
        self.assertEqual(t["product_taste_n"], 3)
        for e in res["picks"]:
            self.assertIn(e["product"]["guess"], (0, 1))
            self.assertEqual(e["product_right"], e["product"]["guess"] == e["chosen"])

    def test_each_pick_is_saved_with_what_the_guessers_read_and_his_real_pick(self):
        res = proof.run_proof(self.key, cache_dir=os.path.join(self.tmp, "cache"), log=lambda *a: None)
        out = os.path.join(self.tmp, "runs")
        proof._save(res, out, "r")
        with open(os.path.join(out, "r-picks.json")) as f:
            saved = json.load(f)
        p = saved["picks"][1]
        self.assertEqual((p["pick_id"], p["his_pick"], p["question"]), ("F2", 1, "How dense again?"))
        self.assertEqual(len(p["options"]), 2)
        self.assertTrue(all(isinstance(d, str) and d for d in p["options"]), "the option descriptions both guessers read")
        self.assertIn("densest", p["memory_before"])
        self.assertIn(p["judge"]["guess"], (0, 1))
        self.assertIn("line", p["judge"])
        for k in ("guess", "used", "line", "reason", "sure", "lines_shown", "lines_read"):
            self.assertIn(k, p["product"])
        self.assertIsInstance(p["product"]["lines_shown"], list)


class TestTheProductGuessUsesNewLines(ReplayBase):
    """Lane 21g end to end: a line the first pick taught reaches the product's guess on the second pick, marked untested."""

    def test_the_line_the_first_pick_taught_is_shown_to_the_product_guess_on_the_next(self):
        res = proof.run_proof(self.key, cache_dir=os.path.join(self.tmp, "cache"), log=lambda *a: None)
        p = res["picks"][1]["product"]
        shown = [l for l in p["lines_shown"] if "densest" in l["text"]]
        self.assertTrue(shown, p)
        self.assertEqual(shown[0]["status"], "untested")
        self.assertIn("untested", p["lines_read"])
        self.assertEqual((p["used"], p["guess"]), ("line", 1))
        self.assertEqual(res["totals"]["product_taste_on_line"], 2)


class TestTheAblation(ReplayBase):
    """Lane 21h: each run records which switches were on, how many lines the product guess read, and (D, --redescribe) can describe the
    replayed options again with the describer as it is now, instead of the old saved readings. Paid once: cached by input."""

    def old_readings(self):
        from ghost import see
        for src in (self.src1, self.src2):
            rows = [json.loads(l) for l in open(os.path.join(src, "forks.jsonl"))]
            cache = {see.option_key(h): {"text": "OLD reading of this option, saved long ago.", "source": "picture"} for r in rows for h in r["options"]}
            cache["cardkey"] = {"text": "On a loopback card: Looks good.", "source": "card"}
            with open(os.path.join(src, "see.json"), "w") as f:
                json.dump(cache, f)

    def test_a_run_records_its_switches_and_the_lines_each_guess_read(self):
        with mock.patch.dict(os.environ, {"GHOST_KIND_MATCH": "1", "GHOST_LINE_ASKS": "0"}):
            res = proof.run_proof(self.key, cache_dir=os.path.join(self.tmp, "cache"), log=lambda *a: None)
        self.assertEqual(res["settings"], {"kind_match": True, "line_asks": False, "memory_prompt": False, "redescribe": False})
        t = res["totals"]
        shown = [len(e["product"]["lines_shown"]) for e in res["picks"] if e["kind"] == "taste"]
        self.assertEqual(t["product_taste_lines_shown"], round(sum(shown) / float(len(shown)), 2))
        self.assertIn("settings: kind_match on, line_asks off, memory_prompt off, redescribe off", "\n".join(proof.table(res)))

    def test_the_old_readings_are_replayed_unless_redescribe_is_asked(self):
        self.old_readings()
        res = proof.run_proof(self.key, cache_dir=os.path.join(self.tmp, "cache"), log=lambda *a: None)
        self.assertTrue(all(d.startswith("OLD reading") for e in res["picks"] for d in e["options"]))

    def test_redescribe_reads_the_options_again_with_the_current_describer_and_pays_once(self):
        from ghost import see as see_mod
        self.old_readings()
        with open(os.path.join(self.src1, "record.jsonl"), "a") as f:
            f.write(json.dumps({"pick_id": "F1", "signals": {}, "source": "click", "labels": ["Two boxes", "Nine boxes"]}) + "\n")
        calls, real = [], see_mod.describe_options

        def spy(htmls, state, labels=None):
            calls.append(labels)
            return real(htmls, state, labels=labels)
        cache = os.path.join(self.tmp, "cache")
        with mock.patch.object(see_mod, "describe_options", spy):
            res = proof.run_proof(self.key, cache_dir=cache, log=lambda *a: None, redescribe=True)
        self.assertTrue(res["settings"]["redescribe"])
        self.assertFalse(any(d.startswith("OLD reading") for e in res["picks"] for d in e["options"]))
        self.assertTrue(all("density" in d for e in res["picks"] for d in e["options"]), "the describer as it is now read them")
        self.assertIn(["Two boxes", "Nine boxes"], calls, "the labels recorded for a pick go to the describer")
        again = proof.run_proof(self.key, cache_dir=cache, log=lambda *a: None, redescribe=True)
        self.assertEqual(again["calls"]["paid"], 0, "cached by input: paid once")
        self.assertEqual([e["options"] for e in again["picks"]], [e["options"] for e in res["picks"]])

    def test_diff_lists_the_picks_that_flipped(self):
        tmp = os.path.join(self.tmp, "flips")
        os.makedirs(tmp)
        n = {"taste_n": 3, "check_n": 0, "product_taste_n": 3, "coverage_n": 1, "retention_n": 1}
        before = {"totals": dict(n, product_taste_pct=33.3, taste_pct=33.3), "picks": [
            {"pick_id": "F1", "kind": "taste", "build": 1, "right": True, "product_right": False},
            {"pick_id": "F2", "kind": "taste", "build": 1, "right": False, "product_right": True},
            {"pick_id": "F3", "kind": "taste", "build": 2, "right": False, "product_right": False}]}
        after = {"totals": dict(n, product_taste_pct=66.7, taste_pct=33.3), "picks": [
            {"pick_id": "F1", "kind": "taste", "build": 1, "right": True, "product_right": True},
            {"pick_id": "F2", "kind": "taste", "build": 1, "right": False, "product_right": False},
            {"pick_id": "F3", "kind": "taste", "build": 2, "right": False, "product_right": True}]}
        for name, d in (("a", before), ("b", after)):
            with open(os.path.join(tmp, name + ".json"), "w") as f:
                json.dump(d, f)
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            proof.main(["diff", os.path.join(tmp, "a.json"), os.path.join(tmp, "b.json")])
        out = buf.getvalue()
        self.assertRegex(out, r"product taste flips: wrong -> right 2 \(F1, F3\), right -> wrong 1 \(F2\)")
        self.assertRegex(out, r"judge taste flips: wrong -> right 0, right -> wrong 0")


class TestPlusOrMinus(unittest.TestCase):
    """Lane 21g: 28 taste picks cannot show a small change. Every accuracy carries its plus or minus, and a change inside the noise of
    two runs is never called real."""

    def test_28_picks_at_25_percent_is_about_8_points(self):
        self.assertAlmostEqual(proof.plus_minus(25.0, 28), 8.2, places=1)
        self.assertIsNone(proof.plus_minus(None, 0))

    def test_a_change_inside_the_noise_is_not_real(self):
        self.assertFalse(proof.real_change(25.0, 28, 32.1, 28))        # one or two picks: luck of the draw
        self.assertFalse(proof.real_change(25.0, 28, 45.0, 28))        # 20 points on 28 picks: still inside two runs' noise
        self.assertTrue(proof.real_change(25.0, 28, 60.0, 28))

    def test_the_table_prints_plus_or_minus_for_every_accuracy(self):
        res = {"builds": [], "retention": [], "calls": {"asked": 0, "paid": 0}, "seconds": 0,
               "totals": {"coverage_pct": 46.3, "taste_pct": 25.0, "check_pct": 60.0, "retention_pct": 59.0, "product_taste_pct": 32.1,
                          "product_check_pct": 55.0, "product_taste_on_line": 4, "product_taste_n": 28,
                          "pm": {"coverage_pct": 8.0, "taste_pct": 8.2, "check_pct": 7.7, "retention_pct": 7.9, "product_taste_pct": 8.8,
                                 "product_check_pct": 7.9}}}
        text = "\n".join(proof.table(res))
        for name, v in (("taste", "25.0% +/-8.2"), ("check", "60.0% +/-7.7"), ("product taste", "32.1% +/-8.8"),
                        ("product check", "55.0% +/-7.9"), ("coverage", "46.3% +/-8.0"),
                        ("retention of lasting items at the end", "59.0% +/-7.9")):
            self.assertIn("%s %s" % (name, v), text)
        self.assertIn("4 of 28 product taste guesses rested on a memory line", text)

    def test_diff_says_not_a_real_change_inside_the_noise(self):
        tmp = os.path.join(os.environ.get("TMPDIR", "/tmp"), "diff-%d" % os.getpid())
        os.makedirs(tmp, exist_ok=True)
        self.addCleanup(shutil.rmtree, tmp, True)
        n = {"coverage_n": 67, "taste_n": 28, "check_n": 40, "retention_n": 39, "product_taste_n": 28, "product_check_n": 40}
        a = dict(n, coverage_pct=46.3, taste_pct=25.0, check_pct=60.0, retention_pct=59.0, product_taste_pct=28.6, product_check_pct=60.0)
        b = dict(a, product_taste_pct=35.7, coverage_pct=80.0)
        for name, t in (("a", a), ("b", b)):
            with open(os.path.join(tmp, name + ".json"), "w") as f:
                json.dump({"totals": t}, f)
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(proof.main(["diff", os.path.join(tmp, "a.json"), os.path.join(tmp, "b.json")]), 0)
        out = buf.getvalue()
        self.assertRegex(out, r"product taste .*28\.6.*35\.7.*not a real change")
        self.assertRegex(out, r"coverage .*46\.3.*80\.0.*REAL")


if __name__ == "__main__":
    unittest.main()
