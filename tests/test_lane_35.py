"""Lane 35: a card that was asked for always opens, and a pick a person made is never lost.

The rule in one sentence: whatever else fails (the model, a damaged or unreadable file, a folder that cannot be written), the card
opens with every option, the agent gets the person's pick, and the answer says in one plain line what went wrong and what happens next;
guessing, describing, learning and drawing are extras that are skipped when they fail, and nothing that could not be read is ever
deleted or overwritten.

The brief's table (model down, a half written line in forks.jsonl and record.jsonl, a damaged memory file, a damaged picture cache, a
damaged build record, a read only folder) is here, and so are breaks the brief does not name: a model that hangs, one that answers
nonsense, a usage limit, a truncated UTF-8 character, an empty file, a folder where a file should be, a wrong-shaped file, a bad line in
the middle, a damaged saved pick, the window program missing or killed mid pick, the clock going backwards, a 50 MB pick log, two
terminals asking while one file is damaged, a disk that fills during an append, and every option undrawn (lane 32's reviewer note).
"""
import errno, fcntl, json, os, re, stat, subprocess, sys, threading, time, unittest
from unittest import mock

from tests import support
from tests.support import PROJECT, click_at, patient
from ghost import cardcheck, fork, llm, predict as predict_mod, state as state_mod
from ghost.state import State

BIN = os.path.join(support.REPO, "bin", "ghost-fork")
PY_NAMES = re.compile(r"\b(\w+Error|Errno|Traceback|Exception)\b|\[Errno")


def plain(test, text):
    """An answer a person can read: no Python names, one sentence or two."""
    test.assertTrue(text and isinstance(text, str), text)
    test.assertIsNone(PY_NAMES.search(text), "a Python name reached the agent: %r" % text)


class Timed:
    """A stand-in window that notes when it was opened (the card is on screen) and clicks `pos`."""

    def __init__(self, pos=1):
        self.pos, self.opened = pos, []

    def __call__(self, moment_path, timeout):
        self.opened.append(time.monotonic())
        with open(moment_path) as f:
            n = len(json.load(f)["options"])
        return click_at(self.pos, cards=n)


def fork_rows(st):
    return [r for r in st.read_jsonl("forks.jsonl") if r.get("event") == "fork"]


class DamagedFiles(support.ForkBase):
    """A bad line is skipped and counted; a damaged file is set aside with its bytes kept; the card opens; the pick is kept; said once."""

    def setUp(self):
        super().setUp()
        fork.EARLY_WINDOW = True               # the normal path

    def ask_ok(self, pos=1):
        win = Timed(pos)
        out = fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=win)
        self.assertEqual(len(win.opened), 1, "the card did not open")
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        return out

    def first_good(self):
        self.ask_ok()
        self.assertTrue(fork_rows(self.state))

    def test_a_half_written_last_line_in_the_pick_log(self):
        self.first_good()
        with open(self.state.path("forks.jsonl"), "a") as f:
            f.write('{"event": "fork", "fork_id": "half')
        out = self.ask_ok()
        self.assertIn("forks.jsonl", out.get("trouble", ""))
        plain(self, out["trouble"])
        self.assertEqual(len(fork_rows(self.state)), 2, "both picks are in the log")
        kept = [n for n in os.listdir(self.state.root) if n.startswith("forks.jsonl.damaged-")]
        self.assertEqual(len(kept), 1)
        with open(self.state.path(kept[0]), "rb") as f:
            self.assertIn(b'"fork_id": "half', f.read(), "the bytes that could not be read are kept")
        again = self.ask_ok()
        self.assertNotIn("forks.jsonl", again.get("trouble", ""), "said once, not on every card")
        self.assertEqual(len(fork_rows(self.state)), 3)

    def test_a_damaged_file_a_background_step_found_is_said_once_by_the_next_answer(self):
        self.first_good()
        with open(self.state.path("sheet.json"), "w") as f:
            f.write("{broken")
        bg = State(self.state.root)
        bg.background = True                   # the background learn read it first
        from ghost import memory
        memory.sheet(bg)
        out = self.ask_ok()
        self.assertIn("sheet.json", out.get("trouble", ""))
        self.assertNotIn("sheet.json", self.ask_ok().get("trouble", ""))

    def test_a_half_written_line_in_the_record(self):
        self.first_good()
        with open(self.state.path("record.jsonl"), "a") as f:
            f.write('{"pick_id": "x", "right"')
        out = self.ask_ok()
        self.assertIn("record.jsonl", out.get("trouble", ""))
        self.assertEqual(len(fork_rows(self.state)), 2)

    def test_a_bad_line_in_the_middle_keeps_every_good_line(self):
        self.first_good()
        self.ask_ok()
        p = self.state.path("forks.jsonl")
        with open(p, "rb") as f:
            lines = f.read().splitlines(True)
        with open(p, "wb") as f:
            f.write(lines[0] + b"not json at all\n" + b"".join(lines[1:]))
        self.ask_ok()
        self.assertEqual(len(fork_rows(self.state)), 3)

    def test_a_line_that_is_json_but_not_a_row(self):
        self.first_good()
        with open(self.state.path("forks.jsonl"), "a") as f:
            f.write('5\n"text"\n')
        out = self.ask_ok()
        self.assertIn("2 damaged lines in forks.jsonl", out.get("trouble", ""))
        self.assertEqual(len(fork_rows(self.state)), 2)

    def test_a_save_over_a_damaged_file_nobody_read_keeps_its_bytes(self):
        self.state.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 7})
        with open(self.state.path("sheet.json"), "w") as f:
            f.write("{broken")
        self.state.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 8})
        self.state.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 9})
        kept = [n for n in os.listdir(self.state.root) if n.startswith("sheet.json.damaged-")]
        self.assertEqual([open(self.state.path(n)).read() for n in kept], ["{broken"])
        self.assertEqual(json.load(open(self.state.path("sheet.json.prev")))["pick_no"], 8, "the last good copy is a good one")

    def test_a_damaged_file_that_cannot_be_set_aside_is_never_written_over(self):
        with open(self.state.path("sheet.json"), "w") as f:
            f.write("{broken")
        with mock.patch.object(state_mod.os, "rename", mock.Mock(side_effect=OSError(errno.EPERM, "not allowed"))):
            self.assertEqual(self.state.read_json("sheet.json", {"lines": []}), {"lines": []})
            for st in (self.state, State(self.state.root)):              # this process, and one that never read it
                with self.assertRaises(OSError):
                    st.write_json("sheet.json", {"lines": [], "next": 1, "pick_no": 3})
        self.assertEqual(open(self.state.path("sheet.json")).read(), "{broken")

    def test_a_restore_cut_off_by_a_full_disk_never_loses_the_last_good_copy(self):
        from ghost import memory
        good = {"lines": [{"id": "S1", "text": "You go for airy pages."}], "next": 2, "pick_no": 7, "learned": []}
        self.state.write_json("sheet.json", good)
        self.state.write_json("sheet.json", dict(good, pick_no=8))      # the copy before it (pick 7) is the last good copy
        with open(self.state.path("sheet.json"), "w") as f:
            f.write("{broken")
        support.FailOnce(self.state, "write_json", "sheet.json")       # putting the good copy back hits a full disk
        self.assertEqual(self.state.read_json("sheet.json", {})["pick_no"], 7)
        self.assertFalse(os.path.exists(self.state.path("sheet.json")), "the restore was cut off")
        for _ in range(2):                                              # a fresh terminal reads and saves, twice
            memory.sheet(State(self.state.root)).save()
        for name in ("sheet.json", "sheet.json.prev"):
            got = json.load(open(self.state.path(name)))
            self.assertEqual((got["pick_no"], got["lines"][0]["text"]), (7, "You go for airy pages."), name)
        self.assertEqual(memory.sheet(State(self.state.root)).pick_no, 7)

    def test_a_disk_read_error_sets_the_file_aside(self):
        self.state.write_json("see.json", {"a": 1})
        real = self.state._load
        with mock.patch.object(self.state, "_load", lambda rel, p: (_ for _ in ()).throw(OSError(errno.EIO, "I/O error"))
                               if p.endswith("see.json") else real(rel, p)):
            self.assertEqual(self.state.read_json("see.json", {}), {})
        self.assertTrue([n for n in os.listdir(self.state.root) if n.startswith("see.json.damaged-")])

    def test_a_folder_where_the_trouble_notes_go(self):
        os.makedirs(self.state.path("trouble.jsonl"))
        self.ask_ok()
        self.assertTrue(os.path.isdir(self.state.path("trouble.jsonl")), "left where it was")

    def test_a_line_nested_too_deep_to_read(self):
        self.first_good()
        with open(self.state.path("forks.jsonl"), "a") as f:
            f.write("[" * 200000 + "]" * 200000 + "\n")
        with open(self.state.path("see.json"), "w") as f:
            f.write("[" * 200000 + "]" * 200000)
        out = self.ask_ok()
        self.assertIn("1 damaged line in forks.jsonl", out.get("trouble", ""))
        self.assertEqual(len(fork_rows(self.state)), 2)

    def test_no_room_for_the_lock_file_still_gives_the_pick(self):
        real = os.open

        def full(path, flags, *a):
            if str(path).endswith(".lock") and flags & os.O_CREAT:
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(path, flags, *a)
        os.remove(self.state.path(".lock")) if os.path.exists(self.state.path(".lock")) else None
        with mock.patch.object(state_mod.os, "open", full):
            out = self.ask_ok()
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])

    def test_a_truncated_utf8_character_at_the_end(self):
        self.first_good()
        with open(self.state.path("forks.jsonl"), "ab") as f:
            f.write(b'{"event": "fork", "question": "caf\xc3')
        self.ask_ok()
        self.assertEqual(len(fork_rows(self.state)), 2)

    def test_a_damaged_memory_file_is_set_aside_and_the_last_good_copy_is_used(self):
        self.first_good()
        self.ask_ok()                          # the sheet has been saved at least twice: a good copy of the one before exists
        before = json.load(open(self.state.path("sheet.json")))
        with open(self.state.path("sheet.json"), "w") as f:
            f.write("{broken")
        out = self.ask_ok()
        self.assertIn("sheet.json", out.get("trouble", ""))
        plain(self, out["trouble"])
        kept = [n for n in os.listdir(self.state.root) if n.startswith("sheet.json.damaged-")]
        self.assertEqual(len(kept), 1)
        self.assertEqual(open(self.state.path(kept[0])).read(), "{broken")
        after = json.load(open(self.state.path("sheet.json")))
        self.assertGreaterEqual(after.get("pick_no", 0), before.get("pick_no", 0) - 1, "the newest good copy was used, not an empty one")

    def test_empty_wrong_shaped_and_folder_memory_files(self):
        for i, damage in enumerate(("", "[1]", None)):
            with self.subTest(damage=damage):
                p = self.state.path("sheet.json")
                if os.path.isdir(p):
                    os.rmdir(p)
                elif os.path.exists(p):
                    os.remove(p)
                if damage is None:
                    os.makedirs(p)             # a folder where a file should be
                else:
                    with open(p, "w") as f:
                        f.write(damage)
                out = self.ask_ok()
                self.assertIn("sheet.json", out.get("trouble", ""))
                self.assertTrue(os.path.isfile(p) or not os.path.exists(p))
        self.assertEqual(len(fork_rows(self.state)), 3)
        self.assertEqual(len([n for n in os.listdir(self.state.root) if n.startswith("sheet.json.damaged-")]), 3)

    def test_a_damaged_picture_cache_is_rebuilt(self):
        self.first_good()
        with open(self.state.path("see.json"), "w") as f:
            f.write("{broken")
        self.ask_ok()
        self.assertIsInstance(json.load(open(self.state.path("see.json"))), dict)

    def test_a_damaged_saved_pick_does_not_stop_the_card(self):
        os.makedirs(self.state.path("pending"), exist_ok=True)
        with open(self.state.path("pending", "f1-x.json"), "w") as f:
            f.write("{broken")
        self.ask_ok()
        self.assertTrue(any(n.startswith("f1-x.json.damaged-") for n in os.listdir(self.state.path("pending"))))

    def test_a_damaged_build_record_gives_a_fresh_plan(self):
        from ghost import builds
        os.makedirs(self.state.path("builds"), exist_ok=True)
        for name, text in (("y1", "{broken"), ("y2", "[1]")):
            with open(self.state.path("builds", name + ".json"), "w") as f:
                f.write(text)
            out = builds.plan(self.state, PROJECT, name, sections=["a"])
            self.assertEqual(out["action"], "plan")
            self.assertTrue(any(n.startswith(name + ".json.damaged-") for n in os.listdir(self.state.path("builds"))))


class Appends(support.Base):
    """Rule 5: how a half written line could happen (a kill between two writes, two writers, a full disk), and the door closed."""

    def test_a_row_after_a_torn_line_is_not_glued_to_it(self):
        with open(self.state.path("forks.jsonl"), "w") as f:
            f.write('{"event": "fork", "fork_id": "a"}\n{"event": "fo')
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "b"})
        self.assertEqual([r["fork_id"] for r in self.state.read_jsonl("forks.jsonl")], ["a", "b"])

    def test_a_disk_that_fills_mid_append_leaves_no_half_line(self):
        self.state.append_jsonl("forks.jsonl", {"fork_id": "a"})
        real = os.write

        def half(fd, data):
            real(fd, data[: len(data) // 2])
            raise OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(state_mod.os, "write", half):
            with self.assertRaises(OSError):
                self.state.append_jsonl("forks.jsonl", {"fork_id": "b", "pad": "x" * 5000})
        with open(self.state.path("forks.jsonl"), "rb") as f:
            self.assertEqual(f.read(), b'{"fork_id": "a"}\n')

    def test_a_big_row_is_one_write(self):
        calls = []
        real = os.write
        with mock.patch.object(state_mod.os, "write", lambda fd, d: calls.append(len(d)) or real(fd, d)):
            self.state.append_jsonl("forks.jsonl", {"fork_id": "a", "pad": "x" * 200000})
        self.assertEqual(len(calls), 1, "one write: a kill cannot land between two halves of a row")

    def test_two_state_objects_on_one_folder_nest_their_lock_in_one_thread(self):
        other = State(self.state.root)
        done = []

        def nested():
            with self.state.lock():
                other.append_jsonl("x.jsonl", {"a": 1})
                done.append(1)
        t = threading.Thread(target=nested, daemon=True)
        t.start()
        t.join(patient(10))
        self.assertEqual(done, [1], "a second State on the same folder deadlocked inside the first one's lock")

    def test_a_lock_file_nobody_can_open_still_makes_terminals_take_turns(self):
        with open(self.state.path(".lock"), "w"):
            pass
        os.chmod(self.state.path(".lock"), 0)
        self.addCleanup(os.chmod, self.state.path(".lock"), 0o600)
        log = self.state.path("order.txt")
        holder = subprocess.Popen([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\nfrom ghost.state import State\n"
                                   "st = State(%r)\nwith st.lock():\n    print('held', flush=True)\n    sys.stdin.readline()\n"
                                   "    open(%r, 'a').write('first done\\n')\n" % (support.REPO, self.state.root, log)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        fd = os.open(self.state.root, os.O_RDONLY)          # a second terminal, right now: it must find the turn taken
        try:
            with self.assertRaises(BlockingIOError, msg="the first terminal held no lock at all"):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)
            holder.stdin.write("go\n")
            holder.stdin.flush()
            holder.wait(patient(30))
        with State(self.state.root).lock():                 # and gets it once the first is done
            open(log, "a").write("second in\n")
        self.assertEqual(open(log).read(), "first done\nsecond in\n")

    def test_many_writers_never_tear_a_line(self):
        def write(k):
            st = State(self.state.root)
            for i in range(40):
                st.append_jsonl("w.jsonl", {"k": k, "i": i, "pad": "y" * (9000 + k)})
        ts = [threading.Thread(target=write, args=(k,)) for k in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.state.read_jsonl("w.jsonl")), 240)
        self.assertEqual([n for n in os.listdir(self.state.root) if ".damaged-" in n], [])


class NoGuess(support.ForkBase):
    """Rule 1: the model is down, out of usage, hangs or answers nonsense: the card opens in a few seconds with every option, no guess."""

    def setUp(self):
        super().setUp()
        llm.call = llm.real_call               # the real retry loop, against a stand-in model command
        self.release = threading.Event()
        self.addCleanup(self.release.set)

        def guess(moment, project, state, descs=None):
            llm.ask("s", "p", state, "predict:test")
            raise AssertionError("the stand-in model never answers well")
        predict_mod.predict = guess            # this fork has a line in play: the guess needs the model

    def model(self, script):
        path = os.path.join(self.tmp, "model.sh")
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + script + "\n")
        os.chmod(path, 0o755)
        os.environ["GHOST_LLM_CMD"] = path

    def check(self, script, wait=None):
        self.model(script)
        win = Timed(2)
        t0 = time.monotonic()
        out = fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=win, spawner=support.Spawner(self.state))
        self.assertEqual(len(win.opened), 1)
        self.assertLess(win.opened[0] - t0, (wait or 0) + patient(3), "the person waited for a model that is not answering")
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        self.assertTrue(out.get("trouble"))
        plain(self, out["trouble"])
        self.assertEqual(len(fork_rows(self.state)), 1)
        self.assertEqual(len(os.listdir(self.state.path("pending"))), 1, "the pick is kept to be learned later")
        return out

    def test_the_default_wait_is_a_few_seconds(self):
        self.assertLessEqual(fork.GUESS_WAIT, 10)

    def test_model_down(self):
        self.check("exit 1")

    def test_usage_limit(self):
        self.check("echo 'Claude usage limit reached. Your limit will reset at 5pm' >&2; exit 1")

    def test_an_odd_reply(self):
        self.check("echo 'I am not sure what you mean'")

    def test_a_model_that_hangs(self):
        with mock.patch.object(fork, "GUESS_WAIT", 2):
            self.check("sleep 25", wait=2)

    def test_an_old_pick_learned_inline_never_holds_the_card(self):
        self.model("exit 1")
        fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=Timed(0), spawner=support.Spawner(self.state))
        self.assertEqual(len(os.listdir(self.state.path("pending"))), 1)     # a kept pick waits to be learned
        self.model("sleep 25")                 # now the model hangs
        win = Timed(1)

        def card(moment_path, timeout):        # once the card is up, the model fails fast again (this pick's own inline learn)
            self.model("exit 1")
            return win(moment_path, timeout)
        t0 = time.monotonic()
        with mock.patch.object(fork, "GUESS_WAIT", 2):
            fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=card)     # inline: it learns old picks first
        self.assertLess(win.opened[0] - t0, 2 * 2 + patient(3), "an old pick's learn held the card")

    def test_a_late_guess_that_arrives_before_the_click_is_still_used(self):
        self.model("exit 1")                   # options are read from their code
        opened, done = threading.Event(), threading.Event()

        def slow(moment, project, state, descs=None):
            opened.wait(patient(30))           # the card had to open without it
            done.set()
            return {"pick": 2, "second": None, "sure": 40, "line": "none", "reason": "a late guess", "used": "line", "evidence": 0.0,
                    "probs": None, "line_strength": None}
        predict_mod.predict = slow

        def window(moment_path, timeout):
            opened.set()
            done.wait(patient(30))             # the person clicks after the guess arrived
            return click_at(1, cards=4)
        with mock.patch.object(fork, "GUESS_WAIT", 0.5):
            out = fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=window, spawner=support.Spawner(self.state))
        self.assertIn("prediction made while the user looked", out["why"], "the guess arrived in time and was thrown away")
        self.assertNotIn("No guess", out.get("trouble") or "")

    def test_inline_learn_with_a_hanging_model_gives_the_pick_in_seconds(self):
        self.model("sleep 25")
        t0 = time.monotonic()
        with mock.patch.object(fork, "GUESS_WAIT", 2):
            out = fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=Timed(0))
        self.assertLess(time.monotonic() - t0, 3 * 2 + patient(4), "the agent waited on a model that is not answering")
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        self.assertEqual(len(os.listdir(self.state.path("pending"))), 1, "kept for a later learn")

    def test_ten_stalled_old_picks_share_one_short_wait(self):
        self.model("exit 1")
        for _ in range(10):
            fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=Timed(0), spawner=support.Spawner(self.state))
        saved = lambda: [n for n in os.listdir(self.state.path("pending")) if n.endswith(".json")]
        self.assertEqual(len(saved()), 10)
        self.model("sleep 25")
        win = Timed(1)

        def card(moment_path, timeout):
            self.model("exit 1")
            return win(moment_path, timeout)
        t0 = time.monotonic()
        with mock.patch.object(fork, "GUESS_WAIT", 2):
            fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=card)
        self.assertLess(win.opened[0] - t0, 2 * 2 + patient(4), "ten old picks held the card")
        self.assertEqual(len(saved()), 11, "none of them lost")

    def test_inline_learn_with_the_model_down_keeps_the_pick(self):
        self.model("exit 1")
        t0 = time.monotonic()
        out = fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=Timed(0))
        self.assertLess(time.monotonic() - t0, patient(4), "a model that is down cost the agent its waits between tries")
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        self.assertEqual(len(fork_rows(self.state)), 1)
        self.assertEqual(len(os.listdir(self.state.path("pending"))), 1, "kept for a later learn, never dropped")
        plain(self, out["trouble"])


class Clock(support.ForkBase):
    def test_a_clock_that_went_backwards_never_strands_a_failed_pick(self):
        os.makedirs(self.state.path("pending", "failed"), exist_ok=True)
        p = self.state.path("pending", "failed", "f0-old.json")
        with open(p, "w") as f:
            json.dump({"fork_id": "f0-old", "tries": 3}, f)
        later = time.time() + 86400               # written "tomorrow": the clock has since gone back a day
        os.utime(p, (later, later))
        fork._requeue_failed(self.state)
        self.assertTrue(os.path.exists(self.state.path("pending", "f0-old.json")), "the pick waited forever for a time that passed")


class BigLog(support.ForkBase):
    def test_a_50_mb_pick_log(self):
        fork.EARLY_WINDOW = True
        row = json.dumps({"event": "fork", "fork_id": "old", "project": "other", "question": "q", "options": ["<p>%s</p>" % ("z" * 4000)],
                          "action": "asked", "chosen": 0, "ts": 1}) + "\n"
        with open(self.state.path("forks.jsonl"), "w") as f:
            f.write(row * (50 * 1024 * 1024 // len(row)))
        win = Timed(1)
        t0 = time.monotonic()
        out = fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=win, spawner=support.Spawner(self.state))
        self.assertLess(win.opened[0] - t0, patient(15))
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        with open(self.state.path("forks.jsonl"), "rb") as f:
            f.seek(-200000, 2)
            self.assertIn(out["fork_id"].encode(), f.read())


class Undrawn(unittest.TestCase):
    """Lane 32's reviewer note: a change only inside things with no box makes every option look undrawn: say nothing then."""

    PIC = (40, 30, 3, [bytes([30] * 120)] * 5 + [bytes([200] * 120)] * 20 + [bytes([30] * 120)] * 5)   # three alike, all drawn

    def test_every_option_undrawn_is_not_a_blank_card(self):
        self.assertEqual(cardcheck.blank_options([self.PIC] * 3, None, ["a", "b", "c"], [True, True, True]), [])

    def test_one_undrawn_option_is_still_named(self):
        self.assertEqual(cardcheck.blank_options([self.PIC] * 3, None, ["a", "b", "c"], [False, True, False]), [1])


class Command(support.HermeticCase):
    """The real command, as an agent runs it, with a stand-in window program."""

    def setUp(self):
        super().setUp()
        self.st = os.path.join(self.tmp, "ghost_state")
        self.files = []
        for i in range(3):
            p = os.path.join(self.tmp, "opt%d.html" % i)
            with open(p, "w") as f:
                f.write("<html><body><h1>Layout %d</h1>%s</body></html>" % (i, "<div>row</div>" * (i + 2)))
            self.files.append(p)
        self.win = os.path.join(self.tmp, "win.sh")
        self.window("echo '{\"chosen\": 1, \"ms_to_pick\": 2500, \"none\": false}'")

    def window(self, body):
        with open(self.win, "w") as f:
            f.write("#!/bin/sh\ntouch '%s/shown.flag'\n%s\n" % (self.tmp, body))
        os.chmod(self.win, 0o755)

    def run_ask(self, **env):
        e = dict(os.environ, GHOST_SHOW_CMD=self.win, GHOST_LEARN_INLINE="1", GHOST_CARD_CHECK="0", GHOST_LLM_CMD="false")
        e.update(env)
        r = subprocess.run([BIN, "ask", "--state", self.st, "--project", "harbor", "--question", "How is the list laid out?",
                            "--options"] + self.files, capture_output=True, text=True, env=e, timeout=patient(120))
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_a_folder_that_cannot_be_written_still_gives_the_pick(self):
        self.run_ask()                                      # the folder exists and has been used
        for d in (self.st, os.path.join(self.st, "pending")):
            os.chmod(d, 0o500)
        self.addCleanup(lambda: [os.chmod(d, 0o700) for d in (self.st, os.path.join(self.st, "pending"))])
        os.remove(os.path.join(self.tmp, "shown.flag"))
        out = self.run_ask()
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "shown.flag")), "the card did not open")
        self.assertNotEqual(out["action"], "error", out)
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        self.assertIs(out.get("saved"), False)
        self.assertIn("not saved", out["trouble"])
        plain(self, out["trouble"])

    def test_a_new_folder_that_cannot_be_written_still_gives_the_pick(self):
        os.makedirs(self.st)
        os.chmod(self.st, 0o500)                            # never used: no lock file, no pending folder
        self.addCleanup(os.chmod, self.st, 0o700)
        out = self.run_ask()
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "shown.flag")), "the card did not open")
        self.assertEqual(out.get("chosen_path"), self.files[out.get("chosen") or 0], out)
        self.assertIs(out.get("saved"), False)
        plain(self, out["trouble"])

    def test_the_window_program_missing(self):
        out = self.run_ask(GHOST_SHOW_CMD=os.path.join(self.tmp, "no-such-window"))
        self.assertEqual(out["action"], "error")
        plain(self, out["error"])

    def test_the_window_killed_mid_pick(self):
        self.window("kill -9 $$")
        out = self.run_ask()
        self.assertEqual(out["action"], "error")
        plain(self, out["error"])
        pend = os.path.join(self.st, "pending")
        self.assertEqual(os.listdir(pend) if os.path.isdir(pend) else [], [], "nothing half saved")

    def test_a_state_path_that_is_a_file(self):
        with open(os.path.join(self.tmp, "ghost_state_file"), "w") as f:
            f.write("x")
        self.st = os.path.join(self.tmp, "ghost_state_file", "ghost_state")
        out = self.run_ask()
        self.assertEqual(out["action"], "error")
        plain(self, out["error"])

    def test_two_terminals_while_the_pick_log_is_damaged(self):
        self.run_ask()
        with open(os.path.join(self.st, "forks.jsonl"), "a") as f:
            f.write('{"half')
        e = dict(os.environ, GHOST_SHOW_CMD=self.win, GHOST_LEARN_INLINE="1", GHOST_CARD_CHECK="0", GHOST_LLM_CMD="false")
        cmd = [BIN, "ask", "--state", self.st, "--project", "harbor", "--question", "How is the list laid out?", "--options"] + self.files
        ps = [subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=e) for _ in range(2)]
        outs = [json.loads(p.communicate(timeout=patient(120))[0].strip().splitlines()[-1]) for p in ps]
        for out in outs:
            self.assertEqual(out["chosen_path"], self.files[out["chosen"]], out)
        rows = [r for r in State(self.st).read_jsonl("forks.jsonl") if r.get("event") == "fork"]
        self.assertEqual(len(rows), 3, "every pick is in the log")
        self.assertEqual(sum("forks.jsonl" in (o.get("trouble") or "") for o in outs), 1, "said once")



class Rules(support.Base):
    """The last round: one write rule, one read rule, plain guess waits, logs only in regular files, private files stay private."""

    def _damage(self, rel, text="{half"):
        os.makedirs(os.path.dirname(self.state.path(rel)), exist_ok=True)
        with open(self.state.path(rel), "w") as f:
            f.write(text)

    def _asides(self, rel):
        d, base = os.path.split(self.state.path(rel))
        return [open(os.path.join(d, n)).read() for n in sorted(os.listdir(d)) if n.startswith(base + ".damaged-")]

    def test_a_damaged_pick_nobody_read_is_set_aside_before_a_save(self):
        self._damage("pending/f1.json")
        State(self.state.root).write_json("pending/f1.json", {"fork_id": "f1"})       # a fresh terminal that never read it
        self.assertEqual(json.load(open(self.state.path("pending/f1.json"))), {"fork_id": "f1"})
        self.assertEqual(self._asides("pending/f1.json"), ["{half"])

    def test_a_damaged_pick_that_cannot_be_moved_is_never_written_over(self):
        self._damage("pending/f1.json")
        with mock.patch.object(state_mod.os, "rename", side_effect=OSError(errno.EACCES, "denied")):
            with self.assertRaises(OSError):
                State(self.state.root).write_json("pending/f1.json", {"fork_id": "f1"})
        self.assertEqual(open(self.state.path("pending/f1.json")).read(), "{half")
        self.assertEqual(os.listdir(self.state.path("pending")), ["f1.json"], "no temp file left behind")

    def test_a_damaged_last_good_copy_is_set_aside_not_written_over(self):
        self.state.write_json("sheet.json", {"pick_no": 1})
        self._damage("sheet.json.prev", "{bad")
        State(self.state.root).write_json("sheet.json", {"pick_no": 2})
        self.assertEqual(self._asides("sheet.json.prev"), ["{bad"])
        self.assertEqual(json.load(open(self.state.path("sheet.json.prev"))), {"pick_no": 1})

    def test_a_file_moved_by_another_terminal_mid_read_still_gives_the_good_copy(self):
        self.state.write_json("sheet.json", {"pick_no": 1})
        self.state.write_json("sheet.json", {"pick_no": 2})
        main, real, moved = self.state.path("sheet.json"), State._load, []

        def load(st, rel, path):
            if path == main and not moved:                 # damaged at first look; another terminal sets it aside meanwhile
                moved.append(os.rename(main, main + ".damaged-elsewhere"))
                raise ValueError("damaged")
            return real(st, rel, path)
        with mock.patch.object(State, "_load", load):
            self.assertEqual(State(self.state.root).read_json("sheet.json", {}), {"pick_no": 1})

    def test_odd_guess_waits_mean_the_default(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for v in ("0", "-3", "abc", "nan", "inf", ""):
            r = subprocess.run([sys.executable, "-c", "from ghost import fork; print(fork.GUESS_WAIT)"], cwd=root,
                               env=dict(os.environ, GHOST_GUESS_WAIT=v), capture_output=True, text=True, timeout=patient(30))
            self.assertEqual(r.stdout.strip(), "8", "GHOST_GUESS_WAIT=%r: %s" % (v, r.stderr[-300:]))

    def test_a_pipe_where_a_log_or_the_trouble_notes_go_never_hangs(self):
        for name in ("forks.jsonl", "trouble.jsonl"):
            os.mkfifo(self.state.path(name))
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        r = subprocess.run([sys.executable, "-c", """if 1:
            import sys; from ghost.state import State
            st = State(sys.argv[1]); st.background = True
            print(st.read_jsonl("forks.jsonl")); st._said("x.json", "a note"); print(st.unsaid())
            try: st.append_jsonl("forks.jsonl", {"event": "fork"})
            except OSError as e: print("refused")
            """, self.state.root], cwd=root, capture_output=True, text=True, timeout=patient(30))
        self.assertEqual(r.stdout.split("\n")[:3], ["[]", "[]", "refused"], r.stderr[-500:])

    def test_a_private_file_stays_private(self):
        self.state.write_json("sheet.json", {"pick_no": 1})
        os.chmod(self.state.path("sheet.json"), 0o600)
        self.state.write_json("sheet.json", {"pick_no": 2})
        self.assertEqual(stat.S_IMODE(os.stat(self.state.path("sheet.json")).st_mode), 0o600, "a save")
        os.remove(self.state.path("sheet.json"))                       # the put-back from the last good copy
        self.assertEqual(State(self.state.root).read_json("sheet.json", {}), {"pick_no": 1})
        self.assertEqual(stat.S_IMODE(os.stat(self.state.path("sheet.json")).st_mode), 0o600, "a put-back")
        self._damage("forks.jsonl", '{"event": "fork"}\n{bad\n')
        os.chmod(self.state.path("forks.jsonl"), 0o600)
        self.assertEqual(len(State(self.state.root).read_jsonl("forks.jsonl")), 1)
        self.assertEqual(stat.S_IMODE(os.stat(self.state.path("forks.jsonl")).st_mode), 0o600, "a log cleaned of a bad line")

    def test_a_pipe_in_place_of_a_memory_file_or_its_backup_never_holds_the_folder(self):
        for name in ("sheet.json", "sheet.json.prev"):
            with self.subTest(name):
                self.state.write_json("sheet.json", {"lines": [1]})
                self.state.write_json("sheet.json", {"lines": [2]})
                for n in {name, "sheet.json"}:
                    os.remove(self.state.path(n))
                os.mkfifo(self.state.path(name))
                got = []
                t = threading.Thread(target=lambda: got.append(self.state.read_json("sheet.json", {"lines": []})), daemon=True)
                t.start()
                t.join(10)
                self.assertFalse(t.is_alive(), "reading waited on a pipe")
                self.assertEqual(got, [{"lines": [1]}] if name == "sheet.json" else [{"lines": []}])
                for n in os.listdir(self.state.root):
                    if n.startswith("sheet.json"):
                        os.remove(self.state.path(n))

    def test_a_private_file_is_private_while_its_new_copy_is_written(self):
        self.state.append_jsonl("forks.jsonl", {"a": 1})
        self.state.write_json("sheet.json", {"lines": []})
        for n in ("forks.jsonl", "sheet.json"):
            os.chmod(self.state.path(n), 0o600)
        with open(self.state.path("forks.jsonl"), "a") as f:
            f.write("{half")
        seen, real = [], os.open

        def spy(path, flags, mode=0o777, **kw):
            fd = real(path, flags, mode, **kw)
            if str(path).endswith(".tmp"):
                seen.append(os.fstat(fd).st_mode & 0o077)
            return fd
        with mock.patch.object(os, "open", spy):
            self.assertEqual(self.state.read_jsonl("forks.jsonl"), [{"a": 1}])
            self.state.write_json("sheet.json", {"lines": [1]})
        self.assertEqual(seen, [0, 0])


class GuessThatTriesToEndTheRun(support.ForkBase):
    def test_the_pick_still_comes_back_and_is_kept(self):
        with mock.patch.object(predict_mod, "predict", side_effect=SystemExit("stop")):
            out = fork.ask(PROJECT, "how the list is laid out", self.files, self.state, runner=Timed(2), spawner=support.Spawner(self.state))
        self.assertEqual(out["chosen_path"], self.files[out["chosen"]])
        self.assertEqual(len(fork_rows(self.state)), 1)
        self.assertEqual(len(os.listdir(self.state.path("pending"))), 1)


if __name__ == "__main__":
    unittest.main()
