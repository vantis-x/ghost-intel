"""Exercise the upgrade on real state files, including a second open and an interrupted write."""
import os
from pathlib import Path
from unittest.mock import patch

from ghost import builds, learn, memory, page, predict, review, seed, sleep, window
from ghost.state import State
from tests.support import Base, FailOnce, moment


def history(text, pick):
    row = memory.new_line("P1", text, "layout", "grid", 1)
    row["evidence"] = [pick]
    return {"lines": [row], "next": 2, "pick_no": 1, "learned": [pick]}


class ReopenKeys(Base):
    def spellings(self):
        for name in ("Thé", "The\u0301"):
            self.state.append_jsonl("forks.jsonl", {"project": name})

    def test_same_build_in_two_non_latin_projects_keeps_its_own_approval(self):
        builds.record_check(self.state, "sale", {"project": "北京-store", "action": "done", "at": 1}, "北京-store")
        st = State(self.state.root)
        self.assertFalse(builds.finish(st, "上海-store", "sale", [])["passed"], "Use the complete project name for build ownership")
        self.assertTrue(builds.finish(st, "北京-store", "sale", [])["passed"])

    def test_waiting_cards_for_one_project_keep_one_turn_and_one_name(self):
        waiting = [{"seq": n, "project": p} for n, p in enumerate(("Café", "Cafe\u0301", "Cafe"))]
        order = window.show_order(waiting, {"project": "CAFÉ", "run": window.BATCH_MAX})
        self.assertEqual([t["seq"] for t in order], [2, 0, 1], "Group waiting cards by project key before counting turns")
        self.assertEqual(window.queue_info(order), {"waiting": 3, "next": ["Cafe", "Café"]})

    def test_long_project_and_next_project_each_learn_their_pick_once(self):
        for i, name in enumerate(("p" * 232, "Ash"), 1):
            st = State(self.state.root)
            click = {"chosen": 1, "action": "ask", "ms_to_pick": 9000, "shown_order": [0, 1]}
            card = moment(i, [2, 4], name)
            learn.learn(card, predict.predict(card, name, st), click, name, st)
            self.assertEqual(memory.lean(st, name).pick_no, 1, "Bound the key before saving a project's history")
        self.assertFalse(learn.recover(State(self.state.root)))
        self.assertEqual([r["pick_id"] for r in self.state.read_jsonl("record.jsonl")], ["M001", "M002"])

    def test_read_and_write_wait_for_a_complete_scan_then_retry_on_the_same_state(self):
        st = self.state
        st.append_jsonl("forks.jsonl", {"project": "Plum+"})
        st.write_json("lean/plum.json", history("Keep a wide banner.", "p1"))
        st.write_json("seeds/plum.json", {"project": "Plum+", "status": "forgotten"})
        with patch.object(memory, "_listed", side_effect=PermissionError("cannot list seeds")):
            for use in (lambda: page.render(st, "Plum"), lambda: seed.write_record(st, "Plum", {"status": "seeded"}),
                        lambda: builds.save(st, "home", {}, "Plum")):
                with self.assertRaises(OSError, msg="Resolve the old keys before reading or writing project files"):
                    use()
        self.assertFalse(os.path.exists(st.path("keys.json")))
        self.assertEqual(memory.lean(st, "Plum").lines, [])
        self.assertEqual(memory.lean(st, "Plum+").learned, ["p1"])
        self.assertEqual(seed.read_record(st, "Plum+")["status"], "forgotten")

    def test_read_only_state_can_open_after_a_complete_scan_and_records_it_once_writable(self):
        st = self.state
        st.write_json("lean/ash.json", history("Keep the logo.", "a"))
        os.chmod(st.root, 0o500)
        try:
            self.assertEqual(memory.lean(st, "Ash").learned, ["a"], "Read a resolved file even if the scan marker cannot be saved")
            self.assertFalse(os.path.exists(st.path("keys.json")))
        finally:
            os.chmod(st.root, 0o700)
        self.assertEqual(memory.lean(st, "Ash").learned, ["a"])
        self.assertTrue(os.path.isfile(st.path("keys.json")), "Retry the marker on the first writable open")

    def test_a_new_project_cannot_claim_the_links_of_an_unowned_history(self):
        st = self.state
        for name in ("Plum+", "Plum!"):
            st.append_jsonl("forks.jsonl", {"project": name})
        st.write_json("lean/plum.json", history("Old heading.", "b"))
        st.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 2,
                                     "candidates": [{"projects": ["plum", "ash"], "lean": "lean/plum.json:P1"}]})
        lean = memory.lean(st, "Plum")
        lean.add("New heading.", "layout", "grid")
        lean.save()
        sheet = memory.sheet(State(st.root))
        self.assertIsNone(sheet.candidate_for(lean.rel + ":P1"), "Quarantine links along with ambiguous project files")
        self.assertNotIn("plum", sheet.candidates[0]["projects"])

    def test_interrupted_merge_preserves_both_line_links_and_their_evidence(self):
        self.spellings()
        st = self.state
        st.write_json("lean/th.json.prev", history("Keep a wide banner.", "a"))
        st.write_json("lean/the.json", history("Show a small badge.", "b"))
        st.write_json("sheet.json", {"candidates": [{"lean": "lean/th.json:P1"}, {"lean": "lean/the.json:P1"}],
                                     "lines": [{"from_lean": "lean/the.json:P1"}], "next": 2, "pick_no": 2})
        cut = FailOnce(st, "write_json", "sheet.json")
        with self.assertRaises(OSError, msg="Keep both source files until the sheet links have been saved"):
            memory.lean(st, "Thé")
        cut.off()
        for _ in range(2):
            st = State(st.root)
            lean = memory.lean(st, "The\u0301")
            sheet = st.read_json("sheet.json", {})
            links = [c["lean"] for c in sheet["candidates"]] + [sheet["lines"][0]["from_lean"]]
            evidence = []
            for link in links:
                path, lid = link.split(":")
                self.assertEqual(path, lean.rel)
                evidence.append(lean.get(lid)["evidence"])
            self.assertEqual(evidence, [["a"], ["b"], ["b"]], "Rewrite the path and the line id together")
            self.assertEqual(len(lean.lines), 2)

    def test_journal_replaces_only_its_own_spelling_even_if_a_page_opened_first(self):
        self.spellings()
        st = self.state
        st.write_json("lean/th.json", history("Keep the logo.", "a"))
        st.write_json("lean/the.json", history("Old heading.", "b"))
        sheet = {"lines": [], "next": 1, "pick_no": 2, "learned": ["a", "b"],
                 "candidates": [{"lean": "lean/the.json:P1", "projects": ["th", "the"]}]}
        st.write_json(learn.JOURNAL, {"jid": "b", "record": [{"project": "The\u0301", "pick_id": "b"}],
                                      "archive": [], "files": [["lean/the.json", history("New heading.", "b")], ["sheet.json", sheet]]})
        memory.lean(st, "Thé")
        cut = FailOnce(st, "append_jsonl", "record.jsonl")
        with self.assertRaises(OSError):
            learn.recover(st)
        cut.off()
        st = State(st.root)
        self.assertTrue(learn.recover(st))
        self.assertFalse(learn.recover(st))
        lean = memory.lean(st, "Thé")
        self.assertCountEqual([row["text"] for row in lean.lines], ["Keep the logo.", "New heading."],
                              "Apply the journal to its own history before merging the aliases")
        self.assertEqual([r["pick_id"] for r in st.read_jsonl("record.jsonl")], ["b"])
        c = memory.sheet(st).candidates[0]
        self.assertEqual(len(c["projects"]), 1)
        self.assertEqual(lean.get(c["lean"].split(":")[1])["text"], "New heading.")

    def test_retry_after_a_cut_during_cleanup_does_not_restore_an_old_snapshot(self):
        self.spellings()
        st = self.state
        st.write_json("lean/th.json", history("Keep the logo.", "a"))
        st.write_json("lean/the.json", history("Old heading.", "b"))
        st.write_json(learn.JOURNAL, {"jid": "b", "record": [{"project": "The\u0301", "pick_id": "b"}],
                                      "archive": [], "files": [["lean/the.json", history("New heading.", "b")]]})
        remove = os.remove

        def cut(path):
            if path == st.path("lean/the.json"):
                raise OSError("interrupted cleanup")
            remove(path)

        with patch("os.remove", side_effect=cut), self.assertRaises(OSError):
            learn.recover(st)
        reopened = State(st.root)
        learn.recover(reopened)
        self.assertCountEqual([r["text"] for r in memory.lean(reopened, "Thé").lines], ["Keep the logo.", "New heading."],
                              "Keep the committed snapshot authoritative until its old copy is gone")

    def test_a_late_legacy_journal_cannot_write_under_another_projects_current_key(self):
        st = self.state
        lean = memory.lean(st, "Thé")
        lean.add("Keep the logo.", "layout", "logo")
        lean.save()
        st.write_json(learn.JOURNAL, {"jid": "b", "record": [{"project": "The\u0301", "pick_id": "b"}],
                                      "archive": [], "files": [["lean/the.json", history("New heading.", "b")]]})
        learn.recover(State(st.root))
        self.assertEqual(memory.lean(st, "The").lines, [], "Resolve an old journal even when the file migration already ran")
        self.assertCountEqual([r["text"] for r in memory.lean(st, "Thé").lines], ["Keep the logo.", "New heading."])

    def test_unidentified_oversized_save_cannot_block_the_next_project(self):
        st = self.state
        snapshot = history("Keep the logo.", "a")
        st.write_json(learn.JOURNAL, {"jid": "a", "archive": [], "record": [], "files": [["lean/" + "x" * 240 + ".json", snapshot]]})
        self.assertTrue(learn.recover(st), "Keep a snapshot with no known owner outside project memory under a bounded name")
        self.assertFalse(learn.recover(State(st.root)))
        copies = list(Path(st.path("unowned")).rglob("*.json"))
        self.assertEqual([st.read_json(str(p.relative_to(st.root)), None) for p in copies], [snapshot])
        self.assertEqual(memory.lean(st, "Ash").lines, [])

    def test_an_interruption_between_the_two_copies_never_restores_discarded_text(self):
        for moving in (True, False):
            with self.subTest(moving=moving):
                st = self.fresh_state("moving" if moving else "merging")
                self.spellings()
                if not moving:
                    st.write_json("lean/th.json", history("Keep the logo.", "a"))
                st.write_json("lean/the.json", history("Old heading.", "b"))
                st.write_json("lean/the.json", history("New heading.", "b"))
                operation = "replace" if moving else "remove"
                original = getattr(os, operation)

                def cut(path, *args):
                    if path == st.path("lean/the.json.prev"):
                        raise OSError("interrupted backup move")
                    return original(path, *args)

                with patch.object(os, operation, side_effect=cut), self.assertRaises(OSError):
                    memory.lean(st, "Thé")
                lean = memory.lean(State(st.root), "Thé")
                self.assertCountEqual([r["text"] for r in lean.lines], ["New heading."] + ([] if moving else ["Keep the logo."]),
                                      "Keep the current copy authoritative until the backup has moved")

    def test_internal_looking_project_keeps_its_repo_opt_out_for_other_worktrees(self):
        seed.write_record(self.state, "_first-run", {"status": "forgotten", "repo_key": "one"})
        self.assertEqual(seed.seeded_sibling(self.state, "one", "Other"), ("_first-run", "forgotten"),
                         "Recognize project records by their owner even when their keys start with an underscore")

    def test_forget_does_not_remove_a_project_named_after_a_key(self):
        st = self.state
        name = "Café"
        literal = memory.safe_name(name)
        seed.write_record(st, name, {"status": "seeded"})
        seed.write_record(st, literal, {"status": "seeded"})
        sheet = memory.sheet(st)
        sheet.ctx = [{"id": x, "kind": "notes", "project": x} for x in (name, literal)]
        sheet.save()
        seed.forget(name, st)
        self.assertEqual([c["id"] for c in memory.sheet(st).ctx], [literal], "Distinguish current names from legacy key tags")

    def test_intent_aliases_retain_unique_ids_and_all_supporting_cards(self):
        self.spellings()
        for key, card, what in [("th", "abc", "Show the title."), ("the", "xyz", "Keep it short.")]:
            self.state.write_json("intent/" + key + ".json", {"lines": [
                {"id": "I1", "what": what, "evidence": [{"card": card}]},
                {"id": "I2", "what": "Use one grid.", "evidence": [{"card": card}]}]})
        for _ in range(2):
            st = State(self.state.root)
            rows = st.read_json(memory.project_rel(st, "intent", "Thé"), {})["lines"]
            self.assertEqual(len({r["id"] for r in rows}), 3, "Assign each distinct instruction its own id")
            cards = {r["what"]: sorted(e["card"] for e in r["evidence"]) for r in rows}
            self.assertEqual(cards, {"Show the title.": ["abc"], "Keep it short.": ["xyz"], "Use one grid.": ["abc", "xyz"]})

    def test_a_review_backup_is_discoverable_even_without_a_project_argument(self):
        self.state.write_json("review/ash/r1.json.prev", {"project": "Ash+", "run_id": "r1", "steps": []})
        self.assertEqual(review.load_run(self.state, "r1")["project"], "Ash+")
        self.assertEqual(review.load_run(State(self.state.root), "r1", "Ash+")["project"], "Ash+")
        with self.assertRaises(review.ReviewError):
            review.load_run(self.state, "r1", "Ash")

    def test_sleep_refreshes_the_original_page_even_without_a_logged_name(self):
        paths = {}
        for i, name in enumerate(("Café", "north+shop", "General", "q" * 240)):
            path = Path(page.write(self.state, name))
            note = "Show the heading in column %d." % i
            lean = memory.lean(self.state, name)
            lean.add(note, "layout", "heading", general=False)
            lean.save()
            paths[path] = note
        self.assertEqual(sleep.run(self.state)["page"], "written 4")
        self.assertEqual(set(Path(self.state.path("pages")).iterdir()), set(paths), "Write each page by its stored key")
        for path, note in paths.items():
            self.assertIn(note, path.read_text(), "Refresh the original page from its own project history")

    def test_punctuation_and_format_characters_keep_separate_approvals(self):
        for a, b in (("red/blue", "red:blue"), ("logo@2", "logo-2"), ("dev\tbuild", "dev build"),
                     ("branch-👩\u200d💻", "branch-👩💻"), ("stage#2", "stage*2")):
            with self.subTest(names=(a, b)):
                builds.record_check(self.state, a, {"project": "Maple", "action": "done", "at": 1}, "Maple")
                self.assertFalse(builds.finish(self.state, "Maple", b, [])["passed"], "Hash the complete build identity")

    def test_a_build_key_from_the_command_keeps_its_case_alias(self):
        key = builds.safe("release-2.1")
        self.assertNotEqual(key, builds.safe("release-2-1"), "Keep version punctuation when making build keys")
        self.assertEqual(builds.safe(" " + key.upper() + " "), key, "Apply the same case and spacing rule to a saved build key")
