"""Lane 20a: a reference library, so the first draft starts from bold, different directions instead of one thin page.
ghost/refs.py and bin/ghost-refs: list (fit, spread, ranked for this person, --bolder-than) and picked (learn from a choice).
No model call, no window: only card files in temp folders."""
import io, json, os, re, subprocess, unittest
from tests.support import patient
from contextlib import redirect_stderr, redirect_stdout

from tests.support import REPO, HermeticCase
from ghost import refs

BIN = os.path.join(REPO, "bin", "ghost-refs")
BUILTIN = os.path.join(REPO, "refs")
SKILL = os.path.join(REPO, "skills", "ghost-intel", "SKILL.md")


def card(folder, cid, kind="landing", tags=(), source="test", picture=None, body=None, raw=None):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, cid + ".md"), "w") as f:
        if raw is not None:
            f.write(raw)
        else:
            f.write("---\nid: %s\nkind: %s            # a comment\nsource: %s\ntags: [%s]\n---\n" % (cid, kind, source, ", ".join(tags)))
            f.write(body or "Layout: a.\nType: b.\nColor: c #112233.\nMotion: none seen.\nWhy it is good: e.\n")
    if picture:
        with open(os.path.join(folder, cid + "." + picture), "wb") as f:
            f.write(b"\x89PNG fake")


class RefsCase(HermeticCase):
    def setUp(self):
        super().setUp()
        self.lib = os.path.join(self.tmp, "lib")
        self.state = os.path.join(self.tmp, "ghost_state")
        os.environ["GHOST_REFS"] = self.lib
        self.only = mock_builtin(self, os.path.join(self.tmp, "no-builtin"))   # the repo's own cards stay out unless a test wants them

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = refs.main(list(argv) + ["--state", self.state])
        return code, (json.loads(out.getvalue()) if out.getvalue().strip() else None), err.getvalue()

    def ids(self, *argv):
        code, out, err = self.run_main("list", "--project", "p", *argv)
        self.assertEqual(code, 0, err)
        return [r["id"] for r in out["refs"]]


def mock_builtin(case, folder):
    from unittest import mock
    p = mock.patch.object(refs, "BUILTIN", folder)
    p.start()
    case.addCleanup(p.stop)
    return folder


class TestList(RefsCase):
    def test_nothing_found_is_empty_and_exit_0(self):
        code, out, err = self.run_main("list", "--project", "p")
        self.assertEqual((code, out), (0, {"refs": [], "total": 0, "playbook": None, "premium": None}))

    def test_fit_kind_first_then_tags(self):
        card(self.lib, "dash-dark", "dashboard", ["dark", "dense"])
        card(self.lib, "land-light", "landing", ["light", "serif"])
        card(self.lib, "land-dark", "landing", ["dark", "dense", "mono"])
        card(self.lib, "land-other", "landing", ["playful", "warm"])
        code, out, err = self.run_main("list", "--project", "p", "--kind", "landing", "--tags", "dark", "dense", "--n", "1")
        self.assertEqual([r["id"] for r in out["refs"]], ["land-dark"])
        self.assertEqual(out["total"], 3)                                  # three landing cards fit the kind
        self.assertNotIn("dash-dark", self.ids("--kind", "landing", "--n", "5"))

    def test_output_shape_and_picture(self):
        card(self.lib, "one", "landing", ["a"], picture="webp")
        card(self.lib, "two", "landing", ["b"])                             # a card with no picture is fine
        code, out, err = self.run_main("list", "--project", "p", "--n", "5")
        by = {r["id"]: r for r in out["refs"]}
        self.assertEqual(set(by["one"]), {"id", "kind", "source", "tags", "domain", "card", "picture"})
        self.assertEqual(by["one"]["picture"], os.path.join(os.path.realpath(self.lib), "one.webp"))
        self.assertTrue(os.path.isabs(by["one"]["picture"]))
        self.assertIsNone(by["two"]["picture"])
        self.assertEqual(by["one"]["card"].splitlines()[0], "Layout: a.")
        self.assertIn("#112233", by["one"]["card"])                        # a hex color in the body is not cut as a comment
        self.assertEqual(len(by["one"]["card"].splitlines()), 5)
        self.assertEqual(by["one"]["kind"], "landing")                     # the "# a comment" after kind is dropped

    def test_a_wrapped_line_joins_its_field(self):
        card(self.lib, "wrap", "landing", ["a"], body="Layout: a.\nType: b.\nColor: c.\nMotion: d.\nWhy it is good: one\nand two.\n")
        code, out, err = self.run_main("list", "--project", "p")
        self.assertEqual(out["refs"][0]["card"].splitlines()[4], "Why it is good: one and two.")

    def test_spread_never_three_that_share_most_tags(self):
        for i in range(4):
            card(self.lib, "dark-%d" % i, "landing", ["dark", "dense", "mono", "tech", "x%d" % i])
        card(self.lib, "paper", "landing", ["light", "serif", "calm"])
        card(self.lib, "poster", "landing", ["loud", "big-type", "flat"])
        got = self.ids("--kind", "landing", "--tags", "dark", "dense", "mono", "--n", "3")
        self.assertEqual(got[0], "dark-0")                                 # the best fit leads (ties by id)
        self.assertEqual(sorted(got[1:]), ["paper", "poster"])            # then far-apart ones, not three near twins

    def test_two_that_share_most_of_their_tags_are_kept_apart(self):
        # found by hand in the 24-card library: two cards sharing 4 of 6 tags both came back (Jaccard said exactly 0.5)
        card(self.lib, "a1", "landing", ["dark", "dense", "cards", "grid", "sans", "technical"])
        card(self.lib, "a2", "landing", ["dark", "dense", "bento", "grid", "colorful", "technical"])
        card(self.lib, "b", "landing", ["dark", "photo", "serif"])
        card(self.lib, "c", "landing", ["dense", "playful"])
        self.assertEqual(self.ids("--tags", "dark", "dense", "--n", "3"), ["a1", "b", "c"])

    def test_spread_fills_when_only_twins_are_left(self):
        for i in range(3):
            card(self.lib, "t%d" % i, "landing", ["dark", "dense", "mono"])
        self.assertEqual(len(self.ids("--n", "3")), 3)

    def test_bad_cards_are_skipped_with_a_warning(self):
        card(self.lib, "good", "landing", ["a"])
        card(self.lib, "nofront", raw="just some words\n")
        card(self.lib, "nokind", raw="---\nid: nokind\ntags: [a]\n---\nLayout: a\nType: b\nColor: c\nMotion: d\nWhy it is good: e\n")
        card(self.lib, "badkind", "spaceship", ["a"])
        card(self.lib, "short", "landing", ["a"], body="Layout: only one line\n")
        with open(os.path.join(self.lib, "binary.md"), "wb") as f:
            f.write(b"\xff\xfe\x00garbage")
        code, out, err = self.run_main("list", "--project", "p", "--n", "9")
        self.assertEqual(code, 0)
        self.assertEqual([r["id"] for r in out["refs"]], ["good"])
        for name in ("nofront", "nokind", "badkind", "short", "binary"):
            self.assertIn(name, err)

    def test_three_libraries_merged_first_one_wins_a_shared_id(self):
        env_lib, own, built = self.lib, os.path.join(self.tmp, "home", ".vantis", "refs"), os.path.join(self.tmp, "built")
        mock_builtin(self, built)
        card(env_lib, "same", "landing", ["from-env"])
        card(own, "same", "landing", ["from-own"])
        card(own, "mine", "landing", ["own"])
        card(built, "ours", "landing", ["built"])
        code, out, err = self.run_main("list", "--project", "p", "--n", "9")
        by = {r["id"]: r for r in out["refs"]}
        self.assertEqual(set(by), {"same", "mine", "ours"})
        self.assertEqual(by["same"]["tags"], ["from-env"])
        self.assertEqual(out["total"], 3)

    def test_no_env_library_is_fine(self):
        del os.environ["GHOST_REFS"]
        card(os.path.join(self.tmp, "home", ".vantis", "refs"), "mine", "landing", ["a"])
        self.assertEqual(self.ids(), ["mine"])

    def test_bolder_than_same_kind_fewest_shared_tags(self):
        card(self.lib, "base", "landing", ["dark", "dense", "mono", "tech"])
        card(self.lib, "near", "landing", ["dark", "dense", "mono"])
        card(self.lib, "half", "landing", ["dark", "serif"])
        card(self.lib, "far", "landing", ["light", "serif", "calm"])
        card(self.lib, "far-dash", "dashboard", ["light", "airy"])
        self.assertEqual(self.ids("--bolder-than", "base", "--n", "2"), ["far", "half"])
        self.assertNotIn("base", self.ids("--bolder-than", "base", "--n", "9"))
        self.assertNotIn("far-dash", self.ids("--bolder-than", "base", "--n", "9"))

    def test_bolder_than_an_unknown_id_fails_cleanly(self):
        card(self.lib, "base", "landing", ["dark"])
        code, out, err = self.run_main("list", "--project", "p", "--bolder-than", "nope")
        self.assertNotEqual(code, 0)
        self.assertIsNone(out)
        self.assertIn("nope", err)


def domain_card(folder, cid, kind, tags, domain):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, cid + ".md"), "w") as f:
        f.write("---\nid: %s\nkind: %s\nsource: t\ntags: [%s]\ndomain: [%s]\n---\n" % (cid, kind, ", ".join(tags), ", ".join(domain)))
        f.write("Layout: a.\nType: b.\nColor: c.\nMotion: d.\nWhy it is good: e.\n")


def playbook(folder, name, lines):
    os.makedirs(os.path.join(folder, "playbooks"), exist_ok=True)
    with open(os.path.join(folder, "playbooks", name + ".md"), "w") as f:
        f.write("\n".join(lines) + "\n")


class TestDomain(RefsCase):
    def setUp(self):
        super().setUp()
        domain_card(self.lib, "money-calm", "dashboard", ["light"], ["finance", "invoicing"])
        domain_card(self.lib, "ads-wall", "dashboard", ["dark", "dense"], ["ads", "analytics"])
        domain_card(self.lib, "plain-dark", "dashboard", ["dark", "dense", "mono"], [])
        domain_card(self.lib, "money-site", "landing", ["dark", "dense"], ["finance"])

    def test_domain_ranks_above_tags_below_kind(self):
        code, out, err = self.run_main("list", "--project", "p", "--kind", "dashboard", "--domain", "finance",
                                       "--tags", "dark", "dense", "mono", "--n", "3")
        got = [r["id"] for r in out["refs"]]
        self.assertEqual(got[0], "money-calm")                            # a domain match beats a 3-tag match
        self.assertNotIn("money-site", got)                               # but never beats the kind
        self.assertNotIn("note", out)
        self.assertEqual(out["refs"][0]["domain"], ["finance", "invoicing"])

    def test_no_domain_match_falls_back_and_says_so(self):
        code, out, err = self.run_main("list", "--project", "p", "--kind", "dashboard", "--domain", "health",
                                       "--tags", "dark", "dense", "mono", "--n", "1")
        self.assertEqual(code, 0)
        self.assertEqual([r["id"] for r in out["refs"]], ["plain-dark"])
        self.assertIn("health", out["note"])

    def test_a_card_without_domain_is_fine(self):
        card(self.lib, "old-style", "dashboard", ["x"])
        code, out, err = self.run_main("list", "--project", "p", "--kind", "dashboard", "--n", "9")
        self.assertEqual({r["id"]: r["domain"] for r in out["refs"]}["old-style"], [])

    def test_domains_command_counts_kinds_and_domains(self):
        code, out, err = self.run_main("domains")
        self.assertEqual(code, 0, err)
        self.assertEqual(out["kinds"]["dashboard"]["cards"], 3)
        self.assertEqual(out["kinds"]["dashboard"]["domains"], {"finance": 1, "invoicing": 1, "ads": 1, "analytics": 1})
        self.assertEqual(out["kinds"]["landing"], {"cards": 1, "domains": {"finance": 1}})
        self.assertEqual(out["domains"]["finance"], 2)
        self.assertEqual(out["cards"], 4)


class TestPlaybooks(RefsCase):
    def setUp(self):
        super().setUp()
        domain_card(self.lib, "d1", "dashboard", ["a"], ["finance"])

    def list_(self, *argv):
        code, out, err = self.run_main("list", "--project", "p", *argv)
        self.assertEqual(code, 0, err)
        return out, err

    def test_kind_domain_playbook_first_then_kind(self):
        playbook(self.lib, "dashboard", ["general dashboards"])
        playbook(self.lib, "dashboard-finance", ["money dashboards"])
        self.assertEqual(self.list_("--kind", "dashboard", "--domain", "finance")[0]["playbook"].strip(), "money dashboards")
        self.assertEqual(self.list_("--kind", "dashboard", "--domain", "ads")[0]["playbook"].strip(), "general dashboards")
        self.assertEqual(self.list_("--kind", "dashboard")[0]["playbook"].strip(), "general dashboards")

    def test_no_playbook_is_null(self):
        self.assertIsNone(self.list_("--kind", "dashboard")[0]["playbook"])
        self.assertIsNone(self.list_()[0]["playbook"])                    # no kind, no playbook

    def test_a_long_playbook_is_cut_to_60_lines_with_a_warning(self):
        playbook(self.lib, "dashboard", ["line %d" % i for i in range(100)])
        out, err = self.list_("--kind", "dashboard")
        self.assertEqual(len(out["playbook"].splitlines()), refs.PLAYBOOK_LINES)
        self.assertIn("60", err)

    def test_the_first_library_wins_and_another_library_is_used_when_the_first_has_none(self):
        own = os.path.join(self.tmp, "home", ".vantis", "refs")
        playbook(own, "dashboard", ["own one"])
        self.assertEqual(self.list_("--kind", "dashboard")[0]["playbook"].strip(), "own one")
        playbook(self.lib, "dashboard", ["env one"])
        self.assertEqual(self.list_("--kind", "dashboard")[0]["playbook"].strip(), "env one")

    def test_bolder_than_uses_the_base_kind(self):
        playbook(self.lib, "dashboard", ["general dashboards"])
        domain_card(self.lib, "d2", "dashboard", ["b"], [])
        self.assertEqual(self.list_("--bolder-than", "d1")[0]["playbook"].strip(), "general dashboards")

    def test_built_in_playbooks(self):
        for kind in ("landing", "dashboard", "app"):
            with self.subTest(kind):
                path = os.path.join(BUILTIN, "playbooks", kind + ".md")
                with open(path, encoding="utf-8") as f:
                    lines = f.read().splitlines()
                self.assertTrue(20 <= len(lines) <= refs.PLAYBOOK_LINES, len(lines))
                self.assertIn("school", "\n".join(lines).lower())


class TestPicked(RefsCase):
    def setUp(self):
        super().setUp()
        for cid, tags in (("aa", ["x1"]), ("bb", ["x2"]), ("cc", ["x3"]), ("dd", ["x4"])):
            card(self.lib, cid, "landing", tags)

    def pick(self, *argv):
        code, out, err = self.run_main("picked", "--project", "p", *argv)
        self.assertEqual(code, 0, err)
        return out

    def test_ranking_moves_after_picked(self):
        self.assertEqual(self.ids("--n", "1"), ["aa"])                     # no history: ties by id
        self.pick("--shown", "aa", "bb", "cc", "--chosen", "cc")
        self.assertEqual(self.ids("--n", "1"), ["cc"])
        w = json.load(open(os.path.join(self.state, "refs.json")))["weights"]
        self.assertGreater(w["cc"], 0)
        self.assertLess(w["aa"], 0)
        self.assertLess(w["bb"], 0)
        self.assertGreater(w["cc"], -w["aa"])                             # chosen goes up more than a pass-over goes down

    def test_near_miss_goes_up_a_little(self):
        self.pick("--shown", "aa", "bb", "cc", "--chosen", "cc", "--near-miss", "bb")
        w = json.load(open(os.path.join(self.state, "refs.json")))["weights"]
        self.assertGreater(w["bb"], 0)
        self.assertLess(w["bb"], w["cc"])
        self.assertEqual(self.ids("--n", "4")[:2], ["cc", "bb"])

    def test_none_lowers_all_shown(self):
        self.pick("--shown", "aa", "bb", "--chosen", "none")
        w = json.load(open(os.path.join(self.state, "refs.json")))["weights"]
        self.assertLess(w["aa"], 0)
        self.assertLess(w["bb"], 0)
        self.assertEqual(self.ids("--n", "2"), ["cc", "dd"])

    def test_weights_stay_bounded(self):
        for _ in range(200):
            self.pick("--shown", "aa", "bb", "--chosen", "aa")
        data = json.load(open(os.path.join(self.state, "refs.json")))
        self.assertLessEqual(data["weights"]["aa"], refs.CAP)
        self.assertGreaterEqual(data["weights"]["bb"], -refs.CAP)
        self.assertLessEqual(len(data.get("recent", [])), refs.RECENT)
        for i in range(refs.MAX_IDS + 50):
            self.pick("--shown", "z%d" % i, "--chosen", "z%d" % i)
        self.assertLessEqual(len(json.load(open(os.path.join(self.state, "refs.json")))["weights"]), refs.MAX_IDS)

    def test_a_broken_weights_file_does_not_crash(self):
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, "refs.json"), "w") as f:
            f.write("{not json")
        self.assertEqual(len(self.ids("--n", "4")), 4)
        self.pick("--shown", "aa", "--chosen", "aa")


class TestTheCommand(RefsCase):
    def test_bin_works_from_another_folder(self):
        card(self.lib, "one", "landing", ["a"])
        env = dict(os.environ)
        p = subprocess.run([BIN, "list", "--project", "p", "--tags", "a", "--state", self.state], cwd=self.tmp, env=env,
                           capture_output=True, text=True, timeout=patient(60))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["refs"][0]["id"], "one")
        p = subprocess.run([BIN, "picked", "--project", "p", "--shown", "one", "--chosen", "one", "--state", self.state], cwd=self.tmp,
                           env=env, capture_output=True, text=True, timeout=patient(60))
        self.assertEqual(p.returncode, 0, p.stderr)


class TestTheBuiltInCards(unittest.TestCase):
    """The 14 first directions (lane 20a) stay as they were; the whole library (lane 20d) is checked in test_refs_library."""
    FIRST = ("bento-pastel", "brutalist-grid", "control-room", "gallery-noir", "ledger-paper", "night-terminal", "one-number-focus",
             "poster-type", "pro-workbench", "soft-glass-aurora", "sunday-sketchbook", "swiss-signal", "warm-companion",
             "warm-paper-editorial")

    def setUp(self):
        self.all, self.warnings = refs.load_library(BUILTIN)
        self.cards = [c for c in self.all if c["id"] in self.FIRST]

    def test_every_card_parses_and_the_first_fourteen_are_there(self):
        self.assertEqual(self.warnings, [])
        self.assertEqual(sorted(c["id"] for c in self.cards), sorted(self.FIRST))
        files = sorted(f for f in os.listdir(BUILTIN) if not f.startswith(".") and f != "playbooks")
        self.assertEqual(len(files), len(self.all))                       # text cards only: no pictures, nothing else
        self.assertTrue(all(f.endswith(".md") for f in files))

    def test_kinds_and_source(self):
        kinds = [c["kind"] for c in self.cards]
        self.assertEqual((kinds.count("landing"), kinds.count("dashboard"), kinds.count("app")), (8, 4, 2))
        self.assertTrue(all(c["source"] == "ghost-intel" for c in self.all))
        self.assertTrue(all(c["picture"] is None for c in self.all))

    def test_no_two_share_more_than_half_their_tags(self):
        for i, a in enumerate(self.cards):
            for b in self.cards[i + 1:]:
                shared = len(set(a["tags"]) & set(b["tags"]))
                with self.subTest(a=a["id"], b=b["id"]):
                    self.assertLessEqual(shared * 2, min(len(a["tags"]), len(b["tags"])))

    def test_each_card_is_a_concrete_recipe(self):
        for c in self.all:
            with self.subTest(c["id"]):
                lines = c["card"].splitlines()
                self.assertEqual([l.split(":")[0] for l in lines], ["Layout", "Type", "Color", "Motion", "Why it is good"])
                self.assertRegex(c["card"], r"#[0-9a-fA-F]{6}")          # a specific palette
                self.assertNotIn("none seen", lines[3])                   # our own directions name a motion idea
                self.assertGreaterEqual(len(c["tags"]), 4)


class TestTheSkill(unittest.TestCase):
    def setUp(self):
        with open(SKILL, encoding="utf-8") as f:
            self.text = re.sub(r"\s+", " ", f.read())

    def test_the_starving_rules_are_gone(self):
        for phrase in ("within 2 minutes", "Get the first card up fast", "ONE page plus a switch", "Options differ only in the part",
                       "Add nothing the person did not ask for", "No polish pass", "no polish pass"):
            with self.subTest(phrase):
                self.assertNotIn(phrase, self.text)

    def test_the_kept_rules_stay(self):
        for phrase in ("Use the Edit and Write tools for every file change", "Work in the project folder",
                       "at most ONE screenshot per change", "no phone-width work unless"):
            with self.subTest(phrase):
                self.assertIn(phrase, self.text)

    def test_the_new_first_step(self):
        for phrase in ("ghost-refs list", "three clearly different whole directions", "ghost-refs picked", "--bolder-than",
                       "never copy a reference's text, logo or pictures", "at a glance", "named after its direction",
                       "--domain", "read the playbook"):
            with self.subTest(phrase):
                self.assertIn(phrase, self.text)
        self.assertLess(self.text.index("ghost-refs list"), self.text.index("ghost-fork plan"))

    def test_the_person_can_always_just_say_it(self):
        self.assertIn("just say what they want in the terminal", self.text)


if __name__ == "__main__":
    unittest.main()
