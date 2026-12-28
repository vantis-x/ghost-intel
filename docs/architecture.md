# Architecture

Ghost Intel is a Python package (`ghost/`, standard library only), a small Swift window (`window/`), five commands (`bin/`) and a Claude Code plugin around them (`skills/`, `hooks/`, `.claude-plugin/`). Memory is plain JSON files in one folder. There is no database, and the only network service is the feedback inbox, which receives what the feedback card shows when the person presses Send.

## Pieces

| Folder | What it is |
|---|---|
| `bin/` | `ghost-fork` (ask, plan, satisfied, refine, finish, undo, stats, seed), `ghost-page` (print the intent page), `ghost-refs` (the reference library), `ghost-sleep` (nightly tidy), `ghost-score` (counts the corrections you still type after each build; read only). Thin shell wrappers that find the repo from their own path and call into `ghost/`. |
| `ghost/` | The brain. One package, no runtime dependencies. |
| `window/` | The picker: a Swift and WebKit window. `bash window/build.sh` builds it with `swiftc`. It shows the options, measures the mouse, and prints one JSON line. |
| `skills/ghost-intel/` | The skill that tells the agent when and how to fork. |
| `hooks/` | Four Claude Code hooks, wired by `hooks/hooks.json`. |
| `launchd/` | Optional nightly run of `ghost-sleep`. |
| `bench/` | A kit for measuring how well any guesser guesses your picks: made-up forks, file formats and a scorer. It calls no model and is not needed to use Ghost Intel. |
| `tests/` | Python unit tests. Run everything with `bash scripts/check.sh`, which starts with the lint and the type check (`scripts/static_check.py`). |

## One fork, start to finish

```mermaid
flowchart TD
    A["agent: ghost-fork ask"] --> B["see: draw and describe each option"]
    B --> C["guess: which option you will pick"]
    C --> D{"gate: sure enough to act?"}
    D -->|yes| E["act: return the pick, show nothing"]
    D -->|no| F["window: you pick"]
    F --> G["learn: update memory"]
    E -.->|"undo, if you disagree"| G
    G --> H[("sheet, project lines, dials")]
    H --> I["sleep: tidy"]
    I --> J["page: the intent page"]
    J --> K["next session loads it"]
```

In order, with the module that does each step:

1. **Entry.** `ghost/fork.py`. `ask` reads the option files, makes a cheap estimate with no model call of whether the brain could possibly act on this fork, and picks a path. On the *full* path it runs see, guess and gate before showing anything. On the *early* path, where it is going to ask anyway, the window opens at once, in an order drawn from the fork id before any guess exists, and see and guess run in the background while you look. The guess is saved before your click is read, so it can never see the click.
2. **See.** `ghost/see.py`. Each option is drawn to a PNG with a headless Chromium shell (`chrome-headless-shell`, never the Chrome app), and one model call describes the pictures in plain design words and places each on the scales. If no headless shell is installed, a rough description from the option's code is used and marked `source: code`. Replies are cached by a hash of the option text.
3. **Dials.** `ghost/dials.py`. A fixed set of neutral 0 to 4 scales (for example how loud the color is) that apply to almost any fork, so one pick teaches something about the next fork. Pure functions, no model call.
4. **Guess.** `ghost/predict.py` makes one model call that sees your intent lines, a short block of recent picks (`ghost/recent.py`) and the option descriptions, under random letters (`ghost/blind.py`) so position says nothing. `ghost/diary.py` is a second voter that reads your earlier picks in more detail. `ghost/referee.py` combines the voters by their record on this kind of thing. `ghost/links.py` and `ghost/signals.py` add context links and the mouse readings.
5. **Gate.** `ghost/gate.py`. One number: the chance the top option is right for this fork, built from the guess's own confidence and the track record of similar calls on this project. The brain acts only when the lower end of that chance clears 0.70 (`NEED`), or 0.85 when it expects you to be torn. History alone never acts. Neither does a record that did not read whole: while a line of `record.jsonl` could not be read or looked up, a copy of it set aside as damaged is still in the state folder, or a row that is not marked right has lost its project, its sure or its right, the missing row may be a correction. Otherwise it asks, and decides how many options to show.
6. **Window.** `window/`, started by `ghost/fork.py` (`default_runner`). Page options are compared token by token (`ghost/focus.py`): changed words are wrapped in a mark and a small change is outlined, and every card shows the whole page scaled to fit, or the whole section when the change sits inside one section or the agent names one with `--section`. A card is never zoomed in on the change. `ghost/cardcheck.py` draws every card at card size with the headless shell. Options you could hardly tell apart are still shown, with a warning line on the card and in the answer. An option that cannot be shown as a real choice is turned away before the window opens, for example a blank page, options that are byte for byte the same, or an option that comes out empty where the others show content (unless the agent passes `--blank-ok`). The window only shows; learning reads the options as the agent gave them. You click one option, choose None of these, or press Esc to decide later, and every card has "Something else" (Tab; `GHOST_NOTE=0` hides it). A card you do not touch waits about 20 seconds (`GHOST_WAIT_S`), then the build goes on with the best guess and the card waits for you. The window reports your pick plus how long the pointer rested on each card and which cards it crossed.
7. **Learn.** `ghost/learn.py` and `ghost/lessons.py`. A pick on one of four options gives three lessons: the winner beat each loser, weighted by the signals you gave: a fast pick counts more, a close loss counts more, a very slow pick counts less. One model call proposes which memory lines the pick supports or contradicts and at most two new or rewritten lines. Nothing is written until that call returns. Your click is first saved in `pending/` so it survives a crash, then learned in a detached background step.
8. **Memory.** `ghost/memory.py`. One general sheet (at most 12 lines) and one lean per project (at most 8). New lines replace the weakest slot only if stronger. A pick against a line is a break, never an instant reversal: the memory narrows the line instead. `ghost/state.py` is the folder, with a file lock for one writer at a time.
9. **Sleep.** `ghost/sleep.py`, run as `ghost-sleep run`. No model calls. It merges repeats, drops lines your picks keep contradicting (to `archive.jsonl`, written first), holds the caps, and rewrites each project's page.
10. **Page.** `ghost/page.py`, run as `ghost-page print --project <name>`. The memory rendered as one markdown page, capped at 40 lines and 3,500 characters, strongest lines first, weak ones marked unsure. The SessionStart hook puts it in the agent's context.

A whole build (`ghost/builds.py`, records in `<state>/builds/<build>.json`; a build belongs to one project, so a second project's
build of the same name is `<build>@<project>.json`):

- `ghost-fork plan` suggests forks for the kinds of choice a person notices. A new page or app always considers brand and color,
  type and headlines, plus charts when a section sounds like data and a layout fork per named section; the agent adds the rest
  with `--kinds` (motion, marketing text, imagery, code choices). The request, or a firm line that answers the whole choice (this
  project's lines first, then lines shared across projects), settles a kind; a firm line about one part of it only makes that
  favorite one of the options ("Your usual", `ask --usual N`). Earlier pages' decisions come along as `decided_before`
  (`ghost/decisions.py`). Related kinds are grouped;
  `CEILING` is 8 forks for a new page or app, `CEILING_CHANGE` 3 for a change.
- `ghost-fork satisfied` is the final review: the built page (a file, or the app on localhost; nothing else is fetched, and a
  redirect off the machine is refused) plus up to 3 sections framed by CSS selector, with "Looks good, ship it" and "Keep refining". A
  section click comes back as `section`. Nothing is learned from it. The last answer (this or a refine round) decides "review passed".
- `ghost-fork refine` is one refine round: up to 4 variants of the current page, each labelled with its change, framed and marked
  against the current page, with "This is it", "None of these", the note and a strip of earlier rounds. It always shows the window
  (never acts) and is learned like any fork ("This is it" is learned as none of these changes). `ROUND_CAP` is 6.
- `ghost-fork finish` prints the one finish line from the fork rows tagged with the build, the plan and the rounds.

Around the edges:

- `ghost/llm.py` is the only place a model is called. Tests replace one function (`llm.call`), so the test suite never touches a network.
- `ghost/seed.py` turns git history and your own notes into short context lines on the general layer (`sheet.json`, `ctx`). History has no weight and never touches a dial or a project's own lean; the intent page shows the lines under "From your history (context)" and the brain's model prompt reads them as background. A project's own intent comes only from live picks. See [privacy.md](privacy.md#seed).
- `ghost/compare.py` is practice tooling: it replays past forks to compare the brain against a plain notes file. It never writes into the state it reads.
- `ghost/k1.py` is an experimental per-kind learner. It is off unless `GHOST_K1=1`.

## Claude Code hooks

All four are `bash` scripts in `hooks/`, declared in `hooks/hooks.json`. Each exits 0 on any internal error, so a bug in a hook never blocks your work. If Ghost Intel is not set up, they print nothing.

| Event | Script | What it does |
|---|---|---|
| `SessionStart` | `session-start.sh` | Prints the intent page for the project (the session folder's name, or `GHOST_PROJECT`), then one standing rule: plan the build's forks with `ghost-fork plan` (every kind of choice, at most 8 for a new page or app, 3 for a change), then the satisfied check, refine rounds and the finish line. With `GHOST_AUTOSEED=1`, when the project has no history-seed record yet, it first starts `ghost-fork autoseed` in the background and does not wait for it (`ghost/autoseed.py`). Without it (the default) it starts nothing and, once per project with no seed record, prints one line saying the seed exists and how to try it (`<state>/notices/`). |
| `UserPromptSubmit` | `prompt-nudge.sh` | Writes the time you sent your message to a marker file, and adds one row (time, session, project) to `prompt-times.jsonl` in the state folder, which `ghost-score` reads. That file rotates to `prompt-times.1.jsonl` at 1 MB (two files, 2 MB at most), under a short lock so hooks firing together cannot lose the rotated copy. It never reads, judges or stores the message. |
| `Stop` | `stop-wake.sh` | Runs in the background (`async`, `asyncRewake`, 24 h timeout). When this session's transcript holds an `away` answer, `ghost/wake.py` waits for that ask's late pick and exits so that Claude Code wakes the same session with the change (the hook script turns the wake code into exit 2; any other trouble is exit 0). It reads this session's own transcript, only for the Bash results of `ghost-fork` commands that can leave a card, in memory, and keeps none of it. Each card has one owner session (`later/<fork>.owner`, written by `ghost-fork` when the card is made), and only the owner is handed the pick. `GHOST_WAKE=0` turns it off. See [wake.md](wake.md). |
| `PreToolUse` | `fork-nudge.sh` | A guide, not a gate. If no `ghost-fork ask` has run since that message, the first write of a new UI file, an edit that adds more than 15 lines to a UI file, or a shell write into a UI file gets one reminder line for the agent, at most once per request, and the write goes on. Only with `GHOST_STRICT=1` is that one write denied instead, once per request. |

Modes, set with `GHOST_TRIGGER` in your shell or in Claude Code's `env` settings:

- `firm` (default): the behavior above.
- `soft`: the standing rule, and a reminder at most once every 10 minutes, only for the Write and Edit tools. Nothing is ever denied.
- `off`: silent. `GHOST_NUDGE=0` does the same.

Because the hook does not read your words, a UI file you asked for exactly, or a bug fix that adds many lines, gets the reminder too (with `GHOST_STRICT=1` it is stopped once; the agent answers in one line and writes again). Small edits, rewrites of existing pages with the Write tool, and files written by scripts or `cp`, `mv` or `sed` are not caught.

## State and the plugin folder

The plugin folder is a read-only copy managed by Claude Code. Memory is never written there. It lives at `~/.vantis/ghost_state` so it survives updates and uninstalls. The default is set in `ghost/fork.py` (`DEFAULT_STATE`), and the same `--state` flag or `GHOST_STATE` variable is honored by `ghost-fork`, `ghost-page` and `ghost-sleep`. Files in the state folder are listed in [privacy.md](privacy.md#what-is-stored-and-where).
