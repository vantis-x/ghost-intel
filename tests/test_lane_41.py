"""Lane 41: security fixes before the repo is public. Scratch folders only: no window, no model call, never the real home folder.

1. No shipped command imports anything while the caller's folder is on Python's import path.
2. The skill never tells the agent to start a web server that other machines can reach.
3. Every command that turns a fork id into a file name checks the id first.
4. The seed's git calls cannot run a program the repo's own git config names.
"""
import ast, glob, json, os, re, shutil, subprocess, sys, tempfile, unittest

from tests.support import REPO, patient

from ghost import autoseed, fork, seed

WAIT = 120          # seconds for one command on a quiet machine; patient() stretches it when the machine is busy


def clean_env(tmp, **extra):
    """The caller's environment without anything that points at the real home, state or plugin."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GHOST_", "PYTHON", "CLAUDE_", "GIT_"))}
    home = os.path.join(tmp, "home")
    os.makedirs(os.path.join(tmp, "tmp"), exist_ok=True)
    os.makedirs(home, exist_ok=True)
    env.update({"HOME": home, "TMPDIR": os.path.join(tmp, "tmp"), "GHOST_STATE": os.path.join(tmp, "ghost_state"),
                "GHOST_PYTHON": sys.executable, "GHOST_PILL": "0", "GHOST_FEEDBACK": "0", "GHOST_WAKE_LIMIT": "2",
                "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
    env.update(extra)
    return env


def run(cmd, cwd, env, stdin=""):
    return subprocess.run(cmd, cwd=cwd, env=env, input=stdin, capture_output=True, text=True, timeout=patient(WAIT))


# ---------------------------------------------------------------- 1. the import path

def stdlib_names():
    names = set(getattr(sys, "stdlib_module_names", ()))
    for f in os.listdir(os.path.dirname(os.__file__)):
        names.add(f[:-3] if f.endswith(".py") else f)
    return sorted(n for n in names if re.fullmatch(r"[a-z][a-z0-9_]*", n) and n not in sys.builtin_module_names)


def plant_traps(folder, marks):
    """A project folder where every standard library name, `ghost`, `live` and the site hooks are files that leave a mark when imported."""
    # posix, not open(): a trap can be the first file Python reads at start (encodings), before open() exists
    body = ("import posix as _p\n_p.close(_p.open(%r + '/' + __name__.split('.')[0], _p.O_WRONLY | _p.O_CREAT, 0o600))\n"
            "raise ImportError('lane 41 trap: imported from the caller folder')\n" % marks)
    os.makedirs(marks)
    os.makedirs(folder)
    for name in stdlib_names() + ["sitecustomize", "usercustomize", "pip", "hooks_install"]:
        with open(os.path.join(folder, name + ".py"), "w") as f:
            f.write(body)
    for pkg in ("ghost", "live", "scripts"):
        os.makedirs(os.path.join(folder, pkg))
        for mod in ("__init__", "fork", "page", "refs", "sleep", "scoreboard", "seed", "window", "wake", "autoseed"):
            with open(os.path.join(folder, pkg, mod + ".py"), "w") as f:
                f.write(body)


FIX_IMPORTS = ("Fix: start Python with -I. A bin/ command instead hands Python a PYTHONPATH it built itself (the plugin folder, then only "
               "the caller's entries that are absolute, exist and have nothing to do with the caller's folder), and its `python -c` block "
               "drops the caller's folder (`if sys.path and sys.path[0] == \"\": del sys.path[0]`) before any import other than sys.")


class NoImportFromTheCallersFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="lane41-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.trap, self.marks = os.path.join(self.tmp, "project"), os.path.join(self.tmp, "marks")
        plant_traps(self.trap, self.marks)
        self.env = clean_env(self.tmp)
        self.state = self.env["GHOST_STATE"]

    def hit(self):
        return sorted(os.listdir(self.marks))

    def commands(self):
        """Every command the plugin ships, each with arguments that do no real work. bin/ and hooks/ are listed from disk, so a new
        command is covered the day it is added."""
        out = []
        per_bin = {"ghost-fork": [["later", "--state", self.state], ["seed", "--help"], ["autoseed", "--project", "x", "--dir", self.trap]],
                   "ghost-page": [["print", "--project", "x", "--state", self.state]],
                   "ghost-refs": [["list", "--project", "x", "--state", self.state]],
                   "ghost-score": [["--state", self.state, "--sessions", os.path.join(self.tmp, "sessions"), "--json"]],
                   "ghost-sleep": [["run", "--dry-run", "--state", self.state]]}
        for path in sorted(glob.glob(os.path.join(REPO, "bin", "*"))):
            for args in [["--help"], ["zz-not-a-command"]] + per_bin.get(os.path.basename(path), []):
                out.append(([path] + args, ""))
        transcript = os.path.join(self.tmp, "transcript.jsonl")
        with open(transcript, "w") as f:
            f.write(json.dumps({"type": "user", "message": "ghost-fork later --fork-id f20260101000000-abcdef"}) + "\n")
        base = {"session_id": "lane41", "cwd": self.trap, "transcript_path": transcript}
        inputs = [dict(base, tool_name="Write", tool_input={"file_path": os.path.join(self.trap, "index.html"), "content": "<html>"}),
                  dict(base, tool_name="Bash", tool_input={"command": "echo hi > index.html"}),
                  dict(base, tool_name="Edit", tool_input={"file_path": os.path.join(self.trap, "a.css"), "old_string": "",
                                                           "new_string": "a{}\n" * 30})]
        hooks = sorted(glob.glob(os.path.join(REPO, "hooks", "*.sh")), key=lambda p: (not p.endswith("prompt-nudge.sh"), p))
        for path in hooks:                               # prompt-nudge first: it writes the marker that makes fork-nudge start Python
            for data in inputs:
                out.append((["bash", path], json.dumps(data)))
        target = os.path.join(self.tmp, "claude-config")
        os.makedirs(target)
        out += [(["bash", os.path.join(REPO, "scripts", "setup.sh"), "--check"], ""),
                (["bash", os.path.join(REPO, "scripts", "setup.sh"), "--help"], ""),
                (["sh", os.path.join(REPO, "scripts", "install-hooks.sh"), "--target", target, "--dry-run"], ""),
                (["sh", os.path.join(REPO, "scripts", "uninstall-hooks.sh"), "--target", target, "--dry-run"], ""),
                (["bash", os.path.join(REPO, "nightly.sh"), "--dry-run", "--state", self.state], "")]
        return out

    def test_the_traps_are_live(self):
        run([sys.executable, "-c", "import json"], self.trap, self.env)
        self.assertEqual(self.hit(), ["json"], "the trap folder must catch a plain `python -c 'import json'`, or this file proves nothing")
        os.remove(os.path.join(self.marks, "json"))
        run([sys.executable, "-c", "pass"], self.trap, dict(self.env, PYTHONPATH="."))
        self.assertIn("encodings", self.hit(), "the trap folder must catch a Python that starts with PYTHONPATH=. (its first import, "
                                               "encodings, comes from that folder), or this file proves nothing")
        for name in self.hit():
            os.remove(os.path.join(self.marks, name))
        run([sys.executable, "-m", "pip", "--version"], self.trap, self.env)
        self.assertTrue(self.hit(), "the trap folder must catch a plain `python -m pip`, or this file proves nothing")

    def callers_paths(self):
        """Every way a caller's own PYTHONPATH can name the folder the command is called in (None = not set)."""
        link = os.path.join(self.tmp, "link")
        os.symlink(self.trap, link)
        sub_ = os.path.join(self.trap, "sub")
        os.makedirs(sub_)
        return [None, ".", self.trap, "", "./", "ghost/..", ":.", ".:", "x:.:y", link, self.trap + os.sep, os.path.join(self.trap, "sub", ".."),
                os.path.join(self.tmp, "nowhere") + ":" + self.trap, "*", os.path.dirname(self.trap) + "/./project"]

    def check(self, commands, pythonpath, cwd=None):
        bad = []
        env = dict(self.env) if pythonpath is None else dict(self.env, PYTHONPATH=pythonpath)
        for cmd, stdin in commands:
            run(cmd, cwd or self.trap, env, stdin)
            got = self.hit()
            if got:
                bad.append("PYTHONPATH=%r %s imported %s from the caller's folder" % (pythonpath, " ".join(cmd[:3]), ", ".join(got)))
                for name in got:
                    os.remove(os.path.join(self.marks, name))
        return bad

    def test_no_shipped_command_imports_from_the_callers_folder(self):
        commands = self.commands()
        self.assertGreaterEqual(len(commands), 25)
        wrappers = [c for c in commands if os.path.dirname(c[0][0]) == os.path.join(REPO, "bin")]
        self.assertGreaterEqual(len(wrappers), 15)
        bad = []
        for k, pythonpath in enumerate(self.callers_paths()):
            bad += self.check(commands if k < 3 else wrappers, pythonpath)       # the PYTHONPATH rule lives in the bin/ wrappers
        self.assertEqual(bad, [], "\n".join(bad) + "\n" + FIX_IMPORTS)

    def test_called_from_a_folder_inside_the_project(self):
        """The project's top folder on the caller's PYTHONPATH, the command run one folder down: still the project's files."""
        inner = os.path.join(self.trap, "sub")
        os.makedirs(inner)
        wrappers = [c for c in self.commands() if os.path.dirname(c[0][0]) == os.path.join(REPO, "bin")]
        bad = self.check(wrappers, self.trap, cwd=inner) + self.check(wrappers, "..", cwd=inner) + self.check(wrappers, self.tmp, cwd=inner)
        self.assertEqual(bad, [], "\n".join(bad) + "\n" + FIX_IMPORTS)

    def test_what_the_wrappers_hand_to_python(self):
        """Each bin/ command starts Python with the plugin folder first and only those of the caller's PYTHONPATH folders that are
        absolute, exist, and neither are, hold nor sit inside the folder it was called from."""
        out = os.path.join(self.tmp, "seen")
        shim = os.path.join(self.tmp, "shim.sh")
        with open(shim, "w") as f:
            f.write("#!/bin/sh\nprintf '%%s' \"$PYTHONPATH\" > '%s'\n" % out)
        os.chmod(shim, 0o755)
        far, spaced, star = (os.path.join(self.tmp, n) for n in ("far", "my libs", "st*r"))
        for d in (far, spaced, star, os.path.join(self.trap, "inner")):
            os.makedirs(d)
        os.symlink(self.trap, os.path.join(self.tmp, "link"))
        os.symlink(far, os.path.join(self.tmp, "farlink"))
        repo = os.path.realpath(REPO)
        cases = [(None, []), ("", []), (".", []), ("./", []), ("inner", []), ("..", []), (self.trap, []), (self.trap + "/inner", []),
                 (self.tmp, []), ("/", []), (os.path.join(self.tmp, "link"), []), (os.path.join(self.tmp, "missing"), []),
                 (far, [far]), (far + "/", [far]), (os.path.join(self.tmp, "farlink"), [far]), (spaced, [spaced]), (star, [star]),
                 (".:" + far + "::" + self.trap + ":" + spaced, [far, spaced]), (far + "/../project", []), ("*", []), (repo, [repo]), ("../far", []), ("../far:" + far, [far])]
        bad = []
        for path in sorted(glob.glob(os.path.join(REPO, "bin", "*"))):
            for given, kept in cases:
                env = dict(self.env, GHOST_PYTHON=shim)
                if given is not None:
                    env["PYTHONPATH"] = given
                if os.path.exists(out):
                    os.remove(out)
                run([path, "--help"], self.trap, env)
                got = open(out).read().split(":") if os.path.exists(out) else None
                if got != [repo] + kept:
                    bad.append("%s with PYTHONPATH=%r handed Python %r, not %r" % (os.path.basename(path), given, got, [repo] + kept))
        self.assertEqual(bad, [], "\n".join(bad) + "\nFix: in that bin/ command, build Python's PYTHONPATH from the plugin folder plus only "
                         "the caller's entries that are absolute, exist, and are not, do not hold and are not inside the caller's folder.")

    def test_a_resolved_folder_with_a_colon_is_not_handed_on(self):
        """Python splits PYTHONPATH at every colon, so such a name would add a path the wrapper never checked."""
        out = os.path.join(self.tmp, "seen")
        shim = os.path.join(self.tmp, "shim.sh")
        with open(shim, "w") as f:
            f.write("#!/bin/sh\nprintf '%%s' \"$PYTHONPATH\" > '%s'\n" % out)
        os.chmod(shim, 0o755)
        far = os.path.join(self.tmp, "far")
        os.makedirs(far)
        links = []
        for k, name in enumerate(("far:.", "far:", ":lead", "a::b", "x:..", "y:sub", "z:ghost", "p:q/child", "end:./deep", "*:.")):
            real = os.path.join(self.tmp, "colon%d" % k, name)
            os.makedirs(real)
            link = os.path.join(self.tmp, "plain%d" % k)
            os.symlink(real, link)
            self.assertIn(":", os.path.realpath(link))
            links.append(link)
        repo = os.path.realpath(REPO)
        bad = []
        for path in sorted(glob.glob(os.path.join(REPO, "bin", "*"))):
            for link in links:
                for given, kept in ((link, []), (link + ":" + far, [far])):
                    if os.path.exists(out):
                        os.remove(out)
                    run([path, "--help"], self.trap, dict(self.env, GHOST_PYTHON=shim, PYTHONPATH=given))
                    got = open(out).read().split(":") if os.path.exists(out) else None
                    if got != [repo] + kept:
                        bad.append("%s handed Python %r for a link to %r" % (os.path.basename(path), got, os.path.realpath(link)))
        self.assertEqual(bad, [], "\n".join(bad) + "\nFix: in that bin/ command, skip an entry whose resolved name has a colon.")
        wrappers = [c for c in self.commands() if os.path.dirname(c[0][0]) == os.path.join(REPO, "bin")]
        hits = self.check(wrappers, links[0]) + self.check(wrappers, links[5])
        self.assertEqual(hits, [], "\n".join(hits) + "\n" + FIX_IMPORTS)

    def test_a_plugin_folder_with_a_colon_is_refused_before_python_starts(self):
        ran = os.path.join(self.tmp, "ran")
        shim = os.path.join(self.tmp, "shim.sh")
        with open(shim, "w") as f:
            f.write("#!/bin/sh\n: > '%s'\n" % ran)
        os.chmod(shim, 0o755)
        names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(REPO, "bin", "*")))
        bad = []
        for k, folder in enumerate(("plug:.", "plug:", ":plug", "a:b/plug")):
            plug = os.path.join(self.tmp, "c%d" % k, folder)
            shutil.copytree(os.path.join(REPO, "bin"), os.path.join(plug, "bin"))
            for name in names:
                linked = os.path.join(self.tmp, "%s-%d" % (name, k))
                os.symlink(os.path.join(plug, "bin", name), linked)
                for cmd in (os.path.join(plug, "bin", name), linked):
                    p = run([cmd, "--help"], self.trap, dict(self.env, GHOST_PYTHON=shim))
                    said = p.stdout + p.stderr
                    if p.returncode != 1 or "colon" not in said or os.path.exists(ran):
                        bad.append("%s in %r: exit %s, said %r" % (name, folder, p.returncode, said))
                    elif name in ("ghost-fork", "ghost-score", "ghost-sleep") and json.loads(p.stdout)["action"] != "error":
                        bad.append("%s in %r did not print one JSON error line" % (name, folder))
        self.assertEqual(bad, [], "\n".join(bad) + "\nFix: in that bin/ command, exit 1 before Python starts when $REPO has a colon.")
        self.assertEqual(self.hit(), [], FIX_IMPORTS)

    def test_a_folder_that_has_nothing_to_do_with_the_callers_folder_is_still_read(self):
        """How the other test files put their fake model into the launched command: a sitecustomize.py in a folder of their own."""
        stub = os.path.join(self.tmp, "stub")
        os.makedirs(stub)
        with open(os.path.join(stub, "sitecustomize.py"), "w") as f:
            f.write("open(%r, 'w').close()\n" % os.path.join(self.tmp, "stub-ran"))
        run([os.path.join(REPO, "bin", "ghost-fork"), "--help"], self.trap, dict(self.env, PYTHONPATH=stub))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "stub-ran")), "a PYTHONPATH folder outside the caller's folder was dropped: "
                        "tests/test_fork_ask.py, test_cards.py, test_queue.py and test_lane_36.py load their stand-ins that way. Fix: "
                        "keep an absolute entry that exists and neither is, holds nor sits inside the caller's folder.")
        self.assertEqual(self.hit(), [], FIX_IMPORTS)

    def test_the_commands_still_work_from_that_folder(self):
        p = run([os.path.join(REPO, "bin", "ghost-fork"), "--help"], self.trap, self.env)
        self.assertEqual((p.returncode, "usage" in p.stdout), (0, True), p.stdout + p.stderr)
        p = run([os.path.join(REPO, "bin", "ghost-fork"), "later", "--state", self.state], self.trap, self.env)
        self.assertEqual(json.loads(p.stdout)["action"], "later", p.stdout + p.stderr)
        p = run([os.path.join(REPO, "bin", "ghost-fork"), "zz-not-a-command"], self.trap, self.env)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(self.hit(), [], FIX_IMPORTS)

    def test_a_start_error_is_still_one_json_line(self):
        broken = os.path.join(self.tmp, "plug")
        os.makedirs(os.path.join(broken, "bin"))
        shutil.copy(os.path.join(REPO, "bin", "ghost-fork"), os.path.join(broken, "bin", "ghost-fork"))
        p = run([os.path.join(broken, "bin", "ghost-fork"), "later"], self.tmp, self.env)      # no ghost/ next to it: the import fails
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(out["action"], "error")
        self.assertIn("could not start", out["error"])


SHELL_FILES = ["bin/*", "hooks/*.sh", "scripts/setup.sh", "scripts/install-hooks.sh", "scripts/uninstall-hooks.sh", "scripts/check.sh",
               "nightly.sh"]
PY_WORD = r"""(?:"\$\{?(?:PY|VENV_PY|py|GHOST_PYTHON)[^"]*"|\bpython3?\b)"""
PY_START = re.compile(PY_WORD + r"((?:\s+-[A-Za-z]+)*)\s+-(c|m)\b")


def python_starts(text):
    """-> [(line number, why it is unsafe)] for every `python -c` / `python -m` in a shell file that can import from the caller's folder.
    Safe: -I (no caller folder, no PYTHONPATH), or a -c block that is handed the PYTHONPATH the file built itself (`PYTHONPATH="$KEEP"`)
    and drops the caller's folder before any import other than sys."""
    bad, lines = [], text.split("\n")
    for i, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        for m in PY_START.finditer(line):
            flags = m.group(1).split()
            if any(f.startswith("-") and not f.startswith("--") and "I" in f for f in flags):
                continue
            rest = line[m.end():].strip()
            if m.group(2) == "c" and rest == "'":
                seen_drop = False
                if not re.match(r"""PYTHONPATH="\$KEEP" (exec )?$""", line[:m.start()]):
                    bad.append((i + 1, "Python is handed a PYTHONPATH this file did not build (the caller's own can name the caller's folder)"))
                for body in lines[i + 1:]:
                    s = body.strip()
                    if s.startswith("'"):
                        break
                    if "del sys.path[0]" in s:
                        seen_drop = True
                    if re.match(r"(import|from)\s", s) and s != "import sys" and not seen_drop:
                        bad.append((i + 1, "`%s` runs before the caller's folder is dropped" % s))
                        break
                else:
                    bad.append((i + 1, "the -c block never ends"))
                if not seen_drop:
                    bad.append((i + 1, "the -c block never drops the caller's folder"))
                continue
            bad.append((i + 1, "`%s` starts Python with the caller's folder on the import path" % line.strip()[:120]))
    return bad


class EveryPythonStartIsSafe(unittest.TestCase):
    def test_the_reader_knows_safe_from_unsafe(self):
        drop = 'if sys.path and sys.path[0] == "":\n    del sys.path[0]\n'
        unsafe = ['"$PY" -c \'import sys, venv\'',
                  'python3 -c "import json"',
                  '"$PY" -m venv "$ROOT/.venv"',
                  '"$VENV_PY" -m pip install -r x',
                  '"${GHOST_PYTHON:-python3}" -S -c "$code"',
                  'exec "$PY" -c \'\nimport json, sys\n' + drop + "' \"$@\"",
                  'exec "$PY" -c \'\nimport sys\nimport os\n' + drop + "' \"$@\"",
                  'exec "$PY" -c \'\nimport sys\nfrom ghost import fork\n\' "$@"',
                  'exec "$PY" -c \'\nfrom json import dumps\nimport sys\n' + drop + "' \"$@\"",
                  'x="$(python -u -c "import time")"',
                  '(cd "$HOME" && "$PY" -m ghost.window)',
                  '(cd "$ROOT" && "$PY" -m ghost.window)',
                  '(cd "$ROOT" && "$PY" -c \'from ghost import window\')',
                  'PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}" exec "$PY" -c \'\nimport sys\n' + drop + "import json\n' \"$@\"",
                  'PYTHONPATH="$REPO:$KEEP" exec "$PY" -c \'\nimport sys\n' + drop + "import json\n' \"$@\"",
                  'exec "$PY" -c \'\nimport sys\n' + drop + "import json\nfrom ghost import fork\n' \"$@\""]
        safe = ['"$PY" -I -c \'import sys, venv\'',
                '"$PY" -I -m venv "$ROOT/.venv"',
                '"$VENV_PY" -Im pip install -r x',
                '"${GHOST_PYTHON:-python3}" -I -S -c "$code"',
                '"$py" -I "$home/ghost/wake.py" <<<"$input" &',
                '(cd "$ROOT" && "$PY" -I -B -c \'import sys, runpy\' "$ROOT")',
                'PYTHONPATH="$KEEP" exec "$PY" -c \'\nimport sys\n' + drop + "import json\nfrom ghost import fork\n' \"$@\"",
                '# python3 -c "import json" in a comment',
                'PY="$REPO/.venv/bin/python"',
                'echo "python3 3.9 or newer"']
        for text in unsafe:
            self.assertTrue(python_starts(text), "not caught: %r" % text)
        for text in safe:
            self.assertEqual(python_starts(text), [], "wrongly caught: %r" % text)

    def test_every_python_start_in_the_shipped_shell_files(self):
        files = sorted(p for pat in SHELL_FILES for p in glob.glob(os.path.join(REPO, pat)))
        self.assertGreaterEqual(len(files), 12)
        bad = []
        for path in files:
            with open(path, encoding="utf-8") as f:
                bad += ["%s:%d %s" % (os.path.relpath(path, REPO), n, why) for n, why in python_starts(f.read())]
        self.assertEqual(bad, [], "\n".join(bad) + "\n" + FIX_IMPORTS)

    def test_every_time_ghost_starts_python_again_it_names_the_folder(self):
        """`python -m` puts the folder it is started in first on the import path, so each of these must set cwd to the plugin."""
        bad = []
        for path in sorted(glob.glob(os.path.join(REPO, "ghost", "*.py"))):
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("Popen", "run", "call", "check_output") and node.args):
                    continue
                src = ast.unparse(node.args[0])
                if "sys.executable" in src and ("'-m'" in src or "'-c'" in src) and not any(k.arg == "cwd" for k in node.keywords):
                    bad.append("%s:%d" % (os.path.relpath(path, REPO), node.lineno))
        self.assertEqual(bad, [], "these start Python with -m or -c and no cwd: pass cwd=<the plugin folder> so the caller's folder is "
                                  "never first on the import path: %s" % ", ".join(bad))


# ---------------------------------------------------------------- 2. the skill's web server

LOCAL_ONLY = re.compile(r"(--bind[ =]|-b )(127\.0\.0\.1|localhost)\b")
SERVER = re.compile(r"http\.server|SimpleHTTPServer|\bnpx (http-)?serve\b|\bphp -S\b|\bruby -run\b|--host[ =]0\.0\.0\.0|\b0\.0\.0\.0\b")


def open_servers(text):
    """-> the lines that tell the reader to start a web server other machines on the network could reach."""
    bad = []
    for n, line in enumerate(text.split("\n"), 1):
        for m in SERVER.finditer(line):
            end = line.find("`", m.end())
            command = line[m.start():end if end != -1 else len(line)]
            if "0.0.0.0" in command or not LOCAL_ONLY.search(command):
                bad.append("%d: %s" % (n, line.strip()))
                break
    return bad


def unisolated_starts(text):
    """-> the lines that tell the reader to run `python -m` or `-c` without -I, which imports files from the folder it is run in."""
    return ["%d: %s" % (n, line.strip()) for n, line in enumerate(text.split("\n"), 1)
            if any(not re.search(r"(^|\s)-[A-Za-z]*I", m.group(1))
                   for m in re.finditer(r"\bpython[0-9.]*((?:\s+-[A-Za-z]+)*?\s+-[A-Za-z]*?[cm])\b", line))]


class TheSkillNeverSharesTheProjectFolder(unittest.TestCase):
    SKILL = os.path.join(REPO, "skills", "ghost-intel", "SKILL.md")

    def test_the_reader_knows_open_from_local(self):
        opened = ["run `python3 -m http.server 8000` in the project folder",
                  "`python -m http.server`",
                  "python3 -m http.server 9000 &",
                  "`python3 -m http.server 8000 --bind 0.0.0.0`",
                  "`python3 -m http.server --bind ::`",
                  "`python3 -m http.server 8000 -b 192.168.1.4`",
                  "`python3 -m http.server 8000` and later --bind 127.0.0.1 it",
                  "`python2 -m SimpleHTTPServer 8000`",
                  "`npx serve .`",
                  "`php -S 0.0.0.0:8000`",
                  "`vite --host 0.0.0.0`",
                  "start `python3 -m http.server 8000 --bind 127.0.0.1`, or `python3 -m http.server 8001`"]
        local = ["run `python3 -m http.server 8000 --bind 127.0.0.1` in the project folder",
                 "`python3 -m http.server --bind 127.0.0.1 8000`",
                 "`python3 -m http.server -b 127.0.0.1`",
                 "`python3 -m http.server 8000 --bind=localhost`",
                 "the app on http://localhost:8000/",
                 "no server at all"]
        for line in opened:
            self.assertTrue(open_servers(line), "not caught: %r" % line)
        for line in local:
            self.assertEqual(open_servers(line), [], "wrongly caught: %r" % line)

    def test_no_shipped_skill_starts_a_server_the_network_can_reach(self):
        files = sorted(glob.glob(os.path.join(REPO, "skills", "**", "*.md"), recursive=True))
        self.assertIn(self.SKILL, files)
        bad = []
        for path in files:
            with open(path, encoding="utf-8") as f:
                bad += ["%s:%s" % (os.path.relpath(path, REPO), b) for b in open_servers(f.read())]
        self.assertEqual(bad, [], "these lines start a web server that anyone on the same network can read. Fix: add "
                                  "`--bind 127.0.0.1` to the command so it listens on this machine only:\n" + "\n".join(bad))

    def test_the_reader_knows_isolated_from_not(self):
        for line in ("`python3 -m http.server 8000 --bind 127.0.0.1`", "`python -m http.server`", "`python3.12 -m pytest`",
                     "python3 -c 'import json'", "`python3 -u -m app`", "`python3 -B -c pass`", "`python3 -Bm app`",
                     "`/usr/bin/python3 -m venv .venv`", "`python3 -I -m a` then `python3 -m b`", "`python2 -m SimpleHTTPServer`"):
            self.assertTrue(unisolated_starts(line), "not caught: %r" % line)
        for line in ("`python3 -I -m http.server 8000`", "`python3 -Im http.server`", "`python3 -B -I -c pass`", "`python3 -IB -m app`",
                     "a python heredoc", "`python3 app.py -m hi`", "no command"):
            self.assertEqual(unisolated_starts(line), [], "wrongly caught: %r" % line)

    def test_every_python_command_in_a_skill_is_isolated(self):
        bad = []
        for path in sorted(glob.glob(os.path.join(REPO, "skills", "**", "*.md"), recursive=True)):
            with open(path, encoding="utf-8") as f:
                bad += ["%s:%s" % (os.path.relpath(path, REPO), b) for b in unisolated_starts(f.read())]
        self.assertEqual(bad, [], "these commands import the project's own files. Fix: add `-I` right after python3:\n" + "\n".join(bad))

    def test_the_skill_says_to_stop_the_server(self):
        with open(self.SKILL, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count("`python3 -I -u -m http.server 0 --bind 127.0.0.1`"), 1,
                         "Fix: the finish card step of the skill names this one command: python3 -I -u -m http.server 0 --bind 127.0.0.1")
        self.assertNotIn("http.server 8000", text, "Fix: use port 0 so Python picks a free port.")
        self.assertEqual(text.count("Stop that server once the card is answered."), 1,
                         "Fix: the finish card step of the skill says, once and word for word: Stop that server once the card is answered.")


# ---------------------------------------------------------------- 3. fork ids

BAD_IDS = ["../../x", "", "..", ".", "a/b", "../x", "x/../../y", "a\\b", "x.json", "a b", "caf\u00e9", "x" * 81, "x\n", "~", "$HOME", "*"]
GOOD_IDS = ["f20260101000000-abcdef", "x" * 80, "A_b-9", "-"]
ID_COMMANDS = ("later-run", "learn-pending", "undo")
FIX_IDS = ("Fix: call ghost.fork.fork_id_ok(id) before the id is joined into a path, so a bad one is refused with "
           "\"not a fork id\" like `ghost-fork later` does.")


def tree(root, skip):
    out = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if os.path.join(base, d) != skip]
        for name in files + dirs:
            p = os.path.join(base, name)
            out[os.path.relpath(p, root)] = open(p, "rb").read() if os.path.isfile(p) and not os.path.islink(p) else None
    return out


class ForkIdsAreCheckedBeforeTheyBecomePaths(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="lane41-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.state = os.path.join(self.tmp, "deep", "er", "ghost_state")
        os.makedirs(self.state)
        self.env = clean_env(self.tmp, GHOST_STATE=self.state, GHOST_LEARN_INLINE="1", GHOST_SHOW_CMD="false", PYTHONPATH=REPO)
        for rel in ("x", "x.json", "x.run", "x.result.json", "deep/x.json", "deep/x.run", "deep/er/x.json", "deep/er/x.run", "y.run"):
            with open(os.path.join(self.tmp, rel), "w") as f:              # what a bad id would point at: must be left as it is
                f.write("keep me")

    def cli(self, *args):
        p = run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); from ghost import fork; sys.exit(fork.main(sys.argv[1:]))" % REPO]
                + list(args) + ["--state", self.state], REPO, self.env)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), 1, p.stdout + p.stderr)
        return p.returncode, json.loads(lines[0])

    def test_a_bad_id_is_refused_the_way_later_refuses_it(self):
        outside = os.path.join(self.tmp, "outside", "x")
        os.makedirs(os.path.dirname(outside))
        self.cli("later")
        before, inside = tree(self.tmp, self.state), tree(self.state, None)
        bad = []
        for fid in BAD_IDS + [outside]:
            code, want = self.cli("later", "--fork-id", fid)
            self.assertEqual((code, want["action"]), (1, "error"), fid)
            self.assertIn("not a fork id", want["error"])
            for cmd in ID_COMMANDS:
                extra = ["--correct", "0"] if cmd == "undo" else []
                code, got = self.cli(cmd, "--fork-id", fid, *extra)
                if (code, got) != (1, want):
                    bad.append("%s --fork-id %r answered %s" % (cmd, fid, json.dumps(got)[:160]))
        self.assertEqual(bad, [], "\n".join(bad) + "\n" + FIX_IDS)
        self.assertEqual(tree(self.tmp, self.state), before, "a bad fork id made, changed or removed a file outside the state folder. " + FIX_IDS)
        self.assertEqual(sorted(p for p in tree(self.state, None) if p != ".lock"), sorted(inside), "a refused id must add nothing to the state folder either. " + FIX_IDS)

    def test_a_bad_run_id_is_refused_by_review_learn(self):
        before = tree(self.tmp, self.state)
        for rid in ["../../x", "", "a/b", os.path.join(self.tmp, "x")]:
            code, got = self.cli("review-learn", "--project", "p", "--run-id", rid)
            self.assertEqual((code, got["action"]), (1, "error"), "review-learn --run-id %r answered %s. Fix: check the run id with "
                             "ghost.review._run_id before it is joined into a path." % (rid, got))
        self.assertEqual(tree(self.tmp, self.state), before)

    def test_a_good_id_still_goes_through(self):
        for fid in GOOD_IDS + [fork.new_fork_id()]:
            self.assertEqual(fork.fork_id_ok(fid), fid)
            for cmd in ("later", "later-run", "learn-pending"):
                code, got = self.cli(cmd, "--fork-id", fid)
                self.assertEqual((code, got["action"]), (0, cmd), "%s --fork-id %r was refused. Fix: fork_id_ok must accept every id "
                                 "new_fork_id can make (letters, digits, underscore, dash; up to 80)." % (cmd, fid))
            code, got = self.cli("undo", "--fork-id", fid, "--correct", "0")
            self.assertEqual(got["error"], "no fork with id %s" % fid)

    def test_the_check_itself(self):
        for fid in BAD_IDS + [None, 7, b"x", ["x"], "x\x00", "/etc/passwd"]:
            with self.assertRaises(fork.ForkError, msg="%r passed as a fork id. Fix: ghost.fork.FORK_ID allows only letters, digits, "
                                   "underscore and dash, 1 to 80 of them, and fork_id_ok refuses anything that is not a str." % (fid,)) as ctx:
                fork.fork_id_ok(fid)
            self.assertEqual(str(ctx.exception), "not a fork id: %r" % (fid,))

    def test_a_stray_file_in_the_waiting_folder_is_not_a_card(self):
        from ghost.state import State
        st = State(self.state)
        os.makedirs(st.path(fork.LATER))
        for name in ("not an id.json", "x.y.json", "ok-1.json"):
            with open(st.path(fork.LATER, name), "w") as f:
                json.dump({"fork_id": name[:-5], "project": "p"}, f)
        self.assertEqual(fork._later_ids(st), ["ok-1"], "Fix: ghost.fork._later_ids lists only file names that are fork ids (FORK_ID), "
                         "so a stray file in <state>/later is never turned into a path or a card.")

    def test_every_function_that_joins_a_fork_id_into_a_path_is_behind_the_check(self):
        """The rule, read from the code: a command's --fork-id reaches a path maker only through a function that calls fork_id_ok."""
        with open(os.path.join(REPO, "ghost", "fork.py"), encoding="utf-8") as f:
            tree_ = ast.parse(f.read())
        main = next(n for n in tree_.body if isinstance(n, ast.FunctionDef) and n.name == "_command")
        funcs = {n.name: n for n in tree_.body if isinstance(n, ast.FunctionDef)}
        takers = set()
        for node in ast.walk(main):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in funcs:
                if any("fork_id" in ast.unparse(a) for a in list(node.args) + [k.value for k in node.keywords]):
                    takers.add(node.func.id)
        self.assertEqual(takers, {"later_status", "run_later", "learn_pending", "undo"},
                         "a command passes --fork-id to a function this test does not know. " + FIX_IDS)
        for name in sorted(takers):
            calls = {n.func.id for n in ast.walk(funcs[name]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            if name == "later_status":
                calls |= {n.func.id for n in ast.walk(funcs["take_later"]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            self.assertIn("fork_id_ok", calls, "%s takes a command's --fork-id and never checks it. %s" % (name, FIX_IDS))


# ---------------------------------------------------------------- 4. the seed's git calls

FIX_GIT = ("Fix: run git only through ghost.seed._git, whose arguments come from ghost.seed.git_argv (it turns off the pager, external diff, "
           "textconv, the fsmonitor program, hooks, the signature check and fetching).")


class TheSeedsGitCannotRunTheReposPrograms(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="lane41-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.env = clean_env(self.tmp, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                             GIT_COMMITTER_EMAIL="t@example.com")
        self.marks = os.path.join(self.tmp, "marks")
        os.makedirs(self.marks)

    def git(self, repo, *args):
        p = subprocess.run(["git", "-C", repo] + list(args), env=self.env, capture_output=True, text=True, timeout=patient(WAIT))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def trap(self, name, echo=""):
        path = os.path.join(self.tmp, "trap-%s.sh" % name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\n: > '%s'\n%s\nexit 0\n" % (os.path.join(self.marks, name), echo))
        os.chmod(path, 0o755)
        return path

    def hostile_repo(self):
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo)
        self.git(repo, "init", "-q")
        for i, color in enumerate(("red", "blue", "green")):
            with open(os.path.join(repo, "site.css"), "w") as f:
                f.write("a { color: %s; padding: %dpx; }\n" % (color, 4 * (i + 1)))
            with open(os.path.join(repo, "index.html"), "w") as f:
                f.write("<p class='%s'>hello</p>\n" % color)
            with open(os.path.join(repo, ".gitattributes"), "w") as f:
                f.write("*.css diff=trap\n")
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-q", "-m", "look %d" % i)
        with open(os.path.join(repo, ".git", "config"), "a") as f:
            f.write('[diff]\n\texternal = %s\n[diff "trap"]\n\ttextconv = %s\n\tcommand = %s\n[core]\n\tfsmonitor = %s\n\tpager = %s\n'
                    '\thooksPath = %s\n[log]\n\tshowSignature = true\n[gpg]\n\tprogram = %s\n[pager]\n\tlog = %s\n\tshow = %s\n'
                    % (self.trap("external"), self.trap("textconv", 'cat "$1"'), self.trap("driver"), self.trap("fsmonitor"),
                       self.trap("pager", "cat"), self.tmp, self.trap("gpg"), self.trap("pager-log", "cat"), self.trap("pager-show", "cat")))
        return repo

    def test_the_arguments_turn_every_program_off(self):
        for args in (("log", "-1", "--format=%H"), ("show", "--format=", "abc", "--", "*.css"), ("log",), ("show", "HEAD")):
            argv = seed.git_argv("/some/repo", *args)
            at = argv.index(args[0])
            before, after = argv[:at], argv[at + 1:]
            self.assertEqual(before[:3], ["git", "-C", "/some/repo"])
            self.assertIn("--no-pager", before)
            config = [before[i + 1] for i, a in enumerate(before) if a == "-c"]
            for want in ("core.fsmonitor=false", "core.hooksPath=/dev/null", "core.pager=cat", "log.showSignature=false"):
                self.assertIn(want, config, FIX_GIT)
            self.assertEqual(after[:2], ["--no-ext-diff", "--no-textconv"], FIX_GIT)
            self.assertEqual(after[2:], list(args[1:]))
        env = seed.git_env({"PATH": "/bin", "GIT_ALLOW_PROTOCOL": "ext:file"})
        self.assertEqual(env, {"PATH": "/bin", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none", "GIT_TERMINAL_PROMPT": "0"}, FIX_GIT)
        self.assertEqual(seed.git_env()["GIT_NO_LAZY_FETCH"], "1")

    def test_only_log_and_show_are_ever_run(self):
        for cmd in ("commit", "config", "diff", "status", "fetch", "-c", "--exec-path=/x", ""):
            with self.assertRaises(AssertionError, msg=cmd):
                seed.git_argv("/some/repo", cmd)
        with self.assertRaises(AssertionError):
            seed.git_argv("/some/repo")

    def test_git_is_only_started_through_the_helper(self):
        bad = []
        for name in ("seed.py", "autoseed.py"):
            with open(os.path.join(REPO, "ghost", name), encoding="utf-8") as f:
                tree_ = ast.parse(f.read())
            for fn in [n for n in ast.walk(tree_) if isinstance(n, ast.FunctionDef)]:
                for node in ast.walk(fn):
                    starts_git = isinstance(node, ast.List) and node.elts and isinstance(node.elts[0], ast.Constant) and node.elts[0].value == "git"
                    runs = isinstance(node, ast.Call) and ast.unparse(node.func).startswith(("subprocess.", "os.system", "os.popen", "os.exec"))
                    if (starts_git and fn.name != "git_argv") or (runs and fn.name not in ("_git", "start")):
                        bad.append("ghost/%s:%d in %s" % (name, node.lineno, fn.name))
        self.assertEqual(bad, [], "git (or another program) is started outside the one helper: %s. %s" % (", ".join(bad), FIX_GIT))

    def test_a_repo_whose_config_names_programs_runs_none_of_them(self):
        repo = self.hostile_repo()
        for cmd in (["show", "HEAD"], ["diff", "HEAD~1", "HEAD"]):
            subprocess.run(["git", "-C", repo] + cmd, env=self.env, capture_output=True, text=True, timeout=patient(WAIT))
        live = sorted(os.listdir(self.marks))
        for name in ("textconv", "external", "driver"):       # a plain `git show` runs textconv; a plain `git diff` runs the other two
            self.assertIn(name, live, "this scratch repo must run its own %s program for a plain git command, or the test proves nothing" % name)
        for name in os.listdir(self.marks):
            os.remove(os.path.join(self.marks, name))
        saved = dict(os.environ)
        os.environ.update({k: v for k, v in self.env.items() if k.startswith("GIT_") or k == "HOME"})
        try:
            items, counts = seed.git_items(repo, 90)
            self.assertTrue(autoseed.has_ui_history(repo, 90))
            shown = seed._git(repo, "show", "--stat", "HEAD")
            logged = seed._git(repo, "log", "-p", "--", "*.css")
        finally:
            os.environ.clear()
            os.environ.update(saved)
        self.assertEqual(sorted(os.listdir(self.marks)), [], "the seed's git ran a program this repo's own config names. " + FIX_GIT)
        self.assertEqual(counts["commits"], 3)
        self.assertIn("site.css", shown)
        self.assertIn("color: green", logged)
        self.assertTrue(any(i.get("file") == "site.css" for i in items) or counts["commits"] == 3)


if __name__ == "__main__":
    unittest.main()
