"""Files an older version named with a lossy key move to today's key once, only to the one project known to have made them."""
import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path
from unittest.mock import patch

from tests.support import Base, REPO, patient

OWNER = "Résumé+Studio"
OLD = "rsumstudio"                                          # what the older cleaner left of it


def line(text):
    from ghost import memory
    return memory.new_line("P1", text, "layout", "header", 1)


class EverythingOfOneProjectMoves(Base):
    def old_state(self):
        st, note = self.state, "Keep the timeline above the fold."
        st.write_json("lean/%s.json" % OLD, {"lines": [line(note)], "next": 2, "pick_no": 3, "learned": ["p1"]})
        st.write_json("intent/%s.json" % OLD, {"goal": "Show the work first", "lines": []})
        st.write_json("review/%s/run1.json" % OLD, {"run_id": "run1", "project": OWNER, "steps": [{"n": 1, "title": "Top"}],
                                                    "answer": {"answer": "needs_work", "run_id": "run1", "notes": []}})
        st.write_json("review-pending/%s--run1.json" % OLD, {"project": OWNER, "run_id": "run1"})
        st.write_json("reflect.json", {OLD: {"rows": 3}, "maple": {"rows": 1}})
        st.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 3, "learned": [],
                                     "candidates": [{"topic": "pills", "stance": "none", "where": "", "text": "No pills.", "picks": [],
                                                     "element": True, "projects": [OLD, "maple"], "lean": "lean/%s.json:P1" % OLD}],
                                     "ctx": [{"id": "c1", "kind": "notes", "project": OLD, "text": "From your notes: square corners"}]})
        st.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "p1", "project": OWNER, "action": "asked"})
        return note

    def test_memory_intent_reviews_and_counts_follow_the_project_to_its_new_key_once(self):
        from ghost import fork, memory, reflect, review, seed
        from ghost.state import State
        note = self.old_state()
        key = memory.safe_name(OWNER)
        self.assertNotEqual(key, OLD)
        for spelling in (unicodedata.normalize("NFD", OWNER), OWNER.upper(), OWNER):
            st = State(self.state.root)
            ln = memory.lean(st, spelling)
            self.assertEqual(([l["text"] for l in ln.lines], ln.pick_no), ([note], 3))
            self.assertEqual(st.read_json(memory.project_rel(st, "intent", spelling), {}).get("goal"), "Show the work first")
            self.assertEqual(review.load_run(st, "run1", spelling)["project"], OWNER)
            self.assertEqual(review.load_run(st, "run1")["project"], OWNER)             # found with no project named too
            queued = []
            fork._resume_review_learns(st, lambda s, project, run: queued.append((project, run)))
            self.assertEqual(queued, [(OWNER, "run1")])
            self.assertEqual(st.read_json("reflect.json", {}), {key: {"rows": 3}, "maple": {"rows": 1}})
            cand = st.read_json("sheet.json", {})["candidates"][0]
            self.assertEqual((cand["projects"], cand["lean"]), ([key, "maple"], "lean/%s.json:P1" % key))
            self.assertEqual(os.listdir(st.path("review-pending")), [os.path.basename(fork._review_marker(st, OWNER, "run1"))])
            for gone in ("lean/%s.json" % OLD, "intent/%s.json" % OLD, "review/" + OLD, "review-pending/%s--run1.json" % OLD):
                self.assertFalse(os.path.lexists(st.path(gone)), gone)
            self.assertEqual(memory.lean(st, "Resume Studio").lines, [])
            self.assertEqual(memory.lean(st, OLD).lines, [], "the project that is really named %s starts empty" % OLD)
        with patch.object(review, "learn_review"):
            self.assertEqual(fork.review_learn(State(self.state.root), OWNER, "run1"), "learned")
        seed.forget(OWNER, State(self.state.root))
        self.assertEqual(memory.sheet(State(self.state.root)).ctx, [], "its history lines carry its name now, so forget finds them")

    def test_a_file_two_names_made_is_set_aside_whole_and_reaches_no_project(self):
        from ghost import memory
        for others in (("shop!", "shop?"), ("shop!", "Shop")):       # two lossy names, or one and the project that has the key today
            with self.subTest(names=others):
                st = self.fresh_state("-".join(map(memory.safe_name, others)))
                kept = {"lines": [line("Use a wide header.")], "next": 2, "pick_no": 1, "learned": []}
                st.write_json("lean/shop.json", kept)
                st.write_json("lean/shop.json", kept)                # twice: it has a last good copy too
                for i, name in enumerate(others):
                    st.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "f%d" % i, "project": name, "action": "asked"})
                for name in others + ("Shop", "shop"):
                    self.assertEqual(memory.lean(st, name).lines, [], name)
                self.assertEqual(sorted(os.listdir(st.path("unowned", "lean"))), ["shop.json", "shop.json.prev"])
                self.assertEqual(st.read_json("unowned/lean/shop.json", None), kept, "nothing of it is lost")

    def test_the_name_every_unreadable_name_once_shared_is_claimed_by_no_project(self):
        from ghost import memory
        self.state.write_json("lean/unknown.json", {"lines": [line("Use a wide header.")], "next": 2, "pick_no": 1, "learned": []})
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "f1", "project": "東京", "action": "asked"})
        self.assertEqual(memory.lean(self.state, "東京").lines, [])
        self.assertEqual(len(memory.lean(self.state, None).lines), 1)

    def test_nothing_is_moved_through_a_linked_folder(self):
        from ghost import memory
        outside = Path(self.tmp, "outside")
        outside.mkdir()
        (outside / ("%s.json" % OLD)).write_text(json.dumps({"project": OWNER, "status": "forgotten"}))
        os.symlink(outside, self.state.path("seeds"))
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "p1", "project": OWNER, "action": "asked"})
        memory.lean(self.state, OWNER)
        self.assertEqual(sorted(os.listdir(outside)), ["%s.json" % OLD])


class OneProjectOneCount(Base):
    def test_two_spellings_of_a_project_back_a_general_line_as_one_project(self):
        from ghost import intent
        for i, name in enumerate(("My App", "myapp", "MYAPP", "Maple")):
            self.state.append_jsonl("record.jsonl", {"pick_id": "f1-%06x" % (i + 10), "project": name, "chosen": 0})
        names = {c["project"] for c in intent.evidence(self.state).values()}
        self.assertEqual(names, {"My App", "Maple"})

    def test_the_table_of_all_projects_has_one_row_per_project(self):
        from ghost import fork
        for i, name in enumerate(("My App", "myapp", "Maple", "MY APP")):
            self.state.append_jsonl(fork.FORKS, {"event": "fork", "fork_id": "f%d" % i, "project": name, "action": "asked"})
        rows = fork.stats_all(self.state)["projects"]
        self.assertEqual([(r["project"], r["forks"]) for r in rows], [("My App", 3), ("Maple", 1)])



class StartupNotice(Base):
    def hook(self, folder):
        env = dict(os.environ, GHOST_STATE=self.state.root, GHOST_HOME=REPO, GHOST_PYTHON=sys.executable, GHOST_NUDGE="0", GHOST_AUTOSEED="0")
        p = subprocess.run(["/bin/bash", os.path.join(REPO, "hooks/session-start.sh")], cwd=self.tmp, env=env, text=True,
                           input=json.dumps({"cwd": str(folder)}, ensure_ascii=False), capture_output=True, timeout=patient(20))
        self.assertEqual(p.returncode, 0, p.stderr)
        return "the history seed is off" in p.stdout

    def test_one_project_is_told_once_however_its_folder_is_spelled_and_never_again_after_an_update(self):
        from ghost import memory
        said = [self.hook(Path(self.tmp, name)) for name in ("Café", unicodedata.normalize("NFD", "Café"), "CAFÉ", "Cafe")]
        self.assertEqual(said, [True, False, False, True])
        self.assertEqual(sorted(os.listdir(self.state.path("notices"))), sorted("seed-" + memory.safe_name(n) for n in ("Café", "Cafe")))
        Path(self.state.path("notices", memory.old_notice("Blog Site"))).write_text("")      # the mark an older version left
        self.assertFalse(self.hook(Path(self.tmp, "Blog Site")), "a project an older version already told is not told again")

    def test_a_folder_name_with_a_quote_a_backslash_or_a_newline_is_its_own_project(self):
        from ghost import memory
        for name in ('say "hi"', "back\\slash", "two\nlines", "tab\there"):
            ln = memory.lean(self.state, name)
            ln.add("Only for %s." % memory.safe_name(name), "layout", "x", general=False)
            ln.save()
        for name in ('say "hi"', "back\\slash", "two\nlines", "tab\there"):
            env = dict(os.environ, GHOST_STATE=self.state.root, GHOST_HOME=REPO, GHOST_PYTHON=sys.executable, GHOST_NUDGE="0")
            p = subprocess.run(["/bin/bash", os.path.join(REPO, "hooks/session-start.sh")], cwd=self.tmp, env=env, text=True,
                               input=json.dumps({"cwd": os.path.join(self.tmp, name)}), capture_output=True, timeout=patient(20))
            mine = "Only for %s." % memory.safe_name(name)
            self.assertIn(mine, p.stdout, name)
            self.assertEqual(p.stdout.count("Only for "), 1, "the session in %r was shown another project's line" % name)
