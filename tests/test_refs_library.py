"""Lane 20d: the shipped reference library. Every card in refs/ is a text recipe in our own words that any model can read: it
parses, names no site, handle or person, has a unique id and a sensible domain, and the main kind + domain asks return three
directions that really differ. Playbooks exist for every kind + domain pair with 4 or more cards.
No model call, no window, no network."""
import json, os, re, subprocess, unittest
from tests.support import patient

from tests.support import REPO, HermeticCase
from ghost import refs

BIN = os.path.join(REPO, "bin", "ghost-refs")
BUILTIN = os.path.join(REPO, "refs")
BOOKS = os.path.join(BUILTIN, "playbooks")
DOMAINS = {"finance", "ads", "analytics", "health", "devtools", "ecommerce", "crm", "education", "productivity", "media", "ai",
           "agency", "other"}
FIRST_ONLY_DOMAINS = {"invoicing"}          # one of the 14 first cards (lane 20a) uses it; new cards keep to DOMAINS
# the tags the 14 first cards use, plus the few a library of looks needs that they did not
EXTRA_TAGS = {"dither", "3d", "product-shot", "split", "centered",
              # lane 20f: the newer references need a few more words for what they are made of
              "halftone", "grain", "mascot", "diagram", "glow", "pixel", "collage", "isometric", "wordmark", "motion"}
SKILL = os.path.join(REPO, "skills", "ghost-intel", "SKILL.md")
# a reader of the private collection can point this at it, so the leak check also looks for its names (read before the
# hermetic tests clear the environment)
PRIVATE = os.environ.get("GHOST_PRIVATE_REFS", "")

BANNED = [
    (re.compile(r"http", re.I), "a link"),
    (re.compile(r"\.(com|io|ai|app|dev|co|so)\b", re.I), "a web address"),
    (re.compile(r"@\w"), "an @ handle"),
    (re.compile(r"\bowner\b|\bhe calls\b|\bshe calls\b", re.I), "a person's words"),
]


def texts():
    """Every shipped text file of the library: cards and playbooks, as (path, text)."""
    out = []
    for folder in (BUILTIN, BOOKS):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".md"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    out.append((os.path.join(folder, name), f.read()))
    return out


class TestTheLibrary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards, cls.warnings = refs.load_library(BUILTIN)
        cls.first = [c for c in cls.cards if c["id"] in FIRST]
        cls.vocab = {t for c in cls.first for t in c["tags"]} | EXTRA_TAGS

    def test_every_card_parses_and_there_are_many(self):
        self.assertEqual(self.warnings, [])
        self.assertGreaterEqual(len(self.cards) - len(FIRST), 70)
        for kind in refs.KINDS:
            if kind != "onboarding":
                self.assertGreaterEqual(sum(c["kind"] == kind for c in self.cards), 4, kind)

    def test_ids_are_unique_and_match_the_file_name(self):
        ids = [c["id"] for c in self.cards]
        self.assertEqual(len(ids), len(set(ids)))
        for name in os.listdir(BUILTIN):
            if name.endswith(".md"):
                with self.subTest(name):
                    self.assertIn(name[:-3], ids)
        for cid in ids:
            self.assertRegex(cid, r"^[a-z0-9]+(-[a-z0-9]+)+$")

    def test_front_matter(self):
        for c in self.cards:
            with self.subTest(c["id"]):
                self.assertEqual(c["source"], "ghost-intel")
                self.assertTrue(1 <= len(c["domain"]) <= 3 or (c["id"] in FIRST and not c["domain"]), c["domain"])
                allowed = DOMAINS | (FIRST_ONLY_DOMAINS if c["id"] in FIRST else set())
                self.assertLessEqual(set(c["domain"]), allowed)
                self.assertTrue(3 <= len(c["tags"]) <= 6, c["tags"])
                self.assertLessEqual(set(c["tags"]), self.vocab)
                self.assertEqual(len(c["tags"]), len(set(c["tags"])))

    def test_no_link_handle_or_quoted_person_anywhere(self):
        for path, text in texts():
            for pattern, what in BANNED:
                with self.subTest(path=os.path.basename(path), banned=what):
                    self.assertIsNone(pattern.search(text), pattern.search(text) and text[max(0, pattern.search(text).start() - 40):][:80])

    @unittest.skipUnless(PRIVATE and os.path.isdir(PRIVATE), "no private collection here (GHOST_PRIVATE_REFS)")
    def test_no_name_from_the_private_collection(self):
        names = set()
        common = {"www", "com", "io", "ai", "app", "dev", "in", "so", "co", "sh", "xyz", "inc", "site", "space", "store", "landing",
                  "close", "linear", "details", "stripe", "railway", "lumen", "kin", "igloo", "x", "instagram", "threads",
                  # lane 20f: plain words from newer source lines ("sent as a picture", a generated host of three words, a
                  # host made of a plain phrase): they name nobody
                  "sent", "house", "ten", "brown", "software"}
        for name in os.listdir(PRIVATE):
            if not name.endswith(".md"):
                continue
            with open(os.path.join(PRIVATE, name), encoding="utf-8") as f:
                text = f.read()
            m = re.search(r"^source:\s*(.+)$", text, re.M)
            value = m.group(1).strip().lower() if m else ""
            host = re.match(r"^(?:https?://)?([a-z0-9.-]+\.[a-z]{2,})(/[^/?#]*)?", value)
            if host:
                for label in host.group(1).split(".")[:-1]:
                    names.update(w for w in [label] + label.split("-"))
                if host.group(1).endswith("x.com") and host.group(2):
                    names.add(host.group(2).strip("/"))                 # the handle
            else:
                names.update(re.findall(r"[a-z]+", value)[:1])
                names.update(re.findall(r"\(([a-z]+)", value))
            names.update(re.findall(r"\b([a-z]+)-and-", value))
            if name.endswith("-hero.md"):
                names.add(name[:-len("-hero.md")])
        names = {n for n in names if len(n) > 2 and n not in common}
        self.assertTrue(names)
        for path, text in texts():
            low = text.lower()
            for n in sorted(names):
                with self.subTest(path=os.path.basename(path), name=n):
                    self.assertIsNone(re.search(r"\b%s\b" % re.escape(n), low))

    def test_no_two_cards_of_a_kind_are_near_twins(self):
        for i, a in enumerate(self.cards):
            for b in self.cards[i + 1:]:
                if a["kind"] == b["kind"]:
                    with self.subTest(a=a["id"], b=b["id"]):
                        self.assertFalse(refs._twins(a["tags"], b["tags"]))

    def test_each_kind_and_domain_with_four_cards_has_a_playbook(self):
        pairs = {}
        for c in self.cards:
            for d in c["domain"]:
                pairs.setdefault((c["kind"], d), []).append(c["id"])
        wanted = {"%s-%s" % k for k, v in pairs.items() if len(v) >= 4} | {"landing", "dashboard", "app", "texture", "brand", "component"}
        have = {f[:-3] for f in os.listdir(BOOKS) if f.endswith(".md")} - {"premium"}     # premium is not a kind: tested below
        self.assertLessEqual(wanted, have, sorted(wanted - have))
        ids = {c["id"]: c for c in self.cards}
        for book in sorted(have):
            with self.subTest(book):
                with open(os.path.join(BOOKS, book + ".md"), encoding="utf-8") as f:
                    text = f.read()
                self.assertLessEqual(len(text.splitlines()), refs.PLAYBOOK_LINES)
                self.assertIn("school", text.lower())
                kind, _, domain = book.partition("-")
                named = [i.strip(" `") for group in re.findall(r"\(cards?: ([^)]*)\)", text) for i in group.split(",")]
                if book not in ("landing", "dashboard", "app"):         # the three first playbooks name no cards
                    self.assertTrue(named)
                for cid in named:
                    self.assertIn(cid, ids)
                    self.assertEqual(ids[cid]["kind"], kind, cid)
                    if domain:
                        self.assertIn(domain, ids[cid]["domain"], cid)

    def test_no_two_cards_have_the_same_body(self):
        bodies = {}
        for c in self.cards:
            with self.subTest(c["id"]):
                self.assertNotIn(c["card"], bodies, bodies.get(c["card"]))
                bodies[c["card"]] = c["id"]

    def test_the_premium_playbook(self):
        with open(os.path.join(BOOKS, "premium.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertLessEqual(len(text.splitlines()), refs.PREMIUM_LINES)
        low = text.lower()
        for topic in ("type scale", "spacing", "accent", "shadow", "grain", "hero", "motion", "button", "empty state", "copy",
                      "tells of ai slop"):
            self.assertIn(topic, low)

    def test_the_skill_reads_premium_first_and_checks_the_tells(self):
        with open(SKILL, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("`premium`", text)
        self.assertIn("Tells of AI slop", text)


FIRST = ("bento-pastel", "brutalist-grid", "control-room", "gallery-noir", "ledger-paper", "night-terminal", "one-number-focus",
         "poster-type", "pro-workbench", "soft-glass-aurora", "sunday-sketchbook", "swiss-signal", "warm-companion", "warm-paper-editorial")


class TestTheLibraryThroughTheCommand(HermeticCase):
    def run_bin(self, *argv):
        p = subprocess.run([BIN] + list(argv) + ["--state", os.path.join(self.tmp, "st")], cwd=self.tmp, env=dict(os.environ),
                           capture_output=True, text=True, timeout=patient(60))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, "")                                   # no card skipped
        return json.loads(p.stdout)

    def test_the_main_asks_return_three_different_directions_in_that_domain(self):
        for kind, domain in (("landing", "finance"), ("dashboard", "ads"), ("app", "health"), ("landing", "ai")):
            with self.subTest(kind=kind, domain=domain):
                out = self.run_bin("list", "--project", "p", "--kind", kind, "--domain", domain, "--n", "3")
                got = out["refs"]
                self.assertEqual(len(got), 3)
                self.assertEqual(len({r["id"] for r in got}), 3)
                for r in got:
                    self.assertEqual(r["kind"], kind)
                    self.assertIn(domain, r["domain"])
                for i, a in enumerate(got):
                    for b in got[i + 1:]:
                        shared = len(set(a["tags"]) & set(b["tags"]))
                        self.assertLessEqual(shared * 2, min(len(a["tags"]), len(b["tags"])), (a["id"], b["id"]))
                self.assertNotIn("note", out)
                self.assertTrue(out["playbook"])
                self.assertIn("Tells of AI slop", out["premium"])

    def test_domains_lists_every_kind(self):
        out = self.run_bin("domains")
        for kind in refs.KINDS:
            if kind != "onboarding":
                self.assertIn(kind, out["kinds"])
                self.assertGreaterEqual(out["kinds"][kind]["cards"], 4)
        self.assertLessEqual(DOMAINS - {"other"}, set(out["domains"]))
        for book in ("texture", "brand", "component", "landing-finance", "dashboard-ads", "app-health", "landing-ai"):
            self.assertIn(book, out["playbooks"])


if __name__ == "__main__":
    unittest.main()
