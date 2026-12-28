"""A record of right and wrong that did not read whole never lets Ghost Intel decide alone (hunt 2026-12-26, finding 1).

A row that cannot be read may be a correction. Without it the same guess scores higher, so the damage itself used to carry a
"Ship it?" or "Rename?" card over the bar with no window. Now the gate asks while a line or the file could not be read, and keeps
asking in later runs while the copy that was set aside (record.jsonl.damaged-<time>) is still in the state folder. It also asks
while a row that still reads has lost its project, its sure or its right, and when the record cannot even be looked up."""
import errno, json, os, shutil
from unittest import mock

from ghost import cards, fork, gate
from ghost.state import State
from tests.support import Base, FakeWindow, Spawner, click_at

RECORD = "record.jsonl"
QUESTIONS = {"ship": "Ship this change?", "approve": "Approve this draft?", "rename": "Rename this page?", "compare": "Keep this change?"}
EXTRA = {"rename": {"old": "Orders", "new": "Purchases"}}
SURE = {"pick": 1, "second": 0, "sure": 99, "line": "none", "reason": "Earlier picks", "used": "dial", "evidence": 100,
        "live_evidence": 100, "picks": 100, "probs": [0.01, 0.99]}
MEND = ("Fix: ghost/gate.py must ask (record_gap) while ghost/state.py set_aside('record.jsonl') lists a copy, the record did not read "
        "or look up (State.read_jsonl must say so), or a row that may be a correction lost a field (_read_record).")


def copies(state):
    return sorted(n for n in os.listdir(state.root) if n.startswith(RECORD + ".damaged-"))


def tear_last_row(state):
    """Cut the newest row of the record in half, as a crash or a bad disk block leaves it. -> the row that was lost."""
    path = state.path(RECORD)
    with open(path, "rb") as f:
        rows = f.read().splitlines(keepends=True)
    with open(path, "wb") as f:
        f.write(b"".join(rows[:-1]) + rows[-1][:len(rows[-1]) // 2])
    return json.loads(rows[-1])


class TestACorrectedCardAsks(Base):
    """The hunter's proof with real clicks and the real bar: one card kind is corrected, the next question is another kind."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"TMPDIR": self.tmp})      # `ask` leaves a stamp there: never in the real temp folder
        env.start()
        self.addCleanup(env.stop)

    def word(self, state, kind, choice, project="studio"):
        card = cards.build(kind, QUESTIONS[kind], project, **EXTRA.get(kind, {}))
        win = FakeWindow(click_at(choice, cards=2))
        out = fork.ask(project, QUESTIONS[kind], [], state, runner=win, spawner=Spawner(state), card=card)
        return out, win.calls

    def copied(self, name):
        dest = os.path.join(self.tmp, name, "ghost_state")
        shutil.copytree(self.state.root, dest)
        return State(dest)

    def decided(self, kind):
        for _ in range(60):
            out, _ = self.word(self.state, kind, 1)
            if out["action"] == "act":
                return out["fork_id"]
        self.fail("the %s card never came to be decided alone, so this test proves nothing: %r" % (kind, out))

    def corrected(self, first, then):
        """The person says yes on `first` and on `then` until each is decided alone, then takes the `first` decision back."""
        undone = self.decided(first)
        self.decided(then)
        fork.undo(undone, 0, self.state)
        return undone

    def test_the_draft_approval_honors_hold_off_and_explains_the_skipped_correction(self):
        undone = self.decided("ship")
        for _ in range(60):
            out, shown = self.word(self.state, "approve", 1)
            self.assertEqual((out["action"], shown), ("asked", 1), "Keep approval cards on the person's own answer path.")
            if (out["chance_low"] or 0) >= 70:
                break
        fork.undo(undone, 0, self.state)
        torn = self.copied("torn")
        self.assertEqual(tear_last_row(torn)["pick_id"], undone)
        for st in (self.state, torn):
            out, shown = self.word(st, "approve", 0)
            self.assertEqual((out["action"], out["pick"], shown), ("asked", "Hold off", 1), MEND)
            if st is torn:
                self.assertGreaterEqual(out["chance_low"], 70, "Train until the missing correction would let the gate act.")
                self.assertIn(copies(st)[0], out["why"], MEND)
            else:
                self.assertLess(out["chance_low"], 70, "Count the intact correction against the guess.")

    def test_a_torn_correction_still_gets_a_card_for_every_kind_that_may_act_alone(self):
        for first, then in (("ship", "rename"), ("rename", "ship"), ("ship", "compare")):
            with self.subTest(corrected=first, asked=then):
                self.fresh_state("%s-%s" % (first, then))
                undone = self.corrected(first, then)
                whole, torn = self.copied("whole-%s-%s" % (first, then)), self.copied("torn-%s-%s" % (first, then))
                lost = tear_last_row(torn)
                self.assertEqual((lost["pick_id"], lost["right"]), (undone, False), "the torn row must be the correction")
                good, opened = self.word(whole, then, 0)
                self.assertEqual((good["action"], opened), ("asked", 1), "with the correction on file this card asks: %r" % good)
                bad, shown = self.word(torn, then, 0)
                self.assertEqual((bad["action"], shown, bad["chosen"]), ("asked", 1, 0),
                                 "a torn correction let the %s card be answered with no window. %s Answer: %r" % (then, MEND, bad))
                self.assertEqual(bad["pick"], good["pick"])
                self.assertEqual(len(copies(torn)), 1)
                self.assertIn(copies(torn)[0], bad["why"], "the answer must name the copy to take away. " + MEND)
                self.assertIn(RECORD, bad.get("trouble", ""))

    def test_a_record_that_cannot_be_opened_still_gets_a_card(self):
        self.corrected("ship", "rename")
        real_open, record = os.open, self.state.path(RECORD)

        def unreadable(path, flags, *a, **kw):
            if path == record and (flags & os.O_ACCMODE) == os.O_RDONLY:
                raise OSError(errno.EIO, "Input/output error", path)
            return real_open(path, flags, *a, **kw)

        with mock.patch("os.open", unreadable):
            out, shown = self.word(self.state, "rename", 0)
        self.assertEqual((out["action"], shown, out["chosen"]), ("asked", 1, 0),
                         "a record that could not be opened let the card be answered with no window. %s Answer: %r" % (MEND, out))
        self.assertIn("could not be read", out["why"])
        self.assertEqual(copies(self.state), [], "a passing read error sets nothing aside")

    def test_an_unreadable_score_cannot_stop_the_card_before_it_opens(self):
        undone = self.corrected("ship", "rename")
        rows = self.state.read_jsonl(RECORD)
        self.assertEqual(rows[-1]["pick_id"], undone)
        rows[-1].pop("claim")
        rows[-1]["sure"] = [rows[-1]["sure"]]
        with open(self.state.path(RECORD), "w") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        for choice, pick in ((1, "Rename it"), (0, "Keep Orders")):
            out, shown = self.word(State(self.state.root), "rename", choice)
            self.assertEqual((out["action"], shown, out["pick"]), ("asked", 1, pick), MEND)
            self.assertIn(undone, out["why"], MEND)

    def test_it_keeps_asking_in_later_runs_and_decides_alone_again_once_the_copy_is_taken_away(self):
        self.corrected("ship", "rename")
        tear_last_row(self.state)
        State(self.state.root).read_jsonl(RECORD)                   # an earlier run found the damage: the record itself reads clean now
        aside, = copies(self.state)
        for run in range(3):                                         # the person agrees every time: more yes clicks never stand in for the lost row
            out, shown = self.word(State(self.state.root), "rename", 1)
            self.assertEqual((out["action"], shown), ("asked", 1), "run %d decided alone with %s still there. %s" % (run, aside, MEND))
            self.assertIn(aside, out["why"])
        self.assertEqual(copies(self.state), [aside])
        os.rename(self.state.path(aside), os.path.join(self.tmp, aside))    # the person takes it out of the state folder, every byte kept
        out, shown = self.word(State(self.state.root), "rename", 1)
        self.assertEqual((out["action"], shown), ("act", 0), "with the copy taken away it may decide alone again: %r" % out)


    def test_a_correction_whose_field_was_changed_on_disk_still_gets_a_card(self):
        undone = self.corrected("ship", "rename")
        path = self.state.path(RECORD)
        with open(path) as f:
            rows = [json.loads(line) for line in f]
        self.assertEqual((rows[-1]["pick_id"], rows[-1]["right"]), (undone, False), "the last row must be the correction")
        intact = dict(rows[-1])
        rows[-1]["surd"] = rows[-1].pop("sure")                      # still a line that reads, so nothing is set aside
        with open(path, "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))
        out, shown = self.word(State(self.state.root), "rename", 0)
        self.assertEqual((out["action"], shown, out["chosen"]), ("asked", 1, 0),
                         "a correction that lost its `sure` field let the card be answered with no window. %s Answer: %r" % (MEND, out))
        self.assertIn(undone, out["why"], "the answer names the pick whose row to mend")
        self.assertEqual(copies(self.state), [])
        with open(path) as f:
            now = [json.loads(line) for line in f]
        self.assertEqual(now[len(rows) - 1], rows[-1], "the row is left as it was found: mending it is the person's call")
        now[len(rows) - 1] = intact
        with open(path, "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in now))
        out, shown = self.word(State(self.state.root), "rename", 0)
        self.assertEqual((out["action"], shown), ("asked", 1))
        self.assertNotIn("mend", out["why"], "with the row mended the hold is over: it asks only because the correction counts again")


class TestTheGateAsksWhileTheRecordIsNotWhole(Base):
    """The gate itself, with a guess that clears the bar by a wide margin: only the state of the record changes."""
    PROJECT = "Maple"

    def gate(self, state=None, project=None, n=2):
        state = state or State(self.state.root)                      # a fresh run each time, as every command is
        self.count = getattr(self, "count", 0) + 1
        moment = {"pick_id": "f%d" % self.count, "project": project or self.PROJECT, "question": "Ship this change?",
                  "options": ["<p>option %d</p>" % i for i in range(n)]}
        return gate.gate(moment, project or self.PROJECT, state, prediction=dict(SURE, probs=[0.01 / (n - 1)] * (n - 1) + [0.99], pick=n - 1))

    def acts(self, why, **kw):
        g = self.gate(**kw)
        self.assertEqual(g["action"], "act", "%s: %s" % (why, g["why"]))

    def asks(self, why, **kw):
        g = self.gate(**kw)
        self.assertEqual((g["action"], g["show_n"] >= 2), ("ask", True), "%s, yet it decided alone. %s It said: %s" % (why, MEND, g["why"]))
        return g

    def rows(self, n, project=None):
        for i in range(n):
            self.state.append_jsonl(RECORD, {"pick_id": "p%d" % i, "project": project or self.PROJECT, "sure": 99, "claim": 99, "n": 2,
                                             "right": True, "used": "dial", "evidence": 100})

    def damage(self, raw):
        with open(self.state.path(RECORD), "ab") as f:
            f.write(raw)

    def test_a_bad_line_anywhere_holds_every_project(self):
        cases = {"half a row at the end": b'{"pick_id": "x", "project": "Maple", "ri',
                 "half a row in the middle": b'{"pick_id": "x", "proj\n{"pick_id": "y", "project": "Maple", "sure": 99, "right": true}\n',
                 "a row of another project, cut": b'{"pick_id": "x", "project": "Birch", "sure": 90, "right": fal\n',
                 "a line that is not a row": b'[1, 2, 3]\n',
                 "bytes cut inside a character": "{\"pick_id\": \"caf\u00e9".encode()[:-1] + b"\n",
                 "three bad lines": b'{"a\n{"b\n{"c\n'}
        for name, raw in cases.items():
            with self.subTest(damage=name):
                self.fresh_state(name.replace(" ", "-"))
                self.rows(5)
                self.acts("an intact record with 5 right calls")
                self.damage(raw)
                for project in (self.PROJECT, "Birch", "a project with no rows"):
                    g = self.asks("%s, project %s" % (name, project), project=project)
                self.assertEqual(len(copies(self.state)), 1, "set aside once, never again on a later ask")
                self.assertIn(copies(self.state)[0], g["why"])

    def test_three_options_ask_too_and_every_option_that_matters_is_shown(self):
        self.rows(3)
        self.damage(b'{"pick_id": "x", "ri')
        g = self.asks("a torn row, three options", n=3)
        self.assertIn(2, g["show"])

    def test_a_record_that_is_a_folder_or_cannot_be_read_asks_without_a_copy(self):
        os.mkdir(self.state.path(RECORD))
        g = self.asks("a folder where the record should be")
        self.assertIn("could not be read", g["why"])
        os.rmdir(self.state.path(RECORD))
        self.rows(2)
        self.acts("the record is a readable file again")
        real = os.open

        def no_read(path, flags, *a, **kw):
            if path == self.state.path(RECORD) and (flags & os.O_ACCMODE) == os.O_RDONLY:
                raise OSError(errno.EIO, "Input/output error", path)
            return real(path, flags, *a, **kw)
        with mock.patch("os.open", no_read):
            self.asks("a disk error on the record")
        self.acts("the disk error passed")
        self.assertEqual(copies(self.state), [])

    def test_a_full_disk_that_cannot_set_the_line_aside_asks_on_every_run(self):
        self.rows(3)
        self.damage(b'{"pick_id": "x", "ri')
        with mock.patch("os.link", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            for run in range(3):
                g = self.asks("a bad line that could not be set aside, run %d" % run)
        self.assertEqual(copies(self.state), [])
        self.assertIn("could not be read", g["why"])

    def test_a_read_error_while_setting_aside_a_torn_row_still_asks(self):
        self.rows(3)
        self.damage(b'{"right": fal')
        record, real_open = self.state.path(RECORD), os.open
        with open(record, "rb") as f:
            before = f.read()
        reads = 0

        def failing(path, flags, *args, **kwargs):
            nonlocal reads
            if path == record and (flags & os.O_ACCMODE) == os.O_RDONLY:
                reads += 1
                if reads == 2:
                    raise OSError(errno.EIO, "Input/output error", path)
            return real_open(path, flags, *args, **kwargs)

        with mock.patch("os.open", failing):
            self.asks("the disk failed when re-reading the torn record under the lock")
        with open(record, "rb") as f:
            self.assertEqual(f.read(), before, "Leave the record untouched if the second read fails.")
        self.asks("the next run must still see the torn row")
        self.assertEqual(len(copies(self.state)), 1, MEND)

    def test_a_copy_from_an_earlier_run_holds_until_every_one_is_gone(self):
        self.rows(4)
        names = [RECORD + ".damaged-20261201-090000", RECORD + ".damaged-20261201-090000-1", RECORD + ".damaged-20261226-173500"]
        for name in names:
            with open(self.state.path(name), "wb") as f:
                f.write(b'{"pick_id": "x", "project": "Maple", "right": fal')
        while names:
            g = self.asks("%d set-aside copies in the folder" % len(names))
            self.assertIn(names[0], g["why"], "the answer names a copy that is really there")
            self.assertIn(self.state.root, g["why"], "and where it is")
            os.remove(self.state.path(names.pop(0)))
        self.acts("every copy is gone")

    def test_only_a_copy_of_the_record_holds_whatever_it_is(self):
        self.rows(4)
        for other in ("forks.jsonl.damaged-20261226-173500", "sheet.json.damaged-20261226-173500", RECORD + ".prev", RECORD + ".12.3.tmp",
                      "old-" + RECORD + ".damaged-1", RECORD + ".damaged"):
            with open(self.state.path(other), "w") as f:
                f.write("{")
        os.makedirs(self.state.path("pending", RECORD + ".damaged-20261226-173500"))
        self.acts("only other files were set aside")
        odd = self.state.path(RECORD + ".damaged-20261226-173500")
        for name, make in (("an empty copy", lambda: open(odd, "w").close()), ("a folder with a copy's name", lambda: os.mkdir(odd)),
                           ("a link that leads nowhere", lambda: os.symlink(self.state.path("gone"), odd))):
            make()
            self.asks(name)
            os.rmdir(odd) if os.path.isdir(odd) and not os.path.islink(odd) else os.remove(odd)
            self.acts(name + ", taken away")

    def test_many_copies_a_missing_record_and_a_folder_that_cannot_be_listed(self):
        for i in range(300):
            open(self.state.path("%s.damaged-20261226-1735%02d-%d" % (RECORD, i % 60, i)), "w").close()
        self.assertFalse(os.path.exists(self.state.path(RECORD)))
        g = self.asks("300 copies and no record at all")
        self.assertLess(len(g["why"]), 900, "the answer stays one readable line, however many copies there are")
        for name in copies(self.state)[1:]:
            os.remove(self.state.path(name))
        self.asks("one copy left of 300")
        os.remove(self.state.path(copies(self.state)[0]))
        self.acts("no copy and no record")
        real = os.listdir

        def no_list(path="."):
            if os.path.realpath(path) == os.path.realpath(self.state.root):
                raise PermissionError(errno.EACCES, "Permission denied", path)
            return real(path)
        with mock.patch("os.listdir", no_list):
            g = self.asks("a state folder that cannot be listed")
        self.assertIn("could not be listed", g["why"])

    def test_the_hold_changes_nothing_but_the_decision(self):
        self.rows(6)
        want = self.gate()
        self.damage(b'{"pick_id": "x", "ri')
        got = self.asks("a torn row")
        for key in ("sure", "chance", "chance_low", "torn_expected"):
            self.assertEqual(got[key], want[key], "%s is the same number, damaged or not: the damage only takes away acting alone" % key)
        self.assertEqual(want["action"], "act")
        with open(self.state.path(RECORD), "rb") as f:
            self.assertEqual(f.read().count(b"\n"), 6, "the six rows that read are all still there")

    CORRECTION = {"pick_id": "f-old", "project": "Maple", "predicted": 1, "sure": 99, "claim": 99, "n": 2, "chosen": 0, "right": False,
                  "used": "dial", "evidence": 100}

    def changed(self, **fields):
        """The correction with one field renamed (name=None drops it, name="new name" renames it) or given another value."""
        row = dict(self.CORRECTION)
        for key, to in fields.items():
            if isinstance(to, tuple):
                row[key] = to[0]
            elif to is None:
                row.pop(key)
            else:
                row[to] = row.pop(key)
        return row

    def test_a_correction_with_one_field_lost_or_changed_holds_every_project_until_it_is_mended_or_taken_out(self):
        nan = float("nan")
        cases = {"sure renamed": dict(sure="surd"), "sure gone": dict(sure=None), "sure emptied": dict(sure=(None,)),
                 "sure as words": dict(sure=("99",)), "sure as a yes": dict(sure=(True,)), "sure not a number": dict(sure=(nan,)),
                 "sure as a list": dict(sure=([99],)), "right renamed": dict(right="righu"), "right gone": dict(right=None),
                 "right emptied": dict(right=(None,)), "right as a word": dict(right=("false",)), "right as a number": dict(right=(0,)),
                 "project renamed": dict(project="projecu"), "project gone": dict(project=None), "project emptied": dict(project=(None,)),
                 "project as a number": dict(project=(7,)), "project blank": dict(project=("  ",)),
                 "no id left either": dict(sure="surd", pick_id=None),
                 "wrong choices without a verdict": dict(sure=None, right=None, used=None, evidence=None, claim=None),
                 "wrong marked right": dict(right=(True,)), "pick outside the options": dict(predicted=(2,)),
                 "sure too high": dict(sure=(101,)), "sure negative": dict(sure=(-1,)), "sure too large for float": dict(sure=(10**400,)),
                 "no claim and unreadable sure": dict(claim=None, sure=([99],)),
                 "claim as words": dict(claim=("99",)), "claim as a list": dict(claim=([99],)), "claim empty": dict(claim=(None,)),
                 "claim as a yes": dict(claim=(True,)), "claim negative": dict(claim=(-1,)), "claim too high": dict(claim=(101,)),
                 "claim infinite": dict(claim=(float("inf"),)), "claim not a number": dict(claim=(nan,)),
                 "no source for evidence": dict(used=None), "source empty": dict(used=(None,)), "source blank": dict(used=(" ",)),
                 "guess with evidence": dict(used=("guess",)), "evidence as a no": dict(evidence=(False,)),
                 "evidence negative": dict(evidence=(-1,)), "evidence not a number": dict(evidence=(nan,)),
                 "zero options": dict(n=(0,)), "too few options for the pick": dict(n=(1,)), "fractional count": dict(n=(2.5,)),
                 "count as a yes": dict(n=(True,)), "huge count": dict(n=(10**400,)), "count as a list": dict(n=([0, 1],)),
                 "count disagrees with the options": dict(n=(4,), blind_order=([0, 1],))}
        harmless = [dict(self.CORRECTION, project="Birch"),                                         # a whole correction of another project
                    {"kept_for": "f-kept", "project": "Maple", "right": True, "line": "P1"},         # came true: never a correction
                    {"pick_id": "f-show", "project": "Maple", "predicted": None, "sure": None, "chosen": 1, "card": "show"},
                    {"pick_id": "f-done", "project": "Maple", "chosen": 0, "n": 2, "card": "satisfied", "note": "more air"},
                    {"pick_id": "f-undo", "project": "Birch", "predicted": 1, "sure": 80, "chosen": None, "right": False, "source": "override"}]
        for name, fields in cases.items():
            with self.subTest(damage=name):
                st = self.fresh_state(name.replace(" ", "-"))
                self.rows(5)
                for row in harmless:
                    st.append_jsonl(RECORD, row)
                self.acts("rows that are whole, or are no call at all")
                st.append_jsonl(RECORD, self.changed(**fields))
                with open(st.path(RECORD), "rb") as f:
                    before = f.read()
                for project in (self.PROJECT, "Birch", "a project with no rows"):
                    g = self.asks("%s, project %s" % (name, project), project=project)
                self.assertIn("row 11", g["why"], "the answer says which row to mend")
                self.assertEqual("f-old" in g["why"], "pick_id" not in fields)
                self.assertIn(st.root, g["why"])
                with open(st.path(RECORD), "rb") as f:
                    self.assertEqual(f.read(), before, "the row stays as it was found, every byte")
                self.assertEqual(copies(st), [], "a line that reads is not set aside")
                lines = before.splitlines(keepends=True)
                with open(st.path(RECORD), "wb") as f:                # mended: the correction counts again, as on the day it was made
                    f.write(b"".join(lines[:-1]) + (json.dumps(self.CORRECTION) + "\n").encode())
                mended = self.gate()
                self.assertNotIn("mend", mended["why"])
                self.assertLess(mended["chance_low"], g["chance_low"], "the mended correction pulls the chance down again")
                with open(st.path(RECORD), "wb") as f:                # or taken out
                    f.write(b"".join(lines[:-1]))
                self.acts("the damaged row was taken out")

    def test_even_one_other_estimate_identifies_a_missing_claim(self):
        kept = dict(project=self.PROJECT, kept_for="f-kept", predicted=1, chosen=1, right=True, sure=99, chance=91, source="kept")
        undo = dict(project=self.PROJECT, pick_id="f-undo", predicted=1, chosen=None, right=False, sure=99, chance=91, source="override")
        correction = self.changed(claim=None)
        for name, row in (("kept", kept), ("undo", undo), ("low", dict(correction, chance_low=0)),
                          ("wanted", dict(correction, wanted_n=None)), ("torn", dict(correction, torn_expected=False))):
            with self.subTest(name=name):
                self.fresh_state(name)
                self.state.append_jsonl(RECORD, row)
                g = self.asks("an estimate without its claim")
                self.assertIn(row.get("pick_id") or row["kept_for"], g["why"], MEND)

    def test_only_the_damaged_correction_is_withheld_from_scoring(self):
        for row in (dict(self.CORRECTION, used="guess", evidence=0, sure=0, claim=50),
                    dict(self.CORRECTION, pick_id="line", chosen=None, sure=100, claim=100, used="line", evidence=0),
                    dict(project=self.PROJECT, sure=99, right=False),
                    dict(project=self.PROJECT, source="collect", chosen=1)):
            self.state.append_jsonl(RECORD, row)
        self.acts("a guess, an untested line, a legacy row and a collected pick are intact")
        self.state.append_jsonl(RECORD, dict(project=self.PROJECT, sure=99, right=False, used="dial", blind_order=[1, 0]))
        legacy = self.asks("the last correction has no claim and counts by its sure")
        self.assertNotIn("mend", legacy["why"], MEND)
        raw = dict(self.CORRECTION, pick_id="raw", chance=None, claim=None, chance_low=None, wanted_n=None, torn_expected=None)
        self.state.append_jsonl(RECORD, raw)
        intact = self.asks("a click learned directly from a prediction also counts by its sure")
        self.assertLess(intact["chance_low"], legacy["chance_low"], "Use sure when learn saved no gate estimates.")
        self.state.append_jsonl(RECORD, dict(self.CORRECTION, claim=float("nan")))
        damaged = self.asks("a bad claim must not erase the earlier correction")
        self.assertEqual(damaged["chance_low"], intact["chance_low"], "Validate the claim before combining it with intact calls.")

    def test_empty_record_and_empty_row_are_different(self):
        self.damage(b"\n")
        self.acts("there is no history yet")
        self.damage(b"{}\n")
        self.asks("an empty object cannot tell us whether it held a correction")

    def test_many_damaged_rows_are_one_readable_line_and_all_must_go(self):
        self.rows(3)
        for i in range(400):
            self.state.append_jsonl(RECORD, dict(self.changed(sure="surd"), pick_id="f-%d" % i + "x" * 300))
        g = self.asks("400 corrections with no `sure`")
        self.assertLess(len(g["why"]), 900)
        self.assertIn("399 more", g["why"])
        with open(self.state.path(RECORD), "rb") as f:
            lines = f.read().splitlines(keepends=True)
        with open(self.state.path(RECORD), "wb") as f:
            f.write(b"".join(lines[:4]))
        self.asks("one damaged row left of 400")
        with open(self.state.path(RECORD), "wb") as f:
            f.write(b"".join(lines[:3]))
        self.acts("no damaged row left")

    def test_a_record_that_cannot_be_looked_up_is_never_taken_for_an_empty_one(self):
        self.rows(2)
        self.state.append_jsonl(RECORD, self.CORRECTION)
        record, real = self.state.path(RECORD), os.lstat

        def failing(code):
            def lookup(path, *a, **kw):
                if path == record:
                    raise OSError(code, os.strerror(code), path)
                return real(path, *a, **kw)
            return mock.patch("os.lstat", lookup)

        for code in (errno.EIO, errno.EACCES, errno.ELOOP, errno.ENAMETOOLONG, errno.ESTALE):
            with self.subTest(error=errno.errorcode[code]):
                st = State(self.state.root)
                with failing(code):
                    g = self.asks("the record could not be looked up (%s)" % errno.errorcode[code], state=st)
                self.assertIn("could not be read", g["why"])
                self.assertIn(RECORD, " ".join(st.notes), "and the answer's trouble line says which file")
        os.remove(record)
        for code in (errno.ENOENT, errno.ENOTDIR):                   # really not there: an empty record, as before
            with self.subTest(error=errno.errorcode[code]):
                with failing(code):
                    self.acts("there is no record (%s)" % errno.errorcode[code])
        self.assertEqual(copies(self.state), [])
