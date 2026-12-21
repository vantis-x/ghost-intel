"""Starting from history as context (ghost/seed.py), no fixed pick count, and made-up users end to end: random clickers never act. Temp git repos and the stub model in tests/seed_sim.py."""
import itertools, json, os, random, subprocess, sys, time, unittest


from tests.support import HermeticCase, Base, DialBase
from ghost import dials, gate as gate_mod, learn as learn_mod, links as links_mod, llm, memory, predict as predict_mod, seed as seed_mod


class TestSharperNotLonger(DialBase):
    BUDGET = 60000                     # characters a prediction may read, after 200 picks

    def test_what_a_prediction_reads_stays_under_a_fixed_budget_after_200_picks(self):
        rng = random.Random(2)
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        for i in range(200):
            d = rng.sample(["color", "roundness", "roominess", "emphasis", "amount", "lightness"], 2)
            vecs = [{x: rng.randint(0, 4) for x in d} for _ in range(rng.choice((2, 3, 4)))]
            if all(v == vecs[0] for v in vecs):
                continue
            proj = rng.choice(("alpha", "beta"))
            m = {"pick_id": "big%d" % i, "project": proj, "options": self.opts("big%d" % i, *vecs), "question": rng.choice(("a button", "a table"))}
            p = predict_mod.predict(m, proj, self.state)
            learn_mod.learn(m, p, {"chosen": rng.randrange(len(vecs)), "ms_to_pick": 9000, "action": "ask"}, proj, self.state)
        size = memory.reads_chars(self.state, "alpha")
        self.assertLess(size, self.BUDGET)
        sh = memory.sheet(self.state)
        self.assertLessEqual(len(sh.links), links_mod.LINKS_MAX)
        self.assertTrue(all(len(v) <= dials.SHEET_OBS_MAX for v in sh.dials.values()))
        self.assertLessEqual(len(sh.lines), memory.SHEET_MAX)


class TestHistorySeed(Base):
    def _repo(self):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo)
        run = lambda *a: subprocess.run(["git", "-C", repo] + list(a), check=True, capture_output=True,
                                        env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
        run("init", "-q")
        css = os.path.join(repo, "a.css")

        def commit(text, msg):
            with open(css, "w") as f:
                f.write(text)
            run("add", "a.css")
            run("commit", "-qm", msg)
        commit(".card { border-radius: 16px; padding: 8px; }\n", "start")
        commit(".card { border-radius: 2px; padding: 8px; }\n", "sharper corners")           # kept
        commit(".card { border-radius: 2px; padding: 40px; }\n", "airy")                     # redone right after: not kept
        commit(".card { border-radius: 2px; padding: 8px; }\n", "back to tight")
        with open(os.path.join(repo, "b.css"), "w") as f:
            f.write(".x { color: #ff0000; } /* api_key = abc */\n")
        run("add", "b.css")
        run("commit", "-qm", "private")
        with open(os.path.join(repo, "b.css"), "w") as f:
            f.write(".x { color: #888888; } /* api_key = abc */\n")
        run("add", "b.css")
        run("commit", "-qm", "private 2")
        return repo

    def _notes(self):
        d = os.path.join(self.tmp, "notes")
        os.makedirs(d)
        with open(os.path.join(d, "feedback-design-quiet.md"), "w") as f:
            f.write('The user said "I want the colors way quieter than this, almost grey" about the dashboard.\n')
        with open(os.path.join(d, "user-owner.md"), "w") as f:
            f.write('"this file is not about looks at all really"\n')
        return d

    def _model(self):
        def seedcall(prompt):
            return json.dumps([{"i": 0, "about_look": True, "applies": "this", "dial": "color", "end": 0, "topic": "color", "stance": "quiet"}])
        good = self.fake

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("seed:"):
                self.fake.calls.append(tag)
                return seedcall(prompt)
            return good(system, prompt, cache_dir, tag, must_match, image_dir, validate)
        llm.call = call

    def test_seed_reads_kept_and_redone_changes_skips_private_and_is_idempotent(self):
        repo, notes = self._repo(), self._notes()
        self._model()
        self.assertEqual([os.path.basename(p) for p in seed_mod.note_files(notes)], ["feedback-design-quiet.md"])   # not the user-* note
        text, counts = seed_mod.run("alpha", [repo], 100, self.state, notes_dir=notes)
        self.assertEqual(counts["skipped_private"], 2)
        self.assertEqual(counts["redone"], 1)
        ln = memory.lean(self.state, "alpha")
        self.assertEqual((ln.dials, ln.lines), ({}, []))            # nothing on the project: history is general context
        ctx = memory.sheet(self.state).ctx
        quote = [c for c in ctx if c["kind"] == "notes"]
        self.assertEqual([c["text"] for c in quote], ['From your notes: "I want the colors way quieter than this, almost grey"'])   # word for word
        self.assertTrue(quote[0]["src"].endswith("feedback-design-quiet.md"))
        self.assertEqual(quote[0]["project"], "alpha")
        snap = json.dumps(memory.sheet(self.state).snapshot(), sort_keys=True)
        seed_mod.run("alpha", [repo], 100, self.state, notes_dir=notes)       # twice: nothing doubles
        self.assertEqual(json.dumps(memory.sheet(self.state).snapshot(), sort_keys=True), snap)
        self.assertIn("Context (", text)
        self.assertIn("never changes a pick", text)
        self.assertIn("model calls used", text)

    def test_one_repos_history_never_adds_a_dial_item(self):
        repo = self._repo()
        items, counts = seed_mod.git_items(repo, 100)
        self.assertTrue(items)                                                 # the code rules still measure the changes ...
        redo = [i for i in items if i["dial"] == "roominess" and i["after"] == 4]
        self.assertTrue(redo and not redo[0]["kept"])                          # ... and still count an undone change the other way
        self.assertNotIn("w", items[0])                                        # ... but nothing carries a weight
        seed_mod.run("alpha", [repo], 100, self.state, repo_md=False)
        self.assertEqual(memory.sheet(self.state).dials, {})
        self.assertEqual(memory.lean(self.state, "alpha").dials, {})

    def test_dry_run_writes_nothing_and_says_practice(self):
        repo, notes = self._repo(), self._notes()
        self._model()
        before = sorted(os.listdir(self.state.root))
        text, _ = seed_mod.run("alpha", [repo], 100, self.state, dry_run=True, notes_dir=notes)
        self.assertEqual(text.splitlines()[0], "PRACTICE, NOT A RESULT")
        self.assertEqual(sorted(os.listdir(self.state.root)), before)
        self.assertEqual(memory.sheet(self.state).ctx, [])
        self.assertEqual(os.listdir(self.state.cache_dir), [])

    def test_a_note_about_another_project_is_never_used_for_this_one(self):
        self.assertTrue(seed_mod.other_project("/m/project-demoapp-design-notes.md", "shopfront"))
        self.assertFalse(seed_mod.other_project("/m/project-demoapp-design-notes.md", "demo-app"))
        self.assertFalse(seed_mod.other_project("/m/reference-brand-and-design.md", "shopfront"))

    def test_git_is_only_ever_read(self):
        with self.assertRaises(AssertionError):
            seed_mod._git(self.tmp, "commit", "-m", "x")


class TestHistoryIsNotAVote(DialBase):
    def _seed(self):
        seed_mod.apply("alpha", [seed_mod._ctx("git", "Tends to go muted on color loudness: 29 of 30 UI changes in alpha went that way.",
                                               "git s000", "alpha", "2026-12-01", time.time())], self.state)

    def test_history_gives_the_dials_nothing_so_the_first_fork_is_still_blind(self):
        self._seed()
        far = {"pick_id": "f1", "project": "alpha", "options": self.opts("f1", {"color": 0}, {"color": 4})}
        g = gate_mod.gate(far, "alpha", self.state)
        self.assertEqual((g["prediction"]["used"], g["action"]), ("guess", "ask"))
        self.assertEqual(g["prediction"]["evidence"], 0.0)

    def test_live_clicks_alone_make_the_dials_call(self):
        self._seed()
        for i in range(6):
            self.click("live%d" % i, [{"color": 0}, {"color": 4}], 1, ms=4000)   # the user keeps taking the loud one, live
        p = self.ask("after", [{"color": 0}, {"color": 4}])
        self.assertEqual(p["pick"], 1)                                          # the "muted" history line did not get a say


class TestNoFixedCountEndToEnd(HermeticCase):
    def test_a_habit_user_with_history_context_acts_exactly_when_without_it_and_a_random_clicker_never_acts(self):
        from tests import seed_sim as sim
        from ghost import fork as fork_mod
        saved_id = fork_mod.new_fork_id
        self.addCleanup(setattr, fork_mod, "new_fork_id", saved_id)

        def repeatable():                              # the shown order is drawn from the fork id: same ids = the same run every time
            c = itertools.count()
            fork_mod.new_fork_id = lambda: "t-%d" % next(c)
        repeatable()
        plain, _ = sim.run(40, root=self.tmp)
        repeatable()
        seeded, _ = sim.run(40, seeded=True, root=self.tmp)
        repeatable()
        first = lambda rows: next((r["fork"] for r in rows if r["action"] == "act"), 999)
        self.assertEqual(first(seeded), first(plain))
        early = lambda rows, k: sum(r["chance"] for r in rows[:k]) / k
        self.assertEqual([r["chance"] for r in seeded], [r["chance"] for r in plain])    # history is text: not one number moves
        self.assertTrue(all(r["right"] for r in seeded if r["action"] == "act"))
        chances = [r["chance"] for r in plain]
        self.assertGreater(len(set(chances)), 20)                            # it moves fork to fork
        rnd, st = sim.run(200, random_user=True, root=self.tmp)
        self.assertEqual(sum(1 for r in rnd if r["action"] == "act"), 0)
        rnd2, _ = sim.run(120, random_user=True, seeded=True, rng_seed=3, root=self.tmp)   # even with history context that does not fit the user
        self.assertEqual(sum(1 for r in rnd2 if r["action"] == "act"), 0)
        self.assertEqual(len(st["trend"]), 20)
        self.assertLess(st["reads_chars"], TestSharperNotLonger.BUDGET)


class TestRandomClickersNeverAct(HermeticCase):                                      # review 2
    def test_thirty_random_clickers_on_two_option_forks_never_act(self):
        from tests import seed_sim as sim
        saved = sim.make_fork
        from ghost import fork as fork_mod
        saved_id = fork_mod.new_fork_id               # the shown order is drawn from the fork id: a repeatable id = a repeatable run

        def two(rng, i, lopsided=False, two=False):
            on = rng.choice(sorted(sim.HABITS))
            a = rng.randint(0, 4)
            b = rng.choice([x for x in range(5) if abs(x - a) >= 2])
            return [{on: a, sim.NOISE_DIAL: rng.randint(0, 4)}, {on: b, sim.NOISE_DIAL: rng.randint(0, 4)}]
        sim.make_fork = two
        try:
            acts = 0
            for sd in range(1, 31):
                counter = iter(range(10 ** 6))
                fork_mod.new_fork_id = lambda sd=sd, counter=counter: "f%d-%d" % (sd, next(counter))
                rows, _ = sim.run(40, random_user=True, rng_seed=sd, root=self.tmp)
                acts += sum(1 for r in rows if r["action"] == "act")
            self.assertEqual(acts, 0)
        finally:
            sim.make_fork = saved
            fork_mod.new_fork_id = saved_id


if __name__ == "__main__":
    unittest.main()
