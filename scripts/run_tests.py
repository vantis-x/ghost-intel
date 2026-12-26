"""Runs every Python test in tests/ in parallel worker processes, then the few that must not share the machine.
Standard library only, Python 3.9.   python3 scripts/run_tests.py [--workers N] [--window-slots N]
Workers default to 12 and use the configured count regardless of load, with room reserved for window helpers.

Same tests and same pass/fail meaning as `python3 -m unittest discover -s tests -t .`: discovery picks the tests, then each
test class (or, for a slow class with no class-level setup, each of its tests) runs as its own `python3 -m unittest <name>`
process, so nothing is skipped and no assertion changes. The check fails if any process fails, or if fewer or more tests ran
than discovery found. The last run's seconds per process ($TMPDIR/ghost-check-test-times.json, else the seed
scripts/test_times_seed.json) only decide the order and the split; a class in neither runs whole and starts first.

Output: one summary line, the 10 slowest test files with their seconds, and on a failure, last, each failing test's
traceback and then the list of failing test names, so the last 40 lines that scripts/check.sh shows hold them.
"""
import argparse, ast, importlib.util, json, math, os, re, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

os.environ.update(GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Test files or classes that cannot share the machine with the other tests. They run after the parallel pool, with nothing
# else running (only alongside chunks of each other). Keep each reason.
RUN_ALONE = {
    # The run card is driven through `ghost card-eval`, which waits a fixed 5 s for the page and 1 s after the script, then reads
    # window.__out. With the other tests busy on the machine it missed twice in ~12 full runs ("the probe returned nothing",
    # 2026-12-13); six copies of it at once with nothing else running all passed. So it runs after the pool, in parallel chunks
    # of its own (about 35 s), when nothing else is running.
    "tests.test_review_window.TestRunPage": "fixed waits in card-eval miss on a busy machine",
    # Eight installs and uninstalls race on one folder; after them a last uninstall must leave no ghost-intel-hooks folder. Under
    # load it was left behind once in ~13 full runs and 1 in 48 runs of 16 copies at once (2026-12-13). That looks like a real race
    # in scripts/hooks_install.py that load makes likelier, reported to the coordinator; until it is fixed it runs without load.
    "tests.test_install.TestSafeHookInstall.test_install_and_uninstall_racing_each_other_never_fail_or_corrupt":
        "install/uninstall race leaves the folder behind under load",
    # A second ask must reach the queue while the first picker is still open; it needs about 0.4 s. With three full checks at once
    # (297 s instead of 150) it never got there in 30 s ("ask blog 1 never reached the queue", 2026-12-12 and 2026-12-13), so the
    # clean-exit queue tests run after the pool, when nothing else is running.
    "tests.test_queue.TestCleanExits": "the second ask misses the queue on a busy machine",
    # The same race in the away test: the first picker gives up after GHOST_AWAY (1.5 s, stretched only once the load passes the
    # core count) and the second ask must be in the queue before that. In a full run on a busy machine (305 s instead of 151,
    # 2026-12-14) "ask blog 1 never reached the queue" again; alone it passed 3 of 3. So it runs after the pool too.
    "tests.test_queue.TestAway": "the second ask misses the queue before the away limit on a busy machine",
}
ALONE_CHUNK = 2         # tests per process in the run-alone group (each process repeats the class setup, e.g. one window build)

# Work is handed out one test class per process (methods of a class keep sharing its setUpClass and their order). A class
# that took longer than this last time runs one test per process instead, when it has no class- or module-level setup.
SPLIT_CLASS_OVER_S = 15.0
CHUNK_S = 30.0          # a slow class that does share a setUpClass is cut into chunks of about this many seconds instead

# A window probe can keep the picker and several WebKit processes busy at once.
WINDOW_TEST = re.compile(r"card[-_](?:eval|render)|\b(?:cls|self)\.bin\b|\b(?:WindowCase|swiftc|headless_shell)\b")
WINDOW_COST = 5

HANG_S = 600  # Stop a stuck test process before it holds the machine lock indefinitely.
PROGRESS_S = 60

TIMES = os.path.join(tempfile.gettempdir(), "ghost-check-test-times.json")   # last run's seconds per process target
SEED = os.path.join(ROOT, "scripts", "test_times_seed.json")   # a copy of TIMES from 2026-12-13, used when TIMES is missing


def _has_shared_setup(cls, module):
    if any(hasattr(module, n) for n in ("setUpModule", "tearDownModule")):
        return True
    return any(n in k.__dict__ for k in cls.__mro__ if k not in (unittest.TestCase, object) for n in ("setUpClass", "tearDownClass"))


def discover():
    """[(file module, class target, [method targets], shared setup?)] and the total test count, as unittest discovery sees them."""
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), top_level_dir=ROOT)
    classes, total = {}, 0

    def walk(s):
        nonlocal total
        for t in s:
            if isinstance(t, unittest.TestSuite):
                walk(t)
                continue
            total += 1
            cls = type(t)
            if cls.__module__.startswith("unittest"):        # an import or load error: run the module itself so the error shows
                mod = t.id().split("._FailedTest.")[-1]
                classes.setdefault(mod, (mod, mod, [], True))
                continue
            key = "%s.%s" % (cls.__module__, cls.__name__)
            entry = classes.setdefault(key, (cls.__module__, key, [], _has_shared_setup(cls, sys.modules[cls.__module__])))
            entry[2].append(t.id())
    walk(suite)
    return list(classes.values()), total


def changed_files():
    if "HARNESS_CHANGED_FILES" in os.environ:
        return os.environ["HARNESS_CHANGED_FILES"].splitlines()
    try:
        return subprocess.check_output(["git", "diff", "--name-only", "--no-renames", "origin/main...HEAD"],
                                       cwd=ROOT, text=True, timeout=60).splitlines()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def imports(path, source):
    package = ".".join(Path(path).parts[:-1])
    for node in ast.walk(ast.parse(source, path)):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = importlib.util.resolve_name("." * node.level + (node.module or ""), package)
            yield base
            for alias in node.names:
                yield base + "." + alias.name


def affected(paths, sources):
    """Return dotted test modules, or None when the whole suite is needed."""
    if not paths or not sources:
        return None
    selected, changed = set(), set()
    for path in paths:
        if (not path.strip() or path in (".", "tests", "scripts") or path.startswith(("/", '"', "scripts/")) or ".." in Path(path).parts
                or str(Path(path)) != path or (path.startswith("tests/") and path not in sources)):
            return None
        if path.endswith(".py"):
            module = path[:-3].replace("/", ".")
            changed.add(module.removesuffix(".__init__"))
            if path in sources:
                selected.add(module)
    if not changed:
        return selected
    readers = {m: set() for m in changed}
    for path, source in sources.items():
        imported = set(imports(path, source))
        for name in list(imported):
            while "." in name:
                name = name.rsplit(".", 1)[0]
                imported.add(name)
        for module in changed & imported:
            readers[module].add(path)
            if len(readers[module]) * 2 > len(sources):
                return None
            selected.add(path[:-3].replace("/", "."))
    return selected


def quick_list(target):
    paths = changed_files()
    root = Path(ROOT)
    try:
        sources = {str(p.relative_to(root)): p.read_bytes() for p in (root / "tests").rglob("test*.py")}
        selected = affected(paths, sources)
    except (OSError, SyntaxError, ImportError, ValueError):
        selected = None
    if selected is None:
        return
    for name in ("drive", "always"):
        file = root / "tests" / (name + ".txt")
        entries = file.read_text().split()
        if not entries:
            raise ValueError("Restore the required tests in %s" % file)
        selected.update(entries)
    Path(target).write_text("\n".join(sorted(selected)) + "\n")
    if needs_proof(paths):
        print("proof")
    hook_inputs = ("hooks/", ".claude-plugin/", "skills/", "bin/", "pyproject.toml",
                   "ghost/wake.py", "ghost/page.py", "ghost/fork.py", "ghost/autoseed.py")
    if any(p.startswith(hook_inputs) for p in paths):
        print("hooks")


def needs_proof(paths):
    from ghost import proof
    learning = set(proof.learning_files())
    return any(p.startswith("proof/") or os.path.join(ROOT, p) in learning or
               (p.startswith("ghost/") and p.endswith(".py") and not (Path(ROOT) / p).exists()) for p in paths)


def subset(found, names):
    wanted = set(names)
    missing = wanted.copy()
    result, count = [], 0
    for mod, cls, methods, shared in found:
        if not methods:
            raise ValueError("Fix discovery before selecting tests: python3 -m unittest %s" % mod)
        missing.difference_update([mod, cls] + methods)
        chosen = methods if mod in wanted or cls in wanted else [m for m in methods if m in wanted]
        if chosen:
            result.append((mod, cls, chosen, shared))
            count += len(chosen)
    if missing or not count:
        raise ValueError("List existing discovered tests in the subset. Missing: %s" % sorted(missing))
    return result, count


def load_times():
    """This machine's last run, else the seed that ships with the repo (a first run without either took 222 s, with it ~150 s)."""
    for path in (TIMES, SEED):
        try:
            with open(path) as f:
                return {k: float(v) for k, v in json.load(f).items()}
        except Exception:
            pass
    return {}


def run(names):
    target, start = " ".join(names), time.monotonic()
    try:
        p = subprocess.run([sys.executable, "-m", "unittest"] + names, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=HANG_S)
        code, out = p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:                     # a hung test: say which, instead of holding the whole check
        code, out = "hung", (e.output or b"").decode("utf-8", "replace") + "\n(still running after %ds, stopped)" % HANG_S
    m = re.findall(r"^Ran (\d+) tests? in", out, re.M)
    return {"target": target, "code": code, "secs": time.monotonic() - start, "ran": int(m[-1]) if m else 0, "out": out}


def _source(mod):
    try:
        with open(os.path.join(ROOT, *mod.split(".")) + ".py", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def machine_load():
    try:
        return os.getloadavg()[0]
    except (AttributeError, OSError):
        return 0


def available(workers):
    return workers


def schedule(units, workers, window_slots, window):
    """Charge windows for their helpers while keeping an idle pool able to start any unit."""
    cv, pending, results = threading.Condition(), list(units), []
    active = {}
    occupied = drawing = 0
    window_cost = min(WINDOW_COST, max(1, workers // window_slots))

    def fits(unit, room):
        if unit[0] in window:
            return drawing < window_slots and (not occupied or room >= window_cost)
        return room >= 1

    def worker():
        nonlocal occupied, drawing
        while True:
            with cv:
                while pending:
                    room = available(workers) - occupied
                    pick = next((u for u in pending if fits(u, room)), None)
                    if pick:
                        break
                    cv.wait()
                else:
                    return
                pending.remove(pick)
                draws = pick[0] in window
                cost = window_cost if draws else 1
                drawing += draws
                occupied += cost
                active[threading.get_ident()] = pick[1][0]
            r = run(pick[1])
            with cv:
                del active[threading.get_ident()]
                drawing -= draws
                occupied -= cost
                results.append((pick[0], r))
                cv.notify_all()

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        while t.is_alive():
            t.join(timeout=PROGRESS_S)
            if t.is_alive():
                with cv:
                    running = ", ".join(active.values())
                    print("Python: %d groups complete, %d queued, load %.2f, %s" %
                          (len(results), len(pending), machine_load(), running), flush=True)
    return results


def options(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=os.environ.get("GHOST_TEST_WORKERS", 12))
    ap.add_argument("--window-slots", type=int, default=os.environ.get("GHOST_TEST_WINDOW_SLOTS"))
    ap.add_argument("--slowest-to", help="also write the 10-slowest list to this file")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--only", metavar="FILE", help="read dotted test modules, classes or methods from FILE")
    group.add_argument("--quick-list", metavar="FILE", help="write the quick selection and print the extra checks to run")
    a = ap.parse_args(argv)
    if a.window_slots is None:
        a.window_slots = max(1, a.workers // WINDOW_COST)
    if min(a.workers, a.window_slots) < 1:
        ap.error("Set workers and window slots to positive integers")
    return a


def plan(found, past, window, window_slots, only=False):
    units, alone = [], []      # (file module, [test names for one process], guessed seconds)
    for mod, cls, methods, shared in found:
        # With one slot, splitting a window class just recompiles the same picker for every chunk.
        one_build = shared and mod in window and window_slots == 1
        if mod in RUN_ALONE or cls in RUN_ALONE:
            chunk = max(len(methods), 1) if one_build else ALONE_CHUNK
            alone += [(mod, methods[i:i + chunk] or [cls], 0) for i in range(0, max(len(methods), 1), chunk)]
            continue
        alone += [(mod, [m], 0) for m in methods if m in RUN_ALONE]
        if any(m in RUN_ALONE for m in methods):
            methods = [m for m in methods if m not in RUN_ALONE]
            if not methods:
                continue
            shared, cls_whole = True, False                    # the rest of the class: run as listed tests, never as the whole class
        else:
            cls_whole = not only
        whole = [cls] if cls_whole else methods
        took = past.get(cls)
        if took is None:
            units.append((mod, whole, 999))                     # never timed: may be new and heavy, so it starts first
        elif one_build or took <= SPLIT_CLASS_OVER_S or len(methods) < 2:
            units.append((mod, whole, took))
        elif not shared:
            units += [(mod, [m], past.get(m, took / len(methods))) for m in methods]
        else:
            # Its tests share a setUpClass (e.g. one window build). Run them in a few in-order chunks, each process doing the setup
            # once for its chunk: the order inside the class is kept and every test still gets the setup it expects.
            k = min(len(methods), int(math.ceil(took / CHUNK_S)))
            for i in range(k):
                part = methods[i * len(methods) // k:(i + 1) * len(methods) // k]
                units.append((mod, part, took * len(part) / len(methods)))
    units.sort(key=lambda u: -u[2])                            # longest first, so a slow one never starts last
    return units, alone


def main():
    a = options()
    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    if a.quick_list:
        quick_list(a.quick_list)
        return 0
    wall = time.monotonic()
    found, expected = discover()
    if a.only:
        found, expected = subset(found, Path(a.only).read_text().split())
    files = sorted({f[0] for f in found})
    window = {m for m in files if WINDOW_TEST.search(_source(m))}
    units, alone = plan(found, load_times(), window, a.window_slots, only=bool(a.only))
    results = schedule(units, a.workers, a.window_slots, window)
    results += schedule(alone, a.workers, a.window_slots, window)     # after the pool, with nothing else running

    per_file, ran, times = {}, 0, {}
    for mod, r in results:
        per_file[mod] = per_file.get(mod, 0) + r["secs"]
        ran += r["ran"]
        names = r["target"].split()
        if len(names) == 1:
            times[names[0]] = r["secs"]
        cls = names[0].rsplit(".", 1)[0]
        if cls.count(".") == 2:                                # one test or a chunk of a class: the class's time is their sum
            times[cls] = times.get(cls, 0) + r["secs"]
    try:
        if not a.only:
            with open(TIMES, "w") as f:
                json.dump({k: round(v, 2) for k, v in times.items()}, f)
    except OSError:
        pass

    failed = [r for _, r in results if r["code"] != 0]
    slowest = ["  %6.1f  %s%s" % (sec, mod, "  (part runs alone)" if any(k == mod or k.startswith(mod + ".") for k in RUN_ALONE) else "")
               for mod, sec in sorted(per_file.items(), key=lambda kv: -kv[1])[:10]]
    print("python tests: %d of %d tests ran in %d files, %d processes, %d workers, %.0fs wall"
          % (ran, expected, len(files), len(results), a.workers, time.monotonic() - wall))
    print("10 slowest test files (seconds, summed over their processes):")
    print("\n".join(slowest))
    if a.slowest_to:
        with open(a.slowest_to, "w") as f:
            f.write("\n".join(slowest) + "\n")
    if not failed and ran != expected:
        print("FAILED: discovery found %d tests but %d ran" % (expected, ran))
        return 1
    if not failed:
        print("OK")
        return 0
    # Failures go last, so the last 40 lines scripts/check.sh shows hold them: each failing test's traceback, then the names.
    names = []
    for r in failed:
        blocks = re.findall(r"(?ms)^={50,}\n((?:FAIL|ERROR): .*?)(?=^={50,}\n|^-{50,}\nRan |\Z)", r["out"])
        if not blocks:                                         # no unittest report at all (a crash, a hang): show the end of its output
            blocks = ["%s exited %s with no test report:\n%s" % (r["target"], r["code"], "\n".join(r["out"].rstrip().splitlines()[-15:]))]
        for b in blocks:
            print("\n" + b.rstrip())
            head = b.splitlines()[0]
            names.append(head if head.startswith(("FAIL", "ERROR")) else "CRASH: " + r["target"])
    print("\nFAILED %d test(s):" % len(names))
    print("\n".join("  " + n for n in names))
    return 1


if __name__ == "__main__":
    sys.exit(main())
