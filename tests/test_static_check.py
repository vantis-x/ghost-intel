"""scripts/static_check.py: each rule fails on a bad example and passes the right way to write it, and the list of old findings only
gets shorter. No window, no model, no network."""
import collections, importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest

from tests.support import REPO, patient

SCRIPT = os.path.join(REPO, "scripts", "static_check.py")
spec = importlib.util.spec_from_file_location("static_check", SCRIPT)
static_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(static_check)

HELPERS = '''
from typing import Optional
def pair(a, b=1, *, c=2): return a, b
def count(x: int) -> int: return x
def maybe() -> Optional[str]: return None
def words(): return "a b"
class Card:
    size = 1
    def __init__(self, title): self.title = title
    def show(self, big=False): return self.title
'''
# rule -> (file the snippet goes in, [snippets that must fail], [snippets that must pass])
EXAMPLES = {
    "undefined-name": ("ghost/x.py", [
        "def f(options):\n    return options[missing]",
        "def f():\n    return [y for x in range(3)]",
        "class A:\n    b = later",
        "print(jsn.dumps(1))\nimport json",
        "def f():\n    def g():\n        return hidden\n    return g",
        "f = lambda: nowhere",
        "def f():\n    try:\n        pass\n    except Missing:\n        pass",
        "from ghost.helpers import *",
        "@absent\ndef f(): pass",
    ], [
        "def f():\n    return later()\ndef later(): return 1",
        "def f():\n    global made\n    made = 1\ndef g():\n    return made",
        "import os.path as p\nprint(p.sep, __file__, __name__)",
        "class A:\n    x = 1\n    y = x\n    z = [i for i in range(3)]",
        "globals().update(made=1)\nprint(made)",
        "try:\n    old = unicode\nexcept NameError:\n    old = str",
        "try:\n    import fast\nexcept ImportError:\n    fast = None\nprint(fast)",
        "for i in range(3): pass\nprint(i)\nwith open('x') as f: pass\nprint(f)",
        "def f(a, *b, c=1, **d):\n    return [a, b, c, d, (n := 1), n]",
    ]),
    "syntax": ("ghost/x.py", ["def f(:", "match 1:\n    case 1: pass", "x = 'open", "try: pass\nexcept* ValueError: pass", "x = 1\n  y = 2"],
               ["", "# only a comment", "x = 'caf\u00e9'", "def f(a, /, b): return a"]),
    "no-time-limit": ("ghost/x.py", [
        "import subprocess\nsubprocess.run(['x'])",
        "import subprocess as sp\nsp.check_output(['x'], timeout=None)",
        "from subprocess import call\ncall(['x'])",
        "from subprocess import Popen\ndef f():\n    p = Popen(['x'])\n    p.wait()",
        "import subprocess\nwith subprocess.Popen(['x']) as p:\n    p.communicate()",
        "import subprocess\nsubprocess.Popen(['x']).communicate(b'in')",
        "import urllib.request\nurllib.request.urlopen('http://127.0.0.1')",
        "import os\nos.system('x')",
    ], [
        "import subprocess\nsubprocess.run(['x'], timeout=5)",
        "import subprocess\ndef f(**kw):\n    subprocess.run(['x'], **kw)",
        "import subprocess\np = subprocess.Popen(['x'])\np.wait(5)\np.communicate(None, 5)",
        "import threading\nthreading.Event().wait()\nqueue = threading.Condition()\nqueue.wait()",
        "import urllib.request\nurllib.request.urlopen('http://127.0.0.1', None, 5)",
        "def run(x): return x\nrun(['x'])",
    ]),
    "unguarded-json": ("ghost/x.py", [
        "import json\ndef f(p):\n    with open(p) as h:\n        return json.load(h)",
        "from json import loads\ndef f(t):\n    return [loads(x) for x in t]",
        "import json\ndef f(t):\n    try:\n        return json.loads(t)\n    except OSError:\n        return None",
        "import json\ndef f(t):\n    try:\n        pass\n    except ValueError:\n        return json.loads(t)",
        "import json\ndef f(t):\n    try:\n        def g():\n            return json.loads(t)\n    except ValueError:\n        return None\n    return g",
    ], [
        "import json\ndef f(t):\n    try:\n        return json.loads(t)\n    except (OSError, ValueError):\n        return None",
        "import json\ndef f(t):\n    try:\n        with open(t) as h:\n            return json.load(h)\n    except Exception:\n        return None",
        "import contextlib, json\ndef f(t):\n    with contextlib.suppress(json.JSONDecodeError):\n        return json.loads(t)",
        "import json\ndef copy(x):\n    return json.loads(json.dumps(x))",
        "import json\ndef parse(t):\n    got = json.loads(t)\n    if not got:\n        raise ValueError('empty')\n    return got",
    ]),
    "fixed-wait": ("tests/x.py", [
        "import time\ndef test_a():\n    time.sleep(1)",
        "from time import sleep\nWAIT = 0.5\ndef test_a():\n    sleep(WAIT)",
        "import time\ndef test_a():\n    time.sleep(2 * 0.5)",
        "import time\ndef test_a():\n    for _ in range(3):\n        time.sleep(1)",
        "import time\nclass T:\n    def test_a(self):\n        if self:\n            time.sleep(1)",
    ], [
        "import time\ndef patient(s): return s\ndef test_a():\n    time.sleep(patient(1))",
        "import time\ndef test_a(done, end):\n    while not done() and time.time() < end:\n        time.sleep(0.05)",
        "import time\ndef test_a(done):\n    for _ in range(50):\n        if done():\n            break\n        time.sleep(0.05)",
        "import time\ndef test_a(fake):\n    fake.model = lambda prompt: time.sleep(30)",
        "import time\ndef test_a():\n    time.sleep(0)",
    ]),
    "write-in-place": ("ghost/x.py", [
        "def f(state):\n    with open(state.path('sheet.json'), 'w') as h:\n        h.write('{}')",
        "import os\ndef f(state):\n    p = os.path.join(state.root, 'forks.jsonl')\n    open(p, mode='a').write('x')",
        "import pathlib\ndef f(st):\n    pathlib.Path(st.root, 'x').write_text('{}')",
    ], [
        "def f(state):\n    return open(state.path('sheet.json')).read()",
        "def f(state):\n    state.write_json('sheet.json', {})",
        "def f(state):\n    with state.open_private(state.path('x')) as h:\n        h.write('x')",
        "def f(folder):\n    open(folder + '/page.html', 'w').write('x')",
    ]),
    "project-key": ("ghost/x.py", [
        "import re\ndef f(project):\n    return re.sub(r'[^a-z0-9_-]', '', project.lower())",
        "import re\ndef f(name):\n    return re.sub(r'[^a-z0-9_-]+', '-', str(name or '').lower())[:80]",
        "def f(rows, project):\n    return [r for r in rows if r.get('project') == project]",
        "def f(names, project):\n    return project not in names",
    ], [
        "def f(rows, project):\n    return rows if project is None else []",
        "def f(c):\n    return c.get('project') in (None, '')",
        "import re\ndef f(topic):\n    return re.sub(r'[^a-z_]', '', topic.lower())",
    ]),
    "link-parent": ("ghost/x.py", [
        "import os\ndef f(p):\n    return os.path.abspath(os.path.expanduser(p))",
        "import os\ndef f(paths):\n    return [os.path.abspath(os.path.expanduser(p)) for p in paths]",
        "from os.path import abspath, expanduser\ndef f(p):\n    return open(abspath(expanduser(p))).read()",
        "import os\ndef f(raw):\n    t = os.path.expanduser(raw) if raw.startswith('~') else raw\n    t = os.path.abspath(t)\n    return t",
        "import os\ndef f(p, name):\n    return os.path.normpath(os.path.join(os.path.expanduser(p), name))",
        "import argparse, os\ndef main(argv):\n    p = argparse.ArgumentParser()\n    args = p.parse_args(argv)\n    target = os.path.abspath(args.target)\n    return target",
        "import os\ndef f():\n    return os.path.abspath(os.environ.get('GHOST_STATE', ''))",
        "import os\ndef f():\n    root = os.environ['GHOST_NOTES']\n    return os.path.abspath(root)",
        "import os\ndef f():\n    return os.path.normpath(os.getenv('GHOST_HOME') or '.')",
    ], [
        "import os\nHERE = os.path.dirname(os.path.abspath(__file__))",
        "import os\nfrom ghost.state import true_path\ndef f(p):\n    return true_path(os.path.expanduser(p))",
        "import os\ndef f(state):\n    return os.path.abspath(state.root)",
        "import os\ndef f(p):\n    return os.path.realpath(os.path.expanduser(p))",
    ]),
    "wrong-return": ("ghost/x.py", [
        "def f() -> int:\n    return 'three'",
        "def f(a) -> str:\n    n = len(a)\n    return n",
        "def f(a) -> int:\n    return 1 if a else 'one'",
        "def f(a) -> int:\n    if a:\n        return 1",
        "def f() -> str:\n    return",
        "from typing import List\ndef f() -> List[int]:\n    return {}",
        "from ghost import helpers\ndef f() -> int:\n    return helpers.words()",
        "from ghost import helpers\ndef f() -> str:\n    return helpers.maybe()",
        "async def f() -> int:\n    return f'{1}'",
        "def f() -> 'int':\n    return [1]",
        "def f(a) -> None:\n    return a.b == 1",
    ], [
        "def f(a) -> int:\n    return len(a)",
        "def f() -> float:\n    return True",
        "from typing import Optional\ndef f(a) -> Optional[int]:\n    if a:\n        return 1",
        "from typing import Iterator\ndef f() -> Iterator[int]:\n    yield 1",
        "def f(a) -> int:\n    x = None\n    x = a.b\n    return x",
        "def f(a) -> int:\n    while True:\n        if a():\n            return 1",
        "def f(a) -> int:\n    try:\n        return int(a)\n    except ValueError:\n        raise KeyError(a)",
        "def f(a) -> int:\n    with a:\n        return 1",
        "class A:\n    def f(self) -> 'A':\n        return A()\n    def g(self) -> int: ...",
        "def f(a: str) -> int:\n    if isinstance(a, int):\n        return a\n    return 0",
        "from typing import Any\ndef f() -> Any:\n    return 1",
    ]),
    "wrong-argument": ("ghost/x.py", ["from ghost.helpers import count\ncount('1')", "from ghost import helpers\nhelpers.count(x=None)"],
                       ["from ghost.helpers import count\ncount(1)\ncount(True)\ncount(unknown := input)"]),
    "wrong-value": ("ghost/x.py", ["x: int = 'a'", "def f():\n    y: str = 1\n    return y"], ["x: float = 1\ny: 'str'\nz: list = []"]),
    "bad-call": ("ghost/x.py", [
        "from ghost import helpers\nhelpers.pair()",
        "from ghost.helpers import pair as p\np(1, 2, 3)",
        "from . import helpers\nhelpers.pair(1, d=2)",
        "from ghost import helpers\nhelpers.pair(1, a=2)",
        "from ghost.helpers import Card\nCard()",
        "from ghost.helpers import Card\nclass Big(Card):\n    def f(self):\n        return self.show(1, 2)",
        "class A:\n    @staticmethod\n    def s(a): return a\n    def f(self):\n        return self.s()",
        "import json\njson.dumps()",
        "import os\nos.path.join()",
    ], [
        "from ghost import helpers\nhelpers.pair(1, 2, c=3)\nhelpers.pair(*[1], **{})\nhelpers.Card('t').show()",
        "from ghost.helpers import Card\nclass Big(Card):\n    pass\nBig('t')",
        "import functools\n@functools.wraps(len)\ndef f(a): return a\nf()",
        "def f(a): return a\nf = len\nf()",
        "class A:\n    @classmethod\n    def c(cls, a): return cls()\n    def f(self):\n        return self.c(1)",
        "import collections\nP = collections.namedtuple('P', 'a b')\nP(1, 2)",
        "def f(a, *rest, **more): return a\nf(1, 2, 3, x=4)",
    ]),
    "missing-attribute": ("ghost/x.py", [
        "from ghost import helpers\nhelpers.gone()",
        "from ghost.helpers import gone",
        "import os\nos.path.joinn('a')",
        "from json import dump_all",
        "def f():\n    out = {}\n    out.append(1)",
        "class A:\n    def f(self):\n        return self.gone",
        "''.join([]).appendd()",
    ], [
        "from ghost import helpers\nhelpers.Card.size",
        "import os\nif hasattr(os, 'only_elsewhere'):\n    os.only_elsewhere()",
        "import os\ntry:\n    os.only_elsewhere()\nexcept AttributeError:\n    pass",
        "import not_installed\nnot_installed.anything()",
        "class Mix:\n    def f(self):\n        return self.given\nclass A(Mix):\n    def __init__(self):\n        self.given = 1",
        "import xml\nimport xml.dom.minidom\nxml.dom.minidom.parseString('<a/>')",
        "class A:\n    def __init__(self, **kw):\n        for k in kw: setattr(self, k, 1)\n    def f(self): return self.given",
        "x = None\nx = open('f')\nx.read()",
        "import socketserver\nclass H(socketserver.StreamRequestHandler):\n    def handle(self):\n        self.wfile.write(b'')",
    ]),
    "wrong-unpack": ("ghost/x.py", ["from ghost import helpers\na, b, c = helpers.pair(1)", "a, b = 1, 2, 3",
                                    "def f(x):\n    return (1, 2) if x else (3, 4)\na, b, c = f(1)"],
                     ["from ghost import helpers\na, b = helpers.pair(1)\na, *b = helpers.pair(1)", "def f(x):\n    if x:\n        return 1, 2\n    return x\na, b, c = f(1)",
                      "def f():\n    yield 1, 2\na, b, c = f()"]),
    "bad-operand": ("ghost/x.py", ["def f(a):\n    return 'n: ' + len(a)", "[1] + (2,)", "'a' + None"],
                    ["'a' + str(1)", "1 + 2.0", "[1] + [2]", "def f(a):\n    return 'a' + a", "'%d' % 1 + 'x'"]),
}


class Tree(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="ghost-static-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.write("ghost/__init__.py", "")
        self.write("ghost/helpers.py", HELPERS)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode("utf-8"))

    def check(self, *args, code=None):
        p = subprocess.run([sys.executable, "-I", SCRIPT, "--root", self.root, *args], capture_output=True, text=True, timeout=patient(60))
        self.assertEqual(p.stderr, "")
        if code is not None:
            self.assertEqual(p.returncode, code, p.stdout)
        return p.stdout


class TestRules(Tree):
    def test_every_rule_has_a_bad_and_a_good_example(self):
        self.assertEqual(set(EXAMPLES), set(static_check.FIXES))
        for rule, (_, bad, good) in EXAMPLES.items():
            self.assertTrue(bad and good, rule)

    def test_each_bad_example_fails_under_its_rule_and_each_good_one_passes(self):
        for rule, (path, bad, good) in EXAMPLES.items():
            for snippets, fails in ((bad, True), (good, False)):
                for snippet in snippets:
                    with self.subTest(rule=rule, fails=fails, snippet=snippet):
                        self.write(path, snippet + "\n")
                        got = [f for f in static_check.findings(self.root, static_check.FIXES)]
                        if fails:
                            self.assertIn((rule, path), [(f.rule, f.file) for f in got])
                        else:
                            self.assertEqual(got, [])
            os.remove(os.path.join(self.root, path))

    def test_the_rules_about_tests_and_about_the_product_stay_in_their_folders(self):
        self.write("tests/a.py", "import json, subprocess\njson.loads(input())\nsubprocess.run(['x'])\n")
        self.write("ghost/a.py", "import time\ntime.sleep(1)\n")
        self.assertEqual(static_check.findings(self.root, static_check.FIXES), [])

    def test_a_star_import_is_one_finding_not_one_per_name(self):
        self.write("ghost/x.py", "from ghost.helpers import *\npair(1)\nanything()\n")
        self.write("ghost/y.py", "from ghost import x\nx.pair(1)\n")
        self.assertEqual([(f.file, f.line, f.rule) for f in static_check.findings(self.root, static_check.FIXES)], [("ghost/x.py", 1, "undefined-name")])

    def test_odd_files_are_findings_or_nothing_never_a_crash(self):
        for name, body in {"empty": b"", "bom": b"\xef\xbb\xbfx = 1\n", "latin": b"# coding: latin-1\nx = '\xe9'\n", "crlf": b"x = 1\r\ny = x\r\n"}.items():
            self.write("ghost/%s.py" % name, body)
        self.assertEqual(static_check.findings(self.root, static_check.FIXES), [])
        for name, body in {"nul": b"x = 1\x00", "notutf": b"x = '\xff\xfe'\n", "deep": b"x = " + b"(" * 5000 + b")" * 5000}.items():
            self.write("ghost/%s.py" % name, body)
        got = static_check.findings(self.root, static_check.FIXES)
        self.assertEqual([(f.rule, f.file) for f in got], [("syntax", "ghost/%s.py" % n) for n in ("deep", "notutf", "nul")])

    def test_imports_and_classes_that_lead_back_to_themselves_end(self):
        self.write("ghost/a.py", "from ghost.b import thing\nfrom ghost.a import me\nthing()\nme()\n")
        self.write("ghost/b.py", "from ghost.a import thing\nclass A(A):\n    def f(self): return self.g()\nA()\n")
        static_check.findings(self.root, static_check.FIXES)

    def test_functions_that_call_each_other_end(self):
        self.write("ghost/x.py", "def a(): return b()\ndef b(): return a()\nx = a() + 1\ny = y + 1\n")
        self.assertEqual(static_check.findings(self.root, static_check.FIXES), [])


class TestBaseline(Tree):
    BAD = "import json\ndef old(t):\n    return json.loads(t)\n"
    ROW = ["unguarded-json", "ghost/x.py", "old", "return json.loads(t)"]

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=self.root, env=env,
                              check=True, capture_output=True, text=True, timeout=patient(60)).stdout

    def baseline(self, *rows):
        self.write(static_check.BASELINE, json.dumps(rows))

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "x", "--allow-empty")

    def test_an_old_finding_passes_wherever_it_moves_in_its_function_and_nothing_else_does(self):
        self.write("ghost/x.py", self.BAD)
        self.assertIn("ghost/x.py:3", self.check(code=1))
        self.baseline(self.ROW)
        self.check(code=0)
        self.write("ghost/x.py", "# moved\n\n" + self.BAD)
        self.check(code=0)
        for what, text in {"same line, other function": self.BAD + "def new(t):\n    return json.loads(t)\n",
                           "same function, twice": self.BAD.replace("    return", "    if t:\n        return json.loads(t)\n    return"),
                           "same function, other line": self.BAD.replace("json.loads(t)", "json.loads(t + t)")}.items():
            with self.subTest(what):
                self.write("ghost/x.py", text)
                self.assertIn("Fix unguarded-json", self.check(code=1))
        self.write("ghost/x.py", "")
        self.write("ghost/y.py", self.BAD)
        self.assertIn("ghost/y.py:3", self.check(code=1))

    def test_a_fixed_finding_must_leave_the_list_and_prune_only_removes(self):
        gone = ["unguarded-json", "ghost/gone.py", "f", "json.load(x)"]
        self.write("ghost/x.py", self.BAD + "def new(t):\n    return json.loads(t)\n")
        self.baseline(self.ROW, gone)
        self.assertIn("--prune", self.check(code=1))
        out = self.check("--prune", code=1)
        self.assertIn("took 1 fixed", out)
        self.assertIn("ghost/x.py:5", out)
        with open(os.path.join(self.root, static_check.BASELINE), encoding="utf-8") as f:
            self.assertEqual(json.load(f), [self.ROW])
        self.write("ghost/x.py", self.BAD)
        self.check(code=0)
        self.baseline(self.ROW, gone)
        self.assertIn("1 entries already fixed", self.check(code=1))
        self.assertIn("1 entries already fixed", self.check("lint", code=1))
        self.check("types", code=0)
        self.check("--prune", code=0)
        self.check(code=0)

    def test_an_entry_the_base_commit_does_not_have_fails(self):
        self.write("ghost/x.py", self.BAD)
        self.baseline()
        self.git("init", "-q", "-b", "main")
        self.commit()
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.baseline(self.ROW)
        self.assertIn("the list only gets shorter", self.check(code=1))
        self.commit()
        self.assertIn("the list only gets shorter", self.check(code=1), "committing it on a branch changes nothing")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.check(code=0)

    def test_main_getting_shorter_does_not_fail_an_older_branch(self):
        self.write("ghost/x.py", self.BAD)
        self.baseline(self.ROW)
        self.git("init", "-q", "-b", "main")
        self.commit()
        self.git("checkout", "-qb", "work")
        self.commit()
        self.git("checkout", "-q", "main")
        self.write("ghost/x.py", "")
        self.baseline()
        self.commit()
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "work")
        self.check(code=0)

    def test_a_list_that_cannot_be_read_fails(self):
        for text in ("", "{}", "[1]", '[["a", "b"]]', "<<<<<<< HEAD\n[]\n", "null"):
            with self.subTest(text):
                self.write(static_check.BASELINE, text)
                self.assertIn("cannot read scripts/static_baseline.json", self.check(code=1))

    def test_a_long_list_of_findings_fits_the_last_40_lines_with_its_fixes(self):
        self.write("ghost/x.py", "".join("def f%d(t):\n    return missing%d\n" % (i, i) for i in range(200)) + self.BAD)
        lines = self.check(code=1).splitlines()
        self.assertLess(len(lines), 40)
        self.assertIn("...and 181 more", lines)
        self.assertIn("Fix undefined-name: " + static_check.FIXES["undefined-name"], lines)


class TestThisRepo(unittest.TestCase):
    def test_every_old_finding_is_real_and_no_new_one_exists(self):
        with open(os.path.join(REPO, static_check.BASELINE), encoding="utf-8") as f:
            old = static_check.entries(f.read())
        now = collections.Counter(tuple(f[:4]) for f in static_check.findings(REPO, static_check.FIXES))
        self.assertEqual(now, old, "correct each finding that is not listed; take each fixed one off with "
                                   "python3 -I scripts/static_check.py --prune")


if __name__ == "__main__":
    unittest.main()
