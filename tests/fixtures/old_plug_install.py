"""TEST FIXTURE, not shipped as a way to install: makes an install exactly as the older settings.json installer did
(plug/install.sh at 93e80cc), so tests/hooks_test.sh can check that scripts/old-plug/uninstall.sh removes it.
    python3 -I tests/fixtures/old_plug_install.py install --target DIR [--dry-run]
The shared code (manifest, settings.json reading and writing) is the shipped scripts/old-plug/remove_plug.py, loaded by path."""
import argparse, importlib.util, json, os, shlex, sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location("remove_plug", os.path.join(REPO, "scripts", "old-plug", "remove_plug.py"))
rp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rp)
SRC = REPO      # files are copied from skills/ and hooks/
HOME_DIR, BACKUP, FILES = rp.HOME_DIR, rp.BACKUP, rp.FILES
Stop, sha, read, write, parse, dump, commands, load_manifest = (rp.Stop, rp.sha, rp.read, rp.write, rp.parse, rp.dump,
                                                                 rp.commands, rp.load_manifest)
MATCHER = "Write|Edit|Bash"
OLD_MATCHERS = ("Write|Edit",)     # what an earlier install wrote: a reinstall may widen exactly these


def runs(command, script):
    return rp.runs(command, script)


def entries(target):
    """The three hook entries, keyed by event. `|| exit 0`: a removed or broken script never blocks a tool call."""
    def cmd(name):
        return "bash %s || exit 0" % shlex.quote(os.path.join(target, HOME_DIR, "hooks", name))
    return {"SessionStart": {"hooks": [{"type": "command", "command": cmd("session-start.sh"), "timeout": 10}]},
            "UserPromptSubmit": {"hooks": [{"type": "command", "command": cmd("prompt-nudge.sh"), "timeout": 5}]},
            "PreToolUse": {"matcher": MATCHER,
                           "hooks": [{"type": "command", "command": cmd("fork-nudge.sh"), "timeout": 5}]}}


def has(groups, command):
    return any(isinstance(g, dict) and any(isinstance(h, dict) and h.get("command") == command for h in g.get("hooks") or [])
               for g in groups)


def points_at(command, script):
    """Does this command we wrote earlier run `script`, however the folder was spelled then (symlink, letter case)?"""
    try:
        return os.path.samefile(shlex.split(command)[1], script)
    except (OSError, ValueError, IndexError):
        return False


def missing_dirs(target, rel_files):
    out = []
    for rel in rel_files:
        d = os.path.dirname(os.path.join(target, rel))
        while d.startswith(target) and not os.path.isdir(d):
            out.append(d)
            if d == target:
                break
            d = os.path.dirname(d)
    return [os.path.relpath(d, target) for d in sorted(set(out), key=len, reverse=True)]


def install(target, dry):
    settings = os.path.join(target, "settings.json")
    before = read(settings)
    obj = parse(before, settings)
    old = load_manifest(target)
    copy, kept = [], []
    for src, rel in FILES:
        data, there = read(os.path.join(SRC, src)), read(os.path.join(target, rel))
        recorded = (old or {}).get("files", {}).get(rel)
        if there is None or (recorded and (there == data or sha(there) == recorded)):
            copy.append((rel, data))
        elif there == data:
            continue                  # already there before any install: not ours, so uninstall leaves it
        elif recorded:
            kept.append(rel)          # ours once, edited since: it is theirs now
        else:
            raise Stop("%s already exists and was not put there by this install. Move it away and run again. "
                       "Nothing was changed." % os.path.join(target, rel))

    wanted = entries(target)
    recorded = (old or {}).get("commands", {})
    added, stale, edited = {}, {}, []             # stale: our entry still names a folder that is not this one (it was moved or copied)
    for event, group in wanted.items():
        command = group["hooks"][0]["command"]
        groups = obj.get("hooks", {}).get(event, [])
        script = os.path.basename(shlex.split(command)[1])
        was = recorded.get(event)
        if was and has(groups, was):
            if not points_at(was, os.path.join(target, HOME_DIR, "hooks", script)):
                stale[event] = (was, command)
        elif not has(groups, command):
            theirs = [c for every in obj.get("hooks", {}).values() if isinstance(every, list)
                      for c in commands(every) if runs(c, script)]
            if theirs:
                edited.append((event, theirs[0]))     # adding ours next to it would undo their change
            else:
                added[event] = group
    widen = []       # our own group from an earlier install, matcher still as we wrote it, no one else's hook in it
    mine = recorded.get("PreToolUse")
    for g in obj.get("hooks", {}).get("PreToolUse", []):
        if mine and isinstance(g, dict) and g.get("matcher") in OLD_MATCHERS and commands([g]) == [mine]:
            widen.append(g)
    changed = bool(added or stale or widen)
    backup = settings + BACKUP
    found = os.path.exists(backup)

    if dry:
        print("DRY RUN: nothing is written.")
        for rel, _ in copy:
            print("would copy  %s" % os.path.join(target, rel))
        for rel in kept:
            print("would keep  %s (you changed it)" % os.path.join(target, rel))
        for event, (was, command) in stale.items():
            print("would repoint the %s hook: %s -> %s" % (event, was, command))
        if added:
            print("would add to %s:" % settings)
            print(json.dumps({"hooks": {k: [v] for k, v in added.items()}}, indent=2))
        elif not (stale or widen):
            print("%s needs no new hooks." % settings)
        if widen:
            print("would change the PreToolUse matcher to %s" % MATCHER)
        for event, command in edited:
            print("would keep your edited %s hook: %s" % (event, command))
        if found:
            print("would keep the existing backup %s (your original)" % backup)
        return

    manifest = old or {"made_dirs": missing_dirs(target, [rel for _, rel in FILES]), "files": {}, "made_events": [],
                       "commands": {}, "made_hooks": False, "existed": before is not None, "written": None, "edited": False,
                       "first": None if before is None else sha(before)}          # what was really there before the first install
    os.makedirs(target, exist_ok=True)
    for rel, data in copy:
        dest = os.path.join(target, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        write(dest, data, 0o755 if rel.endswith(".sh") else 0o644)
        manifest["files"][rel] = sha(data)
    for event in list(added) + list(stale):
        manifest["commands"][event] = wanted[event]["hooks"][0]["command"]

    if changed:
        # Changed by someone since our last write: remembered for good, so uninstall saves a copy before it restores.
        if old is not None and (before is None or sha(before) != old.get("written")):
            manifest["edited"] = True
        # Only the file from before the FIRST install is the original. A later one already holds our hooks.
        if old is None and before is not None and not found:
            write(backup, before, os.stat(settings).st_mode & 0o7777)
        manifest["made_hooks"] = manifest["made_hooks"] or "hooks" not in obj
        hooks = obj.setdefault("hooks", {})
        for g in widen:
            g["matcher"] = MATCHER
        for event, (was, command) in stale.items():
            for g in hooks[event]:
                for h in (g.get("hooks") or []) if isinstance(g, dict) else []:
                    if isinstance(h, dict) and h.get("command") == was:
                        h["command"] = command
        for event, group in added.items():
            if event not in hooks and event not in manifest["made_events"]:
                manifest["made_events"].append(event)
            hooks.setdefault(event, []).append(group)
        after = dump(obj)
        manifest["written"] = sha(after)
    # the manifest goes first: if the settings write dies, uninstall still knows what to remove
    write(os.path.join(target, HOME_DIR, "manifest.json"), dump(manifest), 0o600)
    if changed:
        write(settings, after)
    if found:
        print("Kept the existing backup %s: it is your original, so no new one was written." % backup)
    for event, command in edited:
        print("Kept your edited %s hook, no second copy added: %s" % (event, command))
    for rel in kept:
        print("Kept %s: you changed it. To get the new copy, move yours away and run install again." % os.path.join(target, rel))
    print("Installed into %s." % target if changed else "Already installed in %s (settings untouched)." % target)
    if not os.environ.get("GHOST_HOME"):
        print("Next: set GHOST_HOME to your Vantis folder (see docs/hooks.md). Without it the plug stays silent.")


def main(argv):
    """argv = ["install", "--target", DIR, ("--dry-run")]: the old install.sh command line, errors as it printed them."""
    p = argparse.ArgumentParser(prog="install.sh", allow_abbrev=False)
    p.add_argument("--target", required=True, help="the Claude config folder to write into (no default)")
    p.add_argument("--dry-run", action="store_true")
    if argv[:1] != ["install"]:
        p.error("the only command is: install --target DIR [--dry-run]")
    args = p.parse_args(argv[1:])
    if not args.target.strip():
        p.error("--target is empty")
    try:
        install(os.path.abspath(args.target), args.dry_run)
    except (Stop, OSError, ValueError, KeyError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
