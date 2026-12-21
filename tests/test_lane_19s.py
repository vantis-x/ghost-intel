"""Lane 19s: the intent page goes into the memory file each agent already reads (ghost/adapters.py, `ghost-page install|uninstall`),
the page shows the user-level lines first under their own heading with area tags, and `print` opens with a one-line receipt.
No model call, no window: only temp folders."""
import json, os, subprocess, sys, unittest
from tests.support import patient

from tests.support import REPO, HermeticCase
from ghost import adapters, memory, page
from ghost.state import State

BIN = os.path.join(REPO, "bin", "ghost-page")
START, END = b"<!-- ghost-intel:start -->", b"<!-- ghost-intel:end -->"


def line(i, text, topic="other", held=0, broke=0, **extra):
    l = memory.new_line("S%d" % i, "x", topic, "s%d" % i, 1)
    l.update(text=text, held=float(held), broke=float(broke), **extra)
    return l


class Base(HermeticCase):
    def setUp(self):
        super().setUp()
        self.state = State(os.path.join(self.tmp, "ghost_state"))
        self.dir = os.path.join(self.tmp, "proj")
        os.makedirs(self.dir)

    def put(self, rel, lines):
        self.state.write_json(rel, {"lines": lines, "next": len(lines) + 1, "pick_no": 5, "learned": []})

    def record(self, *actions):
        with open(self.state.path("record.jsonl"), "a") as f:
            for a in actions:
                f.write(json.dumps({"pick_id": "p", "project": "alpha", "action": a}) + "\n")

    def run_bin(self, *args, cwd=None):
        e = {k: v for k, v in os.environ.items() if k != "GHOST_STATE"}
        e.update(GHOST_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([BIN] + list(args), cwd=cwd or self.dir, env=e, capture_output=True, text=True, encoding="utf-8", timeout=patient(60))

    def install(self, agent, folder=None):
        return adapters.install(self.state, "alpha", agent, folder or self.dir)

    def read(self, rel):
        with open(os.path.join(self.dir, rel), "rb") as f:
            return f.read()

    def write_file(self, rel, data):
        p = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return p


class InstallTest(Base):
    """Item 1: one marked block, everything outside it untouched, a second run replaces only the block."""

    def test_existing_claude_md_keeps_its_content_byte_for_byte(self):
        mine = "# My rules\r\n\nUse tabs.  \né— keep me\n".encode("utf-8")
        self.write_file("CLAUDE.md", mine)
        self.put("sheet.json", [line(1, "Dark pages", held=3)])
        self.install("claude")
        out = self.read("CLAUDE.md")
        self.assertTrue(out.startswith(mine))
        self.assertEqual(out.count(START), 1)
        self.assertEqual(out.count(END), 1)
        self.assertIn(b"Dark pages", out)
        self.assertEqual(out[out.index(END):], END + b"\n")

    def test_second_install_does_not_grow_the_file_and_replaces_only_the_block(self):
        self.write_file("CLAUDE.md", b"before\n")
        self.put("sheet.json", [line(1, "Dark pages", held=3)])
        self.install("claude")
        first = self.read("CLAUDE.md")
        self.assertEqual(self.install("claude")[0]["status"], "unchanged")
        self.assertEqual(self.read("CLAUDE.md"), first)
        with open(os.path.join(self.dir, "CLAUDE.md"), "ab") as f:
            f.write(b"\nafter the block\n")                             # the person adds text below the block
        self.put("sheet.json", [line(1, "Light pages now", held=3)])
        self.install("claude")
        out = self.read("CLAUDE.md")
        self.assertNotIn(b"Dark pages", out)
        self.assertIn(b"Light pages now", out)
        self.assertTrue(out.startswith(b"before\n"))
        self.assertTrue(out.endswith(END + b"\n\nafter the block\n"))
        self.assertEqual(out.count(START), 1)

    def test_a_missing_file_is_created_with_just_the_block(self):
        self.install("codex")
        out = self.read("AGENTS.md")
        self.assertTrue(out.startswith(START + b"\n"))
        self.assertTrue(out.endswith(END + b"\n"))
        self.assertIn(page.HEADER.encode("utf-8"), out)

    def test_each_agent_gets_its_own_file_and_all_gets_every_one(self):
        self.install("gemini")
        self.assertEqual(sorted(os.listdir(self.dir)), ["GEMINI.md"])
        self.install("cursor")
        mdc = self.read(os.path.join(".cursor", "rules", "ghost-intel.mdc"))
        self.assertTrue(mdc.startswith(b"---\n"))
        self.assertIn(b"alwaysApply: true", mdc)
        self.assertIn(START, mdc)
        self.install("all")
        for rel in ("CLAUDE.md", "AGENTS.md", "GEMINI.md", os.path.join(".cursor", "rules", "ghost-intel.mdc")):
            self.assertEqual(self.read(rel).count(START), 1, rel)

    def test_uninstall_removes_the_block_and_nothing_else(self):
        mine = b"# My rules\n\nUse tabs.\n"
        self.write_file("CLAUDE.md", mine)
        self.install("claude")
        res = adapters.uninstall("claude", self.dir)
        self.assertEqual(res[0]["status"], "removed")
        self.assertEqual(self.read("CLAUDE.md"), mine)
        self.assertEqual(adapters.uninstall("claude", self.dir)[0]["status"], "no block")
        self.install("codex")                                           # a file holding only the block goes away whole
        adapters.uninstall("codex", self.dir)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "AGENTS.md")))

    def test_the_command_line(self):
        self.write_file("CLAUDE.md", b"keep\n")
        args = ("--project", "alpha", "--state", self.state.root)
        p = self.run_bin("install", *args, "--agent", "claude")         # default folder: the current one
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("CLAUDE.md", p.stdout)
        self.assertIn(START, self.read("CLAUDE.md"))
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        p = self.run_bin("install", *args, "--agent", "gemini", "--dir", other)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(os.path.exists(os.path.join(other, "GEMINI.md")))
        p = self.run_bin("uninstall", "--agent", "claude")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.read("CLAUDE.md"), b"keep\n")
        p = self.run_bin("install", *args)                              # --agent is required
        self.assertNotEqual(p.returncode, 0)
        p = self.run_bin("print", "--state", self.state.root)          # --project still required for print
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(p.stdout, "")


class SafetyTest(Base):
    """Item 2: what a senior engineer would want before a tool writes into someone's repo."""

    def test_never_follows_a_symlink_out_of_the_folder(self):
        outside = os.path.join(self.tmp, "outside.md")
        with open(outside, "wb") as f:
            f.write(b"not yours\n")
        os.symlink(outside, os.path.join(self.dir, "CLAUDE.md"))
        res = self.install("claude")
        self.assertEqual(res[0]["status"], "refused")
        with open(outside, "rb") as f:
            self.assertEqual(f.read(), b"not yours\n")
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        os.symlink(elsewhere, os.path.join(self.dir, ".cursor"))         # a linked folder on the way counts too
        self.assertEqual(self.install("cursor")[0]["status"], "refused")
        self.assertEqual(os.listdir(elsewhere), [])

    def test_a_link_that_stays_inside_the_folder_is_written_through(self):
        real = self.write_file(os.path.join("docs", "AGENT_RULES.md"), b"shared\n")
        os.symlink(os.path.join("docs", "AGENT_RULES.md"), os.path.join(self.dir, "AGENTS.md"))
        self.assertEqual(self.install("codex")[0]["status"], "installed")
        self.assertTrue(os.path.islink(os.path.join(self.dir, "AGENTS.md")))
        with open(real, "rb") as f:
            self.assertIn(START, f.read())

    def test_one_time_backup_and_atomic_write(self):
        self.write_file("CLAUDE.md", b"original\n")
        os.chmod(os.path.join(self.dir, "CLAUDE.md"), 0o640)
        self.install("claude")
        bak = os.path.join(self.dir, "CLAUDE.md" + adapters.BACKUP_SUFFIX)
        with open(bak, "rb") as f:
            self.assertEqual(f.read(), b"original\n")
        self.put("sheet.json", [line(1, "Changed", held=3)])
        self.install("claude")
        with open(bak, "rb") as f:
            self.assertEqual(f.read(), b"original\n")                   # one time: never overwritten
        self.assertEqual(sorted(os.listdir(self.dir)), ["CLAUDE.md", "CLAUDE.md" + adapters.BACKUP_SUFFIX])   # no temp left
        self.assertEqual(os.stat(os.path.join(self.dir, "CLAUDE.md")).st_mode & 0o777, 0o640)
        self.install("codex")                                           # a new file needs no backup
        self.assertFalse(os.path.exists(os.path.join(self.dir, "AGENTS.md" + adapters.BACKUP_SUFFIX)))

    def test_refuses_a_file_over_one_megabyte(self):
        big = b"x" * (adapters.MAX_BYTES + 1)
        self.write_file("CLAUDE.md", big)
        self.assertEqual(self.install("claude")[0]["status"], "refused")
        self.assertEqual(self.read("CLAUDE.md"), big)

    def test_refuses_a_broken_block_instead_of_guessing(self):
        self.write_file("CLAUDE.md", b"a\n" + START + b"\nno end here\n")
        before = self.read("CLAUDE.md")
        self.assertEqual(self.install("claude")[0]["status"], "refused")
        self.assertEqual(adapters.uninstall("claude", self.dir)[0]["status"], "refused")
        self.assertEqual(self.read("CLAUDE.md"), before)

    def test_never_touches_a_file_the_agent_does_not_name(self):
        for rel in ("AGENTS.md", "GEMINI.md"):
            self.write_file(rel, b"theirs\n")
        self.install("claude")
        adapters.uninstall("claude", self.dir)
        for rel in ("AGENTS.md", "GEMINI.md"):
            self.assertEqual(self.read(rel), b"theirs\n")
        self.assertFalse(os.path.exists(os.path.join(self.dir, ".cursor")))
        with self.assertRaises(ValueError):
            adapters.targets("vim")


class PageTest(Base):
    """Items 3 and 4: user-level lines first under their own heading, area tags, the receipt."""

    def render(self, **kw):
        return page.render(self.state, "alpha", **kw)

    def test_user_level_lines_come_first_under_their_own_heading(self):
        self.put("sheet.json", [line(1, "Dark pages everywhere", "background", held=4), line(2, "Maybe serif", "font")])
        self.put("lean/alpha.json", [line(1, "Dense tables here", "density", held=3)])
        out = self.render()
        order = [out.index(s) for s in (page.EVERY, "- [look] Dark pages everywhere", "- Maybe serif (unsure)", page.PROJECT, "- [layout] Dense tables here")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(out.count("## "), 2)

    def test_area_tag_prefixes_the_line_and_old_lines_print_as_today(self):
        self.put("sheet.json", [line(1, "Dark pages", held=4, area="look"), line(2, "Short headlines", held=3, area="words"),
                                line(3, "No tag on me", held=2), line(4, "Odd tag", held=2, area="banana"),
                                line(5, "Other tag", held=2, area="other")])
        out = self.render()
        self.assertIn("- [look] Dark pages\n", out)
        self.assertIn("- [words] Short headlines\n", out)
        self.assertIn("- No tag on me\n", out)
        self.assertIn("- Odd tag\n", out)
        self.assertIn("- Other tag\n", out)

    def test_lines_about_one_place_only_merge_within_one_area(self):
        self.put("lean/alpha.json", [line(1, "You go for big numbers", held=3, where="hero", area="look"),
                                     line(2, "You go for short words", held=3, where="hero", area="words")])
        out = self.render()
        self.assertIn("[look] ", out)
        self.assertIn("[words] ", out)

    def test_caps_hold_with_tags_and_receipt(self):
        self.put("sheet.json", [line(i, ("w%02d " % i) + "y" * 150, held=i, area="structure") for i in range(memory.SHEET_MAX)])
        self.put("lean/alpha.json", [line(i, ("p%02d " % i) + "z" * 150, held=i, area="layout") for i in range(memory.LEAN_MAX)])
        self.record("ask", "act")
        out = self.render(with_receipt=True)
        self.assertLessEqual(len(out.splitlines()), page.MAX_LINES)
        self.assertLessEqual(len(out), page.MAX_CHARS)
        self.assertTrue(out.startswith("Ghost Intel so far:"))

    def test_receipt_is_the_first_line_of_print_only_when_numbers_exist(self):
        args = ("print", "--project", "alpha", "--state", self.state.root)
        p = self.run_bin(*args)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse(p.stdout.startswith("Ghost Intel so far"))
        self.record("ask", "ask", "act", "ask")
        with open(self.state.path("record.jsonl"), "a") as f:
            f.write("{torn line\n")                                      # a torn row is skipped, never an error
        p = self.run_bin(*args)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.splitlines()[0], "Ghost Intel so far: asked you 3 things, decided 1 for you.")
        self.assertEqual(p.stdout.splitlines()[1], page.HEADER.splitlines()[0])
        w = self.run_bin("write", "--project", "alpha", "--state", self.state.root)
        with open(w.stdout.strip(), encoding="utf-8") as f:
            self.assertNotIn("Ghost Intel so far", f.read())            # the saved page and memory files carry no stale counts
        self.install("claude")
        self.assertNotIn(b"Ghost Intel so far", self.read("CLAUDE.md"))

    def test_receipt_text(self):
        self.assertIsNone(page.receipt(self.state))
        self.record("act")
        self.assertEqual(page.receipt(self.state), "Ghost Intel so far: asked you 0 things, decided 1 for you.")


if __name__ == "__main__":
    unittest.main()
