# Late picks wake the agent (Claude Code)

When the person is away from the picker, `ghost-fork ask` answers `away` at once and the agent goes on with its best guess
(see [agent-protocol.md](agent-protocol.md)). The person's pick comes later. Without this feature the agent had to remember to
run `ghost-fork later --fork-id <id>`. With it, Claude Code wakes the agent by itself, with the pick as the message.

## How it works

1. The agent's turn ends. Claude Code runs the plugin's `Stop` hook, `hooks/stop-wake.sh`, **in the background**.
2. The hook looks in this session's own transcript (Claude Code passes its path). If the transcript has no `ghost-fork later --fork-id`
   line at all, it exits 0 after one `grep`; no Python starts. Once the transcript holds an away answer, that line stays in it for
   good, so Python starts on every later Stop of that session. `ghost/wake.py` reads the away answers (only the results of the
   agent's own Bash calls that run a `ghost-fork` command that can leave a card, see "What counts as running ghost-fork" below;
   every line of each result, and every JSON object on a line), keeps the cards that are this session's (see "Whose card it is"),
   and checks the state folder: picks already read, dropped,
   unreadable or superseded are not pending, and it exits 0 at once if nothing is.
3. Otherwise `ghost/wake.py` waits. It looks at the state folder about once a second (a file check, nothing else).
4. When a pick lands for one of this session's asks, it runs `ghost-fork later --fork-id ...` (the existing command, so the pick is
   stamped delivered exactly once), prints the change to stderr and exits with its own wake code (42). `hooks/stop-wake.sh` turns
   that into **exit 2**; Claude Code wakes the same session and shows the text to the agent. The agent applies the pick when
   `change` is true. A pick the person's later round made out of date (`superseded`) is stamped read but never wakes anybody.

If the pick already arrived during the turn, the hook exits 2 right away.

## What counts as running ghost-fork

The command line is read the way a shell splits it (quotes, comments, line continuations, heredocs, `$(...)` and backticks).
It counts when `ghost-fork`, by name or by path, is a command: also after `if`, `then`, `do` and the like, behind `env`, `timeout`,
`nohup` and the like, as `bash path/ghost-fork`, inside `bash -lc '...'` or `eval '...'`, and inside `$(...)` even in double quotes.
A line that only mentions the word (`grep 'ghost-fork' x.log`, `echo`, a comment, text in a heredoc or single quotes) does not count.

Only the commands that can answer `away` and keep a card count: `ask`, `show`, `refine` and `loopback`. `ghost-fork waiting`,
`later`, `plan`, `finish` and the rest never make a card, so nothing a line with only those prints is this session's, whatever
else the line printed (`ghost-fork waiting --project Maple && cat previous.log`).

## Whose card it is

A transcript can show another session's away answer: one command line can run a real `ghost-fork ask` and print somebody's log.
So every waiting card has one owner, and only the owner's Stop hook is handed its pick and note.

- `ghost-fork` writes the owner down when the card is made: the session id Claude Code gives the commands its agent runs
  (`CLAUDE_CODE_SESSION_ID`, the same id the Stop hook gets as `session_id`). It is one line in `<state>/later/<fork>.owner`.
- The owner never changes. The hook reads it again right before it hands a pick over. A note that cannot be read is nobody's.
- A session that Claude Code gives an id (the hook sees the same `CLAUDE_CODE_SESSION_ID` as its `session_id`) takes only cards
  with its own note. All its cards have one, so a card without a note is never its own, whatever its command line reads.

A card with no owner (made before owners were kept, or from a shell that named no session) can only be taken by a session with no
id of its own, and only when one Bash call plainly made it. The first session that shows that takes it for good:

- A card-making command of the line names the card's project in plain text (`--project Cedar`, `--project=Cedar`). If any word of
  that command is worked out by the shell (`"$P"`, `"Pine$(printf North)"`, `` `...` ``, `Pine*`, `{a,b}`, `~`), the line does not
  say which project the card is for, and names none.
- A command the line does not show to have run and printed its answer does not count: one written after a `||`
  (`ghost-fork ask --project Palm ... || ghost-fork ask --project Fern ...; cat fern.log` names Palm only), one inside an `if`,
  a loop or a `case`, and one whose output goes to a file (`> out.json`). A command that names the
  project in plain text but did not run because the command before its `&&` failed
  (`false && ghost-fork ask --project Fern ...; cat fern.log`), or whose answer a pipe swallowed, does not count.
- The call's result shows no more answers than those commands can have given: each command gives one answer (a card, a pick made
  at once, or an error). One more than that, or two cards for one project the line names once, and the hook cannot tell its own
  card from one a log printed, so it takes none. It takes its own later, once the other card has its owner.

Not seen: a run the command line does not show, such as a script file or a variable that holds the path. That answer does not wake
the session; the agent reads its pick with `ghost-fork later --fork-id <id>`.

## The hook entry

The direct installer (`scripts/install-hooks.sh --target <dir>`) registers the same Stop hook in `<dir>/settings.json`, with
`GHOST_HOME` set in front of the command.

```json
"Stop": [{ "hooks": [{
  "type": "command",
  "command": "bash \"${CLAUDE_PLUGIN_ROOT}/hooks/stop-wake.sh\"; [ $? -eq 2 ] && exit 2; exit 0",
  "async": true, "asyncRewake": true, "timeout": 86400
}]}]
```

Checked against the Claude Code hooks docs (https://code.claude.com/docs/en/hooks.md, read 2026-12-11): `async` runs a command
hook in the background; `asyncRewake` "runs in the background and wakes Claude on exit code 2", with stderr (else stdout) shown to
Claude; `timeout` is still enforced on an `asyncRewake` hook, so it is long (24 hours). It is the same shape Impeccable Loop writes
for Claude's Stop hook (background, `asyncRewake`, timeout 86400). The other hooks end in `|| exit 0`; this one must not, because
that would turn the wake code 2 into 0.

## Rules it keeps

| Rule | How |
| --- | --- |
| Only the agent that asked is woken | The ids come from that session's own transcript, from commands that can leave a card, and each card has one owner (`<state>/later/<fork>.owner`). A pick for another session's ask is never read or stamped, even when its away answer was printed into this transcript. |
| One waiter per session | `<state>/wake/<session>.lock` is a file lock that goes away with the process. A second Stop in the same session adds its ids to `<session>.ids` and leaves. |
| A dead session leaves nothing | The wait gives up when any process above it (the hook's shell, Claude Code) is gone, after the limit (12 hours, `GHOST_WAKE_LIMIT` seconds), or when every ask was dropped. The hook's own shells (`sh -c` from `hooks.json` and the `bash` running `stop-wake.sh`) do not count as the session: when nothing but those is above the wait, they were handed to init and the wait exits. A parent that is a zombie (killed, not yet reaped) counts as gone. It removes its two files. A wait killed outright leaves them; the next wait removes them after 10 minutes. |
| It never hands over a pick twice | Delivery goes through `ghost-fork later`, which stamps `delivered_at`. |
| Any trouble exits 0 | A broken wait never wakes or blocks a session. Only the wake code 42 of `wake.py` becomes exit 2; Python's own exit 2 (a script it cannot open, a bad command line) becomes 0, so a broken install never wakes the agent in a loop. |
| A pick that cannot be delivered does not spin | An unreadable or empty `result.json` is not a pick. A real one that `ghost-fork later` fails to hand over is tried 3 times, then given up for the rest of that one wait, even while other asks are still waiting. The give-up is not saved: once that wait has ended, a later Stop in the same session starts a new wait that tries the pick up to 3 more times. |
| Paths | `~/` is expanded for the transcript path, `GHOST_HOME` and `GHOST_PYTHON` (the expanded `GHOST_PYTHON` is also what `bin/ghost-fork` gets). A transcript path with JSON escapes (non-ASCII letters, quotes, backslashes) goes straight to Python, which decodes it. |

## Turn it off

`GHOST_WAKE=0` (in your shell, or under `"env"` in `settings.json`). The hook then exits 0 before it does anything, and the agent
reads its pick with `ghost-fork later --fork-id <id>` exactly as before.

## Limits

- Claude Code only. In `claude -p` (non-interactive) Claude Code kills background hooks when the run ends, so nothing wakes there.
- The wait sees only `away` answers that came back through the agent's own tool calls in the main session transcript.
- A copy of a session made with `--fork-session` has a new session id, so it does not own the cards the original asked. It reads
  a pick with `ghost-fork later --fork-id <id>`.
- Environment knobs for tests: `GHOST_WAKE_POLL` (seconds between looks, default 1), `GHOST_WAKE_LIMIT` (seconds, default 43200).

Tests: `tests/test_wake.py` (real hook process, throwaway state folder, no Claude), `tests/test_wake_owner.py` and the four
`tests/test_wake_*` files beside it (whose card it is), and the wake cases in `tests/hooks_test.sh`.
