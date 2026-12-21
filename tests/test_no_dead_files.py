"""The public copy ships no dead files, and no kept page points at a file that is gone. No window, no model call.

The rule: a file under docs/, scripts/, tests/fixtures/ or .github/assets/ stays only if a kept file names it (its path, its folder,
or for a script or fixture its bare name, which is how code in the same folder calls it); a name inside another dead file does not
count. And every repo path a stranger's page or a git setting names must exist."""
import fnmatch, os, re, subprocess, unittest

from tests.support import REPO

SCOPE = ("docs/", "scripts/", "tests/fixtures/", ".github/assets/")
BY_BARE_NAME = ("scripts/", "tests/fixtures/")
THIS = "tests/test_no_dead_files.py"
# Files no kept file names, kept on purpose. Each needs its reason; prefer linking the file from a kept page.
KEPT_WITHOUT_A_READER = {
    "docs/pictures/pick-cards-guess/": "the author's before and after pictures of the pre-selected guess; the cleanup brief keeps them",
    "docs/lane-34-output/asks.json": "an answer key: the expected decision per fork, written before any model call; keys are never deleted",
}
TOP = ("docs", "scripts", "tests", ".github", "bin", "ghost", "hooks", "window", "skills", "bench", "proof", "refs", "launchd")
PATH_RE = re.compile(r"(?<![\w./-])((?:%s)/[\w.*/-]*[\w*/])" % "|".join(re.escape(t) for t in TOP))


def tracked():
    out = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p and os.path.isfile(os.path.join(REPO, p))]


def text(rel):
    with open(os.path.join(REPO, rel), "rb") as f:
        raw = f.read()
    return "" if b"\0" in raw[:4096] else raw.decode("utf-8", "replace")


NAME_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-")


def names_of(rel):
    """Every way a kept file can name rel, as (text, is a folder): the path with or without leading folders (keeping at least one),
    the same as os.path.join arguments, each folder above it, and the bare name for scripts and fixtures."""
    parts = rel.split("/")
    out = set()
    for i in range(len(parts) - 1):
        out |= {("/".join(parts[i:]), False), (", ".join('"%s"' % p for p in parts[i:]), False)}
    for j in range(2, len(parts)):
        for i in range(j - 1):
            out |= {("/".join(parts[i:j]), True), (", ".join('"%s"' % p for p in parts[i:j]), True)}
    if rel.startswith(BY_BARE_NAME):
        out.add((parts[-1], False))
    return out


def named(body, word, folder):
    """True when body holds word as a whole name. A folder counts only when named as a whole (docs/out, docs/out/, docs/out/**,
    "docs", "out"), not as the start of a sibling's longer path."""
    at = body.find(word)
    while at != -1:
        end = at + len(word)
        if at == 0 or body[at - 1] not in NAME_CHARS:
            rest = body[end:end + 4]
            if not folder:
                if not rest[:1] or rest[0] not in NAME_CHARS or rest[0] == "." and rest[1:2] not in NAME_CHARS:
                    return True
            elif word.endswith('"'):
                if not rest.lstrip().startswith(","):
                    return True
            else:
                tail = rest.lstrip("/*")
                if not tail or tail[0] not in NAME_CHARS | {"/"} or tail[0] == "." and tail[1:2] not in NAME_CHARS:
                    return True
        at = body.find(word, at + 1)
    return False


def dead_files(files):
    """Files in SCOPE that no kept file names, found by walking out from every file outside SCOPE."""
    texts = {f: text(f) for f in files if f != THIS}
    pending = {f for f in files if f.startswith(SCOPE)}
    reached = [f for f in texts if f not in pending]
    names = {f: names_of(f) for f in pending}
    while reached:
        body = "\n".join(texts[f] for f in reached)
        seen = {}
        for f in pending:
            for n in names[f]:
                if n not in seen:
                    seen[n] = named(body, *n)
        reached = [f for f in pending if any(seen[n] for n in names[f])]
        pending.difference_update(reached)
    return sorted(f for f in pending if not any(f.startswith(k) for k in KEPT_WITHOUT_A_READER))


def pages(files):
    """What a stranger reads or git obeys: the top pages, the docs that stay, .github, and the git settings files."""
    top = {"README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", ".gitattributes", ".gitignore"}
    return [f for f in files if f in top or (f.startswith("docs/") and f.count("/") == 1 and f.endswith(".md"))
            or (f.startswith(".github/") and f.endswith(".md"))]


def ignored(paths):
    if not paths:
        return set()
    p = subprocess.run(["git", "-C", REPO, "check-ignore", "--no-index", "--stdin"], input="\n".join(paths), capture_output=True,
                       text=True)
    return set(p.stdout.split())


def missing_paths(files):
    """(page, path) for each repo path a page names that matches no tracked file, folder, or git-ignored build output."""
    folders = {os.path.dirname(f) for f in files} | {"/".join(f.split("/")[:i]) for f in files for i in range(1, f.count("/") + 1)}
    found = []
    for page in pages(files):
        for path in PATH_RE.findall(text(page)):
            bare = path.rstrip("/")
            if "*" in bare:
                ok = any(fnmatch.fnmatch(f, bare) or fnmatch.fnmatch(f, bare + "/*") for f in files)
            else:
                ok = bare in files or bare in folders
            if not ok:
                found.append((page, path))
    gone = ignored([q for _, p in found for q in (p.rstrip("/"), p.rstrip("/") + "/")])
    return [(page, p) for page, p in found if p.rstrip("/") not in gone and p.rstrip("/") + "/" not in gone]


class TestNoDeadFiles(unittest.TestCase):
    def test_every_file_in_scope_is_named_by_a_kept_file(self):
        dead = dead_files(tracked())
        self.assertEqual(dead, [], "nothing that ships names these files. Delete them with git rm, or link the file from a kept "
                                   "page (README.md or docs/*.md) if a stranger needs it")

    def test_every_path_a_kept_page_names_exists(self):
        bad = ["%s names %s" % hit for hit in missing_paths(tracked())]
        self.assertEqual(bad, [], "a page points at a file that is not in the repo. Remove the link and keep the sentence true, "
                                  "or remove the line from .gitattributes or .gitignore")

    def test_each_kept_without_a_reader_entry_still_exists(self):
        files = tracked()
        for prefix in KEPT_WITHOUT_A_READER:
            self.assertTrue(any(f.startswith(prefix) for f in files), prefix + " is gone: remove its KEPT_WITHOUT_A_READER entry")


class TestTheRuleItself(unittest.TestCase):
    """The walk on small made-up trees, so the rule is proven on cases the real tree does not hold."""

    def walk(self, tree):
        import tests.test_no_dead_files as m
        saved = m.text
        m.text = lambda rel: tree[rel]
        try:
            return m.dead_files(sorted(tree))
        finally:
            m.text = saved

    def test_cases(self):
        cases = [
            ("a report nothing names", {"ghost/a.py": "", "docs/lane-9-report.md": "x"}, ["docs/lane-9-report.md"]),
            ("a page the README links", {"README.md": "see docs/hooks.md", "docs/hooks.md": ""}, []),
            ("named only by a dead file", {"README.md": "", "docs/r.md": "docs/pictures/p.png", "docs/pictures/p.png": ""},
             ["docs/pictures/p.png", "docs/r.md"]),
            ("a chain from a kept page", {"README.md": "docs/a.md", "docs/a.md": "docs/b.md", "docs/b.md": ""}, []),
            ("a folder named by a kept test", {"tests/test_x.py": '"docs", "out"', "docs/out/one.md": ""}, []),
            ("a folder path with a slash", {"README.md": "pictures/run/", "docs/pictures/run/a.png": ""}, []),
            ("a script called by bare name", {"bin/tool": 'python3 "$TOOLS/helper.py"', "scripts/helper.py": ""}, []),
            ("a script by name only in a doc that dies", {"docs/old.md": "helper.py", "scripts/helper.py": ""},
             ["docs/old.md", "scripts/helper.py"]),
            ("a doc file is not kept by its bare name", {"README.md": "results.json", "docs/run/results.json": ""},
             ["docs/run/results.json"]),
            ("a fixture read by a kept test", {"tests/test_y.py": '"fixtures", "notes.json"', "tests/fixtures/notes.json": ""}, []),
            ("two dead files naming each other", {"ghost/a.py": "", "docs/a.md": "docs/b.md", "docs/b.md": "docs/a.md"},
             ["docs/a.md", "docs/b.md"]),
            ("a sibling's path does not keep its folder", {"README.md": "docs/pictures/a.png", "docs/pictures/a.png": "",
                                                           "docs/pictures/b.png": ""}, ["docs/pictures/b.png"]),
            ("a sibling's join form does not keep its folder", {"tests/test_z.py": '"docs", "pictures", "a.png"',
                                                                "docs/pictures/a.png": "", "docs/pictures/b.png": ""},
             ["docs/pictures/b.png"]),
            ("a folder named with a glob", {"README.md": "docs/out/** stays", "docs/out/a.png": ""}, []),
            ("a path at the end of a sentence", {"README.md": "Read docs/hooks.md.", "docs/hooks.md": ""}, []),
            ("a longer name is not this name", {"README.md": "docs/hooks.md5 and my-docs/hooks.md", "docs/hooks.md": ""},
             ["docs/hooks.md"]),
            ("a file outside scope is never judged", {"bench/forks/x.json": ""}, []),
            ("an empty tree", {}, []),
        ]
        for name, tree, want in cases:
            with self.subTest(name):
                self.assertEqual(self.walk(tree), want)

    def test_a_kept_page_pointing_at_a_missing_file_is_found(self):
        import tests.test_no_dead_files as m
        tree = {"README.md": "see docs/gone.md and `scripts/check.sh` and docs/pictures/x/**, window/ghost, scripts/*.sh", "scripts/check.sh": "",
                ".gitattributes": "docs/pictures/lane-1/** -diff", "docs/hooks.md": "bash scripts/old-plug/uninstall.sh"}
        saved = m.text
        m.text = lambda rel: tree[rel]
        try:
            got = m.missing_paths(sorted(tree))
        finally:
            m.text = saved
        self.assertEqual(sorted(got), [(".gitattributes", "docs/pictures/lane-1/**"), ("README.md", "docs/gone.md"),
                                       ("README.md", "docs/pictures/x/**"), ("docs/hooks.md", "scripts/old-plug/uninstall.sh")])


if __name__ == "__main__":
    unittest.main()
