"""Lane 25: Ghost Intel writes the intent files (ghost/intent.py), behind GHOST_INTENT_FILES, default off. Fake model only.

The rule, in one sentence: from everything one project showed, write what he is trying to achieve there (why, the real evidence, what
is still unknown) so the next unseen thing can be built without asking, and let only what two or more projects show into the general
file; brand facts are read by code from the finished page and stay in the project file, under the intent.

Cases the brief does not name (written before the build): a paraphrased quote; a card id that does not exist; a project line citing
another project's card; a line that only names a color or size; a general line the model says two projects back when its cards come
from one; "for everything" claimed with words he never wrote; a marker string inside his note; a broken model reply; the same input
twice; agents he does not use; CLAUDE_CONFIG_DIR; a page whose CSS is in a linked file and one linked out through a symlink; the caps
with a long answer; a second run that settles an unknown.
"""
import json, os, re, subprocess, sys, threading, unittest
from unittest import mock

from tests import support
from ghost import adapters, fork, intent, llm, reflect

PAGE = """<!doctype html><html><head><title>Harbor</title><style>
:root{--bg:#0b0f12;--surface:#12191e;--ink:#eef3f2;--ink-2:rgba(238,243,242,.6);--accent:#5ee0c4;--good:var(--accent);--warn:#ffc65c;
--radius:6px;--display:"SF Pro Display",system-ui,sans-serif;--body:system-ui,sans-serif;--ease:cubic-bezier(.2,.7,.2,1)}
.band{--ink:#06201a}
body{background:var(--bg);color:var(--ink);font-family:var(--body)} .card{border-radius:var(--radius);transition:transform .18s var(--ease)}
.btn{border-radius:6px;transition:background 120ms ease} @keyframes pulse{to{opacity:.5}} @media (prefers-reduced-motion:reduce){*{animation:none}}
</style></head><body><h1>Your day at a glance</h1><p>Every chair, every gap.</p></body></html>"""
QUOTE_RE, ID_RE, HEX_RE = re.compile(r'"([^"]+)"'), re.compile(r"\[([0-9a-f]{6})\]"), re.compile(r"#[0-9a-fA-F]{3,8}\b")


def norm(t):
    return " ".join(str(t or "").split())


def ev(card, words=None, saw="picked the day bar"):
    return {"card": card, "words": words, "saw": saw}


def pline(what, why, evidence, why_words=None, id=None, **extra):
    return dict({"id": id, "what": what, "why": why, "why_words": why_words, "evidence": evidence}, **extra)


def gline(what, why, evidence, against=(), everything=None, why_words=None):
    return {"what": what, "why": why, "why_words": why_words, "evidence": evidence, "against": list(against), "for_everything": everything}


def answer(lines, glines=(), unknown=("how it should talk",), vibe="calm and sure", goal="see the day before the first client",
           how="chooses by idea first, corrects details afterwards", not_general=("light or dark ground",)):
    return {"project": {"goal": goal, "goal_words": None, "lines": list(lines), "use": "lead each new screen with what he must know",
                        "unknown": list(unknown), "vibe": vibe, "serves": "color carries meaning"},
            "general": {"lines": list(glines), "how": how, "not_general": list(not_general)}}


class Base(support.Base):
    def setUp(self):
        super().setUp()
        for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):                    # never the real user-level folders
            os.environ.pop(k, None)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(self.home, ".claude"))
        self.folder = os.path.join(self.tmp, "harbor-dashboard")
        os.makedirs(self.folder)
        self.calls = []
        self.reply = None
        base = self.fake

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, **kw):
            if tag.startswith("reflect:"):
                return json.dumps({"actions": []})
            if tag.startswith("intent:"):
                self.calls.append(prompt)
                out = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
                if validate:
                    validate(out)
                return out
            return base(system, prompt, cache_dir, tag, must_match, image_dir=image_dir, validate=validate)
        llm.call = call
        os.environ[intent.FLAG] = "1"

    def card(self, project, pid, note=None, label="Day bar 9 to 6", chosen=1, n=3):
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": pid, "project": project, "question": "how today is laid out",
                                                "options": ["<p>a</p>", "<p>b</p>", "<p>c</p>"][:n], "card": "taste", "build": project + "-b"})
        self.state.append_jsonl("record.jsonl", {"pick_id": pid, "project": project, "chosen": chosen, "n": n, "card": "taste",
                                                 "note": note, "labels": [label] * n, "how_picked": "a quick sure pick",
                                                 "build": project + "-b"})

    def harbor(self, notes=True):
        self.card("harbor-dashboard", "f20261214000001-aaa001", "you're supposed to not take your eyes off the dashboard" if notes else None)
        self.card("harbor-dashboard", "f20261214000002-aaa002", "this looks like AI slop, make it feel like our own tool" if notes else None)
        self.card("harbor-dashboard", "f20261214000003-aaa003")
        self.card("relay-landing", "f20261214000004-bbb001", "dim the bubbles so the page reads")
        self.card("relay-landing", "f20261214000005-bbb002")
        self.card("tally-landing", "f20261213000006-ccc001", "white, it should feel light")

    def page(self, html=PAGE, name="index.html"):
        with open(os.path.join(self.folder, name), "w") as f:
            f.write(html)

    def run_writer(self, reply, **kw):
        self.reply = reply
        kw.setdefault("folder", self.folder)
        kw.setdefault("home", self.home)
        return intent.write(self.state, "harbor-dashboard", **kw)

    def read(self, *parts):
        with open(os.path.join(*parts)) as f:
            return f.read()

    def project_text(self):
        return self.read(self.folder, "CLAUDE.md")

    def general_text(self):
        return self.read(self.home, ".claude", "CLAUDE.md")

    def notes(self):
        return {r["pick_id"][-6:]: norm(r.get("note")) for r in self.state.read_jsonl("record.jsonl")}

    def assert_quotes_are_his(self, text, notes, asks=()):
        for line in text.splitlines():
            ids = ID_RE.findall(line)
            for q in QUOTE_RE.findall(line):
                ok = any(norm(q) in notes.get(i, "") for i in ids) or ("first ask" in line and any(norm(q) in norm(a) for a in asks))
                self.assertTrue(ok, "not his words, word for word, on a cited card: %r in %r" % (q, line))


GOOD = [pline("Make the day readable in one look", "a barber needs the shape of the day at a glance", [ev("aaa003"), ev("aaa001", "not take your eyes off the dashboard")]),
        pline("Feel made for this shop", "a generic part makes the product feel fake",
              [ev("aaa002", "AI slop")], why_words="make it feel like our own tool"),
        pline("Lead with the total, detail below", "he wants the number before the chart", [ev("aaa003")])]
TWO = gline("A single focus per screen", "the page should read at once", [ev("aaa001"), ev("bbb001", "dim the bubbles")])


class TestOffByDefault(Base):
    def test_off_means_exactly_as_before(self):
        os.environ.pop(intent.FLAG)
        self.assertFalse(intent.on())
        self.harbor()
        writer_calls = []

        def call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, **kw):
            writer_calls.append(tag)
            return json.dumps({"actions": []})
        llm.call = call
        reflect.run(self.state, "harbor-dashboard")
        self.assertEqual([t.split(":")[0] for t in writer_calls], ["reflect"])         # the build writer only, no intent call
        self.assertFalse(os.path.exists(self.state.path(intent.DIR)))
        self.assertFalse(os.path.exists(os.path.join(self.folder, "CLAUDE.md")))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "CLAUDE.md")))
        with mock.patch.object(subprocess, "Popen") as po:
            fork.spawn_reflect(self.state, "harbor-dashboard", "harbor-b")
        self.assertEqual(po.call_args[0][0][-4:], ["--project", "harbor-dashboard", "--build", "harbor-b"])   # the 4510c0a argv
        os.environ[intent.FLAG] = "1"
        with mock.patch.object(subprocess, "Popen") as po:
            fork.spawn_reflect(self.state, "harbor-dashboard", "harbor-b")
        self.assertEqual(po.call_args[0][0][-2:], ["--dir", os.getcwd()])

    def test_on_the_build_writer_then_the_intent_writer_run_once(self):
        self.harbor()
        self.page()
        self.reply = answer(GOOD, [TWO])
        with mock.patch.object(intent, "_folder", return_value=self.folder), mock.patch.object(intent, "_home", return_value=self.home):
            reflect.run(self.state, "harbor-dashboard")
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Make the day readable", self.project_text())


class TestProjectFile(Base):
    def test_shape_goal_then_intent_then_unknown_then_brand_read_from_the_page(self):
        self.harbor()
        self.page()
        out = self.run_writer(answer(GOOD, [TWO]))
        t = self.project_text()
        self.assertEqual(out["calls"], 1)
        i_goal, i_one, i_unknown, i_brand = (t.index(s) for s in ("Goal:", "1. Make the day readable", "Still unknown:", "## The brand"))
        self.assertTrue(i_goal < i_one < i_unknown < i_brand)
        brand = t[i_brand:]
        for fact in ("#0b0f12", "#5ee0c4", "#ffc65c", "SF Pro Display", "6px", "reduced motion"):
            self.assertIn(fact, brand)
        self.assertIn("#5ee0c4 (accent, good)", brand)                  # one color, every job it has
        self.assertNotIn("#06201a", brand)                              # a scoped override is not the page's palette
        self.assertNotIn("#5ee0c4", t[:i_brand])                        # brand never above the intent
        self.assertIn('Why: "make it feel like our own tool" (their words)', t)
        self.assertNotIn("a generic part makes the product feel fake", t)       # code tags the why: the model's reading is not shown as theirs
        self.assertIn("(inferred)", t)
        self.assert_quotes_are_his(t, self.notes())

    def test_a_build_with_no_notes_writes_inferred_whys_and_no_quotes(self):
        self.harbor(notes=False)
        self.page()
        self.run_writer(answer(GOOD))
        t = self.project_text()
        self.assertNotIn('"', intent.read_block(t, "project").split("## The brand")[0])
        self.assertIn("Make the day readable", t)
        self.assertNotIn("(their words)", t)                            # no note, so no why can be their words

    def test_a_build_with_no_finished_page_invents_no_brand(self):
        self.harbor()
        self.run_writer(answer(GOOD, vibe="seafoam #5ee0c4 on deep navy"))
        t = self.project_text()
        self.assertIn("No finished page", t)
        self.assertNotRegex(t, HEX_RE)                                  # no color and no vibe without a page
        self.assertNotIn("Vibe:", t)

    def test_quotes_must_be_his_word_for_word(self):
        self.harbor()
        lines = [pline("Keep his eyes on the work", "the dashboard is the point",
                       [ev("aaa001", "never take your eyes off it"), ev("aaa002", "AI slop")])]
        self.run_writer(answer(lines))
        t = self.project_text()
        self.assertNotIn("never take your eyes off it", t)
        self.assertIn('"AI slop"', t)
        self.assert_quotes_are_his(t, self.notes())

    def test_cards_that_do_not_exist_or_belong_to_another_project_are_not_evidence(self):
        self.harbor()
        lines = [pline("Made up", "no card", [ev("ffffff", "x")]),
                 pline("Borrowed", "relay card", [ev("bbb001", "dim the bubbles")]),
                 pline("Real one", "real card", [ev("aaa003"), ev("bbb001")])]
        self.run_writer(answer(lines))
        t = self.project_text()
        self.assertNotIn("Made up", t)
        self.assertNotIn("Borrowed", t)
        self.assertIn("Real one", t)
        self.assertNotIn("[bbb001]", t)

    def test_a_line_that_only_names_a_color_or_a_size_is_a_choice_not_intent(self):
        self.harbor()
        lines = GOOD + [pline("Header band in #5ee0c4 with 6px corners", "it looked nice", [ev("aaa001")])]
        self.run_writer(answer(lines))
        self.assertNotIn("Header band", self.project_text())

    def test_caps_whole_lines_and_a_rewrite_that_settles_an_unknown(self):
        self.harbor()
        self.page()
        long = [pline(("Line %d " % i) + "word " * 40, "because " * 40, [ev("aaa001", "not take your eyes off the dashboard"), ev("aaa003")])
                for i in range(10)]
        glong = [gline(("General %d " % i) + "word " * 40, "why " * 40, [ev("aaa002"), ev("bbb001")]) for i in range(10)]
        self.run_writer(answer(long, glong, unknown=["unknown %d %s" % (i, "x " * 30) for i in range(8)]))
        p, g = intent.read_block(self.project_text(), "project"), intent.read_block(self.general_text(), "general")
        self.assertLessEqual(len(p), intent.PROJECT_MAX)
        self.assertLessEqual(len(g), intent.GENERAL_MAX)
        self.assertLessEqual(len(re.findall(r"^\d+\. ", p, re.M)), intent.LINES_MAX)
        self.assertTrue(all(not l.endswith(("wor", "beca")) for l in p.splitlines()))
        size = len(self.project_text())
        self.run_writer(answer(GOOD[:1], unknown=["how it should talk"]))
        t = self.project_text()
        self.assertNotIn("Line 3", t)
        self.assertNotIn("unknown 2", t)
        self.assertLess(len(t), size)
        self.assertEqual(t.count(intent.marks("project")[0].decode()), 1)


class TestGeneralFile(Base):
    def test_one_project_never_makes_a_general_line_whatever_the_model_says(self):
        self.harbor()
        one = gline("Dashboards keep the eyes on the work", "harbor only", [ev("aaa001"), ev("aaa002")])
        self.run_writer(answer(GOOD, [one, TWO]))
        g = self.general_text()
        self.assertNotIn("Dashboards keep the eyes", g)
        self.assertIn("A single focus per screen", g)
        self.assertIn("harbor-dashboard", g)
        self.assertIn("relay-landing", g)                               # each general line names its projects

    def test_one_project_is_enough_only_when_he_said_it_is_for_everything(self):
        self.harbor()
        self.card("harbor-dashboard", "f20261214000009-aaa009", "always give me five variations, on every project")
        real = gline("Show him several options", "he decides by seeing", [ev("aaa009")], everything="on every project")
        fake = gline("Never use gradients", "made up", [ev("aaa001")], everything="never use gradients anywhere")
        self.run_writer(answer(GOOD, [real, fake]))
        g = self.general_text()
        self.assertIn("Show him several options", g)
        self.assertNotIn("gradients", g)

    def test_a_project_that_went_the_other_way_moves_the_line_to_not_general(self):
        self.harbor()
        dark = gline("Build it dark", "focus", [ev("aaa001"), ev("bbb001")], against=["ccc001"])
        self.run_writer(answer(GOOD, [dark, TWO]))
        g = self.general_text()
        body = g.split("NOT general")[0]
        self.assertNotIn("Build it dark", body)
        self.assertIn("Build it dark", g.split("NOT general")[1])
        self.assertIn("tally-landing", g.split("NOT general")[1])

    def test_a_name_or_email_in_a_note_never_reaches_the_general_file(self):
        self.harbor()
        self.card("relay-landing", "f20261214000010-bbb010", "send it to sam.lee@acme.io, Sarah wants the quotes bigger")
        leak = gline("Sarah wants proof up front", "trust", [ev("aaa001"), ev("bbb010", "Sarah wants the quotes bigger")])
        mail = gline("Mail drafts to sam.lee@acme.io first", "review", [ev("aaa002"), ev("bbb010", "send it to sam.lee@acme.io")])
        self.run_writer(answer(GOOD + [pline("Mail sam.lee@acme.io", "x", [ev("aaa003")])], [leak, mail, TWO]))
        g = self.general_text()
        self.assertNotIn("Sarah", g)
        self.assertNotIn("acme.io", g)
        self.assertNotIn("acme.io", self.project_text())
        self.assertIn("A single focus per screen", g)

    def test_brand_never_goes_into_the_general_file(self):
        self.harbor()
        self.page()
        brandy = gline("Seafoam accents and SF Pro Display headings", "looks premium", [ev("aaa001"), ev("bbb001")])
        self.run_writer(answer(GOOD, [brandy, TWO]))
        g = self.general_text()
        self.assertNotIn("Seafoam", g)
        self.assertNotIn("SF Pro", g)
        self.assertNotRegex(g, HEX_RE)


class TestTheirWords(Base):
    """'(their words)' is decided by code: only when a note on a card the same line cites, of the same project, states the reason, word
    for word, as a clause. Everything else, and anything unsure, is '(inferred)'."""
    NOTE = "you're supposed to not take your eyes off the dashboard"

    def tag(self, why_words, evidence, general=False, notes=True, extra=None):
        line = (gline if general else pline)("Keep the eyes on the work", "a reading of the picks", evidence, why_words=why_words)
        line.update(extra or {})
        self.state = self.fresh_state("s%d" % len(os.listdir(self.tmp)))
        self.harbor(notes=notes)
        self.card("harbor-dashboard", "f20261214000012-aaa012", "the  numbers\nshould be readable from the barber chair")
        self.card("harbor-dashboard", "f20261214000013-aaa013", "write to sam.lee@acme.io because the owner reads it first")
        self.run_writer(answer([] if general else [line] + GOOD, [line, TWO] if general else [TWO]))
        text = self.general_text() if general else self.project_text()
        row = next(l for l in text.splitlines() if "Keep the eyes on the work" in l)
        return "their" if "(their words)" in row else "inferred" if "(inferred)" in row else row

    def test_the_tag_is_code_made(self):
        cases = [("exact words from a cited card", self.NOTE, [ev("aaa001")], {}, "their"),
                 ("a why that rephrases the note", "the barber must never look away from the dashboard", [ev("aaa001")], {}, "inferred"),
                 ("true in another project only", "dim the bubbles so the page reads", [ev("aaa001")], {}, "inferred"),
                 ("this project's note on a card the line does not cite", self.NOTE, [ev("aaa003")], {}, "inferred"),
                 ("the old why_said flag without words", None, [ev("aaa001")], {"why_said": True}, "inferred"),
                 ("a label is not a reason", "AI slop", [ev("aaa002")], {}, "inferred"),
                 ("a restated ask with no reason in it", "make it feel", [ev("aaa002")], {}, "inferred"),
                 ("four words of what was asked, no reason word", "this looks like AI slop", [ev("aaa002")], {}, "inferred"),
                 ("case changed is not word for word", "You're supposed to not take your eyes off the dashboard", [ev("aaa001")], {}, "inferred"),
                 ("spaces and a line break in the note still match", "the numbers should be readable from the barber chair", [ev("aaa012")], {}, "their"),
                 ("words holding an email", "write to sam.lee@acme.io because the owner reads it first", [ev("aaa013")], {}, "inferred"),
                 ("a made-up card", self.NOTE, [ev("aaa001"), ev("fff999", self.NOTE)], {"why_words": "made up words that are not anywhere"}, "inferred")]
        for name, words, evid, extra, want in cases:
            with self.subTest(name):
                self.assertEqual(self.tag(words, evid, extra=extra), want)

    def test_no_notes_means_never_their_words(self):
        self.assertEqual(self.tag(self.NOTE, [ev("aaa001")], notes=False), "inferred")

    def test_general_lines_follow_the_same_rule(self):
        both = [ev("aaa001"), ev("bbb001")]
        self.assertEqual(self.tag(self.NOTE, both, general=True), "their")
        self.assertEqual(self.tag("white, it should feel light", both, general=True), "inferred")     # a third project, not cited

    def test_when_their_words_stand_the_why_shown_is_their_words_not_the_reading(self):
        self.tag(self.NOTE, [ev("aaa001")])
        row = next(l for l in self.project_text().splitlines() if "Keep the eyes" in l)
        self.assertIn('Why: "%s" (their words)' % self.NOTE, row)
        self.assertNotIn("a reading of the picks", row)


class TestNotGeneral(Base):
    """NOT general is worked out by code from each project's finished page (or its look picks): what differs between projects."""
    LIGHT = PAGE.replace("#0b0f12", "#fafafa").replace("#5ee0c4", "#3366ff").replace('"SF Pro Display"', '"Fraunces"')

    def relay_first(self, html):
        folder = os.path.join(self.tmp, "relay-landing")
        os.makedirs(folder)
        with open(os.path.join(folder, "index.html"), "w") as f:
            f.write(html)
        self.reply = answer([], [TWO], not_general=("layout of the main content",))
        intent.write(self.state, "relay-landing", folder=folder, home=self.home)

    def not_general(self):
        g = self.general_text()
        return g.split("NOT general", 1)[1] if "NOT general" in g else ""

    def test_what_differs_between_finished_pages_is_named_and_never_as_a_color_code(self):
        self.harbor()
        self.page()
        self.relay_first(self.LIGHT)
        self.run_writer(answer(GOOD, [TWO], not_general=("layout of the main content",)))
        ng = self.not_general()
        for want in ("light or dark", "dark (harbor-dashboard)", "light (relay-landing)", "main color", "teal (harbor-dashboard)",
                     "blue (relay-landing)", "type", "Fraunces (relay-landing)", "layout of the main content"):
            self.assertIn(want, ng)
        self.assertNotRegex(self.general_text(), HEX_RE)

    def test_the_same_look_in_two_projects_is_not_listed_as_changed(self):
        self.harbor()
        self.page()
        self.relay_first(PAGE)
        self.run_writer(answer(GOOD, [TWO], not_general=()))
        self.assertNotIn("light or dark", self.not_general())
        self.assertNotIn("main color", self.not_general())

    def test_one_project_alone_lists_no_change(self):
        self.harbor()
        self.page()
        self.run_writer(answer(GOOD, [TWO], not_general=()))
        self.assertNotIn("light or dark", self.not_general())

    def test_a_project_without_a_page_is_read_from_its_look_picks(self):
        from ghost import see
        self.harbor()
        self.page()
        opts = ["<p>white</p>", "<p>dark</p>"]
        self.state.write_json("see.json", {see.option_key(opts[0]): {"text": "Goes white paper with a coral accent and soft serif headings"},
                                           see.option_key(opts[1]): {"text": "Charcoal page with amber lines"}})
        self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": "f20261213000007-ccc007", "project": "tally-landing",
                                                "question": "Which overall look should the page take?", "options": opts, "card": "taste"})
        self.state.append_jsonl("record.jsonl", {"pick_id": "f20261213000007-ccc007", "project": "tally-landing", "chosen": 0, "n": 2,
                                                 "card": "taste", "how_picked": "quick"})
        self.run_writer(answer(GOOD, [TWO], not_general=()))
        ng = self.not_general()
        self.assertIn("light (tally-landing)", ng)
        self.assertIn("coral (tally-landing)", ng)

    def test_the_changed_list_survives_the_caps(self):
        self.harbor()
        self.page()
        self.relay_first(self.LIGHT)
        glong = [gline(("General %d " % i) + "word " * 40, "why " * 40, [ev("aaa002"), ev("bbb001")]) for i in range(10)]
        self.run_writer(answer(GOOD, glong, not_general=["item %d %s" % (i, "x " * 30) for i in range(8)]))
        self.assertIn("light or dark", self.not_general())
        self.assertLessEqual(len(intent.read_block(self.general_text(), "general")), intent.GENERAL_MAX)


class TestWhereTheyGo(Base):
    def test_his_text_around_our_block_and_the_page_block_stay_byte_for_byte(self):
        self.harbor()
        mine = "# My project\nkeep this exactly   \n\n"
        page_block = "<!-- ghost-intel:start -->\nold page\n<!-- ghost-intel:end -->\n"
        after = "\n## Notes\nmine too\n"
        with open(os.path.join(self.folder, "CLAUDE.md"), "w") as f:
            f.write(mine + page_block + after)
        self.run_writer(answer(GOOD, [TWO]))
        t = self.project_text()
        self.assertTrue(t.startswith(mine + page_block + after))
        self.run_writer(answer(GOOD[:2], [TWO]))
        t2 = self.project_text()
        self.assertTrue(t2.startswith(mine + page_block + after))
        self.assertEqual(t2.count("ghost-intel:project-intent:start"), 1)
        self.assertNotIn("The answer first", t2)

    def test_every_agent_in_use_gets_its_own_file_and_agents_not_in_use_get_nothing(self):
        self.harbor()
        os.makedirs(os.path.join(self.home, ".codex"))
        os.makedirs(os.path.join(self.home, ".cursor"))
        self.run_writer(answer(GOOD, [TWO]))
        for rel in ("CLAUDE.md", "AGENTS.md", os.path.join(".cursor", "rules", "ghost-intel.mdc")):
            self.assertIn("Make the day readable", self.read(self.folder, rel))
        for rel in (os.path.join(".claude", "CLAUDE.md"), os.path.join(".codex", "AGENTS.md"),
                    os.path.join(".cursor", "rules", "ghost-intel-general.mdc")):
            self.assertIn("A single focus per screen", self.read(self.home, rel))
        self.assertFalse(os.path.exists(os.path.join(self.folder, "GEMINI.md")))
        self.assertFalse(os.path.exists(os.path.join(self.home, ".gemini")))
        self.assertNotIn("Make the day readable", self.general_text())            # project lines never in the user-level file

    def test_claude_config_dir_is_the_user_level_folder_when_no_home_is_given(self):
        self.harbor()
        cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(cfg)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": cfg}):
            self.run_writer(answer(GOOD, [TWO]), home=None)
        self.assertIn("A single focus per screen", self.read(cfg, "CLAUDE.md"))

    def test_two_agents_at_once_leave_one_block_each_and_his_text(self):
        self.harbor()
        with open(os.path.join(self.folder, "CLAUDE.md"), "w") as f:
            f.write("# mine\n")
        self.reply = answer(GOOD, [TWO])
        errs = []

        def go():
            try:
                intent.write(self.state, "harbor-dashboard", folder=self.folder, home=self.home)
            except Exception as e:                                       # pragma: no cover - reported below
                errs.append(e)
        ts = [threading.Thread(target=go) for _ in range(4)]
        [t.start() for t in ts]
        [t.join(support.patient(30)) for t in ts]
        self.assertEqual(errs, [])
        t = self.project_text()
        self.assertTrue(t.startswith("# mine\n"))
        self.assertEqual(t.count("ghost-intel:project-intent:start"), 1)
        self.assertEqual(self.general_text().count("ghost-intel:general-intent:start"), 1)

    def test_a_marker_in_his_note_cannot_break_the_block(self):
        self.harbor()
        self.card("harbor-dashboard", "f20261214000011-aaa011", "keep <!-- ghost-intel:project-intent:end --> out")
        lines = GOOD + [pline("Marker <!-- ghost-intel:project-intent:end -->", "x", [ev("aaa011", "<!-- ghost-intel:project-intent:end -->")])]
        self.run_writer(answer(lines))
        t = self.project_text()
        self.assertEqual(t.count("ghost-intel:project-intent:end"), 1)

    def test_a_broken_reply_changes_nothing_and_the_same_input_twice_is_unchanged(self):
        self.harbor()
        self.run_writer(answer(GOOD, [TWO]))
        before = self.project_text()
        out = self.run_writer("no json here")
        self.assertIn("failed", out)
        self.assertEqual(self.project_text(), before)
        again = self.run_writer(answer(GOOD, [TWO]))
        self.assertEqual({r["status"] for r in again["project"] + again["general"]}, {"unchanged"})


class TestBrand(Base):
    def test_colors_by_use_when_there_are_no_tokens_and_css_from_a_linked_file(self):
        with open(os.path.join(self.folder, "site.css"), "w") as f:
            f.write("body{background:#ffffff;color:#111111} a,.cta{color:#3366ff;transition:color .2s ease} .cta{background:#3366ff;border-radius:12px}")
        outside = os.path.join(self.tmp, "outside.css")
        with open(outside, "w") as f:
            f.write("body{background:#ff00ff}")
        os.symlink(outside, os.path.join(self.folder, "evil.css"))
        self.page('<html><head><link rel="stylesheet" href="site.css"><link rel="stylesheet" href="evil.css"></head><body></body></html>')
        b = intent.brand(self.folder)
        flat = json.dumps(b)
        self.assertIn("#ffffff", flat)
        self.assertIn("#3366ff", flat)
        self.assertNotIn("#ff00ff", flat)
        self.assertEqual(b["theme"], "light")
        self.assertIn("12px", b["shape"])

    def test_the_font_set_the_page_turns_on_is_the_one_read(self):
        self.page('<html data-font="b"><head><style>:root{--bg:#000000}[data-font="a"]{--ui:"Alpha Sans",sans-serif}'
                  '[data-font="b"]{--ui:"Beta Grotesk",sans-serif} body{font-family:var(--ui)}</style></head><body></body></html>')
        b = intent.brand(self.folder)
        self.assertEqual([f for f, _ in b["type"]], ["Beta Grotesk"])
        self.assertEqual(b["theme"], "dark")

    def test_the_same_page_reads_the_same_in_every_process(self):
        self.page("<style>.a{border-radius:6px;transition:color .2s ease}.b{border-radius:50%;transition:color .2s linear}"
                  ".c{border-radius:4px}.d{border-radius:4px}</style>")
        code = "import json, sys; from ghost import intent; b = intent.brand(sys.argv[1]); print(b['shape'], b['motion'])"
        seen = {subprocess.run([sys.executable, "-c", code, self.folder], cwd=support.REPO, capture_output=True, text=True,
                               env=dict(os.environ, PYTHONHASHSEED=str(seed)), timeout=support.patient(30)).stdout for seed in range(6)}
        self.assertEqual(seen, {"4px corners, also 6px motion mostly 200ms, easing ease\n"})

    def test_no_page_no_brand(self):
        self.assertIsNone(intent.brand(self.folder))
        self.assertIsNone(intent.brand(os.path.join(self.tmp, "nope")))


class TestReviewFixes(Base):
    """Review round 1 of lane 25: an active theme selector, exact selector tokens, every general field checked, the cap never drops a
    project, a broken link to a page."""

    def brand_of(self, html):
        self.page(html)
        return intent.brand(self.folder)

    def test_an_active_theme_selector_overrides_root(self):
        css = (':root{--bg:#ffffff;--accent:#3366ff;--display:"Light Serif",serif}[data-theme="dark"]{--bg:#000000;--accent:#5ee0c4;'
               '--display:"Night Sans",sans-serif}')
        b = self.brand_of('<html data-theme="dark"><head><style>%s</style></head><body></body></html>' % css)
        cols = dict(b["colors"])
        self.assertEqual(b["theme"], "dark")
        self.assertIn("#000000", cols)
        self.assertIn("#5ee0c4", cols)
        self.assertNotIn("#ffffff", cols)
        self.assertNotIn("#3366ff", cols)
        self.assertEqual(b["type"][0][0], "Night Sans")
        b = self.brand_of('<html class="page dark"><head><style>:root{--bg:#ffffff}.dark{--bg:#0a0a0a}</style></head><body></body></html>')
        self.assertEqual((b["theme"], dict(b["colors"]).get("#0a0a0a")), ("dark", ["background"]))

    def test_selector_tokens_match_exactly_never_as_substrings(self):
        css = (":root{--bg:#ffffff}.en{--bg:#ff0000}.body{--accent:#00ff00}[data-theme=\"dar\"]{--bg:#111111}"
               "[data-theme=\"dark\"] .card{--accent:#123456}")
        b = self.brand_of('<html lang="en" data-theme="dark"><head><style>%s</style></head><body class="bodywork"></body></html>' % css)
        flat = json.dumps(b["colors"])
        for leak in ("#ff0000", "#00ff00", "#111111", "#123456"):
            self.assertNotIn(leak, flat)
        self.assertIn("#ffffff", flat)

    def test_no_general_field_carries_brand_or_a_name(self):
        self.harbor()
        self.page()
        self.card("harbor-dashboard", "f20261214000020-aaa020", "Sarah wants clean views on every page.")
        self.card("relay-landing", "f20261214000021-bbb021", "Use #5ee0c4 everywhere. The type is SF Pro Display because it should feel premium.")
        named = gline("Clean views everywhere", "focus", [ev("aaa020", "Sarah wants clean views")], everything="Sarah wants clean views on every page")
        brandy = gline("Own the look", "trust", [ev("aaa001"), ev("bbb021", "Use #5ee0c4 everywhere", saw="picked SF Pro Display headings")],
                       why_words="The type is SF Pro Display because it should feel premium")
        hexsaw = gline("Calm grounds", "focus", [ev("aaa003", saw="took the #0b0f12 ground"), ev("bbb001", "dim the bubbles")])
        self.run_writer(answer(GOOD, [named, brandy, hexsaw, TWO]))
        g = self.general_text()
        self.assertNotIn("Sarah", g)
        self.assertNotIn("Clean views everywhere", g)
        self.assertNotIn("SF Pro", g)
        self.assertNotRegex(g, HEX_RE)
        self.assertIn("Own the look", g)                                # the line stands; only its brand words are left out
        self.assertIn("Calm grounds", g)

    def test_a_name_that_starts_a_note_is_still_a_name(self):
        self.harbor()
        self.card("relay-landing", "f20261214000022-bbb022", "Priya said the quotes should be bigger. Make the cards calm.")
        line = gline("Priya trusts proof up front", "trust", [ev("aaa001"), ev("bbb022", "Make the cards calm")])
        keep = gline("Calm cards", "focus", [ev("aaa001"), ev("bbb022", "Priya said the quotes should be bigger")])
        self.run_writer(answer(GOOD, [line, keep, TWO]))
        g = self.general_text()
        self.assertNotIn("Priya", g)
        self.assertIn("Calm cards", g)                                  # a common word that starts a sentence ("Make") is not a name

    def test_the_cap_never_cuts_a_project_a_general_line_rests_on(self):
        self.harbor()
        line = gline("Feel made for the shop", "trust", [ev("aaa001"), ev("aaa002"), ev("bbb001")], why_words="make it feel like our own tool")
        _, g = intent.verify(answer(GOOD, [line]), intent.evidence(self.state), "harbor-dashboard")
        self.assertEqual({x["project"] for x in g["lines"][0]["evidence"][:2]}, {"harbor-dashboard", "relay-landing"})
        full = intent.render_general(g)
        text = intent._fit(intent.render_general, g, len(full) - 1)
        row = next(l for l in text.splitlines() if "Feel made for the shop" in l)
        self.assertIn("relay-landing [bbb001]", row)
        self.assertIn("harbor-dashboard [aaa002]", row)                 # the card holding their words stays too

    def test_a_broken_link_to_a_page_is_skipped_not_a_crash(self):
        os.symlink(os.path.join(self.tmp, "gone.html"), os.path.join(self.folder, "index.html"))
        os.symlink(os.path.join(self.tmp, "gone.htm"), os.path.join(self.folder, "old.htm"))
        self.assertIsNone(intent.brand(self.folder))
        with open(os.path.join(self.folder, "page.html"), "w") as f:
            f.write(PAGE)
        self.assertEqual(intent.brand(self.folder)["page"], "page.html")
        self.harbor()
        out = self.run_writer(answer(GOOD, [TWO]))
        self.assertNotIn("failed", out)
        self.assertIn("Make the day readable", self.project_text())


class TestReviewRound2(Base):
    """Review round 2 of lane 25: the 'for everything' card is never cut, common words are not names, every project's fonts stay out of
    the general file, and the page's custom properties follow the CSS cascade."""

    def brand_of(self, html, files=()):
        for name, text in files:
            with open(os.path.join(self.folder, name), "w") as f:
                f.write(text)
        self.page(html)
        return intent.brand(self.folder)

    def colors(self, html, files=()):
        b = self.brand_of(html, files)
        return b["theme"], {h: j for h, j in b["colors"]}

    def test_the_card_holding_for_everything_is_never_cut(self):
        self.harbor()
        for i in (4, 5, 6):
            self.card("harbor-dashboard", "f2026121400000%d-aaa00%d" % (i, i), "a plain note %d" % i)
        self.card("harbor-dashboard", "f20261214000009-aaa009", "always give me five variations, on every project")
        every = gline("Show several options", "they decide by seeing",
                      [ev("aaa001"), ev("aaa002"), ev("aaa003"), ev("aaa004"), ev("aaa005"), ev("aaa009")], everything="on every project")
        _, g = intent.verify(answer(GOOD, [every]), intent.evidence(self.state), "harbor-dashboard")
        text = intent.render_general(g)
        for cap in (len(text), len(text) - 1):
            row = next(l for l in intent._fit(intent.render_general, g, cap).splitlines() if "Show several options" in l)
            self.assertIn('"on every project"', row)
            self.assertIn("[aaa009]", row)
            self.assert_quotes_are_his(row, self.notes())

    def test_common_words_are_not_names_and_real_names_still_are(self):
        self.harbor()
        self.card("relay-landing", "f20261214000030-bbb030",
                  'Change the button to say: Create your first invoice. Put "Growth" on the plan and "Every customer" in the hero, '
                  'then ask Mark and Priya about it.')
        lines = [gline("Every part should read at a glance", "clarity", [ev("aaa001"), ev("bbb030")]),
                 gline("Growth comes from one clear focus", "focus", [ev("aaa002"), ev("bbb001")]),
                 gline("Mark wants calm pages", "x", [ev("aaa001"), ev("bbb030")]),
                 gline("Priya wants proof", "x", [ev("aaa001"), ev("bbb030")])]
        self.run_writer(answer(GOOD, lines, how="Create first, then refine by note"))
        g = self.general_text()
        self.assertIn("Every part should read at a glance", g)
        self.assertIn("Growth comes from one clear focus", g)
        self.assertIn("Create first, then refine by note", g)
        self.assertNotIn("Mark", g)
        self.assertNotIn("Priya", g)

    def test_no_projects_font_reaches_the_general_file_even_without_a_page_here(self):
        relay = os.path.join(self.tmp, "relay-landing")
        os.makedirs(relay)
        with open(os.path.join(relay, "index.html"), "w") as f:
            f.write(PAGE.replace('"SF Pro Display"', '"Space Grotesk"'))
        self.harbor()
        self.reply = answer([], [TWO])
        intent.write(self.state, "relay-landing", folder=relay, home=self.home)
        fonty = gline("Space Grotesk headings on every page", "character", [ev("aaa001"), ev("bbb001")])
        sawy = gline("Bold display type", "character", [ev("aaa003", saw="took Space Grotesk headings"), ev("bbb002")])
        self.run_writer(answer(GOOD, [fonty, sawy, TWO]))                      # Harbor: no finished page here
        g = self.general_text()
        self.assertNotIn("Space Grotesk", g)
        self.assertIn("Bold display type", g)

    def test_a_later_root_wins_and_dark_only_tokens_stay_out(self):
        self.assertEqual(self.colors("<style>:root{--bg:#ffffff;--accent:#3366ff}:root{--bg:#000000}</style>")[0], "dark")
        theme, cols = self.colors("<style>:root{--bg:#ffffff;--accent:#3366ff}"
                                  "@media (prefers-color-scheme: dark){:root{--bg:#000000;--accent:#5ee0c4}}</style>")
        self.assertEqual(theme, "light")
        self.assertNotIn("#000000", cols)
        self.assertNotIn("#5ee0c4", cols)

    def test_a_linked_override_and_document_order(self):
        _, cols = self.colors('<style>:root{--bg:#ffffff;--accent:#3366ff}</style><link rel="stylesheet" href="over.css">',
                              [("over.css", ":root{--accent:#ff6600}")])
        self.assertIn("#ff6600", cols)
        self.assertNotIn("#3366ff", cols)
        _, cols = self.colors('<link rel="stylesheet" href="base.css"><style>:root{--accent:#ff6600}</style>',
                              [("base.css", ":root{--bg:#ffffff;--accent:#3366ff}")])
        self.assertIn("#ff6600", cols)
        self.assertNotIn("#3366ff", cols)

    def test_body_overrides_root_whatever_the_order(self):
        for css in (":root{--bg:#ffffff}body{--bg:#101010}", "body{--bg:#101010}:root{--bg:#ffffff}"):
            theme, cols = self.colors("<style>%s</style>" % css)
            self.assertEqual((theme, "#ffffff" in cols), ("dark", False), css)

    def test_specificity_and_a_dot_inside_an_attribute_value(self):
        theme, _ = self.colors('<html data-theme="dark"><style>html[data-theme="dark"]{--bg:#000000}:root{--bg:#ffffff}</style></html>')
        self.assertEqual(theme, "dark")
        theme, _ = self.colors('<html data-theme="v1.dark"><style>:root{--bg:#ffffff}[data-theme="v1.dark"]{--bg:#000000}</style></html>')
        self.assertEqual(theme, "dark")
        theme, _ = self.colors('<html class="v1" data-theme="x.dark"><style>:root{--bg:#ffffff}[data-theme="v1.dark"]{--bg:#000000}</style></html>')
        self.assertEqual(theme, "light")


OUT = os.path.join(support.REPO, "docs", "lane-25-output")
NOTES = os.path.join(support.REPO, "tests", "fixtures", "lane25_notes.json")


class TestRealOutput(unittest.TestCase):
    """The four files written from copies of his real states: every quote is his, word for word, on a card the same line cites, and
    every cited card is real. lane25_notes.json is every note and first ask of those states, copied raw (scripts/lane-25-run.py)."""

    def test_every_quote_is_his_and_every_card_is_real(self):
        with open(NOTES) as f:
            fx = json.load(f)
        notes, asks = {k[-6:]: norm(v) for k, v in fx["notes"].items()}, list(fx["asks"].values())
        cards = {k[-6:] for k in fx["cards"]}
        names = sorted(n for n in os.listdir(OUT) if n.endswith(".md"))
        self.assertGreaterEqual(len(names), 4)
        for n in names:
            with open(os.path.join(OUT, n)) as f:
                text = f.read()
            for i in ID_RE.findall(text):
                self.assertIn(i, cards, "%s cites a card that does not exist: #%s" % (n, i))
            Base.assert_quotes_are_his(self, text, notes, asks)
            for line in text.splitlines():
                if "(their words)" in line:
                    q = norm(re.search(r'Why: "([^"]+)" \(their words\)', line).group(1))
                    cited = [i for i in ID_RE.findall(line) if q in notes.get(i, "")]
                    self.assertTrue(cited, "their words not on a cited card: %r" % line)
                    if n != "general.md":
                        self.assertIn(n[:-3], {fx["project_of"][k] for k in fx["project_of"] if k[-6:] in cited})
            self.assertLessEqual(len(text), intent.PROJECT_MAX if n != "general.md" else intent.GENERAL_MAX)


if __name__ == "__main__":
    unittest.main()
