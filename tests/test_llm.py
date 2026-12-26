"""GHOST_LLM_CMD in ghost/llm.py. No model and no network: the custom command is a tiny script in a temp folder."""
import contextlib, hashlib, io, json, os, shlex, subprocess, sys, unittest
from unittest import mock


from tests.support import HermeticCase
from ghost import llm, see
from ghost.state import State

SCRIPT = """import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "seen.jsonl"), "a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(),
                        "claudecode": "CLAUDECODE" in os.environ}) + "\\n")
mode = os.environ.get("FAKE_MODE", "ok")
if mode == "fail":
    sys.stderr.write("boom key=sk-SECRET\\nsecond line\\n")
    sys.exit(3)
print("" if mode == "empty" else "  the answer  ")
"""


class Base(HermeticCase):
    def setUp(self):
        super().setUp()
        self.cache = os.path.join(self.tmp, "cache")
        self.script = os.path.join(self.tmp, "fake model.py")      # the space is on purpose
        with open(self.script, "w") as f:
            f.write(SCRIPT)
        saved = (llm.call, llm._run, llm._sleep, llm.calls_made, llm.call_cap, llm._warned_pictures)
        self.addCleanup(lambda: self._restore(saved))
        self.sleeps = []
        llm.call, llm._sleep, llm.calls_made, llm.call_cap, llm._warned_pictures = llm.real_call, self.sleeps.append, 0, 20, False
        env = mock.patch.dict(os.environ, {"CLAUDECODE": "1"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("GHOST_LLM_CMD", None)
        os.environ.pop("FAKE_MODE", None)

    def _restore(self, saved):
        llm.call, llm._run, llm._sleep, llm.calls_made, llm.call_cap, llm._warned_pictures = saved

    def use(self, extra=""):
        os.environ["GHOST_LLM_CMD"] = "%s %s %s" % (shlex.quote(sys.executable), shlex.quote(self.script), extra)

    def seen(self):
        with open(os.path.join(self.tmp, "seen.jsonl")) as f:
            return [json.loads(line) for line in f]

    def ask(self, prompt="the prompt", **kw):
        return llm.real_call("the system", prompt, self.cache, "t", kw.pop("must_match", r"\S"), **kw)


class DamagedReply(Base):
    def test_a_damaged_cached_reply_is_asked_again_and_replaced(self):
        self.use()
        self.assertEqual(self.ask(), "the answer")
        (name,) = os.listdir(self.cache)
        for body in (b"", b'{"out": "the ans', b"\x00\xff\xfe", b"[1, 2]", b"7", b"null", b'{"tag": "t"}', b'{"out": 5}', b"[" * 100000):
            with self.subTest(body[:20]):
                with open(os.path.join(self.cache, name), "wb") as f:
                    f.write(body)
                before = len(self.seen())
                self.assertEqual([self.ask(), self.ask()], ["the answer"] * 2)
                self.assertEqual(len(self.seen()), before + 1, "asked once more, and the new reply was kept")


class Unset(Base):
    def capture(self, image_dir):
        got = []
        llm._run = lambda *a: got.append(a) or (0, "ok", "")
        self.ask(image_dir=image_dir)
        return got[0]

    def check(self, image_dir, tools, kind):
        cmd, prompt, cwd, env = self.capture(image_dir)
        # written out from main's ghost/llm.py, word for word
        self.assertEqual(cmd, ["claude", "-p"] + tools + ["--model", "claude-sonnet-5-6", "--no-session-persistence",
                                                          "--setting-sources", "", "--strict-mcp-config",
                                                          "--system-prompt", "the system"])
        self.assertEqual(prompt, "the prompt")
        self.assertEqual(cwd, image_dir or llm._clean_dir())
        self.assertEqual(env, {k: v for k, v in os.environ.items() if k != "CLAUDECODE"})
        key = hashlib.sha256(("claude-sonnet-5-6\nt\nthe system\nthe prompt\n%s" % kind).encode()).hexdigest()[:24]
        self.assertEqual(os.listdir(self.cache), [key + ".json"])

    def test_text_call_is_todays_command_and_key(self):
        self.check(None, ["--tools", ""], "text")

    def test_picture_call_is_todays_command_and_key_and_says_nothing(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.check(self.tmp, ["--tools", "Read", "--allowedTools", "Read"], "picture")
        self.assertEqual(err.getvalue(), "")

    def test_empty_value_is_the_same_as_unset(self):
        os.environ["GHOST_LLM_CMD"] = ""
        self.check(None, ["--tools", ""], "text")


class Custom(Base):
    def test_prompt_goes_in_on_stdin_and_stdout_comes_back(self):
        self.use()
        self.assertEqual(self.ask(), "the answer")
        got = self.seen()[0]
        self.assertEqual(got["stdin"], "the system\n\nthe prompt")
        self.assertEqual(got["args"], [])
        self.assertEqual(os.path.realpath(got["cwd"]), os.path.realpath(llm._clean_dir()))
        self.assertFalse(got["claudecode"])
        self.assertEqual(llm.calls_made, 1)
        self.assertEqual(self.ask(), "the answer")                  # cached: no second run, nothing spent
        self.assertEqual((len(self.seen()), llm.calls_made), (1, 1))

    def test_quotes_are_split_and_no_shell_runs(self):
        mark = os.path.join(self.tmp, "MARK")
        self.use("--name 'two words' \"it's\" '$HOME' ; touch %s" % shlex.quote(mark))
        self.ask()
        self.assertEqual(self.seen()[0]["args"], ["--name", "two words", "it's", "$HOME", ";", "touch", mark])
        self.assertFalse(os.path.exists(mark))

    def one_line_error(self, line):
        os.environ["GHOST_LLM_CMD"] = line
        with self.assertRaises(RuntimeError) as c:
            self.ask()
        msg = str(c.exception)
        self.assertNotIn("\n", msg)
        self.assertNotIn("SECRET", msg)
        self.assertIn("GHOST_LLM_CMD", msg)
        return msg

    def test_missing_command_names_only_the_first_word(self):
        msg = self.one_line_error("no-such-model-tool --key sk-SECRET")
        self.assertIn('"no-such-model-tool"', msg)
        self.assertNotIn("--key", msg)
        self.assertEqual(llm.calls_made, 1)                         # as today with no `claude`: one try, one spent

    def test_a_key_written_in_front_is_not_printed(self):
        self.assertIn('"API_KEY=..."', self.one_line_error("API_KEY=sk-SECRET some-tool"))

    def test_a_whole_line_in_quotes_is_not_printed(self):
        self.assertIn('"some-tool ..."', self.one_line_error("'some-tool --key sk-SECRET'"))
        self.assertIn('"API_KEY=..."', self.one_line_error("'API_KEY=sk-SECRET some-tool'"))

    def test_other_arguments_do_not_reuse_a_saved_answer(self):
        llm._run = lambda cmd, *a: (0, "from " + cmd[-1], "")
        for model in ("one", "two"):
            os.environ["GHOST_LLM_CMD"] = "tool run " + model
            self.assertEqual(self.ask(), "from " + model)

    def test_unclosed_quote_spends_nothing(self):
        self.one_line_error("tool 'sk-SECRET")
        self.assertEqual(llm.calls_made, 0)

    def test_non_zero_exit_is_tried_three_times_then_one_line(self):
        os.environ["FAKE_MODE"] = "fail"
        self.use("--key sk-SECRET")
        msg = self.one_line_error(os.environ["GHOST_LLM_CMD"])
        self.assertIn('"%s" exited with code 3' % sys.executable, msg)
        self.assertNotIn(self.script, msg)
        self.assertEqual((len(self.seen()), llm.calls_made, self.sleeps), (3, 3, [4, 8, 12]))
        self.assertFalse(os.path.exists(self.cache))

    def test_empty_unmatched_and_invalid_replies_are_retried_and_not_cached(self):
        def bad(_):
            raise ValueError("two\nlines")
        self.use()
        for n, (mode, kw) in enumerate((("empty", {}), ("ok", {"must_match": r"\{"}), ("ok", {"validate": bad})), 1):
            os.environ["FAKE_MODE"] = mode
            with self.assertRaises(RuntimeError) as c:
                self.ask(**kw)
            self.assertNotIn("\n", str(c.exception))
            self.assertEqual((llm.calls_made, len(self.seen())), (3 * n, 3 * n))
        self.assertFalse(os.path.exists(self.cache))

    def test_the_call_cap_still_stops_it(self):
        os.environ["FAKE_MODE"] = "fail"
        self.use()
        llm.call_cap = 2
        with self.assertRaises(llm.CallCapReached):
            self.ask()
        self.assertEqual((len(self.seen()), llm.calls_made), (2, 2))

    def test_timeout_is_todays_420_seconds_and_three_tries(self):
        self.use("--key sk-SECRET")
        expired = subprocess.TimeoutExpired(["x", "sk-SECRET"], 420)
        with mock.patch.object(llm.subprocess, "run", side_effect=expired) as run:
            with self.assertRaises(RuntimeError) as c:
                self.ask()
        self.assertEqual([k["timeout"] for _, k in run.call_args_list], [420, 420, 420])
        self.assertFalse(any(k.get("shell") for _, k in run.call_args_list))
        self.assertIn("timeout", str(c.exception))
        self.assertNotIn("SECRET", str(c.exception))
        self.assertEqual(llm.calls_made, 3)

    def test_picture_ask_runs_nothing_and_warns_once(self):
        self.use()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            for prompt in ("one", "two"):
                with self.assertRaises(RuntimeError):
                    self.ask(prompt, image_dir=self.tmp)
        self.assertEqual(err.getvalue(), "GHOST_LLM_CMD is set: options are described from their code, not from pictures.\n")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "seen.jsonl")))
        self.assertEqual((llm.calls_made, self.sleeps), (0, []))

    def test_options_are_described_from_their_code_and_nothing_is_saved(self):
        self.use()
        state = State(os.path.join(self.tmp, "state"))
        htmls = ["<p>alpha</p>", "<div>beta</div>"]
        draw = lambda html, out: open(out, "wb").close()
        with mock.patch.object(see, "render_png", draw), mock.patch.object(see, "fallback_count", 0), \
                contextlib.redirect_stderr(io.StringIO()):
            descs, dials = see.describe_with_dials(htmls, state)
        self.assertEqual(descs, [see.code_description(h) for h in htmls])
        self.assertEqual(dials, [None, None])
        self.assertEqual(state.read_json("see.json", {}), {})
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "seen.jsonl")))
        self.assertEqual(llm.calls_made, 0)

    def test_cache_keys_differ_between_unset_and_set(self):
        llm._run = lambda *a: (0, "from claude", "")
        self.assertEqual(self.ask(), "from claude")
        llm._run = lambda *a: (0, "from the other one", "")
        self.use()
        self.assertEqual(self.ask(), "from the other one")
        words = json.dumps(shlex.split(os.environ["GHOST_LLM_CMD"]))
        key = hashlib.sha256(("claude-sonnet-5-6\nt\nthe system\nthe prompt\ntext\ncmd:%s" % words).encode()).hexdigest()[:24]
        self.assertIn(key + ".json", os.listdir(self.cache))
        self.assertEqual(len(os.listdir(self.cache)), 2)
        del os.environ["GHOST_LLM_CMD"]
        self.assertEqual(self.ask(), "from claude")


if __name__ == "__main__":
    unittest.main()
