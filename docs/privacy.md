# Privacy

Ghost Intel runs on your own Mac, with no account and no telemetry. The one network service is the feedback inbox. This page says what it stores, where, and exactly what leaves your machine.

## What leaves your machine

**Feedback.** Nothing is sent unless you press Send. Send delivers exactly what the card shows (the answer you tapped, your optional note, the Ghost Intel version and your macOS version) over https to the author's private inbox at ghost-intel-feedback.vercel.app. Nothing is posted publicly. No project name, no picks, no code. The inbox stores the four things above and the time it arrived. It does not store your IP address; its host (Vercel) keeps ordinary request logs, like any website. Ghost Intel uses your own GitHub login on this Mac (`gh`) to add a star only when you click Star on GitHub and sends nothing else. A click marked ↗ opens the repo page. To know which of the two the star will do, the card first checks on this Mac whether `gh` is signed in: it runs `gh auth token`, throws the output away and reads only whether the command worked (`star_mode` in `ghost/feedback.py`). Nothing from that check is kept or sent.

Before your note is shown, things that look like keys, passwords, emails, links, phone numbers and file paths are replaced with (removed). The box shows exactly what will be sent. It cannot know that an ordinary word is private, so read the box before you press Send.

Every model call goes through one function, `real_call` in `ghost/llm.py`, and it is the only place a process is started to reach a model.

- **Default:** it runs your own `claude` as `claude -p --tools "" --model claude-sonnet-5-6 --no-session-persistence --setting-sources "" --strict-mcp-config --system-prompt <text>`. The call loads none of your settings, project files or MCP servers, and does not save a session. It runs on your Claude plan or credit.
- **Picture calls** are the same, with only the `Read` tool on, pointed at a temporary folder that holds nothing but the option pictures (`ghost/see.py`, `ghost/llm.py`).
- **Another model:** if you set `GHOST_LLM_CMD`, that command runs instead of `claude`, and the same text goes to it on stdin. Whatever that tool does with it is that tool's business. Pictures are never sent to it: options are described from their code (`ghost/llm.py`).
- **Spend limit:** every attempt, retries included, counts against a cap of 20 model runs per process (`DEFAULT_CAP`, `MAX_ATTEMPTS = 3` in `ghost/llm.py`). `seed` sets its own cap of 200 (`CALL_CAP` in `ghost/seed.py`).

### What each kind of call carries

| Call | Module | Carries |
|---|---|---|
| See | `ghost/see.py` | PNG pictures of each option, drawn at 1280x800. After the call the pictures are deleted. Only the reply (a text description and scale positions per option) is kept. |
| Rate | `ghost/see.py` (`option_dials`) | The saved text descriptions of the options. No pictures. |
| Guess | `ghost/predict.py` | Your intent lines (the sheet and the project lines), text descriptions of the options under random letters, and up to 12 of your recent picks in words: the question asked, the description of what you picked, and short descriptions of what you passed over (`ghost/recent.py`). |
| Diary | `ghost/diary.py` | The same kind of material as Guess, more of it: earlier picks of this project in words, up to a 16,000 character ceiling, plus the current options as descriptions. |
| Learn | `ghost/learn.py` | Your intent lines, the descriptions of the options with which one you picked, how the pick looked (fast, slow, near miss), what the brain had guessed, and your note if you typed one (the note line shows in every picker; `GHOST_NOTE=0` hides it). |
| Build writer | `ghost/reflect.py` (`_run`, `prompt_for`) | Runs in the background, never while a card waits for you: once when you answer "Looks good, ship it", and again whenever about 12 new picks have piled up (a pick with a note counts as 3). Carries your intent lines and one entry per answered card of that build: the question, the saved text descriptions of the options, the agent's labels, which one you picked, your note, and how the pick looked (fast, slow, near miss). Also each change applied to the page, in order, and how the build ended. No pictures. |
| Intent writer | `ghost/intent.py` (`write`, `_prompt`) | Off unless you set `GHOST_INTENT_FILES=1`. Turned on, it runs right after the build writer. Carries the project name and the same per-card entries for every answered card of this project, the goal sentence the agent gave with `ghost-fork plan --goal` if there is one, facts read by code from the finished page in the project folder (colors, type, shape, motion, light or dark, and its headings), the intent files it wrote last time (this project's and the general one), and for each of your other projects either its saved intent lines or its recent cards (question, the label of the pick, the answer and your note). |
| Seed | `ghost/seed.py` (`read_quotes`) | Off unless you turn it on (see [Seed](#seed)). When it runs it sends notes by default, with no flag needed: word-for-word quotes and list items about looks from each repo's CLAUDE.md, AGENTS.md, README.md, .claude/CLAUDE.md and design notes files (`repo_notes`), each with the note's file name and the project name. The automatic seed also sends quotes from your user-level CLAUDE.md (`seed_user_notes`). `--notes <folder>` adds that folder, and `--no-notes` sends nothing. Git content is never sent. |

Option files themselves are not sent as text. Models see pictures of them (See), and after that only descriptions of them. If no headless browser is installed, a rough description built from the option's code is used instead, and that never leaves your machine (`code_description` in `ghost/see.py`).

### The web-link caveat

An option is drawn before anyone looks at it: in the picker window and by the headless browser. If an option's HTML links to something on the web (an image, a font, a stylesheet), drawing it fetches that. The window blocks links being followed (`decidePolicyFor` in `window/Sources/App/Live.swift`), but not resources a page loads to draw itself. The headless browser runs with its sandbox on (Ghost Intel never passes `--no-sandbox`), with its own empty profile, and is not given any block on the network (`render_png` in `ghost/see.py`). The card window draws each option page inside a sandboxed frame that still lets the page's own scripts run (`sandbox="allow-scripts"` on the option frames in `window/card.html`), so an option page can run its own scripts inside the card and fetch what it links to for as long as the card is open. If you do not want that, give options with everything inline.

## What is stored, and where

Default folder: `~/.vantis/ghost_state` (`DEFAULT_STATE` in `ghost/fork.py`). Override with `--state <folder>` or `GHOST_STATE`. A state folder's path must contain `ghost_state` or `practice`, or be a temporary folder (`State.__init__` in `ghost/state.py`).

The state folder is private to your user: every folder Ghost Intel makes in it is 700 and every file 600, whatever your umask (`private_dirs`, `private_file`, `State.write_json` and `State.append_jsonl` in `ghost/state.py`; `hooks/prompt-nudge.sh` too). A state folder an older build made is tightened once, the first time this version opens it: everything in it loses its group and other permissions, a link inside it is never followed, nothing outside it is touched, and a change that fails is counted, never an error (`_tighten` in `ghost/state.py`). The files Ghost Intel writes outside the state folder on purpose (the intent blocks in your project's and your agents' files) keep the permissions they had.

| Path in the state folder | Holds | Written by |
|---|---|---|
| `sheet.json` | The general intent lines (at most 12), dial counts, links, and the "from your history" context lines (at most 60, each with its source and project) | `ghost/memory.py`, `ghost/learn.py`, `ghost/sleep.py` |
| `lean/<project>.json` | The lines for one project (at most 8 each) and its dial counts: live picks only, never history | same |
| `archive.jsonl` | Every line that left the memory, with the reason | `ghost/memory.py`, `ghost/sleep.py` |
| `record.jsonl` | One row per pick: which option you chose, what was guessed, and the mouse readings from the window (time on each card, cards passed over, the pointer path, time to the click) | `ghost/learn.py`, `ghost/fork.py` |
| `feedback.json` | Finished build count and hashed build identifiers, each time the card was shown and what happened (sent, later, never, closed, failed), the answer, the scrubbed note and `starred`. | `ghost/feedback.py` |
| `forks.jsonl` | One row per fork: the project name, your question, the option file paths, **the full text of every option**, the guess | `ghost/fork.py` |
| `prompt-times.jsonl` | One row per message you send while the plugin is on: the time, the session id and the project name. Never the message. Only written when the state folder already exists. Past 1 MB it becomes `prompt-times.1.jsonl`, replacing the older one, so at most about 2 MB. Not learned memory: sleep and `seed --forget` leave it alone; delete both files to drop it | `hooks/prompt-nudge.sh` |
| `shown.jsonl` | The order options were shown in | `ghost/fork.py` |
| `see.json`, `dials.json` | Text descriptions of options and their scale positions, keyed by a hash of the option text | `ghost/see.py` |
| `cache/` | Model replies, keyed by a hash of the call. The reply text and a short tag, not the prompt | `ghost/llm.py` |
| `decided.jsonl` | One row per decision kept for a project's next pages: the project, the decision in the agent's own words, your reason when one was given, the build it came from, and which earlier decision or carried choice it replaces or changes. Never your message | `ghost/decisions.py` |
| `trouble.jsonl` | One plain line per thing that went wrong in a background step (a damaged file that was set aside), kept until the next answer says it | `ghost/state.py` |
| `<name>.prev`, `<name>.damaged-<time>` | The last good copy of a memory, build or intent file, and the untouched bytes of a file or log that could not be read | `ghost/state.py` |
| `pending/` | A saved pick whose learning has not finished yet, including the options | `ghost/fork.py` |
| `pages/<project>.md` | The intent page, if you ran `ghost-page write` or `ghost-sleep` | `ghost/page.py`, `ghost/sleep.py` |
| `sleep.jsonl` | One line per nightly sleep | `ghost/sleep.py` |
| `seeds/` | One record per project the history seed ran in, skipped or forgot (`<project>.json`), the first-run record (`_first-run.json`), what each run did and how long it took (`log.jsonl`), and empty lock files | `ghost/autoseed.py`, `ghost/seed.py` |
| `builds/<build>.json` | One build: its plan (the forks to ask and the ones settled), rounds and checks. With `ghost-fork plan --goal`, one sentence the agent wrote in its own words (never your message): one line, 20 letters to 240 characters, not kept at all when it looks like a login, key, link or number. The first build that states one gives that project's goal; it never goes into the general file | `ghost/builds.py` |
| `notices/` | One empty file per project that was told once that the history seed is off (`seed-<project>-<hash of its name>`) | `hooks/session-start.sh` |
| `private.json` | When this state folder was made private, and how many folders and files that changed or could not change | `ghost/state.py` |
| `.lock` | A lock file, empty | `ghost/state.py` |

`forks.jsonl` is the file to think about before you point Ghost Intel at private work: it keeps the options the agent made, in full, so that older picks can be described again later. Those options are whatever your agent wrote for the fork, usually a mock page, not your source files.

Notes and picks are stored exactly as you typed or made them, in plain text, in the state folder on this Mac. The secret filter covers only the intent files Ghost Intel writes into your project's and your agents' files (`SECRET` and `PRIVATE` in `ghost/intent.py`), so do not type a password into a note.

Other places:

- `~/.vantis/logs/sleep.log`, only if you schedule the nightly sleep (`launchd/`).
- Temporary folders under your temp folder: `ghost-fork-` and `ghost-collect-` (the options handed to the window), `ghost-pics-` (the option pictures for a See call) and `ghost-shot-` (one option's page and a throwaway browser profile). All four are removed after use. `ghost-clean-` is made once per process and used as the working folder of text-only model calls. Nothing is written into it by this code, and it is not removed.
- A file `ghost-intel-last-ask` in your temp folder, touched by `ghost-fork ask` and read by the hooks for its age only. `ASK_STAMP` in `ghost/fork.py`.
- If you install hooks directly with `scripts/install-hooks.sh --target <dir>` (instead of the plugin route), it writes to `<dir>/settings.json` and `<dir>/ghost-intel-hooks/`. If one of those is a link (a `settings.json` kept in a dotfiles folder, say), the write goes through to the file or folder it points at, which can be outside `<dir>`, with a short-lived temporary file next to it; a link that leads into the Ghost Intel repository is refused. `<dir>/ghost-intel-hooks/` holds copies of the hook scripts, `journal.json` (which keeps the exact original bytes of `<dir>/settings.json` for byte-for-byte restore), `.lock` (file lock), and a temporary `pending.json` written before any file changes and removed on commit or rollback (`scripts/hooks_install.py`). It never flips global hook switches (such as `disableAllHooks`) and never modifies hooks it did not write. `scripts/uninstall-hooks.sh --target <dir>` restores the exact original bytes when `settings.json` is unchanged since install, or removes only Ghost Intel's entries if you edited it.
- The `"Applied your intent: <line>"` audit line and the one-line report when the gate acts alone appear only in chat (`ghost/page.py`, `hooks/session-start.sh`); nothing extra is stored or sent off your machine.
- Nothing is ever written inside the plugin folder or the repository.

## Seed

The history seed is the one part that reads outside the state folder. It is off unless you set `GHOST_AUTOSEED=1` (or `true`, `yes`, `on`): with no setting, a session start opens nothing outside the state folder and the project folder, and the first session in a project with no seed record prints one line, once per project, saying the seed exists, that `ghost-fork seed --project <name> --dry-run` shows what it would add, and how to turn it on (`hooks/session-start.sh`). Turned on, it runs by itself once per project: the SessionStart hook starts it in the background when the project has no record in `<state>/seeds/` (`ghost/autoseed.py`). It also runs by hand with `ghost-fork seed`, and `--dry-run` shows what it would add without saving anything (it still sends the note quotes to your model; `--no-notes` reads git only). Keep a project out with `GHOST_SEED_SKIP="name,folder"`.

- **Git history**: only `git log` and `git show` are run, over the last 90 days (by hand: `--days`, default 100), and only for UI file types (`ghost/seed.py`, `_git`, `UI_EXT`). The changed lines are measured by plain code rules; when most changes on a scale went one way, that becomes one plain line ("Tends to go square on corners: 20 of 20 UI changes in alpha went that way."). **No git content is sent to a model.** A diff that holds anything that looks like a key, token, password or email address, or money in the forms listed under notes below, is skipped whole.
- **Your notes, read by default**: in each repo, CLAUDE.md, AGENTS.md, README.md and .claude/CLAUDE.md, plus .md files up to three folders down whose names say design, brand, copy, style, look, voice, tone or ui. Also your user-level CLAUDE.md (in `CLAUDE_CONFIG_DIR`, else `~/.claude`), for the general layer, and a folder you name with `--notes`. Never node_modules, build output, tests, or a file or folder whose name says secret, credential, token, password, customer or client data. From these files it takes word-for-word quotes (four words or more inside quotation marks), and, from these same files, only those list items with a word that is only ever about looks: colors, palette, spacing, padding, margins, whitespace, fonts, typeface, typography, radius, rounded, corners, shadows, gradients, contrast, emoji, dark or light mode, airy, cramped, headlines (`_LOOK` in `ghost/seed.py`). Words that also name build steps, such as type, copy, light, dark, bold or layout, are not enough on their own. A quote that looks like a secret or an email address is dropped, and so is one that mentions money in a way the filter knows: a currency sign before a number, an amount in USD, EUR or GBP, or the words invoice, retainer, revenue, MRR, ARR, salary, payroll, commission, payout or stripe_ (`_SKIP_TEXT` in `ghost/seed.py`). Money written any other way (a bare "4,000") is not caught, so keep client figures out of notes you do not want read. **These quotes go to your own `claude` command**, with the note's file name and the project name, in batches of 20, so the model can say which quotes are about looks. At most 3 such calls per project and 12 for the whole first run, which seeds the current project and up to 8 more. `--no-notes` (by hand) reads none.
- **Your other projects** (first run only): the folder names under `<config dir>/projects/` are turned back into the folders they stand for, and their times are read. Worktrees of one repo count as one repo (its shared `.git` folder), read once. **Chat transcripts are never opened by the seed.** Two other parts do read your transcripts, read only: `ghost-score` (`ghost/scoreboard.py`), only when you run it, classifying each message in memory by plain rules and printing only counts and times, and the Stop hook (`hooks/stop-wake.sh`, `ghost/wake.py`), which reads the current session's own transcript and keeps only the fork ids of its `away` answers.
- What is stored: short context lines on the general layer in `sheet.json` (`ctx`), each with its text, source (a commit or a file) and the project it came from. Nothing goes on a project's own lean and nothing goes on a dial: history has no weight and cannot change a pick, how sure the brain is, whether it acts or asks, or how many options show. The model reads the lines as background text in its prompt, nothing else. Records and timings are in `seeds/`.
- Undo: `ghost-fork seed --project <name> --forget` forgets that project's repo, in every worktree recorded for it. The project then reads no history context at all, and the automatic seed will not run for that repo again, in worktrees opened later too, even if a background seed was running when you forgot it.

## Erase everything

```sh
rm -rf ~/.vantis/ghost_state ~/.vantis/logs
```

Use the folder you set with `--state` or `GHOST_STATE` if you changed it. Nothing is stored anywhere else that persists. Removing the plugin or the repository does not touch this data, on purpose: your memory survives a reinstall.

To erase part of it: `ghost-fork seed --project <name> --forget` removes what the history seed learned for one project; delete `lean/<project>.json` to forget one project, or delete `forks.jsonl` to drop the stored options. Past picks then stop being used as recent history, and `undo` and `stats` lose them.

A feedback note you sent sits in the author's private inbox, with no name and no address on it. To have one removed, open an issue on the repo that says the day and rough time you sent it. The author deletes it and says so there.

Model providers keep calls according to their own terms. Ghost Intel cannot erase what a provider already holds. With the default call, that provider is whoever serves your `claude`.
