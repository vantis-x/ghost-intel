"""Safe, journaled hook installer and exact-undo remover for a Claude Code config folder.

  bash scripts/install-hooks.sh --target DIR [--dry-run] [--recover-only]
  bash scripts/uninstall-hooks.sh --target DIR

Safety rules:
- --target is required: it never guesses ~/.claude or writes outside --target.
- Uses an exclusive flock lock (<target>/ghost-intel-hooks/.lock) during mutations.
- Writes a durable pending transaction record (pending.json) BEFORE changing any file.
- Every file write is atomic: temp file in same folder, flush + fsync, chmod, rename, dir fsync, re-read verify.
- A crash mid-install (tested via failpoints) is rolled back automatically by the next run.
- Uninstall restores the exact original bytes and file mode of settings.json when unchanged since install,
  and removes ONLY Ghost Intel's recorded hook entries when the person edited settings.json after install.
- Never flips any global hook switch (such as disableAllHooks or allowManagedHooksOnly) and never touches
  hooks it did not write.
"""
import argparse, base64, contextlib, errno, fcntl, hashlib, json, os, shlex, stat, sys, tempfile, time, uuid

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME_DIR = "ghost-intel-hooks"
JOURNAL_NAME = "journal.json"
PENDING_NAME = "pending.json"
LOCK_NAME = ".lock"
MATCHER = "Write|Edit|Bash"
EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "Stop")
HOOK_FILES = (
    ("hooks/session-start.sh", HOME_DIR + "/hooks/session-start.sh"),
    ("hooks/prompt-nudge.sh", HOME_DIR + "/hooks/prompt-nudge.sh"),
    ("hooks/fork-nudge.sh", HOME_DIR + "/hooks/fork-nudge.sh"),
    ("hooks/stop-wake.sh", HOME_DIR + "/hooks/stop-wake.sh"),
)
FAILPOINTS = ("after_pending", "after_first_hook", "after_hooks", "after_settings", "after_journal")
NOT_THERE = (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)   # a look that failed because no such name can be there


class Stop(Exception):
    """A plain-words reason to change nothing."""


class InstallCrash(Exception):
    """Test failpoint simulating a hard crash mid-install (no cleanup)."""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def read_maybe(path):
    try:
        return _read_bytes(path)
    except FileNotFoundError:
        return None


def _fsync_dir(directory):
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_write(path, data, mode=None):
    """Atomic write: temp file in same dir, flush + fsync, chmod, rename, dir fsync, re-read verify.
    A symlinked file stays a symlink: the file it points at is replaced."""
    real = os.path.realpath(path)
    parent = os.path.dirname(real)
    os.makedirs(parent, exist_ok=True)
    if mode is None:
        mode = os.stat(real).st_mode & 0o7777 if os.path.exists(real) else 0o600
    fd, tmp = tempfile.mkstemp(dir=parent, prefix=".ghost-tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, real)
        _fsync_dir(parent)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    got = _read_bytes(real)
    if got != data:
        raise OSError("atomic write verification failed for %s: re-read mismatch" % real)


def dump_json(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def parse_settings(data, path):
    if data is None or not data.strip():
        return {}
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise Stop("%s is not valid JSON (%s). Nothing was changed." % (path, e))
    if not isinstance(obj, dict):
        raise Stop("%s must be a JSON object. Nothing was changed." % path)
    hooks = obj.get("hooks", {})
    if not isinstance(hooks, dict) or any(not isinstance(hooks.get(k, []), list) for k in EVENTS):
        raise Stop("%s has a hooks shape I do not understand. Nothing was changed." % path)
    return obj


def _ghost_dir(target):
    return os.path.join(target, HOME_DIR)


def _journal_path(target):
    return os.path.join(_ghost_dir(target), JOURNAL_NAME)


def _pending_path(target):
    return os.path.join(_ghost_dir(target), PENDING_NAME)


def _lock_path(target):
    return os.path.join(_ghost_dir(target), LOCK_NAME)


@contextlib.contextmanager
def _hold_lock(target):
    """Exclusive lock on <target>/ghost-intel-hooks/.lock; yields the folders it had to make. After the lock is won, the file on disk must still be the one we
    hold (another run may have removed it at the end of an uninstall); if not, try again on the new file."""
    gdir = _ghost_dir(target)
    lpath = _lock_path(target)
    created = []       # lane 35: the folders this call made, told by mkdir itself (never by a look first: another run can remove a
    for attempt in range(10000):     # folder between the look and the make) and kept across retries, so no claim is ever lost
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)           # above the target: never ours to undo, as before
            for d in (".", HOME_DIR):
                try:
                    os.mkdir(os.path.normpath(os.path.join(target, d)))
                    created = sorted(set(created) | {d}, key=len, reverse=True)
                except FileExistsError:
                    pass
            fd = os.open(lpath, os.O_CREAT | os.O_RDWR, 0o600)
        except OSError as e:
            # The folder or file was removed by a run that just finished; macOS says EINVAL for a create that races an unlink.
            if e.errno in (errno.ENOENT, errno.EINVAL) and attempt < 9999:
                continue
            raise
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                same = os.fstat(fd).st_ino == os.stat(lpath).st_ino
            except FileNotFoundError:
                same = False
        except BaseException:
            os.close(fd)
            raise
        if same:
            break
        os.close(fd)
    else:
        raise OSError("could not take the lock on %s" % lpath)
    try:
        yield created
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _drop_lock_file(target):
    """Last step of a run that leaves nothing installed, so the folder goes back to exactly how it was. Safe for waiters:
    _hold_lock checks that the file it won is still the one on disk and starts over when it is not."""
    try:
        os.remove(_lock_path(target))
    except FileNotFoundError:
        pass


def _tidy(target, rel_dirs):
    """Put an empty-of-us folder back the way it was (caller holds the lock). Folders inside the Ghost Intel folder go first,
    while the lock file still keeps other runs out; then the lock file, once; then the folders that held it."""
    gdir = os.path.normpath(_ghost_dir(target))
    inside = [d for d in rel_dirs if os.path.normpath(os.path.join(target, d)).startswith(gdir + os.sep)]
    _remove_empty_dirs(target, inside)
    _drop_lock_file(target)
    _remove_empty_dirs(target, [d for d in rel_dirs if d not in inside])


def _true_path(p):
    """ghost/state.py true_path, copied because this file runs alone (python3 -I): a folder link is followed before a ".." after
    it is applied. tests/test_true_path.py holds the copies to the same answers."""
    p = os.fspath(p)
    parts = (p if os.path.isabs(p) else os.path.join(os.getcwd(), p)).split(os.sep)
    cur = os.sep * 2 if p.startswith(os.sep * 2) and not p.startswith(os.sep * 3) else os.sep    # "//x" stays "//x", as abspath has it
    for i, part in enumerate(parts):
        if part in ("", "."):
            continue
        if part != "..":
            cur = os.path.join(cur, part)
            continue
        try:
            link = stat.S_ISLNK(os.lstat(cur).st_mode)
        except ValueError:
            link = False
        except OSError as e:               # nothing there = no link, the text is all there is. Any other failed look stops here:
            if e.errno not in NOT_THERE:   # dropping "name/.." after it would pick a folder without knowing
                raise
            link = False
        if not link:
            cur = os.path.dirname(cur)
            continue
        try:
            up = os.path.dirname(os.path.realpath(cur))
            if not os.path.samefile(up, os.path.join(cur, os.pardir)):     # realpath hides a failed look: the system has the last word
                raise OSError(errno.EIO, "the link could not be followed, try again", cur)
        except OSError as e:
            if e.errno not in NOT_THERE + (errno.ELOOP,):
                raise
            return os.sep.join([cur] + parts[i:])
        cur = up
    return cur


def _clean_target(raw):
    """--target as an absolute path: ~ is expanded (one that cannot be is refused), and nothing inside the repository."""
    t = os.path.expanduser(raw) if raw.startswith("~") else raw
    if t.startswith("~"):
        raise Stop("--target %r starts with ~ but I cannot tell whose home folder that is. Nothing was changed." % raw)
    t = _true_path(t)
    repo = os.path.realpath(REPO)

    def in_repo(path):
        real = os.path.realpath(path)
        return real == repo or real.startswith(repo + os.sep)

    if in_repo(t):
        raise Stop("--target %s is inside the Ghost Intel repository. Nothing is ever written there. Nothing was changed." % t)
    # links are written through, so none of the places we write may lead there either
    ours = [HOME_DIR + "/" + n for n in ("", "hooks", JOURNAL_NAME, PENDING_NAME, LOCK_NAME)] + [dst for _, dst in HOOK_FILES]
    for rel in ["settings.json"] + ours:
        if in_repo(os.path.join(t, rel)):
            raise Stop("%s is a link into the Ghost Intel repository. Nothing is ever written there. Nothing was changed."
                       % _true_path(os.path.join(t, rel)))
    return t


def _remove_file(path):
    """Remove the real file behind path; a symlink at path stays (it may point at a file that is gone now)."""
    real = os.path.realpath(path)
    if os.path.lexists(real) and not os.path.isdir(real):
        os.remove(real)
        _fsync_dir(os.path.dirname(real))


def _missing_dirs(target, rel_paths):
    """Directories that do not exist yet, deepest first, relative to target ('.' = target itself)."""
    missing = set()
    for rel in rel_paths:
        d = os.path.dirname(os.path.join(target, rel))
        while True:
            if not os.path.isdir(d):
                missing.add(d)
            if d == target or not d.startswith(target + os.sep):
                break
            d = os.path.dirname(d)
    if not os.path.isdir(target):
        missing.add(target)
    ordered = sorted(missing, key=len, reverse=True)
    return [os.path.relpath(d, target) for d in ordered]


def _remove_empty_dirs(target, rel_dirs):
    for rel in rel_dirs:
        p = os.path.normpath(os.path.join(target, rel))
        try:
            os.rmdir(p)
        except OSError:
            pass


def _hook_entries(target, source):
    """The Ghost Intel hook groups, keyed by event, the same set as hooks/hooks.json. `|| exit 0` ensures a removed script
    never blocks. The Stop hook is the one that must hand exit 2 through (it wakes the agent), so it ends another way."""
    def cmd(name, ending="|| exit 0"):
        script = os.path.join(target, HOME_DIR, "hooks", name)
        return "GHOST_HOME=%s bash %s %s" % (shlex.quote(source), shlex.quote(script), ending)

    return {
        "SessionStart": {"hooks": [{"type": "command", "command": cmd("session-start.sh"), "timeout": 10}]},
        "UserPromptSubmit": {"hooks": [{"type": "command", "command": cmd("prompt-nudge.sh"), "timeout": 5}]},
        "PreToolUse": {
            "matcher": MATCHER,
            "hooks": [{"type": "command", "command": cmd("fork-nudge.sh"), "timeout": 5}],
        },
        "Stop": {"hooks": [{"type": "command", "command": cmd("stop-wake.sh", "; [ $? -eq 2 ] && exit 2; exit 0"),
                            "async": True, "asyncRewake": True, "timeout": 86400}]},
    }


def _has_command(groups, command):
    return any(
        isinstance(g, dict) and any(isinstance(h, dict) and h.get("command") == command for h in g.get("hooks") or [])
        for g in groups
    )


def _trigger(failpoint, name):
    if failpoint == name:
        raise InstallCrash("failpoint triggered: %s" % name)


def _sha_of(path):
    data = read_maybe(path)
    return None if data is None else sha(data)


def _rollback_unlocked(target, tidy=True):
    """Roll back an unfinished pending transaction (caller holds lock). Returns the pending record it rolled back, or False.
    A file is put back only when it is still what the original or the interrupted install left; a file the person changed
    or removed since is never overwritten or recreated: Stop names it and pending.json stays. tidy=False keeps the (empty) folders and the lock file,
    for a caller that goes on to work under the same lock."""
    ppath = _pending_path(target)
    raw = read_maybe(ppath)
    if raw is None:
        return False
    pending = json.loads(raw.decode("utf-8"))
    todo, edited = [], []
    for entry in reversed(pending.get("files", [])):
        path = os.path.join(target, entry["path"])
        cur = _sha_of(path)
        if cur == entry.get("original_sha256"):
            continue                                            # already how it was
        if cur == entry.get("planned_sha256"):
            todo.append((entry, path))                          # exactly what the interrupted install left
        else:
            edited.append(path)
    if edited:
        raise Stop("an unfinished install was found, but %s changed after it stopped, so I will not overwrite %s. "
                   "Nothing was rolled back and the record %s is kept. Put the file the way you want it, or move it away, then run again."
                   % (", ".join(edited), "it" if len(edited) == 1 else "them", ppath))
    for entry, path in todo:
        if entry.get("existed"):
            atomic_write(path, base64.b64decode(entry["original_b64"]), entry.get("original_mode"))
        else:
            _remove_file(path)
    jpath = _journal_path(target)
    prev_j = pending.get("previous_journal_b64")
    if prev_j is not None:
        atomic_write(jpath, base64.b64decode(prev_j), pending.get("previous_journal_mode", 0o600))
    else:
        if os.path.lexists(jpath):
            os.remove(jpath)
    if os.path.lexists(ppath):
        os.remove(ppath)
        _fsync_dir(_ghost_dir(target))
    if prev_j is None and tidy:
        _tidy(target, pending.get("made_dirs", []))
    return pending


def recover(target):
    """Roll back any unfinished install in target. Returns True if rollback occurred."""
    target = _true_path(target)
    if not os.path.exists(_pending_path(target)):
        return False
    with _hold_lock(target):
        return _rollback_unlocked(target)


def _plan(target, source):
    """Read the folder and decide what an install would change. Pure: writes nothing. Run it under the lock."""
    settings_path = os.path.join(target, "settings.json")
    before = read_maybe(settings_path)
    obj = parse_settings(before, settings_path)
    if os.path.islink(settings_path) and not os.path.isdir(os.path.dirname(os.path.realpath(settings_path))):
        raise Stop("%s is a link into a folder that does not exist. Nothing was changed." % settings_path)
    jpath = _journal_path(target)
    old_journal_bytes = read_maybe(jpath)
    old_journal = json.loads(old_journal_bytes.decode("utf-8")) if old_journal_bytes is not None else None

    # Hook script writes (respect user edits to previously installed scripts).
    copy_plan, kept_files = [], []
    for src_rel, dst_rel in HOOK_FILES:
        src_data = _read_bytes(os.path.join(source, src_rel))
        dst_path = os.path.join(target, dst_rel)
        there = read_maybe(dst_path)
        recorded_sha = (old_journal or {}).get("files", {}).get(dst_rel)
        if there is None or (recorded_sha is not None and (there == src_data or sha(there) == recorded_sha)):
            copy_plan.append((dst_rel, src_data))
        elif there == src_data:
            continue
        elif recorded_sha is not None:
            kept_files.append(dst_rel)
        else:
            raise Stop("%s already exists and was not put there by this installer. Move it away and run again. Nothing was changed." % dst_path)

    # settings.json hook additions (never a global switch, never another hook). Our own command from an earlier install
    # (a clone that moved) is swapped for the new one where it stands.
    wanted = _hook_entries(target, source)
    recorded_cmds = dict((old_journal or {}).get("commands", {}))
    added, replaced = {}, {}
    for event, group in wanted.items():
        cmd = group["hooks"][0]["command"]
        groups = obj.get("hooks", {}).get(event, [])
        prev_cmd = recorded_cmds.get(event)
        if _has_command(groups, cmd):
            continue
        if prev_cmd and _has_command(groups, prev_cmd):
            replaced[event] = (prev_cmd, cmd)
            continue
        added[event] = group
    return {"settings_path": settings_path, "before": before, "obj": obj, "old_journal_bytes": old_journal_bytes,
            "old_journal": old_journal, "copy_plan": copy_plan, "kept_files": kept_files, "added": added,
            "replaced": replaced, "recorded_cmds": recorded_cmds, "wanted": wanted}


def _swap_command(groups, old, new):
    for g in groups:
        if isinstance(g, dict):
            for h in g.get("hooks") or []:
                if isinstance(h, dict) and h.get("command") == old:
                    h["command"] = new


def install(target, dry=False, failpoint=None, recover_only=False, source=REPO):
    target = _clean_target(target)
    source = _true_path(source)
    if failpoint is None:
        failpoint = (os.environ.get("GHOST_INSTALL_FAILPOINT") or "").strip() or None
    if failpoint is not None and failpoint not in FAILPOINTS:
        raise Stop("unknown failpoint %r (valid: %s)" % (failpoint, ", ".join(FAILPOINTS)))

    if recover_only:
        if recover(target):
            print("Rolled back unfinished install in %s." % target)
            return True
        print("Nothing to recover in %s." % target)
        return False

    if dry:
        plan = _plan(target, source)
        print("DRY RUN: nothing is written.")
        for dst_rel, _ in plan["copy_plan"]:
            print("would write  %s" % os.path.join(target, dst_rel))
        for dst_rel in plan["kept_files"]:
            print("would keep   %s (edited after install)" % os.path.join(target, dst_rel))
        for event, (_, new_cmd) in plan["replaced"].items():
            print("would point the %s hook at %s" % (event, source))
        if plan["added"]:
            print("would add hooks to %s:" % plan["settings_path"])
            print(json.dumps({"hooks": {k: [v] for k, v in plan["added"].items()}}, indent=2))
        else:
            print("%s needs no new hooks." % plan["settings_path"])
        if plan["obj"].get("disableAllHooks") is True:
            print("Note: disableAllHooks is true in settings.json; would leave it unchanged.")
        return False

    with _hold_lock(target) as lock_made:
        # folders this install makes (so undo can remove them): ones the lock just made, ones an unfinished first install
        # had made, and the rest that are missing now
        extra = list(lock_made)
        if os.path.exists(_pending_path(target)):
            rolled = _rollback_unlocked(target, tidy=False)
            if rolled:
                print("Rolled back unfinished install in %s." % target)
                if rolled.get("previous_journal_b64") is None:
                    extra += rolled.get("made_dirs", [])
        made_dirs = sorted(set(extra) | set(_missing_dirs(target, [dst_rel for _, dst_rel in HOOK_FILES] + [HOME_DIR + "/" + JOURNAL_NAME])),
                           key=len, reverse=True)
        try:
            plan = _plan(target, source)
            changed = _apply(target, source, plan, made_dirs, failpoint)
        except InstallCrash:
            raise                                               # a simulated hard crash: no cleanup, the next run recovers
        except Exception as e:
            try:
                _rollback_unlocked(target, tidy=False)
                if not os.path.lexists(_journal_path(target)) and not os.path.lexists(_pending_path(target)):
                    _tidy(target, made_dirs)                    # nothing installed: leave the folder how it was found
            except Exception as e2:
                raise Stop("%s; and the rollback stopped too: %s" % (e, e2))
            raise

    obj = plan["obj"]
    if obj.get("disableAllHooks") is True:
        print("Note: disableAllHooks is true in settings.json; left unchanged so your global hook switch stays as you set it.")
    for dst_rel in plan["kept_files"]:
        print("Kept %s: edited after install." % os.path.join(target, dst_rel))
    print("Installed into %s." % target if changed else "Already installed in %s (settings untouched)." % target)
    return True


def _apply(target, source, plan, made_dirs, failpoint):
    """Write the planned install under the lock: pending record first, then scripts, settings, journal, commit."""
    settings_path, before, obj = plan["settings_path"], plan["before"], plan["obj"]
    old_journal, old_journal_bytes = plan["old_journal"], plan["old_journal_bytes"]
    copy_plan, added, replaced, recorded_cmds = plan["copy_plan"], plan["added"], plan["replaced"], plan["recorded_cmds"]
    jpath = _journal_path(target)

    settings_mode = (os.stat(settings_path).st_mode & 0o7777) if before is not None else 0o600
    settings_changed = bool(added or replaced)
    new_obj = json.loads(json.dumps(obj))
    made_hooks = False if old_journal else ("hooks" not in new_obj)
    made_events = list((old_journal or {}).get("made_events", []))
    if settings_changed:
        hooks = new_obj.setdefault("hooks", {})
        for event, (old_cmd, new_cmd) in replaced.items():
            _swap_command(hooks.get(event, []), old_cmd, new_cmd)
        for event, group in added.items():
            if event not in hooks and event not in made_events:
                made_events.append(event)
            hooks.setdefault(event, []).append(group)
        after_settings = dump_json(new_obj)
    else:
        after_settings = before

    # Pending transaction record listing EVERY file about to change, with exact pre-tx bytes.
    pending_files = []
    for dst_rel, src_data in copy_plan:
        dst_path = os.path.join(target, dst_rel)
        cur = read_maybe(dst_path)
        pending_files.append({
            "path": dst_rel,
            "existed": cur is not None,
            "original_b64": base64.b64encode(cur).decode("ascii") if cur is not None else None,
            "original_sha256": sha(cur) if cur is not None else None,
            "original_mode": (os.stat(dst_path).st_mode & 0o7777) if cur is not None else None,
            "planned_sha256": sha(src_data),
        })
    if settings_changed:
        pending_files.append({
            "path": "settings.json",
            "existed": before is not None,
            "original_b64": base64.b64encode(before).decode("ascii") if before is not None else None,
            "original_sha256": sha(before) if before is not None else None,
            "original_mode": settings_mode if before is not None else None,
            "planned_sha256": sha(after_settings),
        })

    pending_record = {
        "tx_id": uuid.uuid4().hex,
        "op": "install",
        "started_at": int(time.time()),
        "files": pending_files,
        "made_dirs": made_dirs,
        "previous_journal_b64": base64.b64encode(old_journal_bytes).decode("ascii") if old_journal_bytes is not None else None,
        "previous_journal_mode": (os.stat(jpath).st_mode & 0o7777) if old_journal_bytes is not None else None,
    }

    # Step 1: Durably write pending transaction record BEFORE modifying any file.
    atomic_write(_pending_path(target), dump_json(pending_record), 0o600)
    _trigger(failpoint, "after_pending")

    # Step 2: Atomically write hook scripts.
    new_files_map = dict((old_journal or {}).get("files", {}))
    for idx, (dst_rel, src_data) in enumerate(copy_plan):
        atomic_write(os.path.join(target, dst_rel), src_data, 0o755)
        new_files_map[dst_rel] = sha(src_data)
        if idx == 0:
            _trigger(failpoint, "after_first_hook")
    _trigger(failpoint, "after_hooks")

    # Step 3: Atomically write settings.json (only if changed).
    if settings_changed:
        atomic_write(settings_path, after_settings, settings_mode)
    _trigger(failpoint, "after_settings")

    # Step 4: Atomically write committed journal.json.
    new_commands = dict(recorded_cmds)
    for event, group in added.items():
        new_commands[event] = group["hooks"][0]["command"]
    for event, (_, new_cmd) in replaced.items():
        new_commands[event] = new_cmd

    if old_journal is not None:
        old_meta = old_journal["settings"]
        was_edited = bool(old_meta.get("user_edited")) or (
            before is None or sha(before) != old_meta.get("written_sha256")
        )
        settings_meta = {
            "existed": old_meta["existed"],
            "original_b64": old_meta["original_b64"],
            "original_sha256": old_meta["original_sha256"],
            "original_mode": old_meta["original_mode"],
            "written_sha256": sha(after_settings) if after_settings is not None else None,
            "user_edited": was_edited,
        }
        # lane 35: a folder this run made joins the ones the install made; a claim is merged, never dropped (another run removed
        # the folder and this one made it again while the install was waiting: without this nobody would ever remove it)
        journal_made_dirs = sorted(set(old_journal.get("made_dirs", [])) | set(made_dirs), key=len, reverse=True)
        journal_made_hooks = old_journal.get("made_hooks", False)
    else:
        settings_meta = {
            "existed": before is not None,
            "original_b64": base64.b64encode(before).decode("ascii") if before is not None else None,
            "original_sha256": sha(before) if before is not None else None,
            "original_mode": settings_mode if before is not None else None,
            "written_sha256": sha(after_settings) if after_settings is not None else None,
            "user_edited": False,
        }
        journal_made_dirs = made_dirs
        journal_made_hooks = made_hooks

    journal = {
        "version": 1,
        "settings": settings_meta,
        "commands": new_commands,
        "files": new_files_map,
        "made_hooks": journal_made_hooks,
        "made_events": made_events,
        "made_dirs": journal_made_dirs,
    }
    atomic_write(jpath, dump_json(journal), 0o600)
    _trigger(failpoint, "after_journal")

    # Step 5: Commit by removing pending.json.
    os.remove(_pending_path(target))
    _fsync_dir(_ghost_dir(target))
    return settings_changed


def uninstall(target):
    target = _clean_target(target)
    if not os.path.isdir(_ghost_dir(target)):
        print("Nothing to remove: no Ghost Intel hook install found in %s." % target)
        return

    with _hold_lock(target) as lock_made:
        jpath = _journal_path(target)
        rolled = False
        if os.path.exists(_pending_path(target)):
            rolled = _rollback_unlocked(target, tidy=False)
            if rolled:
                print("Rolled back unfinished install in %s." % target)
        raw_journal = read_maybe(jpath)
        if raw_journal is None:
            _tidy(target, sorted(set(lock_made) | set((rolled or {}).get("made_dirs", [])), key=len, reverse=True))
            print("Removed from %s." % target if rolled else "Nothing to remove: no Ghost Intel hook install found in %s." % target)
            return

        journal = json.loads(raw_journal.decode("utf-8"))
        settings_path = os.path.join(target, "settings.json")
        now = read_maybe(settings_path)
        meta = journal["settings"]
        unchanged = (
            not meta.get("user_edited")
            and now is not None
            and sha(now) == meta.get("written_sha256")
        )

        if unchanged:
            if meta.get("existed"):
                atomic_write(settings_path, base64.b64decode(meta["original_b64"]), meta.get("original_mode"))
            else:
                _remove_file(settings_path)
                _fsync_dir(target)
        elif now is not None:
            obj = parse_settings(now, settings_path)
            ours = set(journal.get("commands", {}).values())
            hooks = obj.get("hooks", {})
            changed = False
            for event in EVENTS:
                if event not in hooks:
                    continue
                kept_groups = []
                for group in hooks[event]:
                    inner = group.get("hooks") if isinstance(group, dict) else None
                    if isinstance(inner, list):
                        left = [h for h in inner if not (isinstance(h, dict) and h.get("command") in ours)]
                        if len(left) != len(inner):
                            changed = True
                            if not left:
                                continue
                            group = dict(group, hooks=left)
                    kept_groups.append(group)
                hooks[event] = kept_groups
                if not kept_groups and event in journal.get("made_events", []):
                    del hooks[event]
                    changed = True
            if journal.get("made_hooks") and "hooks" in obj and not obj["hooks"]:
                del obj["hooks"]
                changed = True
            if changed:
                mode = os.stat(settings_path).st_mode & 0o7777
                atomic_write(settings_path, dump_json(obj), mode)

        for dst_rel, digest in journal.get("files", {}).items():
            path = os.path.join(target, dst_rel)
            data = read_maybe(path)
            if data is None:
                continue
            if sha(data) == digest:
                os.remove(path)
            else:
                print("Kept %s: edited after install." % path)

        if os.path.lexists(jpath):
            os.remove(jpath)
        _tidy(target, sorted(set(journal.get("made_dirs", [])) | set(lock_made), key=len, reverse=True))   # lane 35: merged, as above

    print("Removed from %s." % target)


def main(argv):
    p = argparse.ArgumentParser(prog="hooks_install.py", allow_abbrev=False)
    p.add_argument("action", choices=("install", "uninstall", "recover"))
    p.add_argument("--target", required=True, help="the Claude config folder to modify (no default)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--recover-only", action="store_true")
    p.add_argument("--source", default=REPO, help="Ghost Intel repository root (default: this repo)")
    args = p.parse_args(argv)
    if not args.target.strip():
        p.error("--target is empty")
    if args.action == "uninstall" and (args.dry_run or args.recover_only):
        p.error("uninstall takes only --target DIR")
    try:
        if args.action == "install":
            install(args.target, dry=args.dry_run, recover_only=args.recover_only, source=args.source)
        elif args.action == "recover":
            install(args.target, recover_only=True, source=args.source)
        else:
            uninstall(args.target)
    except InstallCrash as e:
        print("crash: %s" % e, file=sys.stderr)
        return 99
    except (Stop, OSError, ValueError, KeyError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
