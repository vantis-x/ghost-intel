"""A damaged drawing cache is an empty one, and a stopped window is never waited on. No window, no Chrome."""
import contextlib, json, os, signal, sys, time
from unittest import mock

from ghost import fork, render
from tests.support import HermeticCase, patient

DAMAGED = {"empty": b"", "cut in half": b'{"a": [0.5', "not JSON": b"\x00\xff\xfe", "a list": b"[1, 2]", "a number": b"7",
           "null": b"null", "nested past reading": b"[" * 100000}


class TestDrawings(HermeticCase):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.tmp, "render.json")
        for name, value in (("_mem", None), ("_cache_path", lambda: self.path)):
            patch = mock.patch.object(render, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_damaged_drawings_are_drawn_again(self):
        drawn = [dict.fromkeys(render.NAMES, 0.5)]
        for what, body in dict(DAMAGED, **{"nothing drawn yet": b"{}"}).items():
            with self.subTest(what), mock.patch.object(render, "_render", return_value=drawn) as draw:
                with open(self.path, "wb") as f:
                    f.write(body)
                render._mem = None
                self.assertEqual(render.traits(["<p>a</p>"]), drawn)
                self.assertEqual(draw.call_count, 1)
                render._mem = None
                self.assertEqual(render.traits(["<p>a</p>"]), drawn)
                self.assertEqual(draw.call_count, 1, "the new drawing was kept")

    def test_one_damaged_drawing_is_drawn_again_and_the_others_are_kept(self):
        good, drawn = [0.25] * len(render.NAMES), [dict.fromkeys(render.NAMES, 0.5)]
        with open(self.path, "w") as f:
            json.dump({render._key("good"): good, render._key("short"): [1], render._key("null"): None}, f)
        with mock.patch.object(render, "_render", side_effect=lambda texts: drawn * len(texts)) as draw:
            got = render.traits(["good", "short", "null"])
        self.assertEqual(got, [dict(zip(render.NAMES, good))] + drawn * 2)
        draw.assert_called_once_with(["short", "null"])

    def test_a_reading_chrome_cut_short_is_a_render_error(self):
        run = mock.Mock(stdout='<pre id="__vantis">[{"a": 1</pre>')
        with mock.patch.object(render, "available", return_value=True), mock.patch.object(render.subprocess, "run", return_value=run):
            with self.assertRaises(render.RenderError):
                render._render(["<p>a</p>"])


class TestStoppedWindow(HermeticCase):
    def test_a_helper_that_left_the_group_and_holds_the_pipe_does_not_hold_the_answer(self):
        pidfile = os.path.join(self.tmp, "helper.pid")
        window = ("import os, subprocess, sys, time\n"
                  "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], start_new_session=True)\n"
                  "open(sys.argv[1] + '.new', 'w').write(str(p.pid))\nos.rename(sys.argv[1] + '.new', sys.argv[1])\ntime.sleep(120)\n")
        lock = os.open(os.path.join(self.tmp, "lock"), os.O_CREAT | os.O_RDWR)
        self.addCleanup(os.close, lock)

        def stop_helper():
            with open(pidfile) as f, contextlib.suppress(ProcessLookupError):
                os.kill(int(f.read()), signal.SIGKILL)
        self.addCleanup(stop_helper)
        start = time.monotonic()
        got = fork._window_proc([sys.executable, "-c", window, pidfile], 60, lock, watch=lambda: os.path.exists(pidfile))
        self.assertIsNone(got)
        self.assertLess(time.monotonic() - start, patient(30))
