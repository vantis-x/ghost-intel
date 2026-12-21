import contextlib, http.server, io, json, os, threading, unittest
from pathlib import Path
from unittest import mock

from ghost import fork, state
from tests.support import REPO, patient
from tests.test_cards import Capture, CardBase
from tests.test_wire_every_popup import SHELL


class TestFinishCard(CardBase):
    def test_skill_uses_the_printed_address(self):
        skill = Path(REPO, "skills/ghost-intel/SKILL.md").read_text()
        fix = "Run Python with -I -u on 127.0.0.1 port 0 so the background reader gets the port immediately."
        self.assertNotRegex(skill, r"http://localhost|http\.server\s+8000", fix)
        self.assertIn("python3 -I -u -m http.server 0 --bind 127.0.0.1", skill, fix)
        for cmd in ("satisfied", "refine"):
            self.assertRegex(skill, rf"ghost-fork {cmd} .*--current http://127\.0\.0\.1:PORT/", fix)
        self.assertIn("Stop that server once the card is answered.", skill, "Keep the server shutdown instruction.")

    def test_state_error_keeps_the_fix_even_for_a_long_path(self):
        bad = os.path.join(self.tmp, "x" * 180)
        with mock.patch.object(state, "_is_temp", return_value=False):
            with self.assertRaises(ValueError, msg="Reject state folders with unsafe names.") as caught:
                state.State(bad)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                fork.main(["stats", "--state", bad])
        for error in (str(caught.exception), json.loads(buf.getvalue())["error"]):
            self.assertIn("Name the folder ghost_state", error, "Include the required folder name in the error.")
            self.assertIn("unset GHOST_STATE", error, "Keep the full fix in the command's JSON error.")

    def serve(self):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(self.server.body.encode())

            def log_message(self, *args):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join, patient(5))
        self.addCleanup(self.server.shutdown)
        self.url = "http://127.0.0.1:%d/work?view=day" % self.server.server_port

    def run_card(self, cmd, *parts, current=None, project="calendar"):
        win = Capture({"chosen": 0, "none": False, "ms_to_pick": 900})
        args = [cmd, "--state", self.state.root, "--project", project, "--build", "weekly",
                "--current", current or self.url]
        for part in parts:
            args.extend(["--section", part])
        if current:
            args.extend(["--base", self.url])
        if cmd == "refine":
            args.extend(["--options", self.pages[0], "--labels", "Shorter list"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fork.main(args, runner=win)
        self.assertEqual(len(buf.getvalue().splitlines()), 1, "Return exactly one JSON answer from " + cmd)
        return code, json.loads(buf.getvalue()), win

    def blocked(self, result):
        code, out, win = result
        fix = "Check all named parts on --current before saving a page or opening a window."
        self.assertEqual((code, out["action"], len(win.moments)), (1, "error", 0), fix)
        for word in (self.url, "build", "port", "again"):
            self.assertIn(word, out["error"], "Tell the agent which address to fix and to ask again.")

    def opened(self, result, kind="satisfied"):
        code, out, win = result
        self.assertEqual((code, len(win.moments)), (0, 1), "Allow a partial match or unscoped review: %s" % out)
        self.assertEqual(win.moments[0]["card"]["kind"], kind, "Keep the requested card on a matching page.")

    def test_http_review_and_refine_check_the_current_page(self):
        self.serve()
        parts = ("Events=#events", "Tasks=.tasks")
        self.server.body = "<main>Other app</main>"
        self.blocked(self.run_card("satisfied", *parts))
        self.assertFalse(fork._page_index(self.state), "Reject a wrong page before saving it for loopback.")
        self.server.body = "<main class='open tasks'>Schedule</main>"
        self.opened(self.run_card("satisfied", *parts))
        before = fork._page_index(self.state)
        self.server.body = "<main>Other app</main>"
        self.blocked(self.run_card("refine", "#events"))
        self.assertEqual(fork._page_index(self.state), before, "Keep the last good page after a rejected round.")
        self.opened(self.run_card("refine", project="other"), "refine")
        self.server.body = "<main id=events>Monday</main>"
        self.opened(self.run_card("refine"), "refine")

    def test_only_multiple_missing_parts_on_http_block(self):
        self.serve()
        parts = ("A=#alpha", "B=#beta", "C=#gamma")
        self.server.body = ""
        self.opened(self.run_card("satisfied"))
        self.opened(self.run_card("satisfied", parts[0]))
        self.blocked(self.run_card("satisfied", *parts))
        self.server.body = "<style>#alpha{color:red}</style><!-- id=beta --><p>#gamma</p>"
        self.blocked(self.run_card("satisfied", *parts))
        self.server.body = " " * 200000 + "<article ID='gamma'>Hello</article>"
        self.opened(self.run_card("satisfied", *parts))
        self.opened(self.run_card("satisfied", *parts, current=self.pages[1]))

    @unittest.skipUnless(SHELL, "needs the headless shell for scripted selectors")
    def test_rendered_parts_count(self):
        self.serve()
        os.environ["GHOST_SHELL"] = SHELL
        parts = ("A=main > article[data-day='mon']", "B=#inbox")
        self.server.body = "<main>Empty</main>"
        self.blocked(self.run_card("satisfied", *parts))
        self.server.body += """<script>document.querySelector('main').innerHTML =
            '<article data-day="mon">Monday</article>'</script>"""
        self.opened(self.run_card("satisfied", *parts))


if __name__ == "__main__":
    unittest.main()
