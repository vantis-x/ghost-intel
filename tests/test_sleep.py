"""Tests for ghost/sleep.py. No model, no window: temp state folders only."""
import hashlib, json, os, stat, subprocess, sys, unittest
from tests.support import patient


from tests.support import REPO, HermeticCase, sleep_line as line
from ghost import memory, sleep
from ghost.state import State

BIN = os.path.join(REPO, "bin", "ghost-sleep")


def snapshot(root):
    """Every file and folder under root, with the bytes of each file."""
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs:
            out[os.path.relpath(os.path.join(d, n), root)] = "dir"
        for n in files:
            p = os.path.join(d, n)
            with open(p, "rb") as f:
                out[os.path.relpath(p, root)] = hashlib.sha1(f.read()).hexdigest()
    return out


class Base(HermeticCase):
    def setUp(self):
        super().setUp()
        self.root = os.path.join(self.tmp, "ghost_state")
        self.state = State(self.root)
        real = (sleep.PAGE_CMD, sleep.PAGE_TIMEOUT)
        self.addCleanup(lambda: (setattr(sleep, "PAGE_CMD", real[0]), setattr(sleep, "PAGE_TIMEOUT", real[1])))
        sleep.PAGE_CMD = os.path.join(self.tmp, "no-such-ghost-page")

    def put(self, rel, lines, **extra):
        self.state.write_json(rel, dict({"lines": lines, "next": 50, "pick_no": 5, "learned": ["a"]}, **extra))

    def lines(self, rel):
        return self.state.read_json(rel, {"lines": []})["lines"]

    def archive(self):
        return self.state.read_jsonl("archive.jsonl")

    def page_cmd(self, body):
        p = os.path.join(self.tmp, "ghost-page")
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
        sleep.PAGE_CMD = p

    def messy(self):
        self.put("sheet.json", [line("S1", held=3), line("S2", stance="dense, tight rows", held=1, broke=1),
                                line("S3", topic="color", stance="muted", broke=5)])
        self.put("lean/alpha.json", [line("P%d" % i, topic="other", stance="s%d" % i, held=i) for i in range(1, 11)])


class Tidy(Base):
    def test_weak_lines_are_dropped_and_archived(self):
        weak = line("S1", held=0, broke=5)
        self.put("sheet.json", [weak, line("S2", topic="color", stance="muted", held=2)])
        self.put("lean/alpha.json", [line("P1", broke=6)])
        out = sleep.run(self.state)
        self.assertEqual([l["id"] for l in self.lines("sheet.json")], ["S2"])
        self.assertEqual(self.lines("lean/alpha.json"), [])
        self.assertEqual(out["dropped"], 2)
        self.assertEqual(out["memories"]["sheet.json"], {"before": 2, "after": 1})
        rows = self.archive()
        self.assertEqual([r["line"]["id"] for r in rows], ["S1", "P1"])
        self.assertEqual(rows[0]["line"], weak)
        self.assertIn("contradicted", rows[0]["reason"])

    def test_same_topic_and_stance_become_one_with_summed_evidence(self):
        weaker = line("S1", stance="dense, tight rows", held=1, broke=1, used=4)
        stronger = line("S2", stance="dense", held=4, broke=0, text="You go for dense screens.")
        self.put("sheet.json", [weaker, stronger])
        out = sleep.run(self.state)
        (got,) = self.lines("sheet.json")
        self.assertEqual((got["id"], got["text"]), ("S2", "You go for dense screens."))
        self.assertEqual((got["held"], got["broke"], got["n_held"], got["n_broke"], got["used"]), (5.0, 1.0, 5, 1, 4))
        self.assertEqual(out["merged"], 1)
        (row,) = self.archive()
        self.assertEqual((row["line"], row["into"]), (weaker, "S2"))
        self.assertIn("merged into S2", row["reason"])

    def test_lines_that_do_not_say_the_same_thing_stay_apart(self):
        self.put("sheet.json", [line("S1", stance="dense"), line("S2", stance="not dense"),
                                line("S3", topic="color", stance="muted", where="stat cards"), line("S4", topic="color", stance="muted", where="lists"),
                                line("S5", topic="other", stance="x"), line("S6", topic="other", stance="x"),
                                line("S7", topic="depth", stance=""), line("S8", topic="depth", stance="")])
        out = sleep.run(self.state)
        self.assertEqual((out["merged"], out["dropped"], len(self.lines("sheet.json"))), (0, 0, 8))

    def test_merge_that_turns_out_wrong_is_dropped_the_same_night(self):
        self.put("sheet.json", [line("S1", broke=3), line("S2", broke=3)])
        out = sleep.run(self.state)
        self.assertEqual(self.lines("sheet.json"), [])
        self.assertEqual((out["merged"], out["dropped"], len(self.archive())), (1, 1, 2))

    def test_caps_hold_and_the_weakest_leave(self):
        # lane 22a: room never takes a lasting sheet line (his note or two picks), so these are ranked by weight with no pick behind
        # them (n_held 0); test_lane_22a covers lasting lines past the cap
        self.put("sheet.json", [line("S%d" % i, topic="other", stance="s%d" % i, held=i, n_held=0) for i in range(1, 16)])
        self.put("lean/alpha.json", [line("P%d" % i, topic="other", stance="s%d" % i, held=i) for i in range(1, 12)])
        out = sleep.run(self.state)
        self.assertEqual(len(self.lines("sheet.json")), memory.AREA_MAX)     # lane 20c: 15 lines of one area keep AREA_MAX
        self.assertEqual(len(self.lines("lean/alpha.json")), memory.LEAN_MAX)
        self.assertEqual(out["dropped"], 12)
        self.assertEqual(sorted(r["line"]["id"] for r in self.archive()), ["P1", "P2", "P3"] + ["S%d" % i for i in range(1, 10)])

    def test_a_would_be_sheet_line_follows_its_merged_lean_line(self):
        self.put("sheet.json", [], candidates=[{"topic": "density", "stance": "dense", "where": "", "text": "t", "picks": ["a"],
                                                "lean": "lean/alpha.json:P1"}])
        self.put("lean/alpha.json", [line("P1"), line("P2", held=3)])
        sleep.run(self.state)
        self.assertEqual(memory.sheet(self.state).candidates[0]["lean"], "lean/alpha.json:P2")

    def test_a_learn_cut_off_after_its_commit_is_finished_first(self):
        self.put("sheet.json", [])
        journal = {"jid": "x", "archive": [], "record": [],
                   "files": [["sheet.json", {"lines": [line("S1", held=1), line("S2")], "next": 3, "pick_no": 2, "learned": ["x"]}]]}
        self.state.write_json("journal.json", journal)
        before = snapshot(self.root)
        dry = sleep.run(self.state, dry_run=True)
        self.assertEqual((dry["merged"], snapshot(self.root)), (1, before))
        real = sleep.run(self.state)
        self.assertEqual(real["merged"], 1)
        self.assertEqual(len(self.lines("sheet.json")), 1)
        self.assertFalse(os.path.exists(self.state.path("journal.json")))

    def test_one_broken_file_does_not_stop_the_others(self):
        self.put("sheet.json", [line("S1", broke=5)])
        with open(self.state.path("lean", "bad.json"), "w") as f:
            f.write("{not json")
        out = sleep.run(self.state)
        self.assertIn("lean/bad.json", out["errors"])
        self.assertEqual(self.lines("sheet.json"), [])
        kept = [n for n in os.listdir(self.state.path("lean")) if n.startswith("bad.json.damaged-")]   # lane 35: set aside, every byte kept
        with open(self.state.path("lean", kept[0])) as f:
            self.assertEqual(f.read(), "{not json")

    def test_pending_clicks_are_counted_and_left_alone(self):
        for rel in ("pending/a.json", "pending/b.json", "pending/failed/c.json"):
            self.state.write_json(rel, {"tries": 0})
        before = snapshot(self.state.path("pending"))
        self.assertEqual(sleep.run(self.state)["pending"], 3)
        self.assertEqual(snapshot(self.state.path("pending")), before)


class Runs(Base):
    def test_dry_run_leaves_every_file_byte_identical_and_reports_the_same(self):
        self.messy()
        self.page_cmd('touch "%s/page-was-called"' % self.tmp)
        before = snapshot(self.root)
        dry = sleep.run(self.state, dry_run=True)
        self.assertEqual(snapshot(self.root), before)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "page-was-called")))
        self.assertEqual(dry["page"], "would write 1")
        real = sleep.run(self.state)
        for k in ("memories", "dropped", "merged", "pending"):
            self.assertEqual(dry[k], real[k], k)
        self.assertEqual((real["dropped"], real["merged"]), (3, 1))

    def test_second_run_changes_nothing(self):
        self.messy()
        sleep.run(self.state)
        before = snapshot(self.root)
        out = sleep.run(self.state)
        after = snapshot(self.root)
        before.pop("sleep.jsonl"), after.pop("sleep.jsonl")
        self.assertEqual(after, before)
        self.assertEqual((out["dropped"], out["merged"]), (0, 0))

    def test_exactly_one_log_line_per_real_run(self):
        self.messy()
        sleep.run(self.state, dry_run=True)
        self.assertEqual(self.state.read_jsonl("sleep.jsonl"), [])
        first = sleep.run(self.state)
        self.assertEqual(self.state.read_jsonl("sleep.jsonl"), [first])
        sleep.run(self.state)
        self.assertEqual(len(self.state.read_jsonl("sleep.jsonl")), 2)
        for k in ("date", "memories", "dropped", "merged", "pending", "page", "seconds"):
            self.assertIn(k, first)


class Pages(Base):
    def test_missing_ghost_page_is_skipped_quietly(self):
        self.messy()
        out = sleep.run(self.state)
        self.assertEqual(out["page"], "skipped")
        self.assertNotIn("errors", out)

    def test_one_page_per_project_with_a_lean(self):
        self.put("lean/alpha.json", [line("P1")])
        self.put("lean/beta.json", [])
        calls = os.path.join(self.tmp, "calls")
        self.page_cmd('echo "$@" >> "%s"' % calls)
        self.assertEqual(sleep.run(self.state)["page"], "written 2")
        with open(calls) as f:
            self.assertEqual(f.read().splitlines(), ["write --project %s --state %s" % (p, self.root) for p in ("alpha", "beta")])

    def test_a_failing_page_is_reported_and_the_job_still_finishes(self):
        self.put("lean/alpha.json", [line("P1")])
        self.page_cmd("exit 3")
        self.assertEqual(sleep.run(self.state)["page"], "written 0, failed 1 (alpha: exit 3)")
        self.assertEqual(len(self.state.read_jsonl("sleep.jsonl")), 1)

    def test_a_page_command_that_takes_the_state_lock_does_not_deadlock(self):
        self.put("lean/alpha.json", [line("P1")])
        self.page_cmd('exec "%s" -c \'import fcntl,os; fcntl.flock(os.open("%s/.lock", os.O_RDWR), fcntl.LOCK_EX)\'' % (sys.executable, self.root))
        sleep.PAGE_TIMEOUT = 20
        self.assertEqual(sleep.run(self.state)["page"], "written 1")


class Command(Base):
    def call(self, *args, **env):
        e = dict(os.environ, HOME=self.tmp, GHOST_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1")
        e.pop("GHOST_STATE", None)
        e.update(env)
        r = subprocess.run([BIN] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, env=e, cwd=self.tmp, timeout=patient(120))
        self.assertEqual(len(r.stdout.splitlines()), 1, r.stdout + r.stderr)
        return r.returncode, json.loads(r.stdout)

    def test_prints_one_json_line(self):
        self.put("sheet.json", [line("S1", broke=5)])
        code, out = self.call("run", "--state", self.root, "--dry-run")
        self.assertEqual((code, out["dry_run"], out["dropped"], len(self.lines("sheet.json"))), (0, True, 1, 1))
        code, out = self.call("run", "--state", self.root)
        self.assertEqual((code, out["dropped"], self.lines("sheet.json")), (0, 1, []))

    def test_default_folder_env_and_a_dry_run_that_makes_nothing(self):
        code, out = self.call("run", "--dry-run")
        self.assertEqual((code, os.path.exists(os.path.join(self.tmp, ".vantis"))), (0, False))
        code, out = self.call("run")
        self.assertTrue(os.path.exists(os.path.join(self.tmp, ".vantis", "ghost_state", "sleep.jsonl")))
        other = os.path.join(self.tmp, "other_ghost_state")
        code, out = self.call("run", GHOST_STATE=other)
        self.assertTrue(os.path.exists(os.path.join(other, "sleep.jsonl")))

    def test_bad_command_line_is_one_json_error(self):
        code, out = self.call("nope")
        self.assertEqual((code, out["action"]), (1, "error"))

    def test_a_broken_memory_file_exits_1(self):
        with open(self.state.path("sheet.json"), "w") as f:
            f.write("{not json")
        code, out = self.call("run", "--state", self.root)
        self.assertEqual((code, "sheet.json" in out["errors"]), (1, True))


if __name__ == "__main__":
    unittest.main()
