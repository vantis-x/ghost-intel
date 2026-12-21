"""The outcome table of `ghost-fork compare`: what the user ends up with, and what it costs the user. No model calls anywhere."""
import hashlib, os, re, shutil, sys, unittest


from tests.support import DialBase, FakeWindow, click_at
from ghost import compare as compare_mod, fork, see as see_mod
from ghost.state import State


def row(act, ok, notes_ok, ms=None):
    return {"act": act, "ok": ok, "notes_ok": notes_ok, "ms": ms}


class TestOutcomeMath(unittest.TestCase):
    def table(self, rows, fix=90):
        lines, t = compare_mod.outcome_table(rows, fix)
        return "\n".join(lines), t

    def test_an_asked_fork_ends_right_because_he_picked(self):
        _, t = self.table([row(False, False, False, 10000)])          # its guess was wrong, but it asked, so the user picked
        self.assertEqual((t["g_right"], t["g_fix"], t["g_asked"]), (1, 0, 1))
        self.assertEqual(t["g_secs"], 10.0)                             # the user's real time, not the constant

    def test_an_act_he_kept_ends_right_and_costs_him_nothing(self):
        _, t = self.table([row(True, True, False)])
        self.assertEqual((t["g_right"], t["g_fix"], t["g_asked"], t["g_secs"]), (1, 0, 0, 0))

    def test_an_act_he_undid_ends_wrong_and_counts_as_a_fix(self):
        _, t = self.table([row(True, False, True)], fix=90)
        self.assertEqual((t["g_right"], t["g_fix"], t["g_asked"], t["g_secs"]), (0, 1, 0, 90))

    def test_the_notes_file_never_asks_and_every_wrong_guess_is_a_fix(self):
        text, t = self.table([row(False, True, True, 5000), row(False, True, False, 5000), row(True, True, False)], fix=60)
        self.assertEqual((t["n_right"], t["n_fix"]), (1, 2))
        self.assertIn("notes file | 1 of 3 | 2 | 0 | 120", text)        # asks column is 0, seconds = wrong x fix

    def test_fix_seconds_is_printed_and_changes_the_numbers(self):
        a, _ = self.table([row(True, False, False)], fix=90)
        b, _ = self.table([row(True, False, False)], fix=30)
        self.assertIn("90 seconds", a)
        self.assertIn("30 seconds", b)
        self.assertIn("Ghost Intel | 0 of 1 | 1 | 0 | 90", a)
        self.assertIn("Ghost Intel | 0 of 1 | 1 | 0 | 30", b)

    def test_the_three_parts_of_the_run_add_up_for_any_count(self):
        for n in range(0, 40):
            rows = [row(i % 3 == 0, True, True, 1000) for i in range(n)]
            _, t = self.table(rows)
            self.assertEqual(sum(size for _, size in t["thirds"]), n)
            self.assertEqual(sum(a for a, _ in t["thirds"]), t["g_asked"])

    def test_the_asks_always_print_beside_ended_right(self):
        text, _ = self.table([row(False, True, True, 1000)])
        header = [l for l in text.splitlines() if l.startswith("side |")][0]
        self.assertLess(header.index("ended right"), header.index("times it asked"))
        self.assertIn("first third", text)
        self.assertIn("last third", text)


class TestOutcomeOnARealCopy(DialBase):
    def make_src(self):
        src = os.path.join(self.tmp, "practice_state")
        os.makedirs(src)
        st = State(src)
        for i in range(3):
            files = [os.path.join(self.tmp, "c%d-%d.html" % (i, j)) for j in range(2)]
            for j, h in enumerate(self.opts("c%d" % i, {"color": 0}, {"color": 4})):
                with open(files[j], "w") as f:
                    f.write(h)
            fork.ask("alpha", "a button", files, st, runner=FakeWindow(click_at(0, cards=2)))
        shutil.copy(self.state.path("see.json"), st.path("see.json"))
        shutil.copy(self.state.path(see_mod.DIALS_FILE), st.path(see_mod.DIALS_FILE))
        return src

    def digest(self, src):
        h = hashlib.md5()
        for root, _, names in sorted(os.walk(src)):
            for n in sorted(names):
                h.update(n.encode())
                with open(os.path.join(root, n), "rb") as f:
                    h.update(f.read())
        return h.hexdigest()

    def run_compare(self, src, **kw):
        good = self.fake

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
            if tag.startswith("notes:"):
                return '{"pick": "%s"}' % re.findall(r"OPTION ([A-Z]):", prompt)[0]
            return good(system, prompt, cache_dir, tag, must_match, image_dir, validate)
        import ghost.llm as llm_mod
        llm_mod.call = call
        return compare_mod.compare(src, **kw)

    def test_the_table_prints_after_the_guess_table_and_the_state_is_unchanged(self):
        src = self.make_src()
        before = self.digest(src)
        text, tot = self.run_compare(src, fix_seconds=45)
        lines = text.splitlines()
        self.assertEqual(lines[0], "PRACTICE, NOT A RESULT")
        self.assertLess(text.index("LAST 10"), text.index("WHAT THE USER ENDS UP WITH"))
        self.assertIn("45 seconds", text)
        self.assertEqual(len(tot["outcome"]), 3)
        self.assertEqual(tot["outcome_totals"]["g_asked"] + sum(1 for o in tot["outcome"] if o["act"]), 3)
        self.assertEqual(self.digest(src), before)

    def test_compare_prints_practice_first_and_never_writes_into_what_it_reads(self):     # from the lab's test_fork.py TestCompare
        src = self.make_src()
        before = self.digest(src)
        text, tot = self.run_compare(src)
        self.assertEqual(text.splitlines()[0], "PRACTICE, NOT A RESULT")
        self.assertEqual(tot["n"], 3)
        self.assertIn("TOTAL", text.splitlines()[-2])
        self.assertIn("LAST 10", text.splitlines()[-1])
        self.assertEqual(self.digest(src), before)

    def test_without_fix_seconds_the_old_output_is_unchanged(self):
        text, _ = self.run_compare(self.make_src())
        self.assertNotIn("WHAT THE USER ENDS UP WITH", text)
        self.assertIn("LAST 10", text.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
