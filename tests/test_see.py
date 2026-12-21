"""Describing options (ghost/see.py) and the model-call budget (ghost/llm.py). Fake model and fake picture-drawer; never the Chrome app."""
import concurrent.futures as cf, json, os, re, sys, threading, time, unittest
from tests.support import patient


from tests.support import HermeticCase, Base, DialBase, page, moment, fake_render
from ghost import dials, learn as learn_mod, llm, memory, predict as predict_mod, see
from ghost.state import State


class TestSee(Base):
    def test_description_is_cached_by_content_hash(self):
        a, b = page(3), page(7)
        d1 = see.describe_options([a, b], self.state)
        n_see = len([t for t in self.fake.calls if t.startswith("see")])
        d2 = see.describe_options([b, a, page(3)], self.state)
        self.assertEqual(len([t for t in self.fake.calls if t.startswith("see")]), n_see)
        self.assertEqual(d2[0], d1[1])
        self.assertEqual(d2[1], d1[0])
        self.assertIn("density 7", d1[1])
        self.assertEqual(see.sources([a, b], self.state), ["picture", "picture"])

    def test_one_call_describes_all_new_options_and_they_are_drawn_at_the_same_time(self):
        barrier = threading.Barrier(4, timeout=patient(5))

        def render(html_text, out_path):
            barrier.wait()                      # only passes if all 4 options are being drawn at once
            fake_render(html_text, out_path)
        see.render_png = render
        d = see.describe_options([page(1), page(2), page(3), page(4)], self.state)
        self.assertEqual(len([t for t in self.fake.calls if t.startswith("see")]), 1)
        self.assertEqual(["density %d" % i in d[i - 1] for i in range(1, 5)], [True] * 4)

    def test_falls_back_to_the_code_when_the_picture_path_fails(self):
        def boom(*a, **k):
            raise RuntimeError("model cannot open pictures")
        llm.call = boom
        orig_code, see.code_description = see.code_description, lambda h: "(from the code, not from sight) test"
        try:
            d = see.describe_options([page(2)], self.state)
        finally:
            see.code_description = orig_code
        self.assertIn("not from sight", d[0])
        self.assertEqual(see.sources([page(2)], self.state), [None])          # a fallback is never cached
        self.assertEqual(self.state.read_json("see.json", {}), {})


class TestNoDockIcon(HermeticCase):
    def test_drawing_never_uses_the_chrome_app(self):
        src = ""
        for name in ("see.py", "learn.py"):
            with open(os.path.join(os.path.dirname(see.__file__), name)) as fh:
                src += fh.read()
        self.assertNotIn("render.CHROME", src)
        self.assertNotIn("render.traits", src)
        self.assertNotIn("Google Chrome", see.headless_shell() or "")

    def test_no_shell_means_render_error_not_the_chrome_app(self):
        os.environ["GHOST_SHELL"] = "/nonexistent/shell"        # HermeticCase puts the environment back after the test
        with self.assertRaises(see.render.RenderError):
            see.render_png("<p>x</p>", os.path.join(self.tmp, "never.png"))


class TestSeeThreaded(Base):
    def test_four_threads_lose_no_description_and_leave_valid_json(self):
        barrier = threading.Barrier(4, timeout=patient(10))
        inner = self.fake

        def gated(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("see"):          # force all 4 threads to have READ the cache before any of them writes
                try:
                    barrier.wait()
                except threading.BrokenBarrierError:
                    pass
            return inner(system, prompt, cache_dir, tag, must_match, image_dir=image_dir, validate=validate)
        llm.call = gated
        moments = [[page(10 * i + j + 1) for j in range(4)] for i in range(4)]      # 16 different options
        with cf.ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda m: see.describe_options(m, self.state), moments))
        self.assertEqual(len(self.state.read_json("see.json", None)), 16)


class TestCap(Base):
    def test_call_cap_stops_spending(self):
        llm.call_cap, llm.calls_made = 2, 0
        llm._spend(); llm._spend()
        with self.assertRaises(llm.CallCapReached):
            llm._spend()


class TestCapCountsAttempts(HermeticCase):
    def setUp(self):
        super().setUp()
        self.cache = os.path.join(self.tmp, "cache")          # the model-call cache folder, alone so its files can be counted
        os.makedirs(self.cache)
        self._saved = (llm.call, llm._run, llm._sleep, llm.calls_made, llm.call_cap)
        llm.call, llm._sleep, llm.calls_made = llm.real_call, (lambda s: None), 0

    def tearDown(self):
        llm.call, llm._run, llm._sleep, llm.calls_made, llm.call_cap = self._saved
        super().tearDown()

    def test_every_retry_counts_against_the_cap(self):
        llm.call_cap = 4
        llm._run = lambda *a: (1, "", "fail")
        with self.assertRaises(RuntimeError):
            llm.real_call("s", "p", self.cache, "t", r"\S")
        self.assertEqual(llm.calls_made, 3)                     # 3 attempts = 3 spent, not 1
        with self.assertRaises(llm.CallCapReached):
            llm.real_call("s", "p2", self.cache, "t2", r"\S")
        self.assertEqual(llm.calls_made, 4)

    def test_there_is_a_default_cap_that_must_be_raised_on_purpose(self):
        self.assertEqual(llm.DEFAULT_CAP, 20)
        self.assertIsNotNone(self._saved[4])

    def test_a_reply_with_braces_but_bad_json_is_retried_and_never_cached(self):
        llm.call_cap = 10
        replies = iter([(0, '{"pick": oops}', ""), (0, '{"pick": "K"}', "")])
        llm._run = lambda *a: next(replies)
        out = llm.real_call("s", "p", self.cache, "t", r"\{.*\}", validate=llm.parse_json)
        self.assertEqual(out, '{"pick": "K"}')
        self.assertEqual(llm.calls_made, 2)
        files = os.listdir(self.cache)
        self.assertEqual(len(files), 1)
        with open(os.path.join(self.cache, files[0])) as fh:
            self.assertEqual(json.load(fh)["out"], '{"pick": "K"}')


class TestBadReplyIsNeverCached(Base):
    def setUp(self):
        super().setUp()
        self.real = (llm._run, llm._sleep)
        llm.call, llm._sleep = llm.real_call, (lambda s: None)
        llm.call_cap = 20

    def tearDown(self):
        llm._run, llm._sleep = self.real
        super().tearDown()

    def _files(self):
        return [f for f in os.listdir(self.state.cache_dir) if f.endswith(".json")]

    def _learn(self):
        m = moment(1, [2, 9, 4, 1])
        p = {"pick": 1, "second": None, "reason": "r", "sure": 50, "line": "none", "pick_id": "M001", "project": "alpha", "descs": ["a"] * 4}
        return learn_mod.learn(m, p, {"chosen": 1, "ms_to_pick": 15000}, "alpha", self.state)

    def test_learn_reply_of_the_wrong_shape_is_retried_not_cached(self):
        for bad in ('{"new": ["dense"]}', '{"rewrite": "S1"}', '{"supports": [["S1"]]}'):
            with self.subTest(bad=bad):
                llm.calls_made = 0
                llm._run = lambda *a, b=bad: (0, b, "")
                with self.assertRaises(RuntimeError):
                    self._learn()
                self.assertEqual(self._files(), [])
                self.assertEqual(llm.calls_made, 3)              # three failed attempts, each counted
                with self.assertRaises(RuntimeError):            # and the next try asks the model again instead of replaying the bad reply
                    self._learn()
                self.assertEqual(llm.calls_made, 6)

    def test_a_good_reply_after_a_bad_one_is_used(self):
        replies = iter([(0, '{"new": ["dense"]}', ""), (0, '{"supports": [], "new": []}', "")])
        llm._run = lambda *a: next(replies)
        self._learn()
        self.assertEqual(len(self._files()), 1)

    def test_predict_reply_with_a_sure_that_is_not_a_number_is_retried_not_cached(self):
        for bad in ('{"pick": "K", "sure": "high"}', '{"pick": "K", "sure": null}', '{"pick": "K", "sure": [80]}',
                    '{"pick": "K", "sure": 80, "line": ["S1"]}', '{"pick": "K", "sure": 80, "reason": 5}', '[1, 2]'):
            with self.subTest(bad=bad):
                llm._run = lambda *a, b=bad: (0, b, "")
                with self.assertRaises(RuntimeError):
                    predict_mod.predict(moment(1, [1, 2, 3, 4]), "alpha", self.state, descs=["a"] * 4)
                self.assertEqual(self._files(), [])

    def test_an_old_bad_reply_already_in_the_cache_is_not_trusted(self):
        def fresh(name):
            self.state = State(os.path.join(self.tmp, name, "ghost_state"))
            sh = memory.sheet(self.state)
            sh.add("You always go for the densest option.", "density", "dense")
            sh.save()
        llm._run = lambda *a: (0, '{"supports": [], "new": []}', "")
        fresh("one")
        self._learn()
        (name,) = self._files()
        old_cache = self.state.cache_dir
        fresh("two")                                                    # same lines, same prompt, so the same cache key
        with open(os.path.join(self.state.cache_dir, name), "w") as fh:  # an older version cached a wrongly shaped reply
            json.dump({"tag": "x", "out": '{"new": ["dense"]}'}, fh)
        self._learn()                                                   # must ask again, not raise AttributeError
        with open(os.path.join(self.state.cache_dir, name)) as fh:
            self.assertNotIn("dense", json.load(fh)["out"])


class TestSeeGivesDials(Base):
    def _model(self, rate=True, fail_dials=False):
        self.seen = []

        def model(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            kind = tag.split(":")[0]
            self.seen.append(kind)
            if kind == "see":
                names = sorted(os.listdir(image_dir))
                out = json.dumps({n: ({"text": "A dark page with a quiet button and short copy, picture %s." % n,
                                       "dials": {"color": i, "amount": "x"}} if rate else "A dark page with short copy, picture %s." % n)
                                  for i, n in enumerate(names)})
            elif kind == "dials":
                if fail_dials:
                    raise RuntimeError("model down")
                keys = re.findall(r"OPTION ([0-9a-f]{8}):", prompt)
                out = json.dumps({k: {"color": 4 - i} for i, k in enumerate(keys)})
            else:
                raise AssertionError(tag)
            if validate:
                validate(out)
            return out
        llm.call = model

    def test_the_one_picture_call_rates_the_options_side_by_side_and_it_is_cached_per_set(self):
        self._model()
        a, b, c = page(3), page(5), page(7)
        texts, vecs = see.describe_with_dials([a, b], self.state)
        self.assertEqual(self.seen, ["see"])                               # descriptions AND dials from ONE call, no second call
        self.assertEqual(sorted(v["color"] for v in vecs), [0, 1])
        self.assertIsNone(vecs[0]["amount"])
        self.assertEqual(see.describe_with_dials([b, a], self.state)[1], vecs[::-1])     # the same set again: from the cache
        self.assertEqual(self.seen, ["see"])
        see.describe_with_dials([a, c], self.state)                        # a new option: the set is drawn and rated again, as a set
        self.assertEqual(self.seen, ["see", "see"])
        self.assertTrue(all(see.option_dials_cached([a, c], self.state)))

    def test_options_described_before_the_dials_get_them_from_one_text_call_then_the_cache(self):
        self._model(rate=False)
        a, b = page(3), page(5)
        texts, vecs = see.describe_with_dials([a, b], self.state)          # an older reply shape: descriptions only
        self.assertEqual(self.seen, ["see", "dials"])
        self.assertEqual(sorted(v["color"] for v in vecs), [3, 4])
        see.describe_with_dials([a, b], self.state)
        self.assertEqual(self.seen, ["see", "dials"])

    def test_an_option_seen_only_from_its_code_gets_no_dials_and_no_dial_call(self):
        llm.call = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no pictures"))
        self.assertEqual(see.describe_with_dials([page(1), page(2)], self.state)[1], [None, None])
        self._model()
        descs = ["(from the code, not from sight) x", "(from the code, not from sight) y"]
        self.assertEqual(see.option_dials([page(1), page(2)], descs, self.state), [None, None])
        self.assertEqual(self.seen, [])                                     # nothing was asked

    def test_a_failed_dial_call_is_not_repeated_for_ten_minutes(self):
        self._model(rate=False, fail_dials=True)
        a, b = page(3), page(5)
        see.describe_with_dials([a, b], self.state)
        see.describe_with_dials([a, b], self.state)
        self.assertEqual(self.seen, ["see", "dials"])                      # the second predict did not repeat the failing call
        rows = self.state.read_json(see.DIALS_FILE, {})
        k = see.fork_key([a, b])
        rows[k]["failed_at"] -= see.DIAL_RETRY_AFTER + 1
        self.state.write_json(see.DIALS_FILE, rows)
        self._model(rate=False)
        self.assertTrue(all(see.describe_with_dials([a, b], self.state)[1]))
        self.assertEqual(self.seen, ["dials"])

    def test_dials_file_is_capped_after_300_forks_and_expired_failure_markers_leave(self):
        old_fail = [page(9001), page(9002)]
        see._store_set(self.state, old_fail, {"failed_at": time.time() - see.DIAL_RETRY_AFTER - 5})
        sets = []
        for i in range(300):
            opts = [page(10 * i + 1), page(10 * i + 2)]
            see._store_set(self.state, opts, {see.option_key(h): dict({n: None for n in dials.NAMES}, color=j) for j, h in enumerate(opts)})
            sets.append(opts)
        rows = self.state.read_json(see.DIALS_FILE, {})
        self.assertEqual(len(rows), see.DIAL_SETS_MAX)
        self.assertNotIn(see.fork_key(old_fail), rows)                  # the expired marker is gone
        self.assertFalse(any("failed_at" in v for v in rows.values()))
        self.assertTrue(all(see.option_dials_cached(sets[-1], self.state)))       # the newest are kept
        self.assertFalse(any(see.option_dials_cached(sets[0], self.state)))       # the oldest left

    def test_stats_reads_out_the_dials(self):
        from ghost import fork
        sh = memory.sheet(self.state)
        sh.add_dial_click("color", {"v": [0, 4], "c": 0, "w": 1.0, "p": "beta", "id": "x"}, 40)     # learned on another project
        sh.save()
        out = fork.stats("alpha", self.state)
        self.assertEqual(out["dials"][0]["dial"], "color")
        self.assertIn("how loud the color is", out["dials"][0]["text"])
        self.assertEqual(set(out["used"]), {"line", "dial", "guess"})


class TestAnyKindOfOption(DialBase):
    def test_wrapping_and_kinds(self):
        from ghost import fork
        t = fork.wrap("Ship faster", "text")
        self.assertEqual(dials.kind_of(t), "text")
        self.assertIn("font:600 44px", t)                                   # a title: large type
        c = fork.wrap("def f(x):\n    return x", "code")
        self.assertEqual(dials.kind_of(c), "code")
        self.assertIn("monospace", c)
        self.assertEqual(dials.kind_of("<html><body>x</body></html>"), "page")
        self.assertEqual(fork.option_kind("a.md"), "text")
        self.assertEqual(fork.option_kind("a.py"), "code")
        self.assertLessEqual(len(dials.DIALS), dials.MAX_DIALS)
        for k in ("length", "formality", "warmth", "terseness", "comments", "naming"):
            self.assertIn(k, dials.NAMES)

    def test_a_wording_fork_never_moves_the_roundness_dial(self):
        from ghost import fork
        opts = [fork.wrap("Get started", "text"), fork.wrap("Start your free trial today and see the difference", "text")]
        rated = self.state.read_json(see.DIALS_FILE, {})
        rated[see.fork_key(opts)] = {see.option_key(opts[0]): dict({n: None for n in dials.NAMES}, roundness=0, length=0, warmth=1),
                                     see.option_key(opts[1]): dict({n: None for n in dials.NAMES}, roundness=4, length=3, warmth=3)}
        self.state.write_json(see.DIALS_FILE, rated)
        vecs = see.option_dials_cached(opts, self.state)
        self.assertIsNone(vecs[0]["roundness"])                             # does not apply to text, whatever the rater said
        self.assertEqual(vecs[1]["length"], 3)
        cache = self.state.read_json("see.json", {})
        for i, h in enumerate(opts):
            cache[see.option_key(h)] = {"text": "A line of copy, density %d." % (i + 1), "source": "picture"}
        self.state.write_json("see.json", cache)
        m = {"pick_id": "w1", "project": "alpha", "options": opts}
        p = predict_mod.predict(m, "alpha", self.state)
        learn_mod.learn(m, p, {"chosen": 0, "ms_to_pick": 9000, "action": "ask"}, "alpha", self.state)
        self.assertNotIn("roundness", memory.sheet(self.state).dials)
        self.assertIn("length", memory.sheet(self.state).dials)


if __name__ == "__main__":
    unittest.main()
