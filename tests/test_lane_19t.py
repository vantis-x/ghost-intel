"""Lane 19t (extended in lane 20e): the README a first outside user reads.

Every command the README shows (in code blocks and inline code) must exist: each ghost-* tool is in bin/, and each subcommand is
one its own --help lists. The plugin commands name the marketplace and plugin the repo really ships, and every GHOST_ switch the
README lists is read by the code. The top stays plain: no em dashes, no speed or results claims. No window, no model call.
"""
import json
import os
import re
import subprocess
import unittest

from tests.support import patient

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(REPO, "README.md")
BIN = os.path.join(REPO, "bin")
TOOL = re.compile(r"(?<![\w/.-])(ghost-(?:fork|page|score|sleep|[a-z]+))(?:\s+([a-z][a-z-]*))?")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def code_spans(text):
    """Fenced blocks (line by line) and inline `code`, in that order."""
    spans = []
    for block in re.findall(r"```[^\n]*\n(.*?)```", text, re.S):
        spans.extend(block.split("\n"))
    rest = re.sub(r"```.*?```", "", text, flags=re.S)
    spans.extend(re.findall(r"`([^`\n]+)`", rest))
    return spans


def subcommands(tool):
    """The positional choices a tool's --help lists, e.g. {ask,show,...} -> set."""
    env = dict(os.environ, HOME=os.environ.get("TMPDIR", "/tmp"))
    out = subprocess.run([os.path.join(BIN, tool), "--help"],
                         capture_output=True, text=True, timeout=patient(60), env=env, cwd=REPO).stdout
    found = set()
    for group in re.findall(r"\{([a-z,-]+)\}", out):
        found.update(group.split(","))
    return found


class TestReadmeCommandsExist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read(README)
        cls.spans = code_spans(cls.text)
        cls.uses = []                                    # (tool, subcommand or None)
        for span in cls.spans:
            for tool, sub in TOOL.findall(span):
                if tool in ("ghost-fork-demo", "ghost-intel") or tool.startswith("ghost-fork-"):
                    continue                             # a folder name and the plugin name, not commands
                cls.uses.append((tool, sub or None))

    def test_the_readme_shows_commands(self):
        tools = {t for t, _ in self.uses}
        self.assertTrue({"ghost-fork", "ghost-page"} <= tools, tools)

    def test_every_tool_is_in_bin(self):
        for tool, _ in self.uses:
            self.assertTrue(os.access(os.path.join(BIN, tool), os.X_OK), tool + " is not in bin/")

    def test_every_subcommand_is_in_its_help(self):
        cache = {}
        for tool, sub in self.uses:
            if sub is None:
                continue
            if tool not in cache:
                cache[tool] = subcommands(tool)
            if not cache[tool]:
                continue                                 # a tool without subcommands (ghost-score): the word after is prose
            self.assertIn(sub, cache[tool], "README shows `%s %s`, which %s --help does not list" % (tool, sub, tool))

    def test_ghost_page_print_is_shown(self):
        self.assertTrue(any(("ghost-page", "print") == u for u in self.uses))

    def test_install_line_only_if_the_command_exists(self):
        if "install" not in subcommands("ghost-page"):
            self.assertNotIn("ghost-page install", self.text)

    def test_other_agents_install_is_shown_and_real(self):
        # lane 19u: ghost-page install/uninstall put the memory in Codex, Gemini and Cursor's own files
        subs = subcommands("ghost-page")
        for sub in ("install", "uninstall"):
            self.assertIn(("ghost-page", sub), self.uses, "README does not show ghost-page " + sub)
            self.assertIn(sub, subs)
        env = dict(os.environ, HOME=os.environ.get("TMPDIR", "/tmp"))
        helptext = subprocess.run([os.path.join(BIN, "ghost-page"), "--help"],
                                  capture_output=True, text=True, timeout=patient(60), env=env, cwd=REPO).stdout
        agents = set(re.search(r"--agent \{([a-z,]+)\}", helptext).group(1).split(","))
        flags = set(re.findall(r"(--[a-z][a-z-]*)", helptext))
        page_spans = [s for s in self.spans if "ghost-page" in s]
        shown = set(re.findall(r"--agent (\w+)", self.text))
        self.assertTrue(shown, "README shows no --agent value")
        self.assertLessEqual(shown, agents, "README shows an --agent value ghost-page does not take")
        for span in page_spans:
            for flag in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", span):
                self.assertIn(flag, flags, "README shows `%s`, which ghost-page --help does not list" % flag)

    def test_every_flag_is_in_its_help(self):
        # lane 20e: every `--flag` the README writes after a ghost-* command is one that command's own --help lists
        helps, checked = {}, 0
        for span in self.spans:
            span = re.sub(r"\s#\s.*$", "", span)                      # a shell comment is prose
            hits = list(TOOL.finditer(span))
            for k, m in enumerate(hits):
                tool, sub = m.group(1), m.group(2)
                if tool in ("ghost-fork-demo", "ghost-intel") or tool.startswith("ghost-fork-"):
                    continue
                end = hits[k + 1].start() if k + 1 < len(hits) else len(span)
                flags = re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", span[m.end():end])
                if not flags:
                    continue
                if tool not in helps:
                    helps[tool] = subcommands(tool)
                args = [sub, "--help"] if sub and sub in helps[tool] else ["--help"]
                key = (tool,) + tuple(args)
                if key not in helps:
                    env = dict(os.environ, HOME=os.environ.get("TMPDIR", "/tmp"))
                    helps[key] = subprocess.run([os.path.join(BIN, tool)] + args, capture_output=True, text=True,
                                                timeout=patient(60), env=env, cwd=REPO).stdout
                for flag in flags:
                    checked += 1
                    self.assertRegex(helps[key], r"(?<![\w-])%s\b" % re.escape(flag),
                                     "README shows `%s` with %s, which `%s %s` does not list" % (flag, tool, tool, " ".join(args)))
        self.assertGreater(checked, 5, "the README should show real flags, and this test should find them")

    def test_tonights_commands_are_shown_and_real(self):
        # lane 20e: the waiting list, the reference library and undo are each shown, and each is a real subcommand
        for tool, sub in (("ghost-fork", "waiting"), ("ghost-fork", "undo"), ("ghost-refs", "domains"),
                          ("ghost-refs", "list"), ("ghost-refs", "picked"), ("ghost-page", "print"), ("ghost-page", "install")):
            self.assertIn((tool, sub), self.uses, "README does not show %s %s" % (tool, sub))
            self.assertIn(sub, subcommands(tool), "%s --help does not list %s" % (tool, sub))

    def test_no_line_says_nothing_loads_other_agents(self):
        self.assertNotIn("nothing loads the memory into them", self.text)

    def test_plugin_commands_match_the_marketplace(self):
        market = json.loads(read(os.path.join(REPO, ".claude-plugin", "marketplace.json")))
        plugin = market["plugins"][0]["name"]
        self.assertIn("/plugin install %s@%s" % (plugin, market["name"]), self.text)
        self.assertIn("/plugin marketplace add vantis-x/ghost-intel", self.text)


class TestReadmeSwitchesExist(unittest.TestCase):
    def test_every_listed_switch_is_read_by_the_code(self):
        text = read(README)
        top = text[: text.index("## Your first fork")]
        switches = set(re.findall(r"`(GHOST_[A-Z_]+)=", top))
        self.assertTrue({"GHOST_TRIGGER", "GHOST_NUDGE", "GHOST_WAKE", "GHOST_STRICT", "GHOST_AUTOSEED",
                         "GHOST_WAIT_S", "GHOST_REFS"} <= switches, switches)
        code = ""
        for folder in ("hooks", "ghost"):
            for root, _, files in os.walk(os.path.join(REPO, folder)):
                for name in files:
                    if name.endswith((".sh", ".py", ".json")):
                        code += read(os.path.join(root, name))
        for s in switches:
            self.assertRegex(code, r"\b%s\b" % s, s + " is listed in the README but no hook or module reads it")


class TestReadmeTopIsPlain(unittest.TestCase):
    def setUp(self):
        text = read(README)
        self.top = text[: text.index("## Your first fork")]
        self.words = re.sub(r"<[^>]*>", "", self.top)        # prose only: an image width="100%" is not a claim

    def test_order_of_the_top(self):
        # lane 20e: what it is, a session, directions, memory, install, what it does not do yet, the switches
        order = ("# Ghost Intel", "## What a session is like", "## It starts from directions", "## Memory", "## Install",
                 "## What it does not do yet", "## Turn things off")
        heads = [h for h in order if h in self.top]
        self.assertEqual(len(heads), len(order), heads)
        self.assertEqual(heads, sorted(heads, key=self.top.index))

    def test_tonights_false_lines_are_gone(self):
        # lane 20b: cards are never zoomed, look-alikes are warned not refused, the note is "Something else", a card waits ~20 s
        text = read(README)
        for gone in ("1:30", "Add a note", "zoom", "are refused before", "see-through", "gives up after 5 minutes", "Esc to reject"):
            self.assertNotIn(gone, text)
        self.assertIn("Something else", self.top)
        self.assertIn("20 seconds", self.top)
        self.assertIn("N waiting", self.top)

    def test_not_yet_is_honest(self):
        nope = self.top[self.top.index("## What it does not do yet"):self.top.index("## Turn things off")]
        for words in ("macOS only", "Desktop only", "scroll", "point at", "number of your picks", "not played"):
            self.assertIn(words, nope)

    def test_no_em_dashes_anywhere(self):
        self.assertNotIn("—", read(README))

    def test_no_results_claims_up_top(self):
        for pattern in (r"\d+\s*(x|times)\s+(faster|better|fewer)", r"\d+\s*%", r"faster than", r"\bproven\b"):
            self.assertIsNone(re.search(pattern, self.words, re.I), pattern)


if __name__ == "__main__":
    unittest.main()
