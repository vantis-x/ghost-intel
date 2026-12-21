"""Two minds, one answer: the diary (ghost/diary.py), its voter, and the referee (ghost/referee.py). No real model calls: every call
goes through ghost.llm.call, replaced here by a fake."""
import json, os, re, sys, unittest


from tests import support
from tests.support import FakeWindow, click_at

from ghost import blind, compare as compare_mod, diary, fork, gate as gate_mod, learn as learn_mod, llm, memory, predict as predict_mod
from ghost import dials, referee, see
from ghost.state import State

P = "proj"


def html(tag, i):
    return "<html><body><p>%s option %d</p></body></html>" % (tag, i)


def plant(state, n, question="how the empty list looks", k=3, desc=None, dials=None, chosen=0, start=0, marker=None, ts=1796334424.0):
    """n answered forks written straight to disk (forks.jsonl, record.jsonl, see.json, dials.json), the way learn and fork leave them."""
    cache = state.read_json("see.json", {})
    dset = state.read_json(see.DIALS_FILE, {})
    for x in range(start, start + n):
        opts = [html("f%d" % x, i) for i in range(k)]
        for i, h in enumerate(opts):
            cache[see.option_key(h)] = {"text": (desc(x, i) if desc else "Option %d of fork %d. A plain light page with even spacing." % (i, x)),
                                        "source": "picture"}
        if dials:
            dset[see.fork_key(opts)] = {see.option_key(h): dials(x, i) for i, h in enumerate(opts)}
        c = chosen(x) if callable(chosen) else chosen
        q = question(x) if callable(question) else question
        state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "F%03d" % x, "project": P, "question": q, "options": opts,
                                           "action": "asked", "chosen": c, "ts": ts + x})
        state.append_jsonl("record.jsonl", {"pick_id": "F%03d" % x, "project": P, "chosen": c, "shown_order": list(range(k)),
                                            "reading": {"near_miss": None, "never_looked": [], "how": "fast"}})
    state.write_json("see.json", cache)
    state.write_json(see.DIALS_FILE, dset)


class Fake(support.FakeModel):
    """FakeModel that also answers the diary voter. diary_reply(prompt) -> dict or raw text."""

    def __init__(self, diary_reply=None):
        super().__init__()
        self.diary_reply = diary_reply

    def __call__(self, system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
        if tag.split(":")[0] in ("diary", "diaryw"):
            self.calls.append(tag)
            self.prompts.append((tag, prompt))
            r = self.diary_reply(prompt) if self.diary_reply else {"pick": re.findall(r"OPTION ([A-Z]):", prompt)[0], "second": None, "why": "D1."}
            out = r if isinstance(r, str) else json.dumps(r)
            if validate:
                validate(out)                    # the real call retries a reply that fails; three failures raise
            return out
        return super().__call__(system, prompt, cache_dir, tag, must_match, image_dir, validate)


class Base(support.HermeticCase):
    def setUp(self):
        super().setUp()
        self.state = State(os.path.join(self.tmp, "ghost_state"))
        self.fake = Fake()
        self._saved = (llm.call, see.render_png, llm.calls_made, llm.call_cap, predict_mod.TWO_VOTERS)
        llm.call, see.render_png = self.fake, support.fake_render
        llm.calls_made, llm.call_cap = 0, None

    def tearDown(self):
        llm.call, see.render_png, llm.calls_made, llm.call_cap, predict_mod.TWO_VOTERS = self._saved
        super().tearDown()


class TestDiaryText(Base):
    def test_full_entries_hold_question_winner_losers_and_how(self):
        plant(self.state, 2, question="what the empty Leads list looks like in the app before anyone is added")
        t, info = diary.text(self.state, P, "the empty Deals list")
        self.assertIn("what the empty Leads list looks like in the app before anyone is added", t)   # the question in full
        self.assertIn("Picked: Option 0 of fork 1. A plain light page with even spacing.", t)          # full description, not cut
        self.assertIn("Passed over: Option 1 of fork 1", t)
        self.assertIn("fast", t)
        self.assertEqual(info["same"], 2)

    def test_same_kind_first_newest_first_then_at_most_six_others(self):
        plant(self.state, 3, question="the empty list", start=0)
        plant(self.state, 10, question="the main button", start=3)
        t, info = diary.text(self.state, P, "the empty Deals list")
        self.assertLess(t.index("fork 2."), t.index("fork 1."))         # newest same-kind first
        self.assertLess(t.index("fork 0."), t.index("NEAREST OTHER KINDS"))
        self.assertEqual(info["other"], diary.OTHER_MAX)
        self.assertIn("1 pick ago", t)                                     # how old each one is, in picks

    def test_budget_holds_after_300_picks_and_oldest_are_condensed_not_dropped(self):
        long = lambda x, i: ("Option %d of fork %d. " % (i, x)) + "A dense dark dashboard with many cards and long labels. " * 8
        plant(self.state, 300, question=lambda x: "the empty list" if x % 2 else "the main button", desc=long)
        t, info = diary.text(self.state, P, "the empty Deals list")
        self.assertLessEqual(len(t), diary.DIARY_CHARS)
        self.assertGreater(info["digest"], 0)
        self.assertIn("OLDER PICKS OF THIS KIND, condensed", t)
        self.assertIn("condensed to this count", t)                        # never cut in silence: the count is stated
        self.assertEqual((memory.SHEET_MAX, memory.LEAN_MAX), (12, 8))     # the brain's other fixed sizes are untouched

    def test_a_split_is_stated_with_counts_and_the_newest_side(self):
        # amount: forks 0,1 the user took the fullest; forks 2 the user took the barest (newest)
        dials = lambda x, i: {"amount": (4 - i) if x < 2 else i}
        plant(self.state, 3, dials=dials, chosen=0)
        t, info = diary.text(self.state, P, "the empty Deals list")
        self.assertEqual(info["splits"], 1)
        self.assertRegex(t, r"Split on how much is shown: 2 picks went toward packed with content \(D2, D3\), 1 toward the bare minimum \(D1\); "
                            r"the newest of them \(D1\) went toward the bare minimum\.")

    def test_prune_only_removes_an_entry_three_newer_picks_contradict(self):
        dials = lambda x, i: {"amount": (4 - i) if x == 0 else i}       # fork 0 went full, forks 1..3 went bare
        plant(self.state, 4, dials=dials, chosen=0)
        t, info = diary.text(self.state, P, "the empty Deals list")
        self.assertEqual(info["archived"], ["F000"])
        self.assertNotIn("fork 0.", t)
        self.assertIn("1 older pick of this kind left out", t)
        self.assertEqual(len(self.state.read_jsonl("record.jsonl")), 4)    # kept on disk, nothing deleted or rewritten

    def test_winners_only_is_a_notes_file_filed_by_kind(self):
        plant(self.state, 2)
        t, _ = diary.text(self.state, P, "the empty Deals list", winners_only=True)
        self.assertNotIn("Passed over", t)
        self.assertIn("Picked: Option 0 of fork 1", t)


class TestVoter(Base):
    def test_no_peeking_marker_in_the_fork_being_guessed_is_never_read(self):
        """Foot-gun 1: fork N's answer carries a marker word; nothing the voter reads at fork N holds it, and the referee table is
        only ever written by learn after the click."""
        plant(self.state, 3)
        plant(self.state, 1, start=3, desc=lambda x, i: "ZEBRAMARKER option %d." % i)      # fork 3 = the one being guessed, already on disk
        m = {"pick_id": "F003", "project": P, "options": [html("f3", i) for i in range(3)], "question": "the empty list"}
        descs = ["plain option %d" % i for i in range(3)]
        diary.vote(m, P, self.state, descs)
        tag, prompt = self.fake.prompts[-1]
        self.assertTrue(tag.startswith("diary:"))
        self.assertNotIn("ZEBRAMARKER", prompt)
        self.assertNotIn("fork 3", prompt)
        self.assertIsNone(self.state.read_json(referee.FILE, None))

    def test_letters_map_back_through_a_non_identity_permutation(self):
        """Foot-gun 2: the returned index is the ORIGINAL option index."""
        plant(self.state, 1)
        m = {"pick_id": "Q1", "project": P, "options": [html("q", i) for i in range(4)], "question": "the empty list"}
        descs = ["DESC-%d" % i for i in range(4)]
        perm = [2, 0, 3, 1]
        for target in range(4):
            self.fake.diary_reply = lambda prompt, t=target: {
                "pick": re.search(r"OPTION ([A-Z]): DESC-%d" % t, prompt).group(1), "second": None, "why": "D1."}
            got = diary.vote(m, P, self.state, descs, perm)
            self.assertEqual(got["pick"], target)
            self.assertEqual(blind.LABELS[perm.index(target)], re.search(r"OPTION ([A-Z]): DESC-%d" % target, self.fake.prompts[-1][1]).group(1))

    def test_bad_reply_abstains_and_is_never_scored(self):
        """Foot-gun 3."""
        plant(self.state, 2)
        self.fake.diary_reply = lambda prompt: "{\"pick\": \"ZZ\""                     # cut off, unusable
        m = {"pick_id": "Q2", "project": P, "options": [html("q", i) for i in range(3)], "question": "the empty list"}
        got = diary.vote(m, P, self.state, ["a", "b", "c"])
        self.assertTrue(got["abstained"])
        self.assertIsNone(got["pick"])
        pred = {"pick": 1, "voters": {"dials": 1, "diary": None}, "context": {"thing": "list"}}
        self.assertIsNone(referee.updated(self.state, P, pred, 0))                   # one real voter: nothing to referee, nothing scored

    def test_clean_context_the_voter_never_sees_dials_lines_or_other_voters(self):
        """Memory mechanic 6: the two voters stay independent."""
        plant(self.state, 2)
        m = {"pick_id": "Q3", "project": P, "options": [html("q", i) for i in range(3)], "question": "the empty list"}
        diary.vote(m, P, self.state, ["a", "b", "c"])
        prompt = self.fake.prompts[-1][1]
        for word in ("GENERAL DIALS", "THIS PROJECT (", "FOR THE USER IN GENERAL", "YOUR LAST PICKS", "voters"):
            self.assertNotIn(word, prompt)

    def test_an_added_pick_changes_what_the_voter_reads(self):
        """Foot-gun 5: the model cache is keyed by the whole prompt (ghost/llm.py real_call hashes system + prompt + tag), so a new
        pick, which changes the prompt, can never return an old answer."""
        plant(self.state, 1)
        m = {"pick_id": "Q4", "project": P, "options": [html("q", i) for i in range(3)], "question": "the empty list"}
        diary.vote(m, P, self.state, ["a", "b", "c"])
        before = self.fake.prompts[-1][1]
        plant(self.state, 1, start=1)
        diary.vote(m, P, self.state, ["a", "b", "c"])
        self.assertNotEqual(before, self.fake.prompts[-1][1])


class TestReferee(Base):
    core = {"pick": 0, "second": 2, "used": "dial", "dial_view": {"pick": 0}, "context": {"thing": "list"}, "sure": 70}

    def test_agree_sets_agree_and_keeps_the_pick(self):
        out = referee.decide(self.core, {"dials": 0, "diary": 0}, None, self.state, P)
        self.assertIs(out["agree"], True)
        self.assertEqual(out["pick"], 0)
        self.assertNotIn("conflict", out)

    def test_disagree_with_no_record_falls_back_to_the_brain_and_second_is_the_other_voter(self):
        out = referee.decide(self.core, {"dials": 0, "diary": 1}, None, self.state, P)
        self.assertIs(out["agree"], False)
        self.assertEqual((out["pick"], out["second"], out["referee_used"]), (0, 1, "brain"))

    def test_disagree_follows_the_better_record_on_this_kind_and_then_asks(self):
        self.state.write_json(referee.FILE, {P: {"list": {"dials": [1, 4], "diary": [3, 4]}}})
        out = referee.decide(self.core, {"dials": 0, "diary": 1}, None, self.state, P)
        self.assertEqual((out["pick"], out["second"], out["referee_used"]), (1, 0, "diary"))
        self.assertTrue(out["conflict"])                                               # not the brain's own pick: its sure is not this pick's
        g = gate_mod.gate({"pick_id": "x", "options": ["a", "b", "c"]}, P, self.state,
                          prediction=dict(out, descs=["a", "b", "c"], order=[0, 1, 2], evidence=5.0, probs=[0.6, 0.2, 0.2]))
        self.assertEqual(g["action"], "ask")
        self.assertEqual(set(g["show"][:2]) if g["show_n"] >= 2 else {g["show"][0]}, {0, 1} if g["show_n"] >= 2 else {1})

    def test_kind_tie_goes_to_the_record_across_all_kinds(self):
        self.state.write_json(referee.FILE, {P: {"list": {"dials": [1, 2], "diary": [1, 2]}, referee.ALL: {"dials": [5, 6], "diary": [1, 6]}}})
        out = referee.decide(self.core, {"dials": 0, "diary": 1}, None, self.state, P)
        self.assertEqual((out["pick"], out["referee_used"]), (0, "dials"))

    def test_same_inputs_same_pick(self):
        """Foot-gun 6: no randomness; ties by the stated rule."""
        self.state.write_json(referee.FILE, {P: {"list": {"dials": [2, 3], "diary": [2, 3], "line": [0, 1]}}})
        outs = {json.dumps(referee.decide(self.core, {"dials": 0, "line": 2, "diary": 1}, None, self.state, P), sort_keys=True) for _ in range(20)}
        self.assertEqual(len(outs), 1)

    def test_newer_disagreements_count_more(self):
        tb = {}
        for _ in range(4):
            referee.score(tb, "list", {"dials": 0, "diary": 1}, 0)                     # dials right four times, long ago
        for _ in range(3):
            referee.score(tb, "list", {"dials": 0, "diary": 1}, 1)                     # diary right three times, lately
        self.assertGreater(referee._rate(tb["list"]["diary"]), referee._rate(tb["list"]["dials"]))

    def test_core_voters_reads_line_recent_and_dials_from_the_prediction(self):
        self.assertEqual(referee.core_voters({"pick": 1, "used": "line", "dial_view": {"pick": 0}}), {"dials": 0, "line": 1})
        self.assertEqual(referee.core_voters({"pick": 0, "used": "dial", "dial_view": {"pick": 0},
                                              "conflict": {"line": "recent", "line_pick": 2}}), {"dials": 0, "recent": 2})
        self.assertEqual(referee.core_voters({"pick": 0, "used": "guess", "dial_view": {"pick": None}}), {})


class TestEndToEnd(Base):
    def moment(self, i, divs):
        return dict(support.moment(i, divs, project=P), question="the empty list")

    def test_switch_off_is_exactly_the_old_brain(self):
        """Foot-gun 9 (and 7): with TWO_VOTERS False predict returns _brain's answer untouched; with no diary the referee adds only
        its three fields and changes nothing else."""
        m = self.moment(1, [1, 3, 5])
        predict_mod.TWO_VOTERS = False
        off = predict_mod.predict(m, P, self.state)
        self.assertNotIn("voters", off)
        predict_mod.TWO_VOTERS = True
        on = predict_mod.predict(m, P, self.state)                                    # no picks yet: the diary has nothing, no call
        self.assertEqual({k: v for k, v in on.items() if k not in ("voters", "agree", "referee_used", "diary", "brain_pick")}, off)
        self.assertEqual((on["agree"], on["referee_used"], on["diary"]), (None, None, None))
        self.assertFalse([c for c in self.fake.calls if c.startswith("diary")])

    def test_two_four_options_and_a_non_html_option_do_not_crash(self):
        predict_mod.TWO_VOTERS = True                                                 # the diary only votes with the switch on (Base puts it back)
        plant(self.state, 1)                                                          # one earlier pick, so the diary votes too
        for i, opts in enumerate((["just words, no html", "<p>b</p>"], [support.page(d) for d in (1, 2, 3, 4)])):
            m = {"pick_id": "E%d" % i, "project": P, "options": opts, "question": "the empty list"}
            pred = predict_mod.predict(m, P, self.state, descs=["A page with density %d." % j for j in range(len(opts))])
            self.assertIn(pred["pick"], range(len(opts)))
            self.assertIn(pred["voters"]["diary"], range(len(opts)))

    def test_referee_learns_after_the_click_exactly_once(self):
        """Foot-gun 4: the table moves in learn's own journal; a replayed learn of the same pick never counts twice."""
        m = self.moment(1, [1, 3, 5])
        pred = predict_mod.predict(m, P, self.state)
        pred = dict(pred, voters={"dials": 0, "diary": 1}, context={"thing": "list"})
        click = {"chosen": 1, "ms_to_pick": 4000, "signals": None, "source": "click", "action": "ask"}
        self.assertIsNone(self.state.read_json(referee.FILE, None))
        learn_mod.learn(m, pred, click, P, self.state)
        t1 = self.state.read_json(referee.FILE, None)
        learn_mod.learn(m, pred, click, P, self.state)
        self.assertEqual(self.state.read_json(referee.FILE, None), t1)
        self.assertEqual(t1[P]["list"]["diary"], [1.0, 1.0])
        self.assertEqual(t1[P]["list"]["dials"], [0.0, 1.0])
        row = [r for r in self.state.read_jsonl("record.jsonl") if r.get("pick_id") == m["pick_id"]][0]
        self.assertEqual(row["voters"], {"dials": 0, "diary": 1})

    def test_a_line_is_judged_on_its_own_pick_when_the_referee_followed_another_voter(self):
        with support.ANY_LINE:
            ln = memory.lean(self.state, P)
            lid = ln.add("You go for the densest option.", "density", "dense").split(":")[-1]
            ln.save()
            m = self.moment(2, [1, 3, 5])
            pred = predict_mod.predict(m, P, self.state)
            pred = dict(pred, pick=1, line=lid, used="line", voters={"line": 2, "diary": 1})
            learn_mod.learn(m, pred, {"chosen": 2, "ms_to_pick": 4000, "source": "click", "action": "ask"}, P, self.state)
            held = memory.lean(self.state, P).get(lid)
            self.assertGreater(held["held"], 0)                                       # the line said 2, the user picked 2: it held
            self.assertEqual(held["broke"], 0)


class TestReviewOne(Base):
    def test_cap_path_drops_the_oldest_full_entry_until_it_fits(self):
        """Review finding 2: every part counted at its real length, split lines included; the oldest full entries move to the digest."""
        names = [d for d in ("amount", "roominess", "structure", "word_push", "emphasis") if d in dials.NAMES]
        plant(self.state, 300, k=2, desc=lambda x, i: ("Option %d fork %d " % (i, x) + "x" * 120)[:120],
              dials=lambda x, i: {d: (4 * i if x % 2 else 4 - 4 * i) for d in names})
        t, info = diary.text(self.state, P, "the empty list")
        self.assertLessEqual(len(t), diary.DIARY_CHARS)
        self.assertGreater(info["splits"], 0)
        self.assertLess(info["same"], diary.KIND_CAP)                          # the cap bit: fewer than 40 in full, the rest condensed
        small, sinfo = diary.text(self.state, P, "the empty list", chars=6000)
        self.assertLessEqual(len(small), 6000)
        self.assertLess(sinfo["same"], info["same"])

    def test_over_the_cap_the_voter_abstains_and_says_so(self):
        plant(self.state, 3)
        m = {"pick_id": "Q9", "project": P, "options": [html("q", i) for i in range(3)], "question": "the empty list"}
        real = diary.text
        diary.text = lambda *a, **k: real(*a, **dict(k, chars=50))
        try:
            got = diary.vote(m, P, self.state, ["a", "b", "c"])
        finally:
            diary.text = real
        self.assertTrue(got["abstained"])
        self.assertFalse([c for c in self.fake.calls if c.startswith("diary")])   # nothing past the cap was ever sent

    def test_arm_five_is_silent_when_both_voters_are_silent(self):
        """Review finding 3."""
        predict_mod.TWO_VOTERS = False                                            # also: no winners-only call when the switch is off
        pred = {"pick": 1, "brain_pick": 1, "voters": {"line": 1}, "descs": ["a", "b"], "order": [0, 1], "context": {"thing": "list"}}
        k = compare_mod._knock(pred, {"pick_id": "Z", "options": ["a", "b"], "question": "the empty list"}, P, self.state, {}, 1, True, True)
        self.assertEqual((k["ref2"], k["ref3"], k["dials"], k["diary"], k["silent2"]), (None, None, None, None, True))
        self.assertFalse(self.fake.calls)
        self.assertIn("both silent", "\n".join(compare_mod.knock_table([k])))

    def test_a_slow_referee_needs_disagreements_before_it_leaves_the_dials(self):
        tb = {}
        referee.score(tb, "list", {"dials": 0, "diary": 1}, 1)                  # one lucky diary win
        self.assertEqual(referee.choose({"dials": 0, "diary": 1}, "list", tb, 0)[0], 1)
        self.assertEqual(referee.choose({"dials": 0, "diary": 1}, "list", tb, 0, min_n=2.5)[0], 0)


class TestDialsLearnTheSameUnderTheReferee(support.DialBase):
    """Review finding 1: the referee's pick never leaks into how the dials learn. The same clicks, the switch off (main's brain) and on
    with a diary that the referee follows against the dials: the dials' stored rows and their views match on every fork."""

    def setUp(self):                                                              # the switch is a module global: put it back after the test
        super().setUp()
        self.addCleanup(setattr, predict_mod, "TWO_VOTERS", predict_mod.TWO_VOTERS)

    SEQ =[([{"color": 4}, {"color": 1}], 1), ([{"color": 3}, {"color": 0}, {"color": 2}], 1), ([{"color": 1}, {"color": 4}], 0),
           ([{"color": 0}, {"color": 3}], 0), ([{"color": 4}, {"color": 2}, {"color": 0}], 2), ([{"color": 1}, {"color": 3}], 0),
           ([{"color": 3}, {"color": 1}], 1), ([{"color": 2}, {"color": 0}], 1)]

    def run_seq(self, on):
        predict_mod.TWO_VOTERS = on
        good = self.fake

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("diary"):                                          # the diary always says the option with the LOUDEST color
                return json.dumps({"pick": re.findall(r"OPTION ([A-Z]):", prompt)[-1], "second": None, "why": "D1."})
            return good(system, prompt, cache_dir, tag, must_match, image_dir, validate)
        llm.call = call
        if on:
            self.state.write_json(referee.FILE, {"alpha": {referee.ALL: {"diary": [40.0, 40.0], "dials": [0.0, 40.0]}}})
        views, overruled = [], 0
        for i, (vecs, chosen) in enumerate(self.SEQ):
            m = {"pick_id": "S%d" % i, "project": "alpha", "options": self.opts("s%d" % i, *vecs), "question": "the main button"}
            p = gate_mod.gate(m, "alpha", self.state)["prediction"]                 # as live and the replay do: learn gets the gate's chance
            overruled += p.get("brain_pick", p["pick"]) != p["pick"]
            views.append(p["dial_view"])
            learn_mod.learn(m, p, {"chosen": chosen, "ms_to_pick": 2000, "action": "ask", "source": "click"}, "alpha", self.state)
            self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": m["pick_id"], "project": "alpha", "question": m["question"],
                                                    "options": m["options"], "chosen": chosen, "action": "asked"})   # as fork.ask leaves it
        rows = [{k: v for k, v in r.items() if k in ("predicted", "used", "weight", "dials_learned", "brain_right", "right")}
                for r in self.state.read_jsonl("record.jsonl")]
        return views, memory.sheet(self.state).dials, memory.lean(self.state, "alpha").dials, rows, overruled

    def test_dials_match_with_and_without_the_referee(self):
        off = self.run_seq(False)
        self.tearDown()
        self.setUp()
        on = self.run_seq(True)
        self.assertGreater(on[4], 0)                                              # the referee really did follow the diary somewhere
        self.assertEqual(on[0], off[0])                                           # the dials' view at every fork
        self.assertEqual(on[1], off[1])                                           # every stored dial row on the sheet (weights included)
        self.assertEqual(on[2], off[2])                                           # and on the project lean
        for a, b in zip(on[3], off[3]):
            self.assertEqual(a["weight"], b["weight"])                            # the break weight comes from the brain's own pick
            self.assertEqual(a.get("brain_right"), b.get("brain_right"))


class TestNoPeekThroughTheRealPaths(support.DialBase):
    """Foot-gun 1 through the live fork.ask path and the compare replay: at fork k the diary block holds no pick from fork k or later."""

    def setUp(self):                                                              # the switch is a module global: put it back after the test
        super().setUp()
        self.addCleanup(setattr, predict_mod, "TWO_VOTERS", predict_mod.TWO_VOTERS)
        predict_mod.TWO_VOTERS = True                                             # the diary only reads its past with the switch on

    def spy(self):
        seen, good = [], self.fake

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("diary:"):
                seen.append(prompt.split("THIS CHOICE:")[0])
                return json.dumps({"pick": re.findall(r"OPTION ([A-Z]):", prompt)[0], "second": None, "why": "D1."})
            if tag.startswith("notes:"):
                return '{"pick": "%s"}' % re.findall(r"OPTION ([A-Z]):", prompt)[0]
            return good(system, prompt, cache_dir, tag, must_match, image_dir, validate)
        llm.call = call
        return seen

    def make(self, st, n=6):
        for i in range(n):
            files = []
            for j, h in enumerate(self.opts("c%d" % i, {"color": 0}, {"color": 4})):
                p = os.path.join(self.tmp, "c%d-%d.html" % (i, j))
                with open(p, "w") as fh:
                    fh.write(h)
                files.append(p)
            fork.ask("alpha", "a button MARK%d" % i, files, st, runner=FakeWindow(click_at(0, cards=2)))

    def check(self, seen):
        self.assertTrue(seen)
        for j, block in enumerate(seen):                                          # seen[j] is fork j+1 (fork 0 has no past, no call)
            ks = [int(x) for x in re.findall(r"MARK(\d+)", block)]
            self.assertTrue(ks)
            self.assertLess(max(ks), j + 1, block[:300])                          # only earlier forks, never this one or a later one
            self.assertIn(j, ks)                                                  # and the one just before it is there

    def test_live_fork_ask(self):
        seen = self.spy()
        self.make(self.state)
        self.check(seen)

    def test_compare_replay(self):
        src = os.path.join(self.tmp, "practice_state")
        os.makedirs(src)
        self.make(State(src))
        import shutil as sh
        sh.copy(self.state.path("see.json"), os.path.join(src, "see.json"))
        sh.copy(self.state.path(see.DIALS_FILE), os.path.join(src, see.DIALS_FILE))
        seen = self.spy()
        compare_mod.compare(src, max_calls=500)
        self.check(seen)
        self.assertEqual(len(seen), 5)                                            # forks 2..6 have a past; fork 1 reads nothing


FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "main_13b3cb1_predictions.json")
MAIN_SEQ = [([{"color": 4}, {"color": 1}], 1), ([{"color": 3, "amount": 1}, {"color": 0, "amount": 3}, {"color": 2, "amount": 2}], 1),
            ([{"color": 1}, {"color": 4}], 0), ([{"amount": 0}, {"amount": 4}, {"amount": 2}, {"amount": 3}], 0),
            ([{"color": 4}, {"color": 2}, {"color": 0}], 2), ([{"color": 1}, {"color": 3}], 0), ([{"amount": 1}, {"amount": 3}], 0)]


def main_sequence(case):
    """The fixed click sequence whose predictions main (13b3cb1) produced. Writes fork rows too, so a diary would have something to read.
    -> one dict per fork of every field main's predict and gate return."""
    out = []
    for i, (vecs, chosen) in enumerate(MAIN_SEQ):
        m = {"pick_id": "M%d" % i, "project": "alpha", "options": case.opts("m%d" % i, *vecs), "question": "the main button"}
        g = gate_mod.gate(m, "alpha", case.state)
        p = g["prediction"]
        out.append({"action": g["action"], "show": g["show"], "chance": g["chance"],
                    **{k: p.get(k) for k in ("pick", "second", "sure", "used", "evidence", "probs", "dial", "line", "reason")}})
        learn_mod.learn(m, p, {"chosen": chosen, "ms_to_pick": 2500, "action": "ask", "source": "click"}, "alpha", case.state)
        case.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": m["pick_id"], "project": "alpha", "question": m["question"],
                                                "options": m["options"], "chosen": chosen, "action": "asked"})
    out.append({"sheet_dials": memory.sheet(case.state).dials, "lean_dials": memory.lean(case.state, "alpha").dials})
    return json.loads(json.dumps(out))


class TestSwitchOffEqualsMain(support.DialBase):
    """Foot-gun 9 against MAIN's own output (recorded once from a clean copy of 13b3cb1 into tests/fixtures), not the branch against itself."""

    def test_switch_off_reproduces_main(self):
        predict_mod.TWO_VOTERS = False
        with open(FIXTURE) as f:
            self.assertEqual(main_sequence(self), json.load(f))


if __name__ == "__main__":
    unittest.main()
