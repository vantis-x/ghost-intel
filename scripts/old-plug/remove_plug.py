"""Remove an install made by the older settings.json installer (plug/install.sh, before Ghost Intel was a plugin) from ONE
Claude config folder.  bash scripts/old-plug/uninstall.sh --target DIR

That installer copied the hooks into <target>/ghost-intel-plug/ and added them to settings.json. Left there next to the plugin,
every hook would run twice. Writes only inside --target. There is no default target. The manifest
(<target>/ghost-intel-plug/manifest.json) remembers what was added, so this removes exactly that; the settings.json from before
the first install (settings.json.ghost-intel.bak) is put back byte for byte."""
import argparse, errno, hashlib, json, os, stat, sys, tempfile

HOME_DIR = "ghost-intel-plug"
BACKUP = ".ghost-intel.bak"
ASIDE = ".ghost-intel.before-uninstall"     # settings.json as it was, when restoring the original drops later changes
EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse")
FILES = (("skills/ghost-intel/SKILL.md", "skills/ghost-intel/SKILL.md"),       # (copied from, copied to) by the old install
         ("hooks/session-start.sh", HOME_DIR + "/hooks/session-start.sh"),
         ("hooks/prompt-nudge.sh", HOME_DIR + "/hooks/prompt-nudge.sh"),
         ("hooks/fork-nudge.sh", HOME_DIR + "/hooks/fork-nudge.sh"))


NOT_THERE = (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)   # a look that failed because no such name can be there


class Stop(Exception):
    """A plain-words reason to change nothing."""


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


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def write(path, data, mode=None):
    """Atomic. A symlinked file stays a symlink: the file it points at is replaced."""
    real = os.path.realpath(path)
    if mode is None:
        mode = os.stat(real).st_mode & 0o7777 if os.path.exists(real) else 0o600
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(real), prefix=".ghost-")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, real)


def parse(data, path):
    if data is None or not data.strip():
        return {}
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise Stop("%s is not valid JSON (%s). Nothing was changed." % (path, e))
    hooks = obj.get("hooks", {}) if isinstance(obj, dict) else None
    if not isinstance(hooks, dict) or any(not isinstance(hooks.get(k, []), list) for k in EVENTS):
        raise Stop("%s has a shape I do not understand. Nothing was changed." % path)
    return obj


def dump(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def commands(groups):
    return [h.get("command") for g in groups if isinstance(g, dict) for h in g.get("hooks") or [] if isinstance(h, dict)]


def runs(command, script):
    return isinstance(command, str) and HOME_DIR + "/hooks/" + script in command


def load_manifest(target):
    data = read(os.path.join(target, HOME_DIR, "manifest.json"))
    return None if data is None else json.loads(data)


def original_in(backup):
    """The backup's bytes if they can go back as settings.json: readable settings that do not run this plug. Else None."""
    data = read(backup)
    if data is None:
        return None
    try:
        hooks = parse(data, backup).get("hooks", {})
    except Stop:
        return None
    ran = [c for groups in hooks.values() if isinstance(groups, list) for c in commands(groups)
           if any(runs(c, os.path.basename(rel)) for _, rel in FILES if rel.endswith(".sh"))]
    return None if ran else data


def set_aside(settings, data, mode):
    """Save `data` next to settings.json without overwriting any earlier copy."""
    path, n = settings + ASIDE, 1
    while os.path.lexists(path) and read(path) != data:
        path, n = "%s%s.%d" % (settings, ASIDE, n), n + 1
    write(path, data, mode)
    return path


def uninstall(target):
    manifest = load_manifest(target)
    if manifest is None:
        print("Nothing to remove: no Ghost Intel install found in %s." % target)
        return
    settings = os.path.join(target, "settings.json")
    now = read(settings)
    backup = settings + BACKUP
    original = original_in(backup)
    untouched = now is not None and sha(now) == manifest.get("written") and not manifest.get("edited")
    new, remove_settings = None, False
    if original is not None:
        new = original
    elif untouched and not manifest["existed"]:
        remove_settings = True
    if now is not None and new is None and not remove_settings:
        obj = parse(now, settings)
        ours = set(manifest["commands"].values())
        hooks = obj.get("hooks", {})
        changed = False
        for event in EVENTS:
            kept = []
            for group in hooks.get(event, []):
                inner = group.get("hooks") if isinstance(group, dict) else None
                if isinstance(inner, list):
                    left = [h for h in inner if not (isinstance(h, dict) and h.get("command") in ours)]
                    if len(left) != len(inner):
                        changed = True
                        if not left:
                            continue
                        group = dict(group, hooks=left)
                kept.append(group)
            if event in hooks:
                hooks[event] = kept
                if not kept and event in manifest["made_events"]:
                    del hooks[event]
        if manifest["made_hooks"] and "hooks" in obj and not obj["hooks"]:
            del obj["hooks"]
        # Never delete the scripts while some hook still runs them: that would leave a dead entry and call it removed.
        left = [c for groups in hooks.values() if isinstance(groups, list) for c in commands(groups)
                if any(runs(c, os.path.basename(rel)) for rel in manifest["files"] if rel.endswith(".sh"))]
        if left:
            raise Stop("%s has a hook that runs this plug but was changed or added by hand:\n  %s\nDelete that entry and "
                       "run uninstall again. Nothing was changed." % (settings, "\n  ".join(left)))
        if changed:
            new = dump(obj)

    if remove_settings:
        os.remove(settings)
    elif original is not None:
        mode = os.stat(settings if now is not None else backup).st_mode & 0o7777
        if not manifest["commands"] and now is not None:                       # no install ever added a hook: nothing to undo
            print("Left %s alone: install never changed it. The backup %s stays." % (settings, backup))
        else:
            # No copy needed only when nothing changed since install AND the backup is what install really started from
            # (an older leftover backup is not).
            if now is not None and now != original and not (untouched and sha(original) == manifest.get("first")):
                print("settings.json is going back to the backup. What it held until now is saved as %s"
                      % set_aside(settings, now, mode))
            write(settings, original, mode)
            if read(settings) == read(backup):
                os.remove(backup)
            else:
                print("Kept %s: settings.json does not match it byte for byte." % backup)
    else:
        if new is not None:
            write(settings, new)
        if os.path.exists(backup):
            print("Kept %s: it is not a settings file I can safely put back." % backup)
    for rel, digest in manifest["files"].items():
        path = os.path.join(target, rel)
        data = read(path)
        if data is None:
            continue
        if sha(data) == digest:
            os.remove(path)
        else:
            print("Kept %s: it was changed after install." % path)
    os.remove(os.path.join(target, HOME_DIR, "manifest.json"))
    for d in manifest["made_dirs"]:
        try:
            os.rmdir(os.path.normpath(os.path.join(target, d)))          # only ever removes an empty folder
        except OSError:
            pass
    print("Removed from %s." % target)


def main(argv):
    """argv = ["uninstall", "--target", DIR]."""
    p = argparse.ArgumentParser(prog="uninstall.sh", allow_abbrev=False)
    p.add_argument("--target", required=True, help="the Claude config folder (no default)")
    if argv[:1] != ["uninstall"]:
        p.error("the only command is: uninstall --target DIR")
    args = p.parse_args(argv[1:])
    if not args.target.strip():
        p.error("--target is empty")
    try:
        uninstall(_true_path(args.target))
    except (Stop, OSError, ValueError, KeyError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
