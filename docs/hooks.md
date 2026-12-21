# Ghost Intel plug for Claude Code
Docs this was built from (read 2026-12-07): https://code.claude.com/docs/en/hooks.md ,
https://code.claude.com/docs/en/skills.md , https://code.claude.com/docs/en/settings.md , https://code.claude.com/docs/en/env-vars.md

## What it does
- A `ghost-intel` skill: at a choice about your intent the agent shows you 2 to 4 options and follows your pick.
- At session start it loads your intent page for this project (folder name, or `GHOST_PROJECT`), then adds a
  short standing rule: plan the build's forks (every kind of choice a person would send back, at most 8 for a new page or
  app, 3 for a change), and before saying done, run the satisfied check, refine rounds and the finish line.

## Firm mode (the default)
The plug does not read or guess from what you type. It only notes **when** you sent your latest message, then
watches what the agent does. It is a guide, not a gate: by default it never stops a write.

**What gets a reminder, once.** If no `ghost-fork ask` has run since your latest message, the first of these gets
one reminder line for the agent, and the write goes on:
- writing a UI file that does not exist yet (`.html`, `.css`, `.scss`, `.tsx`, `.jsx`, `.vue`, `.svelte`,
  SwiftUI `.swift`),
- an edit that adds more than 15 lines to a UI file,
- a shell redirect, heredoc, append or `tee` into a UI file, new or existing, however small.

**How the agent answers it.** It runs `ghost-fork plan` and the forks it lists, starting with the overall look. If this truly is not an
intent choice, or a line marked firm on the intent page already decides it, it says why in one line and goes on.

**At most one reminder per request.** After one reminder the session stays quiet until you send another message.
Any error in the hook allows the call.

**Strict mode (`GHOST_STRICT=1`, off by default).** That first write is denied once instead of reminded, and nothing
else is stopped until you send another message. Because your words are not read, a new UI file you asked for
exactly, or a plain bug fix that adds many lines to a page or writes one from the shell, is stopped once too. The
agent says why in one line and writes again.

**Not caught:** small edits, a full rewrite with Write of a page that already exists, files written by a script
or `cp`/`mv`/`sed`, and shell writes the hook cannot be sure about (a variable in the path, a `cd` it cannot
follow, a very long command, or `$(...)` or backticks inside double quotes anywhere in the command).

Apart from that, when the agent writes a UI file and nothing has run `ghost-fork ask` in 10 minutes, it
gets a one-line reminder, at most once per 10 minutes. Every ask touches `$TMPDIR/ghost-intel-last-ask` (or
`/tmp/...`); the hooks only read that file's time.

## Install
    /plugin marketplace add vantis-x/ghost-intel
    /plugin install ghost-intel@ghost-intel

## Uninstall
    /plugin uninstall ghost-intel@ghost-intel

**Old installs only** (made by the older `plug/install.sh`, before Ghost Intel was a plugin). Remove one before
installing the plugin, or every hook runs twice:

    bash scripts/old-plug/uninstall.sh --target ~/.claude

Removes the plug files install added, keeping ones you edited. `settings.json` goes back to the backup,
byte for byte, and the backup is then removed. If you changed settings after install, those changes are
NOT in the restored file: the file as it was is saved as `settings.json.ghost-intel.before-uninstall`.
The same copy is saved when the backup is an older one left from an earlier install.
With no backup (there was no `settings.json` before), only the plug's own entries are taken out.

## Turn it down or off
Set `GHOST_TRIGGER` in your shell, or under `"env"` in `settings.json`:
- `firm` (default): what is described above.
- `soft`: the standing rule and the 10 minute reminder only, for the Write and Edit tools. Nothing is ever denied.
- `off`: silent. No stop, no reminder, no standing rule. `GHOST_NUDGE=0` does the same.

The intent page still loads at session start in every mode. The history seed does not follow `GHOST_TRIGGER`: it starts only with `GHOST_AUTOSEED=1`, and without it the first session in a project says once that it exists.
Test: `bash tests/hooks_test.sh`

## Rehearsing without a person (test-only)
`scripts/robot-rehearsal.sh` runs a whole headless build in a throwaway HOME, with the picker window replaced by
`scripts/robot-picker.py` (`GHOST_SHOW_CMD="python3 scripts/robot-picker.py show"`). The robot picker is off unless that variable is
set; it never opens a window, answers with a fixed card number (`GHOST_ROBOT_PICK`) and logs each fork (`GHOST_ROBOT_LOG`). The sandbox
needs its own login (`ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN`); without one the script stops and says so.
