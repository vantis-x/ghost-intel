"""The one key maker (ghost/memory.py), over awkward names: two names never share a file, one name always gets the same file however
it is spelled, and every file name fits the disk. A failure here means a second way of naming files has appeared: name the file with
memory.safe_name (a build: builds.safe) and compare names with memory.same_project."""
import os
import unicodedata

from tests.support import Base

NFD = lambda s: unicodedata.normalize("NFD", s)
HEX = "0123456789abcdef01234567"
# (one name, another name, are they one project?, are they one build?). Build commands accept different aliases from project names.
PAIRS = [
    ("Café", NFD("Café"), True, True),                       # an accent typed two ways
    ("Résumé Studio", NFD("Résumé Studio"), True, True),
    ("서울", NFD("서울"), True, True),
    ("Café", "Cafe", False, False),
    ("Café", "Caf", False, False),
    ("My App", "myapp", True, False),                        # capitals and plain spaces
    ("МОСКВА", "москва", True, True),
    ("north+shop", "north=shop", False, False),              # symbols
    ("launch-🟢", "launch-🔴", False, False),
    ("my app!", "my app?", False, True),
    ("my app!", "myapp", False, False),
    ("北京-store", "上海-store", False, False),                # letters that are not a-z
    ("東京", "大阪", False, False),
    ("हिंदी", "हिंद", False, False),
    ("Lake\town", "Laketown", False, False),                 # a tab
    ("Lake\town", "Lakeown", False, False),
    ("shop--mobile", "shop", False, False),                  # a separator inside the name
    ("shop--mobile--home", "shop--mobile", False, False),
    ("a@b", "a", False, False),
    ("a~b", "a-b", False, False),
    ("Pine\t", "Pine", False, True),                         # white space that is not a plain space, at an edge
    ("\nPine", "Pine", False, True),
    ("Pine\u00a0", "Pine", False, True),
    ("Pine ", "Pine", True, True),
    ("cafe~" + HEX, "cafe", False, False),                   # a name shaped like a key
    ("General", "general", True, True),                      # names Ghost Intel keeps for itself
    ("_MIGRATED-LANE10", "_migrated-lane10", True, True),
    ("general", "generals", False, False),
    ("q" * 80 + "-first", "q" * 80 + "-second", False, False),          # 80 and more characters
    ("storefront-" + "a" * 100 + "-2026-12-28", "storefront-" + "a" * 100 + "-2026-12-29", False, False),
    ("p" * 239 + "a", "p" * 239 + "b", False, False),                   # 240 characters
    ("J" * 240, "j" * 240, True, True),
    ("a" * 2500 + "b", "a" * 2500 + "c", False, False),
    ("x" * 80, "x" * 81, False, False),
    ("line\nbreak", "linebreak", False, False),              # odd
    ("🌲", "🌳", False, False),
    ("\udcff", "\udcfe", False, None),                       # None: nothing to tell a build by, so no build takes the name
    ("!!!", "???", False, None),
]
KEPT = ("general", "_migrated-lane10", "_first-run", "_carried-lane19r")     # files Ghost Intel keeps beside the project files
RUN = "r" * 120                                              # the longest run id a review takes
ROOM = 40                                                    # what a save adds to a name for its temp copy (State.write_json)


class KeyTable(Base):
    def files(self, name):
        """Every file Ghost Intel names after this project, and after a build of this name in it."""
        from ghost import builds, fork, memory, review, seed
        st = self.state
        key = memory.safe_name(name)
        return {"lean": memory.lean(st, name).rel, "seed": os.path.relpath(seed.record_path(st, name), st.root),
                "intent": "intent/%s.json" % key, "page": "pages/%s.md" % key, "notice": "notices/seed-" + key,
                "review": review._rel(name, RUN), "approved": review._approved_rel(name, RUN),
                "waiting review": os.path.relpath(fork._review_marker(st, name, RUN), st.root)}

    def test_two_projects_never_share_a_file_and_one_project_always_gets_the_same_ones(self):
        from ghost import memory
        for a, b, one, _ in PAIRS:
            with self.subTest(a=a[:40], b=b[:40]):
                fa, fb = self.files(a), self.files(b)
                shared = sorted(k for k in fa if fa[k] == fb[k])
                self.assertEqual(shared, sorted(fa) if one else [], "%r and %r are %s project, but share these files: %s. Name every "
                                 "file with memory.safe_name" % (a, b, "one" if one else "not one", shared))
                self.assertEqual(memory.same_project(a, b), one)
                self.assertEqual(memory.same_project(b, a), one)

    def test_two_builds_never_share_a_record_and_one_build_always_gets_the_same_one(self):
        from ghost import builds
        for a, b, _, one in PAIRS:
            with self.subTest(a=a[:40], b=b[:40]):
                if one is None:
                    for name in (a, b):
                        self.assertRaises(ValueError, builds.safe, name)
                    continue
                self.assertEqual(builds.safe(a) == builds.safe(b), one, "builds.safe must give %r and %r %s" % (
                    a, b, "one key" if one else "two keys: no letter of a build's name may be dropped or cut off"))
                for project in (a, b):                       # the same build name in two projects, and in one
                    self.assertEqual(builds._rel(self.state, a, project) == builds._rel(self.state, b, project), one)
                self.assertEqual(builds.safe(builds.safe(a)), builds.safe(a), "a build key printed back to the agent is that build")

    def test_every_file_name_fits_and_can_really_be_saved(self):
        from ghost import builds
        for n, (name, build) in enumerate(sorted({(n, one is not None) for a, b, _, one in PAIRS for n in (a, b)})):
            with self.subTest(name=name[:40]):
                self.fresh_state("name%d" % n)
                rels = list(self.files(name).values())
                if build:
                    rels.append("builds/%s@%s.json" % (builds.safe(name), os.path.basename(rels[0])[:-5]))
                for rel in rels:
                    for part in rel.split("/"):
                        self.assertLess(len(os.fsencode(part)) + ROOM, 255, "%s is too long a file name once its temp copy is "
                                        "named after it: memory.KEY_MAX sets the length of a key" % part)
                    self.state.write_json(rel, {"saved": True})          # the real save: its temp file and its .prev fit too
                    self.state.write_json(rel, {"saved": True})
                    self.assertEqual(self.state.read_json(rel, None), {"saved": True})

    def test_no_project_gets_a_file_ghost_intel_keeps_for_itself(self):
        from ghost import memory
        for kept in KEPT:
            for name in (kept, kept.upper(), " " + kept + " ", kept.title()):
                with self.subTest(name=name):
                    self.assertNotEqual(memory.safe_name(name), kept,
                                        "a project named %r would read and write Ghost Intel's own %s.json: add it to "
                                        "memory.RESERVED (or start the file's name with _)" % (name, kept))

    def test_a_name_that_is_missing_or_empty_is_one_plain_key_and_matches_no_real_project(self):
        from ghost import memory
        self.assertNotEqual(memory.safe_name("\t"), "unknown", "a tab is a character of the name, not a missing name")
        for name in (None, "", "   "):
            self.assertEqual(memory.safe_name(name), "unknown")
            self.assertFalse(memory.same_project(name, "unknown"))
            self.assertFalse(memory.same_project("Maple", name))
        self.assertTrue(memory.same_project(None, None))

    def test_a_note_saved_under_one_spelling_is_read_under_every_spelling_and_under_no_other_name(self):
        from ghost import fork, memory, page, seed
        for n, (a, b, one, _) in enumerate(PAIRS):
            with self.subTest(a=a[:40], b=b[:40]):
                st = self.fresh_state("pair%d" % n)
                note = "Keep the amber ribbon above the fold."
                ln = memory.lean(st, a)
                ln.add(note, "layout", "ribbon", general=False)
                ln.save()
                seed.write_record(st, a, {"status": "forgotten"})
                st.append_jsonl(fork.FORKS, {"event": "fork", "fork_id": "one", "project": a, "action": "asked"})
                self.assertEqual(note in page.render(st, b), one)
                self.assertEqual((seed.read_record(st, b) or {}).get("status") == "forgotten", one)
                self.assertEqual(fork.stats(b, st)["forks"], 1 if one else 0)
