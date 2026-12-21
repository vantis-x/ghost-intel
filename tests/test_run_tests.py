import os
import threading
import unittest
from unittest.mock import patch

from scripts import run_tests as runner
from tests.support import patient


class TestPool(unittest.TestCase):
    def test_long_run_names_the_active_test_before_it_finishes(self):
        started = threading.Event()
        reported = threading.Event()
        lines = []
        join = threading.Thread.join

        def record(names):
            started.set()
            return reported.wait(patient(2))

        def tick(thread, timeout):
            if reported.is_set():
                return join(thread, timeout)
            self.assertTrue(started.wait(patient(2)), "Start the worker before polling its progress")

        def report(line, **kwargs):
            lines.append(line)
            if kwargs.get("flush") and "example.TestSlow" in line:
                reported.set()

        with patch.object(threading.Thread, "join", tick), patch.object(os, "getloadavg", return_value=(2, 0, 0)), \
                patch.object(runner, "run", record), patch("builtins.print", report):
            results = runner.schedule([("example", ["example.TestSlow"], 0)], 1, 1, set())
        self.assertEqual(results, [("example", True)], "Flush progress while the test process is still running")
        self.assertIn("example.TestSlow", "\n".join(lines), "Name the active test in progress output so interrupted checks can be traced")

    def test_defaults_to_twelve_workers_and_respects_explicit_limits(self):
        with patch.dict(os.environ, {}, clear=True):
            for cores in (None, 1, 7, 18, 32):
                with self.subTest(cores=cores), patch.object(os, "cpu_count", return_value=cores):
                    args = runner.options([])
                    self.assertEqual((args.workers, args.window_slots), (12, 2),
                                     "Default to twelve workers and derive window slots from the worker count")
            os.environ.update(GHOST_TEST_WORKERS="16")
            self.assertEqual(runner.options([]).window_slots, 3, "Scale the window pool with the worker override")
            os.environ.update(GHOST_TEST_WINDOW_SLOTS="7")
            args = runner.options([])
            self.assertEqual((args.workers, args.window_slots), (16, 7), "Respect both explicit pool limits")
            args = runner.options(["--workers", "3", "--window-slots", "2"])
            self.assertEqual((args.workers, args.window_slots), (3, 2), "Prefer explicit command line limits")

    def test_inherited_and_indirect_window_work(self):
        for source in ("class TestMotion(WindowCase):", "shutil.which('swiftc')", "see.headless_shell()", "self.card_eval(m)"):
            with self.subTest(source=source):
                self.assertRegex(source, runner.WINDOW_TEST, "Charge window setup, builds and browser helpers to window slots")

    def test_room_uses_the_configured_pool_at_any_load(self):
        cases = [(12, 3), (12, 14), (12, 0), (12, 3.01), (12, 9.99), (12, 10.01), (12, 12), (12, 1000),
                 (1, 20), (2, 20), (4, 1), (9, 6), (9, 14), (16, 0), (32, 64)]
        for workers, load in cases:
            with self.subTest(workers=workers, load=load), patch.object(os, "getloadavg", return_value=(load, 0, 0)):
                self.assertEqual(runner.available(workers), workers, "Return the configured worker count regardless of load")
        with patch.object(os, "getloadavg", side_effect=OSError):
            self.assertEqual(runner.available(9), 9, "Use the pool budget when load cannot be read")

    def test_high_load_never_parks_an_idle_queue(self):
        for name in ("picker", "plain"):
            cv = threading.Condition()
            with self.subTest(name=name), patch.object(runner, "threading", wraps=threading) as threads, \
                    patch.object(os, "getloadavg", return_value=(14, 0, 0)) as load, \
                    patch.object(runner, "run", lambda names: names), patch.object(cv, "wait") as wait:
                threads.Condition.return_value = cv
                wait.side_effect = lambda *args, **kw: setattr(load, "return_value", (0, 0, 0))
                results = runner.schedule([(name, [name], 0)], 9, 1, {"picker"})
                self.assertFalse(wait.called, "Start a queued group immediately even when the load is above 12")
                self.assertEqual(results, [(name, [name])], "Run every queued group exactly once under high load")

    def test_empty_queue_under_load(self):
        with patch.object(os, "getloadavg", return_value=(14, 0, 0)), patch.object(runner, "run") as run:
            self.assertEqual(runner.schedule([], 2, 1, set()), [], "Return immediately when no tests are pending")
            self.assertFalse(run.called, "Only start workers on discovered test groups")

    def test_single_window_slot_does_not_rebuild_for_each_chunk(self):
        mod, cls = "tests.test_picker", "tests.test_picker.TestDraw"
        methods = [cls + ".test_%d" % i for i in range(6)]
        found = [(mod, cls, methods, True)]
        for alone in ({}, {cls: "isolated"}):
            with self.subTest(alone=bool(alone)), patch.object(runner, "RUN_ALONE", alone):
                pool, isolated = runner.plan(found, {cls: 120}, {mod}, 1)
                units = isolated if alone else pool
                self.assertEqual(len(units), 1, "Group shared window setup when only one window can run at a time")
                self.assertIn(units[0][1], ([cls], methods), "Keep every method in the group when combining window builds")

    def test_heavy_setup_counts_against_plain_workers(self):
        active, peak, ran = 0, 0, []
        lock = threading.Lock()
        considered = threading.Event()
        cv = threading.Condition()
        wait = cv.wait

        def blocked(*args, **kwargs):
            considered.set()
            return wait(*args, **kwargs)

        def record(names):
            nonlocal active, peak
            cost = 5 if names[0] == "window" else 1
            with lock:
                active += cost
                peak = max(peak, active)
                ran.extend(names)
                if active >= 6:
                    considered.set()
            if cost == 5:
                considered.wait(patient(1))
            with lock:
                active -= cost
            return names

        names = ["window", "plain", "plain", "plain"]
        units = [(name, [name], 0) for name in names]
        with patch.object(runner, "run", record), patch.object(os, "getloadavg", return_value=(0, 0, 0)), \
                patch.object(runner, "threading", wraps=threading) as threads, patch.object(cv, "wait", blocked):
            threads.Condition.return_value = cv
            runner.schedule(units, 5, 1, {"window"})
        self.assertTrue(considered.is_set(), "Check that a plain worker tried to run during the window setup")
        self.assertCountEqual(ran, names, "Drain the entire queue when limiting heavy work")
        self.assertLessEqual(peak, 5, "Reserve room for WebKit before admitting plain work alongside a window")
