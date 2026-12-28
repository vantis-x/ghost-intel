<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/banner-dark.png">
  <img src=".github/assets/banner-light.png" alt="Ghost Intel: the accuracy of asking, at the speed of guessing." width="100%">
</picture>

<p align="center">
  <img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude_Code-plugin-000000?style=flat&labelColor=555555">
  <img alt="Python stdlib only" src="https://img.shields.io/badge/Python-stdlib_only-000000?style=flat&labelColor=555555">
  <img alt="macOS 13+" src="https://img.shields.io/badge/macOS-13%2B-000000?style=flat&labelColor=555555">
  <img alt="license MIT" src="https://img.shields.io/badge/license-MIT-000000?style=flat&labelColor=555555">
</p>

<p align="center">
  <a href="https://getvantis.vercel.app">Website</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#install">Install</a> ·
  <a href="docs/architecture.md">How it works</a> ·
  <a href="docs/privacy.md">Privacy</a> ·
  <a href="docs/agent-protocol.md">Agent protocol</a>
</p>

# Ghost Intel

Ghost Intel is a turbo for the coding agent you already use.

You keep driving. You prompt as usual, and you can say anything, any time. Ghost Intel adds two things:

- **You choose by recognising, not by describing.** When a choice is yours, you see real options and pick one, instead of typing what you want and hoping the agent got it.
- **It learns your intent from how you choose.** Each pick turns into a few short lines about what you want, so the next build starts closer to yours.

It is a tool, not a checklist: what you ask for directly always wins.

<p align="center">
  <img src=".github/assets/cards-1.png" alt="Ghost Intel cards: three built directions to pick from, a pick-one card, a did-it-work card and a before and after card" width="100%">
  <br>
  <sub>Real cards, drawn by the real window. Every page in them is something the author built with Ghost Intel.</sub>
</p>

## Quick start

**You need:** a Mac with Apple silicon (macOS 13 or newer), [Claude Code](https://code.claude.com) installed and logged in, and Apple's command line tools (run `xcode-select --install` in Terminal if you have never installed them).

**1. Install.** In Claude Code, type these two lines, one at a time:

```
/plugin marketplace add vantis-x/ghost-intel
/plugin install ghost-intel@ghost-intel
```

**2. Start a new Claude Code session** in the project you want to build in, so the plugin loads.

**3. Build something with a look.** Prompt the way you always do, for example:

```
Build a landing page for a coffee subscription.
```

**4. Pick.** When a choice is yours, a card opens with real, built options. Click one, or press its number. Tab adds a note, N means none of these. The first card takes a few seconds longer, because the window is built on first use. A card you leave alone for about 20 seconds lets the build go on with its best guess.

**5. Keep going.** Each pick is remembered on your Mac, so the next page starts closer to what you want. To read what it has learned, ask Claude Code to run `ghost-page print --project <folder name>`.

There is nothing to set up. More detail is under [Install](#install), and removing it is under [Uninstall](#uninstall).

## What a session is like

- You prompt as usual and go do other things.
- When a choice is yours (how something looks, reads or feels), a card slides in with the options.
- Pick one, or choose None of these, More like this, Push it further, or Something else (type it, or dictate it).
- A card you do not touch waits about 20 seconds, then the build goes on with its best guess. An approval card is never guessed: that step waits until you answer. Cards you missed wait in a small "N waiting" pill at the top right, and in `ghost-fork waiting`.
- Each option shows the whole page, or the whole section when only that section changes. Open (or the O key) shows that option in your browser.
- When it decides something from your memory without asking, the agent says so in one line with the undo command, for example `ghost-fork undo --fork-id <id>`.

### Every card you will see

<p align="center">
  <img src=".github/assets/cards-2.png" alt="The other Ghost Intel cards: refine round, satisfied with this, review a run, hand it to, feedback, ship it, rename and approve" width="100%">
</p>

Big cards are for looks (pick a look, pick one, refine, satisfied). Medium cards check a result (did it do what you wanted, before and after, review a run, hand it to). Small cards are a quick yes or no (ship it, rename, approve). The feedback card shows up after your 1st, 5th and 20th finished build.

### Built with it

<p align="center">
  <img src=".github/assets/built.png" alt="Six things built with Ghost Intel: Harbor, Relay, Tally, Fieldnote, Kiln and Wick, and a money tracker" width="100%">
</p>

## It starts from directions, not from one thin page

The first card for anything with a look (a landing page, a dashboard, an app) is three far-apart directions, each built properly toward a different reference. You pick a direction instead of fixing one thin page, and your picks rank the references for you over time.

The references come with the tool, in `refs/`: written recipes, by kind (landing, dashboard, app, component, brand, texture) and by what the thing is for (finance, ads, health, devtools and more), plus playbooks in `refs/playbooks/` on what the best ones of a kind share. `ghost-refs domains` shows what is covered.

Add your own: drop a card, and a picture if you have one, into `~/.vantis/refs`. Your cards are read before the built-in ones. A card is a small text file `<id>.md`, with an optional picture `<id>.png` (or `.jpg`, `.jpeg`, `.webp`) beside it:

```
---
id: night-shop
kind: landing            # landing, dashboard, app, onboarding, component, texture, brand
tags: [dark, photo, big-type]
domain: [ecommerce]      # optional: what it is FOR (finance, ads, analytics, health, ...)
---
Layout: one line.
Type: one line.
Color: one line.
Motion: one line (or "none seen").
Why it is good: one or two lines.
```

A library can also hold playbooks: `playbooks/landing.md`, or `playbooks/dashboard-finance.md` for one domain, free text of at most 60 lines. `GHOST_REFS=/some/folder` adds a folder that is read first of all.

The agent reads them with `ghost-refs list` and tells Ghost Intel which direction you picked with `ghost-refs picked` ([docs/agent-protocol.md](docs/agent-protocol.md), section References). It takes structure and technique from a reference and never copies its text, logo or pictures. You can always just say what you want instead.

## Memory

- Your memory is short lines about why you choose what you choose ("square corners, because it reads as a tool"), grouped by area: look, layout, words, motion, code, structure.
- Lines are kept per kind of work (landing pages, app screens and dashboards), so a new project of one kind does not erase what another kind taught.
- It lives on your Mac in `~/.vantis/ghost_state`. Claude Code loads it by itself at the start of every session.
- To read it, ask Claude Code to run `ghost-page print --project <name>` (the project name is the folder name).
- Also using Codex, Gemini or Cursor? Ask Claude Code to run `ghost-page install --project <name> --agent codex` in that project folder (or `--agent gemini`, `--agent cursor`, `--agent all`). It writes your memory into that agent's own memory file, inside one marked block. Run it again to refresh it; `ghost-page uninstall --agent codex` takes the block out.

The commands are on the PATH of Claude Code's Bash tool, not of your own terminal. The full command list for agents is in [docs/agent-protocol.md](docs/agent-protocol.md).

### Decisions carry from page to page

What you decide on one page of a project is kept for that project's next pages, with your reason when you gave one. A decision is a pick you made on a card, or something you settled in chat, which the agent writes down in its own words (never your message).

- When the agent plans the next page it gets the list, newest first (the 12 newest when there are more).
- Where an earlier decision answers the same job on the new page, the agent builds it that way instead of asking, and is told to say so in one line, for example "Same as your clients page: lists are tables".
- Where the new page is a different job, it still asks, and can offer the earlier decision as one of the options. A brand new kind of choice is always asked.
- A reuse is not meant to be silent. Besides that one line, the agent records each reuse, and the build's finish line counts and names what carried over and how many of those you changed after.
- You can change one. Tell the agent, and it records the new decision with `ghost-fork decided --project <name> --what "<the new decision>" --replaces <id>`, which retires the old one.
- Not kept as decisions: "None of these", a card you did not answer, anything Ghost Intel decided by itself, and a pick that only settled the look (the finished page already carries that). A pick known only by how the chosen option looked is never reused by itself, only offered as one of the options.

## Install

What it needs:

- macOS 13 or newer, Apple silicon.
- Xcode command line tools, for the picker window: `xcode-select --install`. They bring `python3` (3.9 or newer) and the Swift compiler that builds the window.
- [Claude Code](https://code.claude.com), installed and logged in. Ghost Intel makes its model calls with your own `claude`.
- Optional: Node, then `npx playwright install --only-shell chromium`. This lets it see the options as pictures. Without it the window still works, but options are described from their code instead.

Inside Claude Code:

```
/plugin marketplace add vantis-x/ghost-intel
/plugin install ghost-intel@ghost-intel
```

The picker window is built from source on first use. If the Xcode command line tools are missing, `ghost-fork` prints one JSON error that says so.

**From source** (instead of the plugin):

```sh
git clone https://github.com/vantis-x/ghost-intel.git
cd ghost-intel
bash scripts/setup.sh
```

`scripts/setup.sh` checks what is needed and builds the window. Load the clone into Claude Code with `claude --plugin-dir <path to the clone>`. Clone to a folder outside Desktop, Documents and Downloads if you plan to use the nightly sleep: macOS blocks background jobs there.

## What it does not do yet

- macOS only. The picker is a native Mac window.
- Desktop only. There is no phone or web version of the picker.
- Options are pictures of the real thing. You can open one in your browser, but you cannot yet scroll it or hover it inside the card.
- You cannot yet point at one part of the live page and ask for variations of just that part.
- It needs a number of your picks before it decides things on its own. Until then it asks.
- Motion in the references is described in words, not played.
- Decisions carry between the pages of one project only, never from one project to another. Whether an earlier decision fits a new page is the agent's judgment: Ghost Intel keeps the list and the count, and does not check the reuse itself.
- Made for Claude Code, which loads the memory by itself. Codex, Gemini and Cursor get it only when you run `ghost-page install` once per project folder, and again when you want it refreshed: their copy does not update by itself, and no hook reminds them to show options.

## Turn things off

Set these in your shell before you start `claude`, for example `GHOST_WAKE=0 claude`, or under `"env"` in Claude Code's settings.

| Switch | What it does |
| --- | --- |
| `GHOST_TRIGGER=soft` | Fewer reminders: at most one every 10 minutes, and only when the agent writes with Write or Edit. |
| `GHOST_TRIGGER=off` or `GHOST_NUDGE=0` | No reminders to show options. |
| `GHOST_STRICT=1` | The opposite, stricter: the agent's first new UI write in a request is stopped until it shows options. Off by default. |
| `GHOST_WAKE=0` | Do not wake the agent when a pick you made later arrives. |
| `GHOST_AUTOSEED=1` | Turn the automatic history seed ON: read a project's history in the background the first time you open it (off by default, see "Starting from history"). |
| `GHOST_NOTE=0` | Hide "Something else" (the note) on the cards. |
| `GHOST_WAIT_S=60` | How many seconds an untouched card waits before the build goes on (default 20). |
| `GHOST_REFS=/some/folder` | Read your references from this folder first (several folders joined with `:`). |

## Your first fork (2 minutes)

This opens the window on your main display with two buttons. It uses a throwaway memory in `/tmp`, so the demo teaches your real memory nothing. It does make a few model calls through your `claude`: the brain describes, guesses and learns even in a demo.

Where the commands run:

- **From source**, in your own terminal, from the clone folder: `export PATH="$PWD/bin:$PATH"` once, then paste the block below.
- **Plugin route:** the plugin puts `ghost-fork` on the PATH of Claude Code's Bash tool, not of your terminal. Ask Claude Code to run the block below.

```sh
mkdir -p /tmp/ghost-fork-demo && cd /tmp/ghost-fork-demo
cat > a.html <<'END'
<!doctype html><body style="font:18px system-ui;padding:80px">
<button style="font:inherit;padding:14px 28px;border:0;border-radius:999px;background:#111;color:#fff">Save changes</button>
END
cat > b.html <<'END'
<!doctype html><body style="font:18px system-ui;padding:80px">
<button style="font:inherit;padding:14px 28px;border:2px solid #111;border-radius:4px;background:#fff;color:#111">Save changes</button>
END
ghost-fork ask --project demo --question "which button style" \
  --options a.html b.html --state /tmp/ghost-fork-demo/ghost_state
```

Click one, press Tab for Something else ("this one, but..."), or choose None of these (the N key) to reject both. Esc means decide later. The command prints one line of JSON: `chosen_path` is the file you picked. If you do not touch the card for about 20 seconds, the command answers `away` with its best guess, and the card waits in `ghost-fork waiting`. How an agent reads the answer is in [docs/agent-protocol.md](docs/agent-protocol.md).

## How it works

```mermaid
flowchart LR
    F[1 Fork] --> G[2 Guess]
    G -->|"sure enough"| A[act, show nothing]
    G -->|"not sure"| P[3 Pick]
    P --> L[4 Learn]
    A -.->|"you can undo"| L
    L --> M[(memory)]
    M --> D[5 Load]
    D --> F
    M --> S[6 Sleep]
    S --> M
```

1. **Fork.** The agent makes 2 to 4 real options and runs `ghost-fork ask`.
2. **Guess.** The brain looks at the options and decides whether it knows your intent well enough to act, or should ask.
3. **Pick.** If it asks, a card shows the options. You click one, reject them all, or leave it: after about 20 untouched seconds the build goes on with its best guess and the card waits for you.
4. **Learn.** Your pick changes a short memory: one general sheet, plus a few lines per project.
5. **Load.** That memory becomes the intent page the agent reads when a session starts.
6. **Sleep.** A nightly tidy merges repeats and drops lines your picks keep contradicting.

More detail, with the module for each step: [docs/architecture.md](docs/architecture.md).

## A whole build, without the change loop

Two forks per request was not enough: the agent decided chart style, spacing and section layouts itself, and those came back as
change requests. A build can go like this (the skill guides the agent; you only click, and what you ask for directly always wins):

1. **Plan.** For a brand new page or app, `ghost-fork plan` suggests a starting set of forks for the kinds of choice you could
   send back. It always considers brand and color, fonts and headlines, the layout of each major section the agent names, and
   charts and data display when a section sounds like data. The agent adds the other kinds a build has: motion, marketing text,
   imagery and icons, and code choices you would notice (what an empty state says, the default sort). A kind is skipped when
   something already settles it: a firm line of your intent page that answers the whole choice (this project's lines first, then
   your lines shared across projects), your own request, or a decision carried over from an earlier page of the project (and,
   with `GHOST_INTENT_FILES=1`, the look and type of a page you already passed). Small related choices are grouped (color with type, headlines with marketing text), at most 8
   forks for a new page or app and 3 for a change.
2. **Your usual.** When you already have a favorite for a kind across projects (a font you always pick), one option is that
   favorite, quietly labelled "Your usual", and the others are new. Pick it again and that counts as more evidence; pick a new
   one and this project goes its own way.
3. **Words on the page.** A wording choice is the real page with each wording in place. Every card shows the whole page scaled to
   fit (the whole section, when the change sits inside one section), with the changed words marked and a small change outlined. Options you could hardly tell apart at card size (a 1 px nudge,
   a color one step off) are still shown, with a warning line on the card and in the answer. What is turned away before the
   window opens is an option that cannot be shown as a real choice, for example a blank page, options that are byte for byte the
   same, or an option that comes out empty where the others show content (the agent fixes it, or asks again with `--blank-ok`
   when it is meant to look like that).
4. **Notes everywhere.** Every card has "Something else" (Tab): type or dictate "this one, but...", or send it with no option
   chosen to say what you want instead. `GHOST_NOTE=0` hides it.
5. **Satisfied with this?** Right after your last pick, the agent does one self check against every pick and note (no unasked
   polish, no README, desktop only unless you ask), runs the app on your machine (localhost), and at once shows the final review: the whole page plus its main sections, "Yes, I'm done" or "Keep refining". Click a
   section (Tab for a note) to say "change this part". If none of the named sections are found at that address (some other app is
   running there), no card opens and the agent is told why, so you never review the wrong page.
6. **Refine rounds.** Keep refining shows up to 4 variants of the page as it is now, each one concrete change (an add-on, a
   removal, a wording or a layout change), each drawn whole with its change outlined, with "This is it", "None of these", the note, and a strip of
   what you picked in earlier rounds. Your pick is applied to the project and the next round starts from the new page, until you
   press "This is it" (at most 6 rounds). Each round is learned like any fork.
7. **Finish line.** The agent ends with one line, for example: "Ghost Intel: build done. 6 choices asked, 2 decided from your
   intent page, review passed after 2 refine rounds."

Refine later: say "refine this page with Ghost Intel" on any page that already exists, and the agent starts at step 6.

## When something goes wrong, the card still opens

A card the agent asked for opens with every option, and the pick you make reaches the agent, even when:

- **The model is down**, out of usage, slow or answering nonsense. The card opens without a guess, after a short wait at most (`GHOST_GUESS_WAIT` seconds, default 8).
- **A memory file or a log line is damaged.** It is set aside with every byte kept (as `<name>.damaged-<time>`), and the lines around a bad line are still read. A damaged memory file comes back from its last good copy when there is one: that is the copy from before the latest save, so the newest change can be missing, and a file with no good copy starts empty. Nothing that could not be read is deleted or written over. While a damaged copy of the record of right and wrong guesses (`record.jsonl.damaged-<time>`) is in the memory folder, Ghost Intel asks and never decides for you, because a correction you made may be in the lost line. Put back any line you can mend, then move the copy out of the folder. It also asks while a row of `record.jsonl` has lost which project it is for, how sure the guess was, or whether it was right: mend that row or take it out.
- **The memory folder cannot be written** (a full disk, a read only folder). The agent still gets your pick, or your answer and note on the final review, and is told that it could not be saved, so it is not learned.

A pick whose learning fails is kept and learned on a later ask. The answer carries one plain line about what went wrong, and the agent is told to pass it on to you once. The one thing a card cannot do without is the picker window itself: if that cannot start, or is stopped before you pick, the agent gets a plain error, tells you, and decides that one choice itself.

## The scoreboard: corrections after the build

Ghost Intel is meant to end the loop of "build, look, type corrections, repeat". So the number that counts is not how often it
guessed your pick; it is how many corrections you still type after a build. `ghost-score` counts it, on your machine:

```
$ ghost-score --project my-app
my-app
  landing: 3 forks asked, 2 refine rounds, 2 corrections after, 20 min to satisfied
  settings: 1 fork asked, 0 refine rounds, not ended yet, not satisfied yet
  before (sessions without Ghost Intel): 4 build sessions, median 6 corrections, median 41 min to the last one
```

- **Per build:** forks you answered, refine rounds, corrections typed after the build ended (the "build done" line or "This is
  it"), and minutes from the prompt that started it to "satisfied". `ghost-score` alone shows every project; `--json` gives the
  numbers.
- **Before:** the same count from this project's Claude Code sessions that ran without Ghost Intel. There the build is the first
  file the agent wrote, and every change request after it counts.
  A session that was active while a Ghost Intel build ran is never counted as "before", and with two builds running at once in
  one project, each gets only the corrections typed in its own session.
- **What counts as a correction:** a message that asks to change what was built ("make the header smaller", "the logo looks
  squished"). Questions ("why is this blue?"), new features ("also add export"), approvals ("looks good, ship it", "no, that's
  all") and chores ("run the tests", "make sure the tests pass", "put it on github") do not.
- **How far to trust it.** Plain rules decide, no model call, so the count is approximate and can be wrong in BOTH directions. On
  120 messages written by a separate agent that never saw the rules, scored once, they caught 55 of 60 corrections and wrongly
  counted 3 of 60 other messages (tooling requests such as "use pnpm instead of npm"). That is one set of 120, not a guarantee.
  The rules are hand-written and were shaped on 170 other labelled messages; every set's misses and false alarms are pinned in
  `tests/test_scoreboard.py`, so any change to the rules fails the tests until these numbers are measured again. A chart of this
  count should carry the same caveat (`ghost-score --json` includes it as `measured`).
- **Read only, nothing leaves your machine.** It reads Claude Code's own session files (`~/.claude/projects`, or
  `$CLAUDE_CONFIG_DIR/projects`; `--sessions` points elsewhere), classifies each message in memory and drops it. No message text is
  stored or printed, only counts and times. The prompt hook adds one row per message to `prompt-times.jsonl` in the state folder:
  the time, the session id and the project name, never the message. Past 1 MB the file becomes `prompt-times.1.jsonl` (replacing
  the older one), so the two together stay under about 2 MB.

## What the plugin adds to Claude Code

- A `ghost-intel` skill that tells the agent when and how to run a fork, how to plan the forks of a whole build, and how to run the satisfied check and refine rounds at the end.
- A SessionStart hook that loads the intent page for the current project (the folder name, or `GHOST_PROJECT`) and adds a short standing rule. With `GHOST_AUTOSEED=1` it also starts the history seed in the background the first time in a project; without it, it says once per project that the seed exists (see "Starting from history").
- Two more hooks: one notes when you sent your latest message (it never reads the message), the other adds one reminder line, at most once per request, when the agent writes new UI before any choice was shown. It never stops the write unless you set `GHOST_STRICT=1`. Turn it down or off with `GHOST_TRIGGER=soft` or `GHOST_TRIGGER=off` (`GHOST_NUDGE=0` also turns it off). Exact behavior: [docs/architecture.md](docs/architecture.md#claude-code-hooks).
- A fourth hook (`Stop`, in the background) wakes the agent by itself when your late pick arrives after you were away, so it does not have to remember to run `ghost-fork later`. It reads only this session's own transcript for `ghost-fork` results. Turn it off with `GHOST_WAKE=0`. See [docs/wake.md](docs/wake.md).
- `ghost-fork`, `ghost-page`, `ghost-refs`, `ghost-sleep` and `ghost-score` on the Bash tool's PATH.

### Starting from history

Ghost Intel keeps two layers, and history only feeds one of them.

- **The general layer** is you everywhere. Your past work goes in here as a few short, plain *context* lines, each with its source and
  the project it came from, like "Tends to go square on corners: 20 of 20 UI changes in alpha went that way." It shows on the intent
  page under "From your history (context)", and the brain reads it as background. Your live picks from any project refine this layer
  over time.
- **The project layer** is this project's own intent and taste. It is built only from your live Ghost Intel picks (the options you
  chose, the signals, the notes you gave). Nothing from history is in it.

History is only a little context. It never votes: it has no weight, and it cannot change the brain's pick, how sure it is, whether it
acts or asks, or how many options you see. (We tested starting from history on real repos and it called the kept change right 52.5%
of the time over 20 changes, about a coin flip, so it is not allowed to steer.)

The automatic seed is off unless you set `GHOST_AUTOSEED=1`. With no setting, a session start opens nothing outside the state folder
and the project, and the first session in a project says once that the seed exists and how to preview it. Turned on, the first time
you open Claude Code in a project it reads that project's history in the background, once, and your session starts at the usual
speed. It reads:

- the last 90 days of UI commits (only `git log` and `git show`), measured by plain code rules into a line when most changes went one way;
- the repo's own notes: CLAUDE.md, AGENTS.md, README.md and .md files about design, brand, copy or style, and your user-level CLAUDE.md;
- on the very first run, your other projects too. It finds them from the folders Claude Code keeps sessions for (folder names
  only, never your chats), most recently active first: up to 8 more projects besides this one, and 12 model calls in all. Worktrees of
  one repo count as one project and are read once.

Commands:

```sh
ghost-fork seed --project <name> --repo <path> --dry-run   # preview what it would add, saving nothing (note quotes still go to your model; --no-notes skips them)
ghost-fork seed --project <name> --repo <path>             # seed one project now, by hand
ghost-fork seed --project <name> --forget                  # undo it for that project's repo (every worktree of it)
GHOST_AUTOSEED=1                                           # turn the automatic seed on (off by default)
```

If you used an earlier build that put history on the dials, the first session after the update moves its lines to the general layer
once (no model call) and drops the old weighted items. The seed reads no chat transcripts (only `ghost-score` does, on demand, and
keeps no text; the Stop hook that wakes an agent for a late pick reads the running session's own transcript for `ghost-fork` results, in memory). Details of what is read and sent:
[docs/privacy.md](docs/privacy.md#seed).

## Your data

- Memory, picks and the options you were shown: `~/.vantis/ghost_state`. Sleep logs: `~/.vantis/logs`. Override the state folder with `--state` or `GHOST_STATE`; name that folder `ghost_state` (any other name is refused with a line that says so, unless it is a practice folder or sits in a temp folder).
- The state folder is yours alone: Ghost Intel makes its folders 700 and its files 600 (only your user can open them), and tightens a folder an older build made, once. Your notes and picks are kept there in plain text, exactly as typed, so do not type a password into a note.
- **Feedback.** After your 1st, 5th and 20th finished build a small card asks how it is going. Nothing is sent unless you press Send. Send delivers exactly what the card shows (the answer you tapped, your optional note, the Ghost Intel version and your macOS version) over https to the author's private inbox at ghost-intel-feedback.vercel.app. Nothing is posted publicly. No project name, no picks, no code. Star on GitHub acts only when you click it. With a signed-in `gh` it is one click: the repo is starred right there and no browser opens. Without `gh` it opens the repo page instead. Later asks again after the next finished build. Don't ask again or `GHOST_FEEDBACK=0` turns it off. `ghost-fork feedback` opens it any time.
- Everything is stored locally. Model calls through your own `claude` carry: pictures or text descriptions of the options, your question, memory lines and past picks, and, only when the history seed runs (you turned it on with `GHOST_AUTOSEED=1` or ran `ghost-fork seed`), quotes about looks from your repo notes and your user-level CLAUDE.md.
- One caveat: an option that links to something on the web (an image, a font, a stylesheet) will fetch it when drawn, in the window and by the headless browser (which runs with its sandbox on).
- **The goal is the agent's sentence, never your message.** Nothing you type to your agent is stored (a note you type on a card is, see above). At the start of a build your agent may run `ghost-fork plan --goal "<one sentence>"`: who uses this and what it must do for them, in its own words. It is kept in that build's record (`builds/<build>.json`). With `GHOST_INTENT_FILES=1`, the first build that states one gives the project's goal, marked "(stated at the start)"; once the project file holds a goal it stays word for word unless a later pick of yours goes against it, so a later build's goal (a new page) only informs that page's lines. No stated goal ever goes into your general (user-level) file. A goal on more than one line, under 20 letters, over 240 characters, or with anything that looks like a login, key, link or number is not kept at all. Without one the goal stays inferred.
- `GHOST_INTENT_AGENTS=claude` (a comma list of claude, codex, gemini, cursor) lets the intent writer write only those agents' files; unset, it writes every agent you use.
- `GHOST_BLIND=1` makes a test build: every design card opens before Ghost Intel has made its guess, with every option and no "Your usual" mark, and it never decides alone. Those picks are marked `blind` in your records, so you can check its guesses fairly.

Full list of what is stored and what each model call carries: [docs/privacy.md](docs/privacy.md).

## Nightly sleep (optional)

`ghost-sleep run` tidies the memory and makes no model calls. Nothing runs it until you schedule it: see [launchd/README.md](launchd/README.md).

## Uninstall

Plugin route:

```
/plugin uninstall ghost-intel@ghost-intel
/plugin marketplace remove ghost-intel
```

From source: delete the clone folder, and stop loading it with `--plugin-dir`.

Either way, if you scheduled the nightly sleep, unload it as shown in [launchd/README.md](launchd/README.md). If you ran `ghost-page install` for another agent, first ask Claude Code to run `ghost-page uninstall --agent all` in that project folder, which takes the block out of each of those files.

Your memory is not removed by uninstalling. To erase everything it learned: `rm -rf ~/.vantis/ghost_state ~/.vantis/logs` (or the folder you set with `GHOST_STATE`).

## Status

Version 0.1, early, tested by its author. Mac only. Built for Claude Code; other agents get only the memory, through `ghost-page install`. Expect rough edges. There are no claims here about how well it guesses: judge that from your own use.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md). Changes: [CHANGELOG.md](CHANGELOG.md).

Builders changing how it learns: `bash scripts/ghost-proof run` replays the author's real builds in order from an empty memory and
prints, per build, how much of a frozen answer key of his own words the memory holds and how often a judge reading only the memory
guesses which option he picked. `scripts/check.sh` runs `bash scripts/ghost-proof gate`, which fails when a learning change scores below `proof/bar.json` by
more than the measured noise; raise the bar after a real gain with `bash scripts/ghost-proof bar --from <run json>` and commit it. It needs the
author's machine (the builds live there) and makes model calls, cached by input.

## License

MIT. See [LICENSE](LICENSE).
