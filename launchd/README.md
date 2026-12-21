# Run the nightly sleep by itself (macOS)

`ghost-sleep` tidies the Ghost memory. This runs it every day at 3:30 am. Nothing is scheduled until you load it.

Load it (run from the Vantis repo folder):

```sh
mkdir -p ~/Library/LaunchAgents && sed "s|__GHOST_HOME__|$(pwd -P)|g" launchd/com.vantis.ghost-sleep.plist.template > ~/Library/LaunchAgents/com.vantis.ghost-sleep.plist && launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.vantis.ghost-sleep.plist
```

Unload it:

```sh
launchctl bootout gui/$(id -u)/com.vantis.ghost-sleep && rm ~/Library/LaunchAgents/com.vantis.ghost-sleep.plist
```

- Output goes to `~/.vantis/logs/sleep.log`. Each run also adds one line to `sleep.jsonl` in the state folder.
- See what it would do without changing anything: `bin/ghost-sleep run --dry-run`
- A Mac that is asleep at 3:30 runs the job when it wakes. A Mac that is switched off skips that night.
- If the log says "Operation not permitted", macOS is blocking background jobs from the folder the repo is in (Desktop, Documents and Downloads are protected). Move the repo somewhere else and load it again.
- If you already run `nightly.sh` from cron, use one or the other, not both.
