"""The nightly sleep: boil the day down so the memory gets sharper, not longer.   python -m ghost.sleep run [--state <folder>] [--dry-run]

No model calls. In order:
 1. count the clicks still waiting to be learned (pending/). They are NOT learned here: the next `ghost-fork ask` resumes them.
    Lane 21a: also count the notes no model has read yet (notes_waiting, such as the closing card's). The next learn reads them.
 2. tidy the sheet and every project lean: drop the lines memory.should_drop names, merge lines that say the same thing, hold the caps.
    Every line that leaves goes to archive.jsonl with the reason, written BEFORE the memory is saved, so nothing is lost.
 3. rewrite each project's intent page with `bin/ghost-page write` (skipped when that command is not there).
 4. add one line to sleep.jsonl.

"The same thing" = same topic, same stance (memory.same_stance) AND same `where`. A different `where` is how the memory narrows
("in lists" / "in stat cards"), so those stay apart. Topic "other" and an empty stance name nothing, so they never merge.
Steps 1, 2 and 4 hold state.lock(). Step 3 does not: ghost-page is another process, and if it took the same lock both would wait forever.
"""
import argparse, contextlib, datetime, io, json, os, subprocess, sys, time


from ghost import learn as learn_mod, memory
from ghost.state import REPO, State

LOG = "sleep.jsonl"
ARCHIVE = "archive.jsonl"
from ghost.fork import state_folder   # one rule for --state / GHOST_STATE / default across fork, page and sleep
PAGE_CMD = os.path.join(REPO, "bin", "ghost-page")
PAGE_TIMEOUT = 60          # seconds one page may take before it counts as failed


class _View:
    """The state as a dry run sees it: a learn cut off after its commit (journal.json) is read as finished, and nothing is written."""

    def __init__(self, state):
        self.state = state
        self.files = dict((state.read_json(learn_mod.JOURNAL, None) or {}).get("files") or [])

    def read_json(self, rel, default):
        return self.files[rel] if rel in self.files else self.state.read_json(rel, default)


def _lean_names(state, extra=()):
    d = state.path("lean")
    names = set(f for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else set()
    names.update(rel[len("lean/"):] for rel in extra if rel.startswith("lean/"))
    return sorted(f[:-5] for f in names)


def _pending_count(state):
    n = 0
    for d in (state.path("pending"), state.path("pending", "failed")):     # failed ones are queued again later: still unlearned
        if os.path.isdir(d):
            n += sum(1 for f in os.listdir(d) if f.endswith(".json"))
    return n


def _evidence(line):
    return line.get("held", 0) + line.get("broke", 0)


def _drop_weak(mem, gone):
    for line in [l for l in mem.lines if memory.should_drop(l)]:
        mem.lines.remove(line)
        gone.append(("dropped", line, "nightly sleep: kept being contradicted (held %g, broke %g)" % (line["held"], line["broke"]), {}))


def _same_fact(a, b, loose=False):
    """`loose` (the sheet, lane 19r): the same topic and stance in nearly the same words is the same fact too, whatever the `where`. The sheet is about the person in general: it must
    never say one thing twice."""
    if loose and memory.same_line(a, b):              # same topic, same stance AND the same words: never word overlap alone
        return True
    return (a["topic"] != "other" and a["topic"] == b["topic"] and a.get("where", "") == b.get("where", "")
            and bool(a.get("stance")) and bool(b.get("stance")) and memory.same_stance(a["stance"], b["stance"]))


def _absorb(keep, other):
    """The stronger line keeps its words; the evidence of both is added up."""
    used = max(memory.last_used(keep), memory.last_used(other))
    for k in ("held", "broke"):
        keep[k] = round(keep.get(k, 0) + other.get(k, 0), 3)
    for k in ("n_held", "n_broke"):
        keep[k] = keep.get(k, 0) + other.get(k, 0)
    keep["used"] = used
    keep["touched"] = max(keep.get("touched", 0), other.get("touched", 0))
    keep["born"] = min(keep.get("born", 0), other.get("born", 0))
    if keep.get("unsure") and (other.get("id") != keep.get("id")):
        keep["unsure"] = False         # two lines said it: more than one pick is behind it now


def _merge(mem, gone, moved):
    """`moved` collects {old id: kept id}. Strongest first, so the line that stays is the strongest of its group."""
    order = sorted(mem.lines, key=lambda l: (-memory.strength(l), -_evidence(l), -memory.rank(l, mem.pick_no)))
    kept = []
    for line in order:
        into = next((k for k in kept if _same_fact(k, line, mem.scope == "sheet")), None)
        if into is None:
            kept.append(line)
            continue
        original = dict(line)
        _absorb(into, line)
        mem.lines.remove(line)
        moved[original["id"]] = into["id"]
        gone.append(("merged", original, "nightly sleep: merged into %s (says the same thing)" % into["id"], {"into": into["id"]}))


def _hold_cap(mem, gone):
    # lane 22a: room never takes a lasting sheet line (his note or two picks), or a lean line his note is behind, until the hard limit
    # (memory.may_leave), as when a line is added
    keep, guard = (memory.SHEET_KEEP_MAX, memory.lasting) if mem.scope == "sheet" else (memory.LEAN_KEEP_MAX, memory.has_note)
    if mem.scope == "sheet":                   # lane 20c: room per area; over it, the weakest of that area leaves, never a line from another area
        for a in memory.AREAS:
            while True:
                free = memory.may_leave([l for l in mem.lines if memory.area_of(l) == a], memory.AREA_MAX, memory.AREA_KEEP_MAX)
                if not free:
                    break
                weakest = min(free, key=lambda l: memory.rank(l, mem.pick_no))
                mem.lines.remove(weakest)
                gone.append(("dropped", weakest, "nightly sleep: over the cap of %d lines in %s, this was the weakest" % (memory.AREA_MAX, a), {}))
    while True:
        free = memory.may_leave(mem.lines, mem.cap, keep, guard)
        if not free:
            break
        weakest = min(free, key=lambda l: memory.rank(l, mem.pick_no))
        mem.lines.remove(weakest)
        gone.append(("dropped", weakest, "nightly sleep: over the cap of %d lines, this was the weakest" % mem.cap, {}))


def _tidy(mem):
    """Change `mem` in memory only. -> (what left, {merged id: kept id})"""
    gone, moved = [], {}
    _drop_weak(mem, gone)
    _merge(mem, gone, moved)
    _drop_weak(mem, gone)          # two shaky lines added together can now be plainly wrong: drop it tonight, not tomorrow
    _hold_cap(mem, gone)
    return gone, moved


def _tidy_all(state, dry_run, report):
    """Call it holding state.lock(). -> the projects that have a lean."""
    if dry_run:
        source = _View(state)
        projects = _lean_names(state, source.files)
    else:
        memory.require_keys(state)
        learn_mod.recover(state)   # a cut-off learn must finish first, or it would later write the old lines back over tonight's work
        source = state
        projects = _lean_names(state)
    jobs = [("sheet.json", memory.SHEET_ROOM, "sheet")]
    jobs += [("lean/%s.json" % p, memory.LEAN_MAX, "lean:" + p) for p in projects]
    moved_refs, sheet_mem, sheet_changed = {}, None, False
    for rel, cap, scope in jobs:
        try:
            mem = memory.Memory(source, rel, cap, scope)
            before = len(mem.lines)
            gone, moved = _tidy(mem)
            if gone and not dry_run:
                for _, line, reason, extra in gone:
                    row = {"scope": scope, "memory": rel, "reason": reason, "at_pick": mem.pick_no, "line": line}
                    row.update(extra)
                    state.append_jsonl(ARCHIVE, row)
                if rel != "sheet.json":
                    mem.save()
        except Exception as e:     # one broken file must not stop the others being tidied
            report["errors"][rel] = "%s: %s" % (type(e).__name__, e)
            continue
        if rel == "sheet.json":    # saved last: the leans may move the lines its candidates point at
            sheet_mem, sheet_changed = mem, bool(gone)
        report["memories"][rel] = {"before": before, "after": len(mem.lines)}
        for kind, _, _, _ in gone:
            report[kind] += 1
        for old, new in moved.items():
            moved_refs["%s:%s" % (rel, old)] = "%s:%s" % (rel, new)
    if sheet_mem is None or dry_run:
        return projects
    for cand in sheet_mem.candidates:      # a would-be sheet line remembers which lean line it started on: follow a merge
        if cand.get("lean") in moved_refs:
            cand["lean"] = moved_refs[cand["lean"]]
            sheet_changed = True
    if sheet_changed:
        sheet_mem.save()
    return projects


def _write_pages(state, projects, dry_run):
    if not os.path.isfile(PAGE_CMD):
        return "skipped"
    if dry_run:
        return "would write %d" % len(projects)
    env = dict(os.environ)
    env.setdefault("GHOST_PYTHON", sys.executable)
    failed = []
    for p in projects:
        try:
            args = ["--by-key", "--project=" + p] if "~" in p or p.startswith("-") else ["--project", p]
            r = subprocess.run([PAGE_CMD, "write", *args, "--state", state.root], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=PAGE_TIMEOUT, env=env)
            if r.returncode != 0:
                failed.append("%s: exit %d" % (p, r.returncode))
        except (OSError, subprocess.SubprocessError) as e:
            failed.append("%s: %s" % (p, type(e).__name__))
    out = "written %d" % (len(projects) - len(failed))
    return out + (", failed %d (%s)" % (len(failed), "; ".join(failed)) if failed else "")


def run(state, dry_run=False):
    """One night's tidy. Returns the report; a real run also appends it to sleep.jsonl. "errors" is there only if something failed."""
    t = time.monotonic()
    report = {"date": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "dry_run": bool(dry_run),
              "memories": {}, "dropped": 0, "merged": 0, "pending": 0, "page": "skipped", "errors": {}}
    # a dry run takes the lock only if its file is already there: taking it would otherwise create the file
    locked = not dry_run or os.path.exists(state.path(".lock"))
    with state.lock() if locked else contextlib.nullcontext():
        report["pending"] = _pending_count(state)
        try:
            report["notes_waiting"] = len(learn_mod.notes_waiting(state, True))
        except Exception as e:
            report["errors"]["notes"] = "%s: %s" % (type(e).__name__, e)
        projects = []
        try:
            projects = _tidy_all(state, dry_run, report)
        except Exception as e:             # the cut-off learn could not be finished or read: leave every memory as it is
            report["errors"]["memory"] = "%s: %s" % (type(e).__name__, e)
    report["page"] = _write_pages(state, projects, dry_run)
    for rel, note in state.damaged.items():    # lane 35: a file that could not be read was set aside: say so once, here
        report["errors"].setdefault(rel, note)
    if not report["errors"]:
        del report["errors"]
    report["seconds"] = round(time.monotonic() - t, 3)
    if not dry_run:
        with state.lock():
            state.append_jsonl(LOG, report)
    return report


def _empty_report():
    return {"date": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "dry_run": True,
            "memories": {}, "dropped": 0, "merged": 0, "pending": 0, "page": "skipped", "seconds": 0.0}


def main(argv=None):
    """Prints ONE JSON line. Exit 1 if anything about the memory failed."""
    ap = argparse.ArgumentParser(prog="ghost-sleep")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--state", default=None)                  # None = GHOST_STATE, else DEFAULT_STATE (state_folder)
    r.add_argument("--dry-run", action="store_true")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            args = ap.parse_args(argv)
    except SystemExit as e:
        if e.code in (0, None):
            raise
        print(json.dumps({"action": "error", "error": "usage: ghost-sleep run [--state <folder>] [--dry-run]"}))
        return 1
    try:
        root = state_folder(args.state)
        if args.dry_run and not os.path.isdir(root):          # opening a State makes the folder; a dry run makes nothing
            report = _empty_report()
        else:
            report = run(State(root), dry_run=args.dry_run)
    except Exception as e:
        print(json.dumps({"action": "error", "error": "%s: %s" % (type(e).__name__, e)}))
        return 1
    print(json.dumps(report))
    return 1 if report.get("errors") else 0


if __name__ == "__main__":
    sys.exit(main())
