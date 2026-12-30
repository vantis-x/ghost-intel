"""The lint and the type check for every Python file in this repo. Reads the code, never runs it, never changes it.
Standard library only, Python 3.9: a developer needs nothing beyond the python3 that runs the tests.

    python3 -I scripts/static_check.py [lint | types]     both when neither is named; exits 1 on a finding
    python3 -I scripts/static_check.py --prune            take fixed findings off scripts/static_baseline.json

A type is reported only when it is known for certain; anything the code leaves open passes.
scripts/static_baseline.json lists old findings by rule, file, function and line of code. No command adds to it, and an entry that
the base commit does not have fails the check.
"""
import argparse, ast, builtins, collections, dis, importlib, importlib.util, inspect, json, os, re, subprocess, sys, sysconfig, warnings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = "scripts/static_baseline.json"
OLDEST = (3, 9)                 # requires-python in pyproject.toml: the python3 every Mac's command line tools bring
SHOWN = 20                      # check.sh prints the last 40 lines of a failed step; findings and their fixes must fit

LINT = {
    "undefined-name": "Define or import the name, or correct its spelling.",
    "syntax": "Write it in syntax Python 3.9 accepts; that is the python3 users have.",
    "no-time-limit": "Pass timeout=<seconds> and handle subprocess.TimeoutExpired, so a stuck child never holds the card or the build.",
    "unguarded-json": "Read it with State.read_json or State.read_jsonl, or catch ValueError around it and carry on without the file.",
    "fixed-wait": "Poll for the result in a loop with a deadline of patient(seconds) (tests/support.py), not for a number of seconds.",
    "write-in-place": "Save with State.write_json or State.append_jsonl, or open it with State.open_private: they keep the file private and whole when a write is cut off.",
    "project-key": "Name the file with memory.safe_name (a build: builds.safe) and compare two project names with memory.same_project; a hook asks `ghost-page session` for the key. A second cleaner or a plain == lets two names share one file, or gives one name two.",
    "link-parent": "Clean the typed path with true_path (ghost/state.py; _true_path in scripts/hooks_install.py): it follows a folder link before it steps up from it.",
}
TYPES = {
    "wrong-return": "Return the type the function declares, or correct the declaration.",
    "wrong-argument": "Pass the type the parameter declares, or correct the declaration.",
    "wrong-value": "Assign the type the variable declares, or correct the declaration.",
    "bad-call": "Match the call to the function's parameters.",
    "missing-attribute": "Use a name that exists there (Python 3.9 for the standard library), or define it.",
    "wrong-unpack": "Unpack as many values as the function returns.",
    "bad-operand": "Convert one side first, for example with str() or int().",
}
FIXES = {**LINT, **TYPES}

Finding = collections.namedtuple("Finding", "rule file scope code line message")
Target = collections.namedtuple("Target", "kind module node bound")        # kind: def, class, module, std
FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
COMPS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


# ---------------------------------------------------------------- reading the code

class Scope:
    def __init__(self, node, parent, name):
        self.node, self.parent, self.name = node, parent, name
        self.names = collections.defaultdict(list)          # name -> [(how it is bound, node)]
        self.outer = set()                                  # names declared global or nonlocal here

    def find(self, name):
        """The scope that owns name when it is read here, as Python looks it up, or None."""
        scope, first = self, True
        while scope is not None:
            if name in scope.names and name not in scope.outer and (first or not isinstance(scope.node, ast.ClassDef)):
                return scope
            scope, first = scope.parent, False
        return None


class Module(ast.NodeVisitor):
    def __init__(self, path, source):
        self.path, self.lines = path, source.decode("utf-8", "replace").splitlines()
        parts = path[:-3].split("/")
        self.package = parts[-1] == "__init__"
        self.name = ".".join(parts[:-1] if self.package else parts)
        self.findings, self.scopes, self.up = [], {}, {}
        self.nodes = collections.defaultdict(list)
        self.asked = set()                                  # attribute names the file tests with hasattr or getattr
        self.makes_names = self.makes_members = False       # writes to globals(), or setattr(self, ...) with a name made at run time
        self.tree = ast.parse(source, path, feature_version=OLDEST)
        self.top = self.scope = Scope(self.tree, None, "")
        self.scopes[self.tree] = self.top
        self.generic_visit(self.tree)

    def report(self, rule, node, message):
        line = getattr(node, "lineno", 1)
        code = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        self.findings.append(Finding(rule, self.path, self.at(node).name, code, line, message))

    def at(self, node):
        while node not in self.scopes and node in self.up:
            node = self.up[node]
        return self.scopes.get(node, self.top)

    def parents(self, node):
        """(parent, child) pairs from node up to the function that holds it."""
        while node in self.up and not isinstance(node, FUNCS + (ast.Lambda,)):
            yield self.up[node], node
            node = self.up[node]

    # -- one walk: parents, scopes, and how every name is bound
    def generic_visit(self, node):
        for child in ast.iter_child_nodes(node):
            self.up[child] = node
            self.nodes[type(child)].append(child)
            self.visit(child)

    def bind(self, name, how, node):
        self.scope.names[name].append((how, node))

    def inside(self, node, name, outside):
        """Visit node as a new scope; the children in outside belong to the scope around it."""
        outside = [x for x in outside if x is not None]
        for x in outside:
            self.up[x] = node
            self.nodes[type(x)].append(x)
            self.visit(x)
        around = self.scope
        self.scope = self.scopes[node] = Scope(node, around, (around.name + "." if around.name else "") + name)
        args = getattr(node, "args", None)
        if isinstance(args, ast.arguments):
            for a in args.posonlyargs + args.args + args.kwonlyargs:
                self.bind(a.arg, "param", a)
            for a in (args.vararg, args.kwarg):
                if a:
                    self.bind(a.arg, "open", a)
        for child in ast.iter_child_nodes(node):
            if child in outside or child is args:
                continue
            self.up[child] = node
            self.nodes[type(child)].append(child)
            self.visit(child)
        self.scope = around

    def visit_FunctionDef(self, node):
        self.bind(node.name, "def", node)
        a = node.args
        notes = [x.annotation for x in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg] if x]
        self.inside(node, node.name, node.decorator_list + a.defaults + a.kw_defaults + notes + [node.returns])
    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        self.inside(node, "<lambda>", node.args.defaults + node.args.kw_defaults)

    def visit_ClassDef(self, node):
        self.bind(node.name, "class", node)
        self.inside(node, node.name, node.decorator_list + node.bases + node.keywords)

    def visit_Import(self, node):
        for a in node.names:
            self.bind(a.asname or a.name.split(".")[0], "import", (a.name if a.asname else a.name.split(".")[0], None))

    def visit_ImportFrom(self, node):
        for a in node.names:
            self.bind(a.asname or a.name, "import", (self.absolute(node), a.name, node))

    def absolute(self, node):
        if not node.level:
            return node.module
        parts = self.name.split(".")
        keep = len(parts) - node.level + self.package
        return ".".join(parts[:max(keep, 0)] + ([node.module] if node.module else []))

    def visit_Global(self, node):
        self.scope.outer.update(node.names)
        for name in node.names:
            owner = self.top if isinstance(node, ast.Global) else self.scope.parent.find(name) or self.top
            owner.names[name].append(("open", node))
    visit_Nonlocal = visit_Global

    def visit_ExceptHandler(self, node):
        if node.name:
            self.bind(node.name, "open", node)
        self.generic_visit(node)

    def visit_Name(self, node):
        if not isinstance(node.ctx, ast.Load):
            up = self.up[node]
            if isinstance(up, ast.Assign) or isinstance(up, ast.NamedExpr) and up.target is node:
                self.bind(node.id, "value", up.value)
            elif isinstance(up, ast.AnnAssign):
                self.bind(node.id, "noted", up)
            elif isinstance(up, ast.withitem):
                self.bind(node.id, "with", up.context_expr)
            else:
                self.bind(node.id, "open", node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in ("hasattr", "getattr", "isinstance", "setattr") and node.args:
            name = node.args[1] if len(node.args) > 1 else None
            if isinstance(name, ast.Constant):
                self.asked.add(name.value)
            elif node.func.id == "setattr" and getattr(node.args[0], "id", "") in ("self", "cls"):
                self.makes_members = True
            if node.func.id == "isinstance" and isinstance(node.args[0], ast.Name):
                self.bind_checked(node.args[0].id, node)
        if isinstance(node.func, ast.Name) and node.func.id == "globals":
            up = self.up[node]
            self.makes_names |= isinstance(up, ast.Attribute) and up.attr in ("update", "setdefault") or \
                isinstance(up, ast.Subscript) and not isinstance(up.ctx, ast.Load) or isinstance(up, (ast.Assign, ast.Call))
        self.generic_visit(node)

    def bind_checked(self, name, node):
        """A name the code asks the type of may hold several types: never claim to know it."""
        owner = self.scope.find(name)
        (owner or self.scope).names[name].append(("open", node))


# ---------------------------------------------------------------- the lint

def undefined_names(m):
    """Every global a compiled scope reads must be bound in the module or built in."""
    if "*" in m.top.names:                                  # from here on any name may exist
        m.report("undefined-name", m.top.names["*"][0][1][2], "'import *' hides which names are defined")
        return
    if m.makes_names:
        return
    stores = {"STORE_NAME", "STORE_GLOBAL"}
    known = set(dir(builtins)) | {"__file__", "__builtins__", "__path__", "__annotations__", "__class__", "__module__", "__qualname__"}
    known |= set(m.top.names)
    todo = [compile(m.tree, m.path, "exec", dont_inherit=True)]
    while todo:
        code = todo.pop()
        todo += [c for c in code.co_consts if inspect.iscode(c)]
        if known.issuperset(code.co_names):
            continue
        ops, line = [], code.co_firstlineno
        for op in dis.get_instructions(code):
            start = getattr(op, "line_number", None) or op.starts_line
            line = start if isinstance(start, int) and not isinstance(start, bool) else line
            ops.append((op.opname, op.argval, line))
        own = {name for op, name, _ in ops if op in stores}
        for op, name, line in ops:
            if op in ("LOAD_GLOBAL", "LOAD_NAME") and name not in known and name not in own:
                node = next((n for n in m.nodes[ast.Name] if n.id == name and n.lineno == line), None) or ast.Pass(lineno=line)
                if not catches(m, node, ("NameError",)):
                    m.report("undefined-name", node, "undefined name '%s'" % name)


def dotted(m, node):
    """'subprocess.run' for a call however it was imported, or ''."""
    if isinstance(node, ast.Attribute):
        base = dotted(m, node.value)
        return base and base + "." + node.attr
    if isinstance(node, ast.Name):
        owner = m.at(node).find(node.id)
        bound = owner.names[node.id] if owner else []
        if bound and all(how == "import" for how, _ in bound):
            module, name = bound[0][1][:2]
            return "%s.%s" % (module, name) if name else module
    return ""


def is_none(node):
    return isinstance(node, ast.Constant) and node.value is None


def limited(call, position=None):
    """True when the call passes a time limit, or passes **options that may hold one."""
    for k in call.keywords:
        if k.arg is None or k.arg == "timeout":
            return k.arg is None or not is_none(k.value)
    if any(isinstance(a, ast.Starred) for a in call.args):
        return True
    return position is not None and len(call.args) > position and not is_none(call.args[position])


def holds_popen(m, node):
    if isinstance(node, ast.Call):
        return dotted(m, node.func) == "subprocess.Popen"
    if not isinstance(node, ast.Name):
        return False
    owner = m.at(node).find(node.id)
    return bool(owner) and any(how in ("value", "with") and isinstance(v, ast.Call) and holds_popen(m, v) for how, v in owner.names[node.id])


def time_limits(m):
    if m.path.startswith("tests/"):                          # scripts/run_tests.py stops a stuck test itself
        return
    for call in m.nodes[ast.Call]:
        name = dotted(m, call.func)
        method = call.func.attr if isinstance(call.func, ast.Attribute) else ""
        if name in ("subprocess.run", "subprocess.call", "subprocess.check_call", "subprocess.check_output"):
            endless = not limited(call)
        elif name == "urllib.request.urlopen":
            endless = not limited(call, 2)
        elif name in ("os.system", "os.popen", "subprocess.getoutput", "subprocess.getstatusoutput"):
            endless = True
        else:
            endless = (method == "communicate" and not limited(call, 1) or
                       method == "wait" and holds_popen(m, call.func.value) and not limited(call, 0))
        if endless:
            m.report("no-time-limit", call, "%s waits with no time limit" % (name or method))


def catches(m, node, wanted):
    """True when a try (or suppress) around node, in the same function, catches one of the wanted exceptions."""
    def has(kind):
        kinds = kind.elts if isinstance(kind, ast.Tuple) else [kind]
        return any(getattr(k, "attr", getattr(k, "id", "")) in wanted for k in kinds)
    for up, child in m.parents(node):
        if isinstance(up, ast.Try) and child in up.body and any(h.type is None or has(h.type) for h in up.handlers):
            return True
        if isinstance(up, (ast.With, ast.AsyncWith)) and child in up.body:
            for item in up.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and dotted(m, call.func) == "contextlib.suppress" and any(has(a) for a in call.args):
                    return True
    return False


def refuses(m, node):
    """True when the function raises ValueError itself: bad text is an answer its callers handle."""
    here = m.at(node)
    return any(m.at(r) is here and "ValueError" in ast.dump(r.exc) for r in m.nodes[ast.Raise] if r.exc)


def guarded_json(m):
    if not m.path.startswith("ghost/"):
        return
    for call in m.nodes[ast.Call]:
        if dotted(m, call.func) not in ("json.load", "json.loads"):
            continue
        source = call.args[0] if call.args else None
        own = isinstance(source, ast.Constant) or isinstance(source, ast.Call) and dotted(m, source.func) == "json.dumps"
        if not own and not catches(m, call, ("ValueError", "JSONDecodeError", "Exception", "BaseException")) and not refuses(m, call):
            m.report("unguarded-json", call, "a damaged or half-written file would stop the command here")


def seconds(m, node):
    """True when node is a plain number of seconds: a literal, arithmetic on literals, or a name that only ever holds one."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (int, float)) and node.value > 0
    if isinstance(node, ast.BinOp):
        return seconds(m, node.left) and seconds(m, node.right)
    if isinstance(node, ast.Name):
        owner = m.at(node).find(node.id)
        bound = owner.names[node.id] if owner else []
        return len(bound) == 1 and bound[0][0] == "value" and not isinstance(bound[0][1], ast.Name) and seconds(m, bound[0][1])
    return False


def fixed_waits(m):
    """The waits of the tests themselves. A function made inside a test plays a slow model or window, so its pace is its own."""
    if not m.path.startswith("tests/"):
        return
    for call in m.nodes[ast.Call]:
        if dotted(m, call.func) != "time.sleep" or not call.args or not seconds(m, call.args[0]):
            continue
        around = m.at(call).parent
        if around is not None and isinstance(around.node, FUNCS + (ast.Lambda,)):
            continue
        polls = False
        for up, _ in m.parents(call):
            if isinstance(up, ast.While) and not isinstance(up.test, ast.Constant):
                polls = True
            elif isinstance(up, (ast.For, ast.While)):
                polls = polls or any(isinstance(x, (ast.Break, ast.Return, ast.Raise)) for x in ast.walk(up))
        if not polls:
            m.report("fixed-wait", call, "the test waits a fixed time, which runs out on a busy machine")


def saves_state(m, node):
    """True when the path is built by State.path or from State.root, here or in the variable's only value."""
    if isinstance(node, ast.Name):
        owner = m.at(node).find(node.id)
        bound = owner.names[node.id] if owner else []
        return len(bound) == 1 and bound[0][0] == "value" and not isinstance(bound[0][1], ast.Name) and saves_state(m, bound[0][1])
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr == "path" and getattr(f.value, "id", "") in ("state", "st"):
            return True
        return dotted(m, f) in ("os.path.join", "pathlib.Path") and bool(node.args) and saves_state(m, node.args[0])
    return isinstance(node, ast.Attribute) and node.attr == "root" and getattr(node.value, "id", "") in ("state", "st")


def state_writes(m):
    if not m.path.startswith("ghost/") or m.path == "ghost/state.py":
        return
    for call in m.nodes[ast.Call]:
        mode = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "mode"), None)
        if isinstance(call.func, ast.Name) and call.func.id == "open" and call.args:
            writes = isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) & set("wax+")
            path = call.args[0]
        else:
            writes = isinstance(call.func, ast.Attribute) and call.func.attr in ("write_text", "write_bytes")
            path = call.func.value if writes else None
        if writes and saves_state(m, path):
            m.report("write-in-place", call, "a memory file is written in place")


# ---------------------------------------------------------------- one key maker (ghost/memory.py)

CLEANS = re.compile(r"\[\^|\\[Ws]")
KEY_CLASS = re.compile(r"\[\^(?:[a-z]-[a-z]|[A-Z]-[A-Z]|0-9|\\[dw]|[_\-\\ .])+\]")     # the same, of nothing but letters, digits, _ - .
KEY_MAKERS = {("ghost/memory.py", f) for f in ("_key", "_project_key", "safe_name", "same_project", "build_key", "_legacy_plain", "old_keys", "old_notice", "old_build_key")}
# Not keys of ours: how Claude Code itself spells a folder's path as the name of its session folder.
KEY_MAKERS |= {("ghost/autoseed.py", "_enc"), ("ghost/scoreboard.py", "_hint")}
# A guard, exact on purpose: a waiting card goes only to the session whose command spelled its project letter for letter.
KEY_MAKERS |= {("ghost/wake.py", "_takes")}
PROJECT_FIELDS = ("project", "proj", "project_name")
NAMED = PROJECT_FIELDS + ("name", "build", "build_name")
SHELL_CLEAN = re.compile(r"\btr\s+-(?:cd|dc)\s+\S*(?:[a-zA-Z]-[a-zA-Z]|\[:(?:alpha|alnum|lower|upper):\])|\[\^(?:[a-z]-[a-z]|[A-Z]-[A-Z]|0-9|[_\-\\])+\]")
SHELL_VAR = r"\$\{?\w*proj\w*\}?\"?"                                  # "$project", ${other_project}
SHELL_SAME = re.compile(r"%s\s+(?:==?|!=)\s|\s(?:==?|!=)\s+\"?%s" % (SHELL_VAR, SHELL_VAR), re.I)
SHELL_STRIP = re.compile(r"\$\{\w*(?:proj\w*|name|build)//?\[![^]]+\]", re.I)
WRAPS = ("lower", "upper", "casefold", "strip", "lstrip", "rstrip", "title", "capitalize")


def assigned(m, node):
    if m and isinstance(node, ast.Name):
        owner = m.at(node).find(node.id)
        bound = owner.names[node.id] if owner else []
        if len(bound) == 1 and bound[0][0] == "value":
            return bound[0][1]
    return node


def names_project(node, fields=PROJECT_FIELDS, m=None):
    """True for `project`, x.project, x["project"] and x.get("project"): a project's name as it was typed or stored. Also through
    what only respells it: .lower(), .strip(), str(...), `project or ""`."""
    if isinstance(node, ast.BoolOp):
        return any(names_project(n, fields, m) for n in node.values)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in WRAPS:
        return names_project(node.func.value, fields, m)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "str" and node.args:
        return names_project(node.args[0], fields, m)
    if isinstance(node, (ast.Name, ast.Attribute)):
        name = node.id if isinstance(node, ast.Name) else node.attr
    elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        name = node.slice.value
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args \
            and isinstance(node.args[0], ast.Constant):
        name = node.args[0].value
    else:
        return False
    if isinstance(name, str) and (name in fields or name.endswith(("_project", "_proj"))):
        return True
    value = assigned(m, node)
    return value is not node and names_project(value, fields)


def one_key_maker(m):
    """A project or build name becomes a key in one place and two project names are compared in one place (ghost/memory.py)."""
    if not m.path.startswith(("ghost/", "hooks/")):
        return
    ours = lambda node: (m.path, m.at(node).name.split(".")[0]) in KEY_MAKERS
    for call in m.nodes[ast.Call]:
        fn, source = dotted(m, call.func), call
        if not fn and isinstance(call.func, ast.Attribute) and call.func.attr in ("sub", "subn", "findall", "finditer", "split"):
            source = assigned(m, call.func.value)
            if isinstance(source, ast.Call) and dotted(m, source.func) == "re.compile":
                fn = "re." + call.func.attr
        if ours(call) or not fn.startswith("re."):
            continue
        pattern = source.args[0] if source.args else next((k.value for k in source.keywords if k.arg == "pattern"), None)
        pattern = assigned(m, pattern)
        if not isinstance(pattern, ast.Constant) or not isinstance(pattern.value, str):
            continue
        if not CLEANS.search(pattern.value) and not (fn in ("re.findall", "re.finditer") and re.search(r"\[|\\w", pattern.value)):
            continue
        args = call.args[1:] if source is call else call.args
        rest = (n for a in args + [k.value for k in call.keywords] for n in ast.walk(a))
        kept = fn == "re.compile" and KEY_CLASS.fullmatch(pattern.value.rstrip("+*?"))
        if kept or any(names_project(n, NAMED, m) for n in rest):
            m.report("project-key", call, "a name is cleaned into a key here, outside the one key maker")
    for test in m.nodes[ast.Compare]:
        sides = [test.left] + test.comparators
        if ours(test) or not any(isinstance(op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)) for op in test.ops):
            continue
        fixed = lambda x: isinstance(x, ast.Constant) and x.value in (None, "", "(user notes)") or \
            isinstance(x, (ast.Tuple, ast.List, ast.Set)) and all(map(fixed, x.elts))
        rest = [x for x in sides if not names_project(x, m=m)]
        if len(rest) < len(sides) and not (rest and all(map(fixed, rest))):
            m.report("project-key", test, "two project names are compared as they were typed")


def shell_keys(root):
    """The same rule for the shell hooks: a hook never cleans a name itself (tr -cd, a [^a-z0-9_-] pattern) and never compares
    two project names itself ([ "$project" = "$other" ])."""
    def scripts(folder):
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            path = os.path.join(folder, name)
            if name.endswith(".sh"):
                yield path
            elif not name.startswith(".") and not os.path.islink(path) and os.path.isdir(path):
                yield from scripts(path)

    out = []
    for path in scripts(os.path.join(root, "hooks")):
        rel = os.path.relpath(path, root)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines, 1):
            if line.lstrip().startswith("#"):
                continue
            if SHELL_CLEAN.search(line) or SHELL_STRIP.search(line):
                out.append(Finding("project-key", rel, "", line.strip(), i, "a hook cleans a name into a key itself"))
            if SHELL_SAME.search(line):
                out.append(Finding("project-key", rel, "", line.strip(), i, "a hook compares two project names as they were typed"))
    return out


def typed(m, node, seen=()):
    """True when the path was typed by a person: it holds os.path.expanduser, a command-line value (parse_args) or a setting
    (os.environ), here or in a value its variable was given."""
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and (dotted(m, n.func) in ("os.path.expanduser", "os.environ.get", "os.getenv") or
                                        isinstance(n.func, ast.Attribute) and n.func.attr in ("parse_args", "parse_known_args")):
            return True
        if isinstance(n, ast.Subscript) and dotted(m, n.value) == "os.environ":
            return True
        if isinstance(n, ast.Name) and n.id not in seen:
            owner = m.at(n).find(n.id)
            if owner and any(how == "value" and typed(m, v, seen + (n.id,)) for how, v in owner.names[n.id]):
                return True
    return False


def typed_paths(m):
    if m.path.startswith("tests/"):
        return
    for call in m.nodes[ast.Call]:
        name = dotted(m, call.func)
        if name in ("os.path.abspath", "os.path.normpath") and call.args and typed(m, call.args[0]):
            m.report("link-parent", call, '%s drops "link/.." as text, so a typed path can name another folder' % name)


# ---------------------------------------------------------------- the types

NUMBERS = {"bool": {"int", "float", "complex"}, "int": {"float", "complex"}, "float": {"complex"}}
PLAIN = {"int", "str", "float", "bool", "bytes", "list", "dict", "set", "tuple", "frozenset", "complex"}
CONTAINERS = {"List": "list", "Dict": "dict", "Set": "set", "Tuple": "tuple", "FrozenSet": "frozenset"}
RETURNS = {"len": "int", "ord": "int", "hash": "int", "id": "int", "repr": "str", "chr": "str", "ascii": "str", "hex": "str", "bin": "str",
           "format": "str", "input": "str", "sorted": "list", "dir": "list", "isinstance": "bool", "issubclass": "bool", "callable": "bool",
           "hasattr": "bool", "any": "bool", "all": "bool", **{t: t for t in PLAIN}}
STR_METHODS = {**dict.fromkeys("strip lstrip rstrip lower upper title capitalize casefold replace join format zfill ljust rjust center "
                               "removeprefix removesuffix swapcase expandtabs translate".split(), "str"),
               **dict.fromkeys("split rsplit splitlines".split(), "list"), **dict.fromkeys("find rfind index rindex count".split(), "int"),
               **dict.fromkeys("startswith endswith isdigit isalpha isalnum isspace isupper islower isidentifier".split(), "bool"),
               "encode": "bytes", "partition": "tuple", "rpartition": "tuple"}
KEEPS_SIGNATURE = {"staticmethod", "classmethod", "functools.lru_cache", "functools.cache", "contextlib.contextmanager"}


class Types:
    """What is certain about the project's own calls, attributes and declared types. None always means: not known."""

    def __init__(self, modules):
        self.modules = {m.name: m for m in modules}
        self.std, self.busy, self.returned = {}, set(), {}
        self.defined = collections.Counter(n for m in modules for s in m.scopes.values() if isinstance(s.node, ast.ClassDef) for n in s.names)
        self.shared = {getattr(b, "attr", getattr(b, "id", "")) for m in modules for c in m.nodes[ast.ClassDef] for b in c.bases}
        self.members = set(self.defined) | {a.attr for m in modules for a in m.nodes[ast.Attribute] if isinstance(a.ctx, ast.Store)}

    # -- names to what they stand for
    def std_module(self, name):
        if name not in self.std:
            self.std[name] = None
            try:
                spec = None if name.split(".")[0] in ("antigravity", "this", "idlelib") else importlib.util.find_spec(name)
                origin = (spec.origin or "") if spec else ""
                home = os.path.realpath(sysconfig.get_path("stdlib"))
                inside = os.path.realpath(origin).startswith(home + os.sep) and "site-packages" not in origin
                if spec and (origin in ("built-in", "frozen") or inside):
                    self.std[name] = importlib.import_module(name)
            except Exception:                                # not on this machine: nothing is known about it
                pass
        return self.std[name]

    def module(self, name):
        if name in self.modules:
            return Target("module", self.modules[name], None, False)
        found = self.std_module(name) if name else None
        return Target("std", None, found, False) if found else None

    def member(self, target, name):
        """What target.name is; None when it is not known (missing_attributes says when it cannot exist)."""
        if target.kind == "module":
            m = target.module
            if name in m.top.names:
                return self.bound(m, m.top, name)
            return self.module(m.name + "." + name)
        if target.kind == "std" and (inspect.ismodule(target.node) or inspect.isclass(target.node)) and hasattr(target.node, name):
            return Target("std", None, getattr(target.node, name), False)
        if target.kind == "class":
            return self.method(target, name, False)
        return None

    def bound(self, m, scope, name):
        """The one thing name stands for in scope, or None."""
        ways = scope.names[name]
        if len(ways) != 1:
            return None
        how, node = ways[0]
        if how in ("def", "class"):
            return Target(how, m, node, False)
        if how == "import" and (scope, name) not in self.busy:       # an import can lead back to itself
            self.busy.add((scope, name))
            try:
                base = self.module(node[0])
                return base if node[1] is None or base is None else self.member(base, node[1])
            finally:
                self.busy.discard((scope, name))
        return None

    def resolve(self, m, node):
        if isinstance(node, ast.Name):
            owner = m.at(node).find(node.id)
            if owner:
                return self.bound(m, owner, node.id)
            return Target("std", None, getattr(builtins, node.id), False) if hasattr(builtins, node.id) else None
        if not isinstance(node, ast.Attribute):
            return None
        if isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
            me = self.this_class(m, node.value)
            return self.method(me, node.attr, node.value.id == "self") if me else None
        base = self.resolve(m, node.value)
        return self.member(base, node.attr) if base else None

    def this_class(self, m, name):
        owner = m.at(name).find(name.id)
        if not owner or len(owner.names[name.id]) != 1 or owner.names[name.id][0][0] != "param":
            return None
        cls = owner.parent
        first = owner.node.args.args[:1] if isinstance(owner.node, FUNCS) else []
        if first and first[0].arg == name.id and cls and isinstance(cls.node, ast.ClassDef):
            return Target("class", m, cls.node, False)
        return None

    def family(self, target):
        """[class targets from target up], and whether every base is known."""
        out, todo, whole = [], [target], not target.node.keywords
        while todo:
            t = todo.pop(0)
            if t in out:
                continue
            out.append(t)
            if t.kind == "class":
                for base in t.node.bases:
                    found = self.resolve(t.module, base)
                    if found and (found.kind == "class" or found.kind == "std" and inspect.isclass(found.node)):
                        todo.append(found)
                    else:
                        whole = False
        return out, whole

    def method(self, cls, name, on_instance):
        if on_instance and cls.node.name in self.shared and self.defined[name] > 1:
            return None                                      # a subclass may bring its own
        for t in self.family(cls)[0]:
            if t.kind == "std":
                return None
            scope = t.module.scopes[t.node]
            if name in scope.names:
                got = self.bound(t.module, scope, name)
                if not got or got.kind != "def":
                    return None
                marks = [getattr(d, "id", "") for d in got.node.decorator_list]
                return got._replace(bound="classmethod" in marks or on_instance and "staticmethod" not in marks)
        return None

    def signature_kept(self, target):
        return all((dotted(target.module, d.func if isinstance(d, ast.Call) else d) or getattr(d, "id", "")) in KEEPS_SIGNATURE
                   for d in target.node.decorator_list)

    # -- expressions to types
    def declared(self, m, note):
        if note is None:
            return None
        if isinstance(note, ast.Constant):
            if note.value is None:
                return {"None"}
            if isinstance(note.value, str):
                try:
                    inner = ast.parse(note.value, mode="eval").body
                except SyntaxError:
                    return None
                for n in ast.walk(inner):
                    m.up.setdefault(n, note)
                return self.declared(m, inner)
            return None
        if isinstance(note, ast.BinOp) and isinstance(note.op, ast.BitOr):
            return self.union([self.declared(m, note.left), self.declared(m, note.right)])
        base, inner = (note.value, note.slice) if isinstance(note, ast.Subscript) else (note, None)
        if isinstance(inner, getattr(ast, "Index", ())):
            inner = getattr(inner, "value", inner)
        name = dotted(m, base) or getattr(base, "id", "")
        short = name[len("typing."):] if name.startswith("typing.") else name
        if inner is not None and short in ("Optional", "Union"):
            parts = inner.elts if isinstance(inner, ast.Tuple) else [inner]
            return self.union([self.declared(m, p) for p in parts] + ([{"None"}] if short == "Optional" else []))
        if short in CONTAINERS and name != short:
            return {CONTAINERS[short]}
        found = self.resolve(m, base)
        if found and found.kind == "std" and inspect.isclass(found.node) and found.node.__name__ in PLAIN:
            return {found.node.__name__}
        return self.instance(found)

    def instance(self, target):
        if target and target.kind == "class" and not target.node.bases and not target.node.keywords and not target.node.decorator_list:
            return {"%s.%s" % (target.module.name, target.node.name)}
        return None

    @staticmethod
    def union(types):
        return None if any(t is None for t in types) or not types else set().union(*types)

    def infer(self, m, node):
        if node in self.busy or len(self.busy) > 40:
            return None
        self.busy.add(node)
        try:
            return self.infer_node(m, node)
        finally:
            self.busy.discard(node)

    def infer_node(self, m, node):
        if isinstance(node, ast.Constant):
            return None if node.value is Ellipsis else {"None" if node.value is None else type(node.value).__name__}
        for kinds, name in (((ast.JoinedStr,), "str"), ((ast.List, ast.ListComp), "list"), ((ast.Dict, ast.DictComp), "dict"),
                            ((ast.Set, ast.SetComp), "set"), ((ast.Tuple,), "tuple"), ((ast.Compare,), "bool")):
            if isinstance(node, kinds):
                return {name}
        if isinstance(node, ast.UnaryOp):
            return {"bool"} if isinstance(node.op, ast.Not) else None if isinstance(node.op, ast.Invert) else self.infer(m, node.operand)
        if isinstance(node, ast.BinOp):
            return self.operation(node, self.infer(m, node.left), self.infer(m, node.right))
        if isinstance(node, ast.IfExp):
            return self.union([self.infer(m, node.body), self.infer(m, node.orelse)])
        if isinstance(node, ast.BoolOp):
            return self.union([self.infer(m, v) for v in node.values])
        if isinstance(node, ast.NamedExpr):
            return self.infer(m, node.value)
        if isinstance(node, ast.Name):
            return self.variable(m, node)
        if isinstance(node, ast.Call):
            return self.result(m, node)
        return None

    @staticmethod
    def operation(node, left, right):
        if left == {"str"} and isinstance(node.op, ast.Mod):
            return {"str"}
        if left is None or right is None or len(left) > 1 or len(right) > 1:
            return None
        a, b = min(left), min(right)
        if a in ("int", "bool") and b in ("int", "bool"):
            return None if isinstance(node.op, ast.Pow) else {"float"} if isinstance(node.op, ast.Div) else {"int"}
        if a in NUMBERS and b in NUMBERS:
            return {"float"}
        return {a} if a == b and isinstance(node.op, ast.Add) and a in ("str", "list", "tuple", "bytes") else None

    def variable(self, m, node):
        owner = m.at(node).find(node.id)
        if not owner:
            return None
        for up, _ in m.parents(node):
            if isinstance(up, COMPS) and any(isinstance(n, ast.Name) and n.id == node.id for g in up.generators for n in ast.walk(g.target)):
                return None
        types = []
        for how, bound in owner.names[node.id]:
            if how == "value":
                types.append(self.infer(m, bound))
            elif how == "noted" or how == "param":
                types.append(self.declared(m, bound.annotation))
            else:
                return None
            if types[-1] is None:
                return None
        return self.union(types)

    def result(self, m, call):
        target = self.resolve(m, call.func)
        if target is None:
            f = call.func
            if isinstance(f, ast.Attribute) and self.infer(m, f.value) == {"str"} and f.attr in STR_METHODS:
                return {STR_METHODS[f.attr]}
            return None
        if target.kind == "std":
            name = getattr(target.node, "__name__", "")
            return {RETURNS[name]} if name in RETURNS and getattr(builtins, name, None) is target.node else None
        if target.kind == "class":
            return self.instance(target)
        return self.returns(target) if target.kind == "def" else None

    def own(self, target, *kinds):
        """The nodes of these kinds in the function's own body, nested functions left out."""
        m = target.module
        return [n for k in kinds for n in m.nodes[k] if m.at(n) is m.scopes[target.node]]

    def plain(self, target):
        """True when calling the function gives what its return statements say."""
        marks = {getattr(d, "id", "") for d in target.node.decorator_list}
        return isinstance(target.node, ast.FunctionDef) and marks <= {"staticmethod", "classmethod"} \
            and not self.own(target, ast.Yield, ast.YieldFrom)

    def returns(self, target):
        if target.node not in self.returned:
            self.returned[target.node] = None                # a function that calls itself: not known while it is being read
            if self.plain(target):
                if target.node.returns is not None:
                    got = self.declared(target.module, target.node.returns)
                else:
                    got = self.union([{"None"} if r.value is None else self.infer(target.module, r.value) for r in self.own(target, ast.Return)]
                                     + ([{"None"}] if falls_through(target.node.body) else []))
                self.returned[target.node] = got
        return self.returned[target.node]

    @staticmethod
    def fits(actual, wanted):
        return any(t in wanted or NUMBERS.get(t, set()) & wanted or "." in t and any("." in w for w in wanted) for t in actual)

    def mismatch(self, m, node, wanted):
        """The type node surely has when it is not a wanted one, else ''."""
        if isinstance(node, ast.IfExp):
            return self.mismatch(m, node.body, wanted) or self.mismatch(m, node.orelse, wanted)
        got = self.infer(m, node)
        if got is None:
            return ""
        target = self.resolve(m, node.func) if isinstance(node, ast.Call) else None
        promised = target and target.kind == "def" and target.node.returns is not None
        wrong = [t for t in sorted(got) if not self.fits({t}, wanted)]
        return " or ".join(wrong) if wrong and (promised or len(wrong) == len(got)) else ""

    # -- the checks
    def check(self, m):
        self.check_returns(m)
        self.check_calls(m)
        self.check_attributes(m)
        for node in m.nodes[ast.AnnAssign]:
            wanted = self.declared(m, node.annotation)
            wrong = wanted and node.value is not None and self.mismatch(m, node.value, wanted)
            if wrong:
                m.report("wrong-value", node, "holds %s, but is declared %s" % (wrong, " or ".join(sorted(wanted))))
        for node in m.nodes[ast.BinOp]:
            left, right = self.infer(m, node.left), self.infer(m, node.right)
            if isinstance(node.op, ast.Add) and left and right and len(left) == len(right) == 1 and self.clash(min(left), min(right)):
                m.report("bad-operand", node, "cannot add %s and %s" % (min(left), min(right)))
        for node in m.nodes[ast.Assign]:
            self.check_unpack(m, node)

    @staticmethod
    def clash(a, b):
        known = PLAIN | {"None"}
        return a in known and b in known and not (a == b and a in ("str", "bytes", "list", "tuple") or a in NUMBERS and b in NUMBERS
                                                  or a in NUMBERS and b == "complex" or a == "complex" and b in NUMBERS or a == b == "complex")

    def check_returns(self, m):
        for node in m.nodes[ast.FunctionDef] + m.nodes[ast.AsyncFunctionDef]:
            target = Target("def", m, node, False)
            wanted = self.declared(m, node.returns)
            if wanted is None or self.own(target, ast.Yield, ast.YieldFrom):
                continue
            says = " or ".join(sorted(wanted))
            for r in self.own(target, ast.Return):
                wrong = self.mismatch(m, r.value, wanted) if r.value is not None else "" if "None" in wanted else "None"
                if wrong:
                    m.report("wrong-return", r, "returns %s, but '%s' is declared to return %s" % (wrong, node.name, says))
            stub = all(isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) for s in node.body)
            if "None" not in wanted and not stub and falls_through(node.body):
                m.report("wrong-return", node, "'%s' can end without a return, but is declared to return %s" % (node.name, says))

    def check_calls(self, m):
        for call in m.nodes[ast.Call]:
            target = self.resolve(m, call.func)
            if target is None or catches(m, call, ("TypeError",)):
                continue
            name = ast.unparse(call.func)
            if name.rpartition(".")[2].startswith("__"):     # Python passes these their own first argument
                continue
            if target.kind == "std":
                wrong = std_call(target.node, call)
            else:
                if target.kind == "class":
                    target = self.constructor(target)
                if target is None or target.kind != "def" or not self.signature_kept(target):
                    continue
                params, wrong = match(target, call)
                for p, value in params:
                    wanted = self.declared(target.module, p.annotation)
                    kind = wanted and self.mismatch(m, value, wanted)
                    if kind:
                        m.report("wrong-argument", value, "passes %s, but '%s' of %s is declared %s"
                                 % (kind, p.arg, name, " or ".join(sorted(wanted))))
            if wrong:
                m.report("bad-call", call, "%s() %s" % (name, wrong))

    def constructor(self, cls):
        family, whole = self.family(cls)
        if not whole or any(t.kind == "class" and t.node.decorator_list for t in family):
            return None
        for t in family:
            if t.kind == "std" and t.node is not object:
                return None
            if t.kind == "class":
                names = t.module.scopes[t.node].names
                if "__new__" in names:
                    return None
                if "__init__" in names:
                    return self.method(cls, "__init__", True)
        return Target("def", cls.module, ast.parse("def __init__(self): pass").body[0], True)

    def check_attributes(self, m):
        for node in m.nodes[ast.Attribute]:
            if not isinstance(node.ctx, ast.Load) or node.attr in m.asked or node.attr.startswith("__"):
                continue
            where = ""
            if isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
                me = self.this_class(m, node.value)
                if me and node.attr not in self.members and me.node.name not in self.shared:
                    family, whole = self.family(me)
                    names = {n for t in family if t.kind == "class" for n in t.module.scopes[t.node].names}
                    std = any(t.kind == "std" and t.node is not object for t in family)
                    whole = whole and not any(t.kind == "class" and t.module.makes_members for t in family)
                    if whole and not std and not names & {"__getattr__", "__getattribute__", "__slots__"}:
                        where = "class %s" % me.node.name
            else:
                base = self.resolve(m, node.value)
                if base and self.lacks(base, node.attr):
                    where = "module %s" % base.module.name if base.kind == "module" else ast.unparse(node.value)
                elif base is None:
                    kinds = self.infer(m, node.value)
                    if kinds and kinds <= PLAIN and not any(hasattr(getattr(builtins, k), node.attr) for k in kinds):
                        where = " or ".join(sorted(kinds))
            if where and not catches(m, node, ("AttributeError", "Exception")):
                m.report("missing-attribute", node, "%s has no '%s'" % (where, node.attr))
        for node in m.nodes[ast.ImportFrom]:
            base = self.module(m.absolute(node) or "")
            for a in node.names:
                if base and a.name != "*" and self.lacks(base, a.name) and not catches(m, node, ("ImportError", "Exception")):
                    m.report("missing-attribute", node, "module %s has no '%s'" % (m.absolute(node), a.name))

    def lacks(self, base, name):
        if base.kind == "module":
            top = base.module.top.names
            return name not in top and not {"*", "__getattr__"} & set(top) and not base.module.makes_names and not name.startswith("__") and not self.module(base.module.name + "." + name)
        if base.kind != "std" or hasattr(base.node, name):
            return False
        return inspect.isclass(base.node) or inspect.ismodule(base.node) and not self.std_module(base.node.__name__ + "." + name)

    def check_unpack(self, m, node):
        for target in node.targets:
            if not isinstance(target, (ast.Tuple, ast.List)) or any(isinstance(e, ast.Starred) for e in target.elts):
                continue
            values = [node.value]
            if isinstance(node.value, ast.Call):
                called = self.resolve(m, node.value.func)
                if not called or called.kind != "def" or not self.plain(called) or falls_through(called.node.body):
                    continue
                values = [r.value for r in self.own(called, ast.Return)]
            sizes = set()
            while values:
                v = values.pop()
                if isinstance(v, ast.IfExp):
                    values += [v.body, v.orelse]
                else:
                    known = isinstance(v, ast.Tuple) and not any(isinstance(e, ast.Starred) for e in v.elts)
                    sizes.add(len(v.elts) if known else None)
            if sizes and None not in sizes and len(target.elts) not in sizes:
                m.report("wrong-unpack", node, "%s returns %s values, unpacked into %d"
                         % (ast.unparse(node.value)[:60], " or ".join(map(str, sorted(sizes))), len(target.elts)))


def falls_through(body):
    """True when the end of body can be reached."""
    last = body[-1] if body else None
    if isinstance(last, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
        return False
    if isinstance(last, ast.If):
        return falls_through(last.body) or falls_through(last.orelse)
    if isinstance(last, (ast.With, ast.AsyncWith)):
        return falls_through(last.body)
    if isinstance(last, ast.While):
        endless = isinstance(last.test, ast.Constant) and bool(last.test.value)
        return not endless or any(isinstance(n, ast.Break) for n in ast.walk(last))
    if isinstance(last, ast.Try):
        if last.finalbody and not falls_through(last.finalbody):
            return False
        return falls_through(last.orelse or last.body) or any(falls_through(h.body) for h in last.handlers)
    if isinstance(last, ast.Expr) and isinstance(last.value, ast.Call):
        return ast.unparse(last.value.func) not in ("sys.exit", "os._exit", "exit", "quit", "os.abort", "self.fail", "self.skipTest")
    return True


def std_call(target, call):
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return ""
    if not (inspect.isroutine(target) or inspect.isclass(target)) or (getattr(target, "__module__", "") or "").startswith("unittest.mock"):
        return ""
    try:
        signature = inspect.signature(target)
    except (TypeError, ValueError):
        return ""
    try:
        signature.bind(*[None] * len(call.args), **{k.arg: None for k in call.keywords})
    except TypeError as e:
        return "does not take this call: %s" % e
    return ""


def match(target, call):
    """-> [(parameter, value passed)], and what is wrong with the call or ''."""
    a = target.node.args
    places = (a.posonlyargs + a.args)[1 if target.bound else 0:]
    if target.bound and not a.posonlyargs + a.args:
        return [], ""
    stars = any(isinstance(x, ast.Starred) for x in call.args)
    given = [] if stars else list(zip(places, call.args))
    if not stars and len(call.args) > len(places) and not a.vararg:
        return given, "takes %d positional arguments but gets %d" % (len(places), len(call.args))
    by_name = {p.arg: p for p in places if p not in a.posonlyargs}
    by_name.update((p.arg, p) for p in a.kwonlyargs)
    taken = {p.arg for p, _ in given}
    for k in call.keywords:
        if k.arg is None:
            continue
        if k.arg not in by_name and not a.kwarg:
            return given, "has no parameter '%s'" % k.arg
        if k.arg in taken:
            return given, "gets '%s' twice" % k.arg
        if k.arg in by_name:
            given.append((by_name[k.arg], k.value))
        taken.add(k.arg)
    if stars or any(k.arg is None for k in call.keywords):
        return given, ""
    needed = places[:len(places) - len(a.defaults)] if a.defaults else places
    needed = needed + [p for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is None]
    left = [p.arg for p in needed if p.arg not in taken]
    return given, "is missing %s" % ", ".join("'%s'" % n for n in left) if left else ""


# ---------------------------------------------------------------- running it

def python_files(root):
    for folder, inner, files in os.walk(root):
        inner[:] = sorted(d for d in inner if not d.startswith(".") and d not in ("__pycache__", "node_modules"))
        for name in sorted(files):
            if name.endswith(".py"):
                yield os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/")


def findings(root, rules):
    modules, out = [], []
    for path in python_files(root):
        try:
            with open(os.path.join(root, path), "rb") as f:
                source = f.read()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m = Module(path, source)
                if "undefined-name" in rules:
                    undefined_names(m)
            modules.append(m)
        except (SyntaxError, ValueError, RecursionError, OSError) as e:
            line = getattr(e, "lineno", None) or 1
            out.append(Finding("syntax", path, "", (getattr(e, "text", "") or "").strip(), line, "cannot be read as Python 3.9: %s" % (getattr(e, "msg", "") or e)))
    if "no-time-limit" in rules:
        for m in modules:
            for check in (time_limits, guarded_json, fixed_waits, state_writes, typed_paths):
                check(m)
    if "project-key" in rules:
        for m in modules:
            one_key_maker(m)
        out += shell_keys(root)
    if "bad-call" in rules:
        types = Types(modules)
        for m in modules:
            types.check(m)
    out += [f for m in modules for f in m.findings]
    return sorted(set(out), key=lambda f: (f.file, f.line, f.rule, f.message))


def entries(text):
    rows = json.loads(text)
    if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 4 and all(isinstance(x, str) for x in r) for r in rows):
        raise ValueError("each entry must be [rule, file, function, line of code]")
    return collections.Counter(tuple(r) for r in rows)


def base_entries(root):
    """The baseline this work started from, or None where git has none."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith("GIT_CONFIG")}

    def git(*args):
        try:
            p = subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return p.stdout if p.returncode == 0 else None
    start = (git("merge-base", "origin/main", "HEAD") or "").strip()
    for commit in (start, "origin/main", "HEAD"):
        text = git("show", "%s:./%s" % (commit, BASELINE)) if commit else None
        if text is not None:
            return entries(text)
    return None


def save(path, rows):
    lines = [json.dumps(r, ensure_ascii=False) for r in sorted(rows.elements())]
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write("[\n%s\n]\n" % ",\n".join(lines) if lines else "[]\n")
    os.replace(path + ".tmp", path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lint and type check for the Python in this repo.")
    ap.add_argument("part", nargs="?", choices=("lint", "types"))
    ap.add_argument("--prune", action="store_true", help="take fixed findings off the baseline; it never adds one")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    rules = {"lint": LINT, "types": {**TYPES, "syntax": ""}}.get(a.part, FIXES)
    path = os.path.join(a.root, BASELINE)
    try:
        with open(path, encoding="utf-8") as f:
            allowed = entries(f.read())
        base = base_entries(a.root)
    except FileNotFoundError:
        allowed, base = collections.Counter(), None
    except (OSError, ValueError) as e:
        print("FAILED: cannot read %s: %s\nFix: git checkout origin/main -- %s" % (BASELINE, e, BASELINE))
        return 1
    found = findings(a.root, rules)
    seen = collections.Counter(tuple(f[:4]) for f in found)
    fixed = collections.Counter({k: n for k, n in (allowed - seen).items() if k[0] in rules or k[0] not in FIXES})
    if a.prune:
        save(path, allowed - fixed)
        print("took %d fixed findings off %s, %d left" % (sum(fixed.values()), BASELINE, sum((allowed - fixed).values())))
        fixed = collections.Counter()
    new = [f for f in found if seen[tuple(f[:4])] > allowed[tuple(f[:4])]]
    grown = allowed - base if base is not None else collections.Counter()
    for f in new[:SHOWN]:
        print("%s:%d: %s [%s]" % (f.file, f.line, f.message, f.rule))
    if len(new) > SHOWN:
        print("...and %d more" % (len(new) - SHOWN))
    for rule in sorted({f.rule for f in new[:SHOWN]}):
        print("Fix %s: %s" % (rule, FIXES[rule]))
    for title, rows, fix in (("already fixed, still in", fixed, "Fix: python3 -I scripts/static_check.py --prune"),
                             ("added to", grown, "Fix: correct the code and take the entry out; the list only gets shorter")):
        if rows:
            print("%d entries %s %s, first: %s\n%s" % (sum(rows.values()), title, BASELINE, " | ".join(min(rows)), fix))
    if new or fixed or grown:
        print("FAILED: %d new findings" % len(new))
        return 1
    print("OK: no new findings; %d old ones in %s" % (sum(n for k, n in allowed.items() if k[0] in rules), BASELINE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
