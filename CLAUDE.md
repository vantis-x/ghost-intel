# Ghost Intel

A Claude Code plugin for Mac. When a coding agent reaches a choice that belongs to the person (a look, a wording, a layout), it shows
real options as cards in a small window. The person picks one. Ghost Intel remembers the pick and the reason for it, so the next
build asks less and starts closer to what they are after.

## Where things live

- `bin/`: the commands the agent runs. `ghost-fork` (plan, ask, refine, finish), `ghost-page` (prints the memory page),
  `ghost-sleep` (nightly tidy), `ghost-score`, `ghost-refs`. Thin wrappers around `ghost/`.
- `ghost/`: the brain, in Python. Start at `fork.py`; `state.py` is every read and write of memory; `llm.py` is the only place a
  model is called.
- `window/`: the card window, in Swift. The card itself is `window/card.html`.
- `skills/ghost-intel/SKILL.md`: what the agent is told to do. `hooks/`: what runs at session start, prompt and stop.
- `scripts/`, `tests/`, `proof/`, `bench/`: checks and measurements. `refs/`: design recipes that ship with the plugin.
- `docs/architecture.md`: how one choice flows through the modules. `docs/agent-protocol.md`: the JSON the agent and the commands exchange.

## Run it

- `bash scripts/setup.sh --check` says what this Mac is missing; without `--check` it sets up the clone.
- `bin/ghost-fork --help` lists the commands. The window builds itself on first use.
- To rehearse with no window and no real memory, set both:
  `GHOST_STATE=<temp folder>/ghost_state` and `GHOST_SHOW_CMD="python3 $PWD/scripts/robot-picker.py show"`.

## Check it

- While working: `python3 -m unittest tests.test_page` (any file in `tests/`), and `python3 -I scripts/static_check.py` (lint and
  types, a few seconds).
- Before handing over: `bash scripts/check-quick.sh`. It picks tests from the files committed since `origin/main`, so commit first.
  Any change under `scripts/` runs everything.
- Everything: `bash scripts/check.sh`. One check runs at a time per Mac; a silent start means it is waiting for another one.

## What you cannot guess

- `~/.vantis/ghost_state` is a real person's memory. Without `GHOST_STATE` every command reads and writes it.
- The proof gate in `check.sh` replays the author's real builds when a learning file changed (most of `ghost/`; `ghost/proof.py`
  lists them). It makes real model calls, reuses saved replies when the prompts are unchanged, and only passes on the author's Mac.
- Tests replace `llm.call` and inherit from `tests/support.py`, which gives each test its own home, state folder and fake window.
- `bin/` and the hooks start in whatever folder the agent is in, never this one, usually with the Mac's own Python 3.9.
- An answer key under `docs/lane-34-output/` or `tests/fixtures/` was written before the code it judges. Change the code, not the key.
- A changed stored file, model call or network call also changes `docs/privacy.md`, and users read `CHANGELOG.md`.
