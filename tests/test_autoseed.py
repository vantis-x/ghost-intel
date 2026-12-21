"""Lane 10: history is light CONTEXT for the general layer (ghost/seed.py, ghost/autoseed.py), never a vote. The seed starts by itself,
reads every project and the notes, and writes short plain context lines (with their source and project) on the sheet; a project's own
lean holds nothing from history; the intent page shows the lines under "From your history (context)"; the brain's pick, sure, act or
ask and how many options show do not move; undo (--forget); the one-time move of lane 8 state. Temp git repos with back-dated commits,
a temp config folder, a temp state. No real `claude`, no window."""
import json, os, subprocess, sys, time, unittest
from tests.support import patient
from unittest import mock

from tests.support import REPO, Base, DialBase, HermeticCase
from ghost import autoseed, gate as gate_mod, llm, memory, page as page_mod, predict as predict_mod, seed as seed_mod
from ghost.state import State

DAY = 86400


def make_repo(root, name, n, span_days, ext="css", to=2, extra=None):
    """A git repo with n kept UI changes spread evenly over the last span_days days: the first commit makes n cards with round corners
    (24px), then each later commit sets one card's corners to `to` px (2 = square: a person tidying, always the same way). ext="py"
    makes the same history in a file that is not UI."""
    repo = os.path.join(root, name)
    os.makedirs(repo)
    now = int(time.time())
    for k in range(n + 1):
        when = now - int(span_days * DAY * (n - k) / max(1, n)) - 60
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
                   GIT_AUTHOR_DATE="@%d +0000" % when, GIT_COMMITTER_DATE="@%d +0000" % when)
        if k == 0:
            subprocess.run(["git", "-C", repo, "init", "-q"], check=True, env=env)
        for j in range(n):
            r = to if 0 < k and j < k else 24
            with open(os.path.join(repo, "card%d.%s" % (j, ext)), "w") as f:
                f.write(".card { border-radius: %dpx; }\n" % r if ext == "css" else "x = %d\n" % r)
        subprocess.run(["git", "-C", repo, "add", "-A"], check=True, env=env)
        subprocess.run(["git", "-C", repo, "commit", "-qm", "c%d" % k], check=True, env=env)
    for rel, text in (extra or {}).items():
        p = os.path.join(repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    return repo


def items(dial, n, span_days, before=4, after=0, kept=True):
    now = time.time()
    return [{"dial": dial, "before": before, "after": after, "kept": kept, "src": "s%03d" % k, "file": "a.css", "date": "2026-12-01",
             "ts": int(now - span_days * DAY * k / max(1, n - 1)), "id": "seed:s%03d:%s" % (k, dial)} for k in range(n)]


def ctx_line(text="Tends to go square on corners: 20 of 20 UI changes in alpha went that way.", project="alpha", kind="git", src="git s000", ts=None):
    return seed_mod._ctx(kind, text, src, project, "2026-12-01", ts or time.time())


class TestContextLines(HermeticCase):
    def test_a_consistent_history_becomes_one_plain_line_with_its_source_and_project(self):
        got = seed_mod.history_lines(items("roundness", 30, 90), "alpha")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["text"], "Tends to go square on corners: 30 of 30 UI changes in alpha went that way.")
        self.assertEqual((got[0]["kind"], got[0]["project"], got[0]["src"]), ("git", "alpha", "git s000"))
        self.assertNotIn("w", got[0])                                           # no weight on it, anywhere

    def test_a_handful_or_a_mixed_history_says_nothing(self):
        self.assertEqual(seed_mod.history_lines(items("roundness", 3, 2), "alpha"), [])
        mixed = items("color", 15, 90) + [dict(it, before=0, after=4, id=it["id"] + "x") for it in items("color", 15, 90)]
        self.assertEqual(seed_mod.history_lines(mixed, "alpha"), [])
        self.assertEqual(seed_mod.history_lines(items("decoration", 20, 60), "alpha"), [])   # growth dials never become a line

    def test_the_old_weighting_is_gone(self):
        for name in ("weigh", "strength", "general", "_obs", "HIST_W", "HIST_ITEM_MAX", "HIST_TOTAL_MAX"):
            self.assertFalse(hasattr(seed_mod, name), name)
        from ghost import dials
        for name in ("merge_history", "hist_weight", "HIST_YIELD", "live_disagrees", "YIELD_GAP", "GENERAL_W"):
            self.assertFalse(hasattr(dials, name), name)
        self.assertFalse(hasattr(memory, "history"))


class TestHistoryNeverMovesTheBrain(DialBase):
    """The same moment and the same live picks, with and without history context: with the model stubbed, the pick, sure, act or ask
    and how many options show are identical. History can reach the model only as text."""

    LIVE = [([{"color": 0}, {"color": 4}], 0), ([{"color": 0}, {"color": 3}], 0), ([{"color": 1}, {"color": 4}], 0),
            ([{"color": 0}, {"color": 4}], 1), ([{"color": 0}, {"color": 2}], 0)]

    def _run(self, with_history):
        s = self.fresh_state("with" if with_history else "without")
        if with_history:
            seed_mod.apply("alpha", [ctx_line(), ctx_line("From your notes: \"keep it square and quiet\"", kind="notes", src="/r/design.md"),
                                    ctx_line("Tends to go muted on color loudness: 9 of 10 UI changes in beta went that way.", "beta")], s)
            self.assertEqual(len(memory.sheet(s).ctx), 3)
        out = []
        for i, (vecs, chosen) in enumerate(self.LIVE):
            self.click("live%d" % i, vecs, chosen, ms=4000)
        for k, vecs in enumerate(([{"color": 0}, {"color": 4}], [{"color": 1}, {"color": 2}], [{"color": 0}, {"color": 1}, {"color": 4}])):
            m = {"pick_id": "q%d" % k, "project": "alpha", "options": self.opts("q%d" % k, *vecs)}
            g = gate_mod.gate(m, "alpha", s)
            p = g["prediction"]
            out.append({key: g[key] for key in ("action", "show_n", "sure", "chance", "chance_low", "wanted_n")}
                       | {key: p.get(key) for key in ("pick", "second", "used", "dial", "evidence", "probs", "sure")})
        return out

    def test_pick_sure_action_and_show_n_are_identical_with_and_without_history(self):
        without = self._run(False)
        with_ = self._run(True)
        self.assertEqual(without, with_)
        self.assertTrue(any(r["used"] == "dial" for r in with_))                 # the dials really made calls here

    def test_history_alone_gives_the_dials_no_opinion_and_the_first_fork_is_a_blind_ask(self):
        seed_mod.apply("alpha", [ctx_line(), ctx_line("Tends to go muted on color loudness: 9 of 10 UI changes in beta went that way.", "beta")],
                       self.state)
        m = {"pick_id": "h1", "project": "alpha", "options": self.opts("h1", {"color": 0}, {"color": 4})}
        g = gate_mod.gate(m, "alpha", self.state)
        self.assertEqual(g["action"], "ask")
        self.assertEqual(g["prediction"]["used"], "guess")
        self.assertEqual(g["show_n"], 2)

    def test_history_reaches_the_model_only_as_background_text_and_only_the_predict_call_reads_it(self):
        seed_mod.apply("alpha", [ctx_line()], self.state)
        self.fake.learn = lambda prompt: {"supports": [], "contradicts": [], "new": [], "rewrite": []}
        self.click("c0", [{"color": 0}, {"color": 4}], 0)
        self.click("c1", [{"color": 0}, {"color": 3}], 0)
        predicts = [pr for tag, pr in self.fake.prompts if tag.startswith("predict")]
        learns = [pr for tag, pr in self.fake.prompts if tag.startswith("learn")]
        self.assertTrue(predicts and learns)
        self.assertTrue(all("BACKGROUND FROM THEIR HISTORY" in p and "Tends to go square on corners" in p for p in predicts))
        self.assertFalse(any("Tends to go square" in p for p in learns))
        self.assertTrue(all(p.index("BACKGROUND FROM THEIR HISTORY") > p.index("FOR THE USER IN GENERAL") for p in predicts))
        block, used = predict_mod.lines_block(self.state, "alpha")
        self.assertEqual(used["lean"] + used["sheet"], [])                          # a context line is never a numbered line

    def test_the_prompt_has_no_background_section_when_there_is_no_history(self):
        self.assertNotIn("BACKGROUND", predict_mod.lines_block(self.state, "alpha")[0])
        seed_mod.apply("alpha", [ctx_line()], self.state)
        self.assertIn("BACKGROUND FROM THEIR HISTORY", predict_mod.lines_block(self.state, "alpha")[0])
        self.assertNotIn("BACKGROUND", predict_mod.lines_block(self.state, "alpha", background=False)[0])


class TestTheProjectHoldsNoHistory(Base):
    def test_a_project_lean_holds_nothing_from_history_after_a_seed_and_the_general_layer_holds_the_lines_with_sources(self):
        repo = make_repo(self.tmp, "alpha", 20, 60, extra={"CLAUDE.md": "- Keep the colors quiet and the corners square everywhere\n"})
        before = json.dumps(memory.lean(self.state, "alpha").snapshot(), sort_keys=True)

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            return json.dumps([{"i": 0, "about_look": True, "applies": "general", "dial": "color", "end": 0, "topic": "color", "stance": "quiet"}])
        llm.call = call
        seed_mod.run("alpha", [repo], 90, self.state)
        ln = memory.lean(self.state, "alpha")
        self.assertEqual(ln.snapshot(), json.loads(before))                          # not one byte of the project lean changed
        self.assertEqual((ln.dials, ln.lines, getattr(ln, "ctx", [])), ({}, [], []))
        self.assertNotIn("seed", self.state.read_json("lean/alpha.json", {}))
        sh = memory.sheet(self.state)
        self.assertEqual(sh.dials, {})
        texts = {c["text"]: c for c in sh.ctx}
        self.assertIn("Tends to go square on corners: 20 of 20 UI changes in alpha went that way.", texts)
        git = texts["Tends to go square on corners: 20 of 20 UI changes in alpha went that way."]
        self.assertEqual((git["kind"], git["project"]), ("git", "alpha"))
        self.assertRegex(git["src"], r"^git [0-9a-f]{10}$")
        quote = texts['From your notes: "Keep the colors quiet and the corners square everywhere"']   # word for word
        self.assertEqual((quote["kind"], quote["project"]), ("notes", "alpha"))
        self.assertTrue(quote["src"].endswith("CLAUDE.md"))
        snap = json.dumps(memory.sheet(self.state).snapshot(), sort_keys=True)
        seed_mod.run("alpha", [repo], 90, self.state)                                # twice: nothing doubles
        self.assertEqual(json.dumps(memory.sheet(self.state).snapshot(), sort_keys=True), snap)


class TestPageAndForget(DialBase):
    def test_the_page_shows_the_context_under_the_general_section_and_nothing_under_the_project_section(self):
        self.state.write_json("lean/alpha.json", dict(memory.lean(self.state, "alpha").snapshot(), lines=[{
            "id": "P1", "text": "You go for airy pages on this project.", "topic": "spacing", "stance": "airy", "held": 3, "broke": 0,
            "n_held": 3, "n_broke": 0, "touched": 0, "born": 0}]))
        seed_mod.apply("alpha", [ctx_line(), ctx_line('From your notes: "keep it square and quiet"', kind="notes", src="/r/design.md")], self.state)
        page = page_mod.render(self.state, "alpha")
        self.assertIn(page_mod.HISTORY, page)
        self.assertEqual(page_mod.HISTORY, "## From your history (context)")
        sec = {}
        cur = None
        for line in page.splitlines():
            if line.startswith("## "):
                cur = line
                sec[cur] = []
            elif cur:
                sec[cur].append(line)
        hist = "\n".join(sec[page_mod.HISTORY])
        self.assertIn("Tends to go square on corners: 20 of 20 UI changes in alpha went that way. (git s000, from project alpha)", hist)
        self.assertIn('keep it square and quiet', hist)
        self.assertIn("design.md", hist)
        proj = "\n".join(sec[page_mod.PROJECT])
        self.assertIn("airy pages", proj)
        self.assertNotIn("Tends to go", proj)
        self.assertNotIn("square", proj)
        self.assertLess(page.index(page_mod.HISTORY), page.index(page_mod.PROJECT))          # with the general lines, before the project's
        self.assertLessEqual(len(page), page_mod.MAX_CHARS)
        only = page_mod.render(self.state, "newproject")                                      # a project with no picks still gets the general context
        self.assertIn(page_mod.HISTORY, only)
        self.assertNotIn(page_mod.PROJECT, only)

    def test_forget_takes_the_repos_context_away_and_the_automatic_seed_never_puts_it_back(self):
        seed_mod.apply("alpha", [ctx_line(), ctx_line("Tends to go muted on color loudness: 9 of 10 UI changes in beta went that way.", "beta")], self.state)
        seed_mod.write_record(self.state, "alpha", {"status": "seeded", "repo_key": "rk1"})
        out = seed_mod.forget("alpha", self.state)
        self.assertIn("1 history context lines removed from the general layer", out)
        self.assertEqual([c["project"] for c in memory.sheet(self.state).ctx], ["beta"])      # another repo's context stays
        self.assertNotIn("Tends to go square", page_mod.render(self.state, "alpha"))
        self.assertNotIn(page_mod.HISTORY, page_mod.render(self.state, "alpha"))              # forgotten: no history context at all
        self.assertIn(page_mod.HISTORY, page_mod.render(self.state, "gamma"))
        self.assertEqual(seed_mod.read_record(self.state, "alpha")["status"], "forgotten")
        self.assertEqual(autoseed.seed_project(self.state, "alpha", self.tmp)[0], "done")


class TestMovingLaneEightState(Base):
    def test_old_seeded_lines_move_to_the_general_layer_once_and_old_dial_items_are_dropped(self):
        old_line = {"id": "P1", "text": "From history: 20 of 20 changes to corners went square.", "topic": "corners", "stance": "square",
                    "held": 0, "broke": 0, "n_held": 0, "n_broke": 0, "touched": 0, "born": 0, "from_history": True, "source": "git abc", "date": "2026-12-01"}
        live = {"id": "P2", "text": "You go for airy pages.", "topic": "spacing", "stance": "airy", "held": 2, "broke": 0, "n_held": 2,
                "n_broke": 0, "touched": 0, "born": 0}
        obs = [{"v": [4, 0], "c": 1, "w": 0.2, "w0": 0.2, "ts": 1, "p": "alpha", "id": "seed:a", "hist": True, "src": "abc", "date": "2026-12-01", "from": "git"}]
        base_lean, base_sheet = memory.lean(self.state, "alpha").snapshot(), memory.sheet(self.state).snapshot()   # loads first: they run the (empty) move
        self.state.write_json("lean/alpha.json", dict(base_lean, lines=[old_line, live], seed={"roundness": obs},
                                                      seeded=["line:x"], dials={"color": [{"v": [0, 4], "c": 0, "w": 1.0, "id": "live1", "p": "alpha"}]}))
        self.state.write_json("sheet.json", dict(base_sheet, seed={"roundness": [dict(obs[0], gp="(user notes)", id="u1")]}))
        os.remove(os.path.join(self.state.root, "seeds", "_migrated-lane10.json"))   # the loads above ran an empty move: as if it never ran
        res = seed_mod.migrate_once(self.state)
        self.assertEqual((res["lines"], res["dropped_items"], res["redo_user_notes"]), (1, 2, True))
        ln, sh = memory.lean(self.state, "alpha"), memory.sheet(self.state)
        self.assertEqual([l["id"] for l in ln.lines], ["P2"])                                  # only what live picks made
        self.assertEqual(ln.dials["color"][0]["id"], "live1")                                  # live picks untouched
        self.assertNotIn("seed", self.state.read_json("lean/alpha.json", {}))
        self.assertNotIn("seed", self.state.read_json("sheet.json", {}))
        self.assertEqual([(c["text"], c["project"], c["src"]) for c in sh.ctx], [("From history: 20 of 20 changes to corners went square.", "alpha", "git abc")])
        self.assertTrue(any("moved to the general history context" in r["reason"] for r in self.state.read_jsonl("archive.jsonl")))
        self.assertIsNone(seed_mod.migrate_once(self.state))                                   # once
        self.assertTrue(seed_mod.user_notes_pending(self.state))
        seed_mod.user_notes_done(self.state)
        self.assertFalse(seed_mod.user_notes_pending(self.state))

    def test_until_it_has_run_an_old_history_line_is_never_read_as_this_projects_intent(self):
        old = {"id": "P1", "text": "From history: 20 of 20 changes to corners went square.", "topic": "corners", "stance": "square",
               "held": 0, "broke": 0, "n_held": 0, "n_broke": 0, "touched": 0, "born": 0, "from_history": True, "source": "git abc"}
        self.state.write_json("lean/alpha.json", dict(memory.lean(self.state, "alpha").snapshot(), lines=[old]))
        kept, mine, _ = memory.effective_lines(memory.sheet(self.state), memory.lean(self.state, "alpha"))
        self.assertEqual((kept, mine), ([], []))
        self.assertNotIn("From history", page_mod.render(self.state, "alpha"))


class TestMigrationEverywhere(Base):
    """Review blockers: the move of lane 8 history runs on every path that loads a memory (GHOST_AUTOSEED=0 included), and forget and
    the move compare the same normalized project key."""

    OLD = {"id": "P1", "text": 'From your notes: "Keep corners square on cards"', "topic": "corners", "stance": "square", "held": 0, "broke": 0,
           "n_held": 0, "n_broke": 0, "touched": 0, "born": 0, "from_history": True, "source": "/r/CLAUDE.md", "date": "2026-12-01"}

    def _old_state(self, safe="myapp"):
        self.state.write_json("lean/%s.json" % safe, dict(memory.lean(self.state, "x-scratch").snapshot(), lines=[dict(self.OLD)]))
        os.remove(os.path.join(self.state.root, "seeds", "_migrated-lane10.json"))      # as if it never ran (loading the scratch lean ran it)

    def test_forget_removes_the_migrated_lines_of_a_project_whose_name_has_capitals_and_a_space(self):
        self._old_state("myapp")
        seed_mod.write_record(self.state, "My App", {"status": "seeded", "repo_key": "rk-app"})
        memory.sheet(self.state)                                                   # any load runs the move
        self.assertEqual([c["project"] for c in memory.sheet(self.state).ctx], ["myapp"])
        out = seed_mod.forget("My App", self.state)
        self.assertIn("1 history context lines removed", out)
        self.assertEqual(memory.sheet(self.state).ctx, [])

    def test_the_move_runs_with_the_automatic_seed_off_and_a_live_lesson_is_never_absorbed_by_a_history_line(self):
        self._old_state()
        self.assertEqual(autoseed.start(self.state.root, "MyApp", "/x/MyApp"), "off")          # GHOST_AUTOSEED=0 in tests
        ln = memory.lean(self.state, "MyApp")                                     # a plain load, no seed command anywhere
        self.assertEqual(ln.lines, [])
        self.assertEqual([c["text"] for c in memory.sheet(self.state).ctx], [self.OLD["text"]])
        self.assertTrue(ln.add("Keep corners square on cards", "corners", "square").startswith("added:"))   # a live lesson is its own line
        self.assertTrue(ln.add("Use round corners on cards", "corners", "round").startswith(("kept:", "rewrote:", "added:")))
        self.assertFalse(any(l.get("from_history") for l in ln.lines))

    def test_even_before_the_move_a_history_line_never_absorbs_a_live_lesson(self):
        self.state.write_json("lean/z.json", dict(memory.lean(self.state, "x-scratch").snapshot(), lines=[dict(self.OLD)]))
        raw = memory.Memory(self.state, "lean/z.json", memory.LEAN_MAX, "lean:z")          # loaded without the move
        self.assertTrue(raw.add("Keep corners square on cards", "corners", "square").startswith("added:"))

    def test_the_same_quote_from_two_repos_is_kept_for_each(self):
        a = seed_mod._ctx("notes", 'From your notes: "keep it calm"', "/a/CLAUDE.md", "alpha", "2026-12-01", 1)
        b = seed_mod._ctx("notes", 'From your notes: "keep it calm"', "/b/CLAUDE.md", "beta", "2026-12-01", 2)
        self.assertNotEqual(a["id"], b["id"])
        seed_mod.apply("alpha", [a, b], self.state)
        self.assertEqual(sorted(c["project"] for c in memory.sheet(self.state).ctx), ["alpha", "beta"])


class TestForgetWins(Base):
    """A forget that lands while the background seed is reading the repo must stick, and a forgotten project reads no history context."""

    def test_a_forget_during_a_running_background_seed_sticks(self):
        repo = make_repo(self.tmp, "shop", 20, 60)
        real_build = seed_mod.build
        said = []

        def build(*a, **k):                                                    # the user runs --forget while the seed reads the repo
            out = real_build(*a, **k)
            said.append(seed_mod.forget("shop", self.state))
            return out
        with mock.patch.object(seed_mod, "build", build):
            self.assertEqual(autoseed.seed_project(self.state, "shop", repo, max_calls=0)[0], "forgotten")
        self.assertEqual(len(said), 1)
        self.assertEqual(seed_mod.read_record(self.state, "shop")["status"], "forgotten")
        self.assertEqual(memory.sheet(self.state).ctx, [])
        self.assertNotIn(page_mod.HISTORY, page_mod.render(self.state, "shop"))
        seed_mod.run("shop", [repo], 90, self.state)                            # by hand it still can
        self.assertTrue(memory.sheet(self.state).ctx)

    def test_a_forget_after_the_lines_were_written_still_wins_the_record(self):
        repo = make_repo(self.tmp, "shop", 20, 60)
        real_apply = seed_mod.apply

        def apply(*a, **k):
            out = real_apply(*a, **k)
            seed_mod.forget("shop", self.state)                                 # lands between the lines and the record
            return out
        with mock.patch.object(seed_mod, "apply", apply):
            self.assertEqual(autoseed.seed_project(self.state, "shop", repo, max_calls=0)[0], "forgotten")
        self.assertEqual(seed_mod.read_record(self.state, "shop")["status"], "forgotten")
        self.assertEqual(memory.sheet(self.state).ctx, [])

    def test_a_forgotten_project_reads_no_context_at_all(self):
        seed_mod.apply("alpha", [ctx_line()], self.state)
        self.assertEqual(len(memory.context_lines(memory.sheet(self.state), memory.lean(self.state, "gamma"))), 1)
        seed_mod.forget("gamma", self.state)
        self.assertEqual(memory.context_lines(memory.sheet(self.state), memory.lean(self.state, "gamma")), [])
        self.assertNotIn(page_mod.HISTORY, page_mod.render(self.state, "gamma"))
        self.assertNotIn("BACKGROUND", predict_mod.lines_block(self.state, "gamma")[0])


class TestContextIsShortAndSpread(HermeticCase):
    def test_at_most_a_few_lines_user_notes_first_and_one_busy_project_cannot_fill_the_list(self):
        st = State(os.path.join(self.tmp, "s"))
        now = time.time()
        busy = [ctx_line("Tends to go %d on x." % i, "busy", ts=now - i) for i in range(10)]
        other = [ctx_line("Tends to go quiet on y.", "other", ts=now - 100)]
        user = [ctx_line('From your notes: "keep it calm"', seed_mod.USER, "user", "/c/CLAUDE.md", ts=now - 500)]
        seed_mod.apply("busy", busy, st)
        seed_mod.apply("other", other, st)
        seed_mod.apply(seed_mod.USER, user, st)
        got = memory.context_lines(memory.sheet(st), memory.lean(st, "z"))
        self.assertEqual(len(got), memory.CTX_SHOW_MAX)
        self.assertEqual(got[0]["kind"], "user")
        self.assertIn("other", [c["project"] for c in got])
        for n in range(seed_mod.CTX_MAX + 20):
            seed_mod.apply("many", [ctx_line("line %d" % n, "many", ts=now - n)], st)
        sh = memory.sheet(st)
        self.assertLessEqual(len(sh.ctx), seed_mod.CTX_MAX)
        self.assertTrue(any(c["kind"] == "user" for c in sh.ctx))                           # the user's own rules file never leaves


class TestRepoNotes(HermeticCase):
    def test_the_repo_notes_read_by_default_and_the_private_ones_never(self):
        repo = make_repo(self.tmp, "r", 1, 3, extra={
            "CLAUDE.md": "# Rules\n- Keep **buttons** square with tight padding, never pill shaped\n- run the tests before you push them\n"
                         "- the api_key for buttons lives in the vault, colors too\n- type check before you push\n"
                         "- copy the build output to the server\n- keep the repo layout flat and bold\n- dark launches go behind a flag\n",
            "docs/brand-voice.md": 'He said "short headlines, no exclamation marks anywhere" once.\n',
            "docs/architecture.md": '"this is about the database layer only"\n',
            "secrets/design.md": '"keep it square and quiet everywhere please"\n',
            "node_modules/x/style.md": '"never read a package note like this"\n',
            "tests/ui-notes.md": '"never read a test note like this either"\n'})
        for name, ok in (("brand-voice.md", True), ("UI_notes.md", True), ("design.md", True), ("brandt-notes.md", False),
                         ("brandy.md", False), ("guide.md", False), ("lookup.md", False), ("build.md", False)):
            self.assertEqual(seed_mod.note_name(name), ok, name)              # whole words only, no special case for any name
        for text, private in (("keep the colors quiet on the invoice page header", True), ("the retainer is $4,000 a month", True),
                              ("revenue cards should stay airy", True), ("pricing at 49 usd per seat", True),
                              ("keep the colors quiet and the corners square", False), ("use $space-4 for card padding", False)):
            self.assertEqual(bool(seed_mod._SKIP_TEXT.search(text)), private, text)
        names = sorted(os.path.relpath(p, repo) for p in seed_mod.repo_notes(repo))
        self.assertEqual(names, ["CLAUDE.md", "docs/brand-voice.md"])
        qs = [q["quote"] for q in seed_mod.quotes(seed_mod.repo_notes(repo), list_items_from=set(seed_mod.repo_notes(repo)))]
        self.assertEqual(qs, ["Keep buttons square with tight padding, never pill shaped",         # a list item about looks: bold marks off
                              "short headlines, no exclamation marks anywhere"])                   # quote marks: word for word
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "cfg")}):
            os.makedirs(os.path.join(self.tmp, "cfg"))
            with open(os.path.join(self.tmp, "cfg", "CLAUDE.md"), "w") as f:
                f.write("- quiet colors everywhere\n")
            self.assertEqual(seed_mod.user_notes_paths(), [os.path.join(self.tmp, "cfg", "CLAUDE.md")])


class TestAutoSeed(Base):
    def test_a_folder_with_no_git_or_no_ui_history_is_skipped_once_in_plain_words(self):
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        self.assertEqual(autoseed.seed_project(self.state, "plain", plain)[0], "skipped")
        self.assertIn("no git repo", seed_mod.read_record(self.state, "plain")["why"])
        code = make_repo(self.tmp, "code", 3, 10, ext="py")
        self.assertEqual(autoseed.seed_project(self.state, "code", code)[0], "skipped")
        self.assertIn("no commit touching a UI file", seed_mod.read_record(self.state, "code")["why"])
        self.assertEqual(autoseed.seed_project(self.state, "code", code)[0], "done")         # recorded: never tried again by itself

    def test_session_folder_names_map_back_to_real_folders(self):
        a = os.path.join(self.tmp, "my.app", "web-site")
        os.makedirs(a)
        real = os.path.realpath(a)
        self.assertEqual(autoseed.decode_folder(autoseed._enc(real)), real)
        self.assertIsNone(autoseed.decode_folder(autoseed._enc(real) + "-gone"))

    def test_the_first_run_seeds_this_project_then_the_others_most_recent_first_under_the_caps(self):
        cfg = os.path.join(self.tmp, "cfg")
        repos = {"alpha": make_repo(self.tmp, "alpha", 12, 80), "beta": make_repo(self.tmp, "beta", 12, 70),
                 "gamma": make_repo(self.tmp, "gamma", 3, 10, ext="py"), "delta": make_repo(self.tmp, "delta", 8, 40)}
        for k, (name, repo) in enumerate(repos.items()):
            f = os.path.join(cfg, "projects", autoseed._enc(os.path.realpath(repo)))
            os.makedirs(f)
            open(os.path.join(f, "s.jsonl"), "w").close()
            os.utime(os.path.join(f, "s.jsonl"), (time.time() - 1000 * k, time.time() - 1000 * k))
        os.makedirs(os.path.join(cfg, "projects", "-nowhere-at-all"))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": cfg}), mock.patch.object(autoseed, "MAX_PROJECTS", 1):
            out = autoseed.run(self.state, "alpha", repos["alpha"])
        self.assertEqual(out["status"], "seeded")
        fr = out["first_run"]
        self.assertEqual(fr["projects_found"], 2)                              # beta and delta: gamma has no UI history, alpha is this one
        self.assertEqual(fr["seeded"], [{"project": "beta", "status": "seeded"}])   # most recent first, and the cap of 1 holds
        self.assertLessEqual(fr["model_calls"], autoseed.MAX_CALLS_TOTAL)
        self.assertEqual(fr["user_note_lines"], 0)
        self.assertIsNone(seed_mod.read_record(self.state, "delta"))            # past the cap: its own first session seeds it
        self.assertEqual(sorted({c["project"] for c in memory.sheet(self.state).ctx}), ["alpha", "beta"])   # context lines, one per repo
        self.assertEqual((memory.lean(self.state, "beta").dials, memory.lean(self.state, "beta").lines), ({}, []))
        again = autoseed.run(self.state, "alpha", repos["alpha"])
        self.assertEqual((again["status"], "first_run" in again), ("done", False))


def add_worktree(repo, path, branch):
    subprocess.run(["git", "-C", repo, "worktree", "add", "-q", path, "-b", branch], check=True, capture_output=True)
    return path


def session_folder(cfg, folder, age_s=0):
    f = os.path.join(cfg, "projects", autoseed._enc(os.path.realpath(folder)))
    os.makedirs(f)
    open(os.path.join(f, "s.jsonl"), "w").close()
    os.utime(os.path.join(f, "s.jsonl"), (time.time() - age_s, time.time() - age_s))


class TestWorktreesAreOneRepo(Base):
    """Worktrees of one repo are ONE project's history everywhere (discovery, the once-per-repo seed, undo), and the first-run time
    budget covers discovery."""

    def setUp(self):
        super().setUp()
        self.main = make_repo(self.tmp, "shop", 12, 80)
        self.wt1 = add_worktree(self.main, os.path.join(self.tmp, "shop-lane-1"), "lane1")
        self.wt2 = add_worktree(self.main, os.path.join(self.tmp, "shop-lane-2"), "lane2")

    def test_every_worktree_has_the_repo_key_of_its_main_checkout(self):
        k = seed_mod.repo_key(self.main)
        self.assertEqual({seed_mod.repo_key(self.wt1), seed_mod.repo_key(self.wt2)}, {k})
        other = make_repo(self.tmp, "blog", 3, 10)
        self.assertNotEqual(seed_mod.repo_key(other), k)

    def test_discovery_keeps_one_folder_per_repo_and_spends_no_budget_on_copies(self):
        cfg = os.path.join(self.tmp, "cfg")
        blog = make_repo(self.tmp, "blog", 6, 30)
        for k, f in enumerate((self.wt1, self.wt2, self.main, blog)):
            session_folder(cfg, f, 100 * k)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": cfg}):
            found = autoseed.discover(state_root=self.state.root)
            self.assertEqual([p["project"] for p in found], ["shop-lane-1", "blog"])   # the newest worktree stands for the shop repo
            self.assertEqual(autoseed.discover(state_root=self.state.root, deadline=time.monotonic() - 1), [])   # the budget covers it
            out = autoseed.run(self.state, "shop-lane-2", self.wt2)
        self.assertEqual(out["first_run"]["seeded"], [{"project": "blog", "status": "seeded"}])   # shop is this session's repo

    def test_a_second_worktree_reads_the_repo_once_seeded_and_never_reads_it_again(self):
        self.assertEqual(autoseed.seed_project(self.state, "shop", self.main)[0], "seeded")
        n = len(memory.sheet(self.state).ctx)
        self.assertGreater(n, 0)
        with mock.patch.object(seed_mod, "run", side_effect=AssertionError("the repo was read a second time")):
            self.assertEqual(autoseed.seed_project(self.state, "shop-lane-1", self.wt1)[0], "same repo")
        self.assertEqual(len(memory.sheet(self.state).ctx), n)                 # nothing written again
        self.assertEqual(memory.lean(self.state, "shop-lane-1").snapshot(), memory.lean(self.state, "brand-new").snapshot())
        self.assertIn(page_mod.HISTORY, page_mod.render(self.state, "shop-lane-1"))      # it still reads the general context
        self.assertEqual(autoseed.seed_project(self.state, "shop-lane-1", self.wt1)[0], "done")

    def test_forget_from_any_worktree_forgets_the_repo_and_sticks_for_worktrees_opened_later(self):
        self.assertEqual(autoseed.seed_project(self.state, "shop", self.main)[0], "seeded")
        self.assertEqual(autoseed.seed_project(self.state, "shop-lane-1", self.wt1)[0], "same repo")
        n = len(memory.sheet(self.state).ctx)
        self.assertIn(page_mod.HISTORY, page_mod.render(self.state, "shop-lane-1"))
        out = seed_mod.forget("shop-lane-1", self.state)                        # forgotten from the worktree that showed it
        self.assertIn("and the same repo's shop: %d history context lines removed" % n, out)
        self.assertGreater(n, 0)
        for name in ("shop", "shop-lane-1"):
            self.assertEqual(seed_mod.read_record(self.state, name)["status"], "forgotten")
            self.assertNotIn(page_mod.HISTORY, page_mod.render(self.state, name))
        with mock.patch.object(seed_mod, "run", side_effect=AssertionError("a forgotten repo was seeded again")):
            self.assertEqual(autoseed.seed_project(self.state, "shop-lane-2", self.wt2)[0], "forgotten")
        self.assertEqual(memory.sheet(self.state).ctx, [])
        seed_mod.run("shop", [self.main], 90, self.state)                       # by hand it still can, and then it is seeded
        seed_mod.write_record(self.state, "shop", {"status": "seeded", "repo_key": seed_mod.repo_key(self.main)})
        new = add_worktree(self.main, os.path.join(self.tmp, "shop-lane-3"), "lane3")
        self.assertEqual(autoseed.seed_project(self.state, "shop-lane-3", new)[0], "same repo")


class TestHookStartsItInTheBackground(HermeticCase):
    """The real hook, the real bin/ghost-fork, a sandbox HOME and state: nothing here reaches a real config or state folder."""

    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.tmp, "shop", 10, 60)
        self.state_dir = os.path.join(self.tmp, "ghost_state")
        self.env = dict(os.environ, GHOST_AUTOSEED="1", GHOST_STATE=self.state_dir, GHOST_HOME=REPO,
                        CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "cfg"))

    def hook(self):
        t0 = time.monotonic()
        p = subprocess.run(["bash", os.path.join(REPO, "hooks", "session-start.sh")], input=json.dumps({"cwd": self.repo}),
                           env=self.env, capture_output=True, text=True, timeout=patient(10))
        return p, time.monotonic() - t0

    def wait_record(self, limit=90):
        st = State(self.state_dir)
        deadline = time.monotonic() + patient(limit)
        while time.monotonic() < deadline:
            rec = seed_mod.read_record(st, "shop")
            if rec and st.read_json("seeds/_first-run.json", None) is not None:
                return rec
            time.sleep(0.2)
        self.fail("the background seed did not finish in %d s" % limit)

    def test_the_hook_returns_fast_and_two_sessions_at_once_seed_the_project_once(self):
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(4) as ex:
            got = list(ex.map(lambda _: self.hook(), range(4)))                # four sessions start in the same project at once
        for p, secs in got:
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("Ghost Intel standing rule", p.stdout)
            self.assertLess(secs, 5.0, "the SessionStart hook must stay well under its 10 s limit")
        rec = self.wait_record()
        self.assertEqual(rec["status"], "seeded")
        st = State(self.state_dir)
        log = st.read_jsonl("seeds/log.jsonl")
        self.assertEqual(sum(1 for r in log if r.get("project") == "shop" and r.get("status") == "seeded"), 1)
        ids = [c["id"] for c in memory.sheet(st).ctx]
        self.assertTrue(ids)
        self.assertEqual(len(set(ids)), len(ids))                              # four sessions, one set of lines
        p, secs = self.hook()                                                  # a later session: the record is there, nothing starts
        self.assertIn(page_mod.HISTORY, p.stdout)
        print("\nhook with background seed start: %.2f s, then %.2f s once seeded; background seed of one repo: %.2f s" % (
            max(s for _, s in got), secs, rec["seconds"]), file=sys.stderr)

    def test_switched_off_it_starts_nothing(self):
        self.env["GHOST_AUTOSEED"] = "0"
        p, _ = self.hook()
        self.assertEqual(p.returncode, 0)
        time.sleep(patient(1.5))
        left = sorted(os.listdir(os.path.join(self.state_dir, "seeds"))) if os.path.isdir(os.path.join(self.state_dir, "seeds")) else []
        self.assertEqual(left, ["_migrated-lane10.json"])                      # only the once-only move marker (the page load wrote it): no record, no log, no lock


if __name__ == "__main__":
    unittest.main()
