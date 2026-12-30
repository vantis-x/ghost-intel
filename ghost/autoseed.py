"""Start from the user's history by itself: once per project, in the background, on the first session there.

OFF unless GHOST_AUTOSEED is 1 (or true, yes, on): a stranger's first session reads nothing outside the state folder and the
project. When it is on, hooks/session-start.sh starts `ghost-fork autoseed --project NAME --dir FOLDER` in the background whenever the
project has no seed record yet (<state>/seeds/<project>.json), and never waits for it. When it is off, the hook says once per project
that the seed exists and how to try it (`ghost-fork seed --project NAME --dry-run`). That command hands the work to a detached step (its own session,
no pipes shared) and exits, so the session's start is never slowed. The detached step:
  1. takes this project's seed lock without waiting (a second session starting at the same moment finds it taken and leaves: the
     project is seeded once), reads the record again under the lock, and seeds the project from its git repo (ghost/seed.py: the
     UI commits of the last AUTO_DAYS days and the repo's own notes). A folder with no git repo, or a repo with no UI change in the
     window, is recorded as skipped, in plain words, and never tried again by itself.
  2. on the very first run of all (no <state>/seeds/_first-run.json), it finds the user's OTHER projects from the folders Claude Code
     keeps sessions for (CLAUDE_CONFIG_DIR, else ~/.claude: projects/<folder path with / as ->). Only folder names and times are read:
     never a chat transcript. It keeps the ones that still exist, are git repos and have UI changes in the window, one per repo, and
     seeds the most recently active first, under a fixed budget: MAX_PROJECTS projects, MAX_CALLS_TOTAL model calls (MAX_CALLS_PROJECT
     each), PASS_SECONDS of time. Then the user-level CLAUDE.md goes into the general layer too.
Everything it reads becomes short plain CONTEXT lines on the general layer (sheet), each with its source and project. History never
votes: no dial item, no weight, nothing on a project's lean (lane 10). The first time this code runs on state written by lane 8 it also
moves the old seeded lines there (ghost/seed.migrate_once) and, if the old general layer held the user-level notes, reads that file again.
Every run appends one line to <state>/seeds/log.jsonl (what it did, how long it took). Without GHOST_AUTOSEED=1 none of it runs by itself;
GHOST_SEED_SKIP="name,other" keeps projects (by name or by a folder name in their path) out of it.
"""
import argparse, fcntl, json, os, re, subprocess, sys, time

from . import llm, memory, seed as seed_mod
from .state import State, true_path

AUTO_DAYS = 90                # how far back the automatic seed reads (3 months)
MAX_PROJECTS = 8              # the first-run pass seeds at most this many OTHER projects, most recently active first
MAX_CALLS_PROJECT = 3         # model calls (reading note quotes, 20 a call) for one project
MAX_CALLS_TOTAL = 12          # model calls for the whole first-run pass: this project, the others and the user-level notes together
PASS_SECONDS = 600            # the first-run pass starts no new project after this long
SCAN_MAX = 400                # session folders looked at, at most
FIRST_RUN = "_first-run"
_UI_GLOBS = ["*" + e for e in seed_mod.UI_EXT]


ON = ("1", "true", "yes", "on")   # the values that turn the automatic seed on; anything else, or nothing, is off (hooks/session-start.sh: the same)


def enabled():
    return os.environ.get("GHOST_AUTOSEED", "").strip().lower() in ON


def _skip_list():
    return {s.strip().lower() for s in os.environ.get("GHOST_SEED_SKIP", "").split(",") if s.strip()}


def skipped_by_user(project, folder):
    sk = _skip_list()
    parts = [p for p in os.path.normpath(folder or "").split(os.sep) if p]
    return any(memory.among(name, sk) for name in [project or ""] + parts)       # the same match as everywhere: an opt-out is never missed over a spelling


def repo_root(folder):
    """The git repo a folder is in (the folder holding .git, a folder or a worktree's file), walking up. None if there is none."""
    p = true_path(folder or "")
    while os.pardir not in p.split(os.sep):                # a ".." left in it: a link that leads to no folder, nothing to search
        if os.path.exists(os.path.join(p, ".git")):
            return p
        up = true_path(os.path.join(p, os.pardir))         # not dirname: a folder that is a link has its parent where it leads
        if up == p:
            break
        p = up
    return None


def has_ui_history(repo, days):
    """Any commit touching a UI file in the window? One read-only `git log`."""
    try:
        return bool(seed_mod._git(repo, "log", "-1", "--since=%d days ago" % days, "--no-merges", "--format=%H", "--", *_UI_GLOBS).strip())
    except Exception:
        return False


def config_dir():
    base = os.environ.get("CLAUDE_CONFIG_DIR", "").strip() or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.expanduser(base)


def _enc(name):
    return re.sub(r"[^A-Za-z0-9]", "-", name)


def decode_folder(encoded, root="/", budget=None, deadline=None):
    """A Claude Code session folder name back to the real folder it stands for. Claude Code writes the path with every character that
    is not a letter or a digit as '-', so the name alone is ambiguous: walk the real disk from the root and keep the entries whose
    encoded name matches the next part. -> the path, or None when no folder on disk matches (moved or deleted)."""
    budget = budget if budget is not None else [2000]

    def walk(base, rest):
        if not rest:
            return base
        if budget[0] <= 0 or (deadline is not None and time.monotonic() > deadline):
            return None
        budget[0] -= 1
        try:
            entries = sorted(os.listdir(base))
        except OSError:
            return None
        for e in entries:
            enc = _enc(e)
            if (rest == enc or rest.startswith(enc + "-")) and os.path.isdir(os.path.join(base, e)):
                got = walk(os.path.join(base, e), rest[len(enc) + 1:])
                if got:
                    return got
        return None
    if not encoded.startswith("-"):
        return None
    return walk(root, encoded[1:])


def _last_active(folder):
    """When Claude Code last wrote a session in this folder: the newest time among its entries (only stat: nothing is opened)."""
    best = 0.0
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    best = max(best, e.stat(follow_symlinks=False).st_mtime)
                except OSError:
                    pass
    except OSError:
        pass
    return best


def discover(days=AUTO_DAYS, exclude=(), state_root=None, deadline=None):
    """The user's projects Claude Code has sessions for, most recently active first: [{project, dir, repo, active}]. One per REPO
    (seed.repo_key: every worktree of a repo is the same repo; its most recently active folder stands for it), only git repos with UI
    changes in the window, never the state folder. Stops where it is at `deadline` (time.monotonic): the time budget covers this
    step too."""
    root = os.path.join(config_dir(), "projects")
    try:
        names = [n for n in os.listdir(root) if n.startswith("-")]
    except OSError:
        return []
    seen = sorted(((_last_active(os.path.join(root, n)), n) for n in names), reverse=True)[:SCAN_MAX]
    out, repos = [], set(seed_mod.repo_key(r) for r in exclude if r)
    for active, name in seen:
        if deadline is not None and time.monotonic() > deadline:
            break
        folder = decode_folder(name, deadline=deadline)
        if not folder:
            continue
        real = os.path.realpath(folder)
        if state_root and real.startswith(os.path.realpath(state_root)):
            continue
        repo = repo_root(folder)
        if not repo or seed_mod.repo_key(repo) in repos:
            continue
        project = os.path.basename(folder)
        if skipped_by_user(project, folder):
            continue
        repos.add(seed_mod.repo_key(repo))
        if has_ui_history(repo, days):
            out.append({"project": project, "dir": folder, "repo": repo, "active": int(active)})
    return out


# ---------------------------------------------------------------- one project

def _try_lock(state, name):
    """A file lock taken WITHOUT waiting. -> the open fd, or None when someone else holds it (they are doing this work right now)."""
    state.dirs(state.path(seed_mod.SEEDS))
    fd = os.open(state.path(seed_mod.SEEDS, ".%s.lock" % name), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        os.close(fd)
        return None


def _log(state, row):
    state.append_jsonl(os.path.join(seed_mod.SEEDS, "log.jsonl"), dict(row, at=int(time.time())))


def seed_project(state, project, folder, max_calls=MAX_CALLS_PROJECT, days=AUTO_DAYS, by="first session"):
    """Seed ONE project once. -> (status, model calls used). status: seeded, skipped, busy (another run has it now), done (it has a
    record already), same repo (another worktree or folder of this repo is already seeded: nothing is read or written again; the
    context lines are on the general layer, which every project reads)."""
    fd = _try_lock(state, memory.safe_name(project))
    if fd is None:
        return "busy", 0
    t0 = time.monotonic()
    try:
        if seed_mod.read_record(state, project):
            return "done", 0
        repo = repo_root(folder) if folder else None
        why = None
        if skipped_by_user(project, folder):
            why = "kept out by GHOST_SEED_SKIP"
        elif not repo:
            why = "no git repo in or above %s" % folder
        elif not has_ui_history(repo, days):
            why = "no commit touching a UI file in the last %d days" % days
        if why:
            seed_mod.write_record(state, project, {"status": "skipped", "why": why, "dir": folder, "by": by})
            _log(state, {"project": project, "status": "skipped", "why": why, "seconds": round(time.monotonic() - t0, 2)})
            return "skipped", 0
        rk = seed_mod.repo_key(repo)
        rfd = _try_lock(state, "repo@" + rk)         # one seed per REPO at a time: two worktrees opening at once do not both read it
        if rfd is None:
            return "busy", 0                         # no record: a later session here tries again, and finds the sibling's record
        try:
            sib, sib_status = seed_mod.seeded_sibling(state, rk, project)
            if sib_status == "forgotten":            # the user forgot this repo's history: a new worktree of it stays forgotten
                seed_mod.write_record(state, project, {"status": "forgotten", "forgotten_from": sib, "repo_key": rk, "dir": folder, "by": by})
                _log(state, {"project": project, "status": "forgotten", "use": sib, "seconds": round(time.monotonic() - t0, 2)})
                return "forgotten", 0
            if sib:                                  # another worktree or folder of this repo is seeded: read its history, never again
                seed_mod.write_record(state, project, {"status": "same repo", "use": sib, "repo_key": rk, "dir": folder, "by": by})
                _log(state, {"project": project, "status": "same repo", "use": sib, "seconds": round(time.monotonic() - t0, 2)})
                return "same repo", 0
            return _seed_repo(state, project, folder, repo, rk, max_calls, days, by, t0)
        finally:
            os.close(rfd)
    except Exception as e:                           # a broken repo must not stop the rest: say so in the record, never retry by itself
        seed_mod.write_record(state, project, {"status": "failed", "why": "%s: %s" % (type(e).__name__, e), "dir": folder, "by": by})
        _log(state, {"project": project, "status": "failed", "why": "%s: %s" % (type(e).__name__, str(e)[:200])})
        return "failed", 0
    finally:
        os.close(fd)


def _seed_repo(state, project, folder, repo, rk, max_calls, days, by, t0):
    """Read one repo's history into this project (the caller holds the project and repo locks) and record it."""
    _, counts = seed_mod.run(project, [repo], days, state, max_calls=max(0, max_calls), respect_forget=True)
    calls = counts.get("model_calls", 0)
    with state.lock():                               # a forget that landed while this run read the repo wins: its record stays
        if seed_mod.forgotten(state, project):
            _log(state, {"project": project, "status": "forgotten while seeding", "seconds": round(time.monotonic() - t0, 2)})
            return "forgotten", calls
        rec = {"status": "seeded", "dir": folder, "repo": repo, "repo_key": rk, "days": days, "by": by, "commits": counts["commits"],
               "context": counts.get("added", 0), "quotes": counts.get("quotes", 0),
               "model_calls": calls, "seconds": round(time.monotonic() - t0, 2)}
        seed_mod.write_record(state, project, rec)
    _log(state, dict({k: rec[k] for k in ("status", "commits", "context", "quotes", "model_calls", "seconds")}, project=project))
    return "seeded", calls


# ---------------------------------------------------------------- the whole run

def run(state, project, folder):
    """The detached step: this project first, then (on the very first run of all) the user's other projects and the general layer."""
    t0 = time.monotonic()
    saved = (llm.call_cap, llm.calls_made)
    try:
        seed_mod.migrate_once(state)
        if seed_mod.user_notes_pending(state):       # the old general layer held the user-level notes without their words: read that file again
            llm.call_cap, llm.calls_made = MAX_CALLS_PROJECT, 0
            try:
                seed_mod.seed_user_notes(state)
            except Exception:
                pass
            seed_mod.user_notes_done(state)
            llm.call_cap, llm.calls_made = saved
        status, used = seed_project(state, project, folder, MAX_CALLS_PROJECT)
        out = {"project": project, "status": status}
        if state.read_json(os.path.join(seed_mod.SEEDS, FIRST_RUN + ".json"), None) is not None:
            return out
        fd = _try_lock(state, FIRST_RUN)
        if fd is None:
            return dict(out, first_run="busy")
        try:
            if state.read_json(os.path.join(seed_mod.SEEDS, FIRST_RUN + ".json"), None) is not None:
                return out
            left = MAX_CALLS_TOTAL - used
            found = discover(exclude=[r for r in [repo_root(folder) if folder else None] if r], state_root=state.root,
                             deadline=t0 + PASS_SECONDS)
            done = []
            for p in found:
                if len(done) >= MAX_PROJECTS or time.monotonic() - t0 > PASS_SECONDS:
                    break
                if seed_mod.read_record(state, p["project"]):
                    continue
                st, u = seed_project(state, p["project"], p["dir"], min(MAX_CALLS_PROJECT, left), by="first run, other project")
                left -= u
                done.append({"project": p["project"], "status": st})
            user = 0
            if left > 0:
                llm.call_cap, llm.calls_made = left, 0
                try:
                    user = seed_mod.seed_user_notes(state)
                except Exception:
                    user = 0
                left -= llm.calls_made
            rec = {"projects_found": len(found), "seeded": done, "user_note_lines": user,
                   "model_calls": MAX_CALLS_TOTAL - left, "seconds": round(time.monotonic() - t0, 2),
                   "caps": {"projects": MAX_PROJECTS, "model_calls": MAX_CALLS_TOTAL, "per_project_calls": MAX_CALLS_PROJECT,
                            "seconds": PASS_SECONDS, "days": AUTO_DAYS}}
            state.write_json(os.path.join(seed_mod.SEEDS, FIRST_RUN + ".json"), dict(rec, at=int(time.time())))
            _log(state, dict(rec, step="first run"))
            return dict(out, first_run=rec)
        finally:
            os.close(fd)
    finally:
        llm.call_cap, llm.calls_made = saved


def start(state_root, project, folder):
    """What the hook calls: nothing to do (a record, or switched off) = return at once; else start the detached step and return."""
    if not enabled() or not project:
        return "off"
    st = State(state_root)
    seed_mod.migrate_once(st)                        # lane 8 state: a plain one-time move, no model call (one file read once it has run)
    if seed_mod.read_record(st, project) is not None and not seed_mod.user_notes_pending(st):
        return "done"
    subprocess.Popen([sys.executable, "-m", "ghost.autoseed", "--state", st.root, "--project", project, "--dir", folder or ""],
                     cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    return "started"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ghost.autoseed")
    ap.add_argument("--state", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--dir", default="")
    a = ap.parse_args(argv)
    if not enabled():
        return 0
    out = run(State(a.state), a.project, a.dir or None)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
