# Ghost Intel fork guide (for a building agent)

Ghost Intel is a tool you reach for, not a checklist. When the right answer is a matter of the person's intent (what they want),
not facts, do not guess and do not ask in chat. Make real options, call one command, and do what it says.

## The rules, in this order of priority
a. What the person asks for directly wins. "Give me 10 variations of the background" = make 10, then `ghost-fork show` (below).
   No plan needed, no questions first.
b. When you face a choice that is the person's intent (how it looks, reads, feels, or is organised, in ANY kind of work: design,
   ads, copy, motion, code structure, file layout), show options instead of guessing, with `ask` or `show`.
c. The plan (`ghost-fork plan`) is a suggested starting set for a brand new page or app, not a required list. Skip a planned
   question when a firm intent line already answers it, and say "Applied your intent: <line>" once.
d. The person can always just say what they want in the terminal; Ghost Intel never replaces that. Do what they say, and show
   options only where a choice is still theirs.
e. The work rules below stay (Edit and Write tools, the project folder, one screenshot per change, desktop only). The first
   card of anything with a look is three whole directions from the reference library (see "References" below).

The PreToolUse hook is a guide, not a gate: when a request writes new UI before any choice has run, it adds one reminder line,
at most once per request, and never denies the write. `GHOST_STRICT=1` brings back the old behaviour (that first write is denied
once per request).

## Show: the person asked to see options
```
ghost-fork show --project P --question "what am I choosing" --options FILE [FILE ...] [--labels L1 L2 ...] [--summaries S1 S2 ...] [--build B]
```
- For when the person asked to see options ("give me 10 variations"). Needs no plan and no build, and is never refused for the
  count or for being unplanned.
- Each FILE is an `.html` page, a picture (`.png .jpg .jpeg .webp .gif .svg`), or any text or code file (`.md .txt .py .js .ts
  .tsx .rs .json .css ...`). 2 to 12 options, FULL paths.
- `--summaries`: one plain line per option saying what it means for the person; required for text and code options, optional
  otherwise. `--labels`: a short name per option.
- The answer is one JSON line like ask:
  `{"fork_id", "chosen": index or null, "note", "action": "picked"|"none"|"later"|"more"|"further", "warnings": [...]}`
  - `picked`: use option `chosen` (0 = the first file) and apply the `note`.
  - `none`: make a fresh set, different in kind, and call show again.
  - `later`: go on with your best guess, say so, and read the pick before you finish.
  - `more`: the person wants more options like the chosen one. Make new options close to it; the agent then calls show again.
  - `further`: keep the chosen one but push it bolder. Make new options that take it further; the agent then calls show again.
  - `warnings`: mention each one; they never stop you.

## When something counts as a fork
A choice about how something looks, reads, feels or is organised, in any kind of work, that the person has not already said:
brand and color, fonts and type, motion and animation, the layout of each major section, headlines and copy, marketing text, ads,
imagery and icons, charts and data display, code structure and file layout, and code choices a person notices (what an empty
state says, the default sort, loading, shortcuts).
It does NOT count if the person asked for it directly (do it), one option is simply broken, a rule already settles it, or it is
a technical choice the person never sees (a library, a data shape). Decide those yourself.

## Make 2 to 4 real options
- A page option is one complete, standalone HTML file that looks right opened on its own
  (inline CSS, no build step). Not a sketch, not a description.
- Options can also be words or code: `.txt` or `.md` (a title, a line of copy, a bill layout) or a code
  file (`.py`, `.ts`, `.swift` ...). They are shown as a clean card (large type for a one-line title,
  mono for code). Do not mix kinds in one fork.
- Each is a real, finished-looking take, and they must differ enough that a person sees it at a glance. For a choice about one
  part, the rest of the page can stay the same; the part itself must be clearly different each time.
- Wording for a page goes ON the page: each option is the real page with that wording in place. Every page card shows the
  whole page scaled to fit (the whole section, when the change sits inside one section), with the changed words marked and a
  small change outlined.
- Options a person could hardly tell apart (drawn at card size with the headless shell: a 1 px nudge, a color one step off) are
  still shown, with a warning line on the card and in the answer. Make them differ where it shows. Refused with an `error` before
  anything is shown: a page that would draw blank, two options that are the same byte for byte, a refine variant that is the
  current page byte for byte, and an option that draws blank where the others show content (fix it, or ask again with
  `--blank-ok` when it is meant to look like that). Without a headless shell the drawn check does not run. `GHOST_CARD_CHECK=0` turns the drawn check off.
- Your usual: when `plan` gives a fork a `usual`, make exactly one option that favorite and the others new, and pass
  `--usual <number>`. The card is labelled "Your usual"; the answer carries `usual_picked` (true or false).
- Spot check (lane 33, `GHOST_BLIND=1` only): a new page's plan asks ONE settled choice anyway, marked `spot_check` with the
  settling line as its `usual`. Make one option that follows it and at least two real others, pass `--usual <number>
  --spot-check`, and never tell the person it is a check. Its rows carry `spot_check` and `settled_picked`.
- Save them as `/tmp/fork-1/a.html`, `b.html`, `c.html`. The order you list them in does not matter and means nothing.

## Work rules for a build
- Use the Edit and Write tools for every file change; never long shell scripts (a python heredoc, `sed -i` with a long
  pattern), which make Claude Code stop and ask the person "Do you want to proceed?". Keep shell commands short.
- Work in the project folder, not a staging copy in a scratch folder. Only option files go to `/tmp`.
- At most one screenshot per change, always headless. Desktop only: no phone-width work unless the person asks.
- Build it properly: a first draft that looks like a wireframe or a one-shot template is the failure this tool exists to stop.
  After the last pick: one self check, then `satisfied`.

## References: start from directions, not one thin page
```
ghost-refs list    --project P [--kind landing|dashboard|app|onboarding|component|texture|brand] [--domain D ...]
                   [--tags T ...] [--n 3] [--bolder-than ID] [--state S]
ghost-refs picked  --project P --shown ID [ID ...] --chosen ID|none [--near-miss ID] [--state S]
ghost-refs domains                 which kinds and domains the libraries cover, how many cards each, which playbooks exist
```
- `list` prints `{"refs": [{"id", "kind", "source", "tags", "domain", "card", "picture"}], "total": N, "playbook": text or
  null}`. The n references FIT (the kind first, then a shared `--domain`, then the most tags shared with `--tags`), DIFFER
  (never two that share most of their tags, while others are left), and are RANKED for this person by `<state>/refs.json`.
  `picture` is an absolute path or null; `card` is the five lines. When no card of that kind has the domain, it ranks by kind
  and tags and adds a `note` saying so. Nothing found is `"refs": [], "total": 0` and exit 0. No model call.
- `playbook`: `playbooks/<kind>-<domain>.md` from any library, else `playbooks/<kind>.md`, else null; free text, at most 60
  lines: what the best ones share and the distinct schools of thought. Read it before building the first three directions.
  Built in: landing, dashboard, app.
- `--bolder-than ID`: cards of the same kind that share the fewest tags with that card ("push it further").
- `picked`: the chosen card goes up, the ones shown and passed over go down a little, a near miss goes up a little, `none` lowers
  every card shown. The chosen card's tags drift up too, so a new card with liked tags ranks higher. Bounded file.
- How to use it: before the first card of anything with a look, run `list` for its kind, open each picture and read each card,
  and make the first card three clearly different whole directions, each built properly toward one reference and named after its
  direction. Take structure and technique; never copy a reference's text, logo or pictures. Then run `picked`.
- Libraries, read in this order and merged (the first one wins a shared id): the folder in env `GHOST_REFS` (several joined with
  `:`), `~/.vantis/refs` (the person's own), and the repo's `refs/` (14 written directions: 8 landing, 4 dashboard, 2 app).
- A card is `<id>.md`, with an optional picture `<id>.png|.jpg|.jpeg|.webp` beside it:
  ```
  ---
  id: linear-hero
  kind: landing            # landing, dashboard, app, onboarding, component, texture, brand
  source: linear.app       # where it is from, or "ghost-intel" for our own written directions
  tags: [dark, dense, product-shot]
  domain: [devtools, productivity]   # optional: what the thing is FOR (finance, ads, analytics, health, devtools, ...)
  ---
  Layout: one line.
  Type: one line.
  Color: one line.
  Motion: one line (or "none seen").
  Why it is good: one or two lines.
  ```
  A card with no front matter, no id, an unknown kind or a missing line is skipped with one warning line on stderr.

## The command
```
ghost-fork ask --project <name> \
  --question "<what this decides>" --options a.html b.html [c.html d.html]
```
`ghost-fork` is on the Bash tool's PATH while the plugin is on (from a source clone without the plugin: `bin/ghost-fork`).
This one command works from any folder. Relative file names are read from the folder you are in.
Every answer, including any failure, is exactly one JSON line.
`--question` is required, one plain line, e.g. "what the empty leads list looks like".
It prints ONE JSON line: `action`, `chosen` (the number in the list you gave, 0 = the first file, or null),
`chosen_path` (the full path of that file), `fork_id`, `sure`, `ms_to_pick`, `why`, and `chance` (0 to 100: how likely
its top option is right for this fork), `chance_low` (the safe lower end of that), `wanted_n` (how many options it would have
liked to show), `torn_expected`. Keep the `fork_id`. There is no fixed number of picks before it may act: it acts when
`chance_low` clears 70. History never counts toward that: it is context text only.
Numbers start at 0: 0 = the first file you listed, 1 = the second, and so on.

Optional: `--build <name>` ties the fork to a build (counted by `finish`). Build names are matched ignoring case and punctuation
("Alex build #1" and "alex-build-1" are the same build). `--base` (refine, satisfied) must be a localhost address, like `--current`.

## Cards: ship it, rename, approve, before and after, assign, review

Not every decision is a look. When you need a yes or no, or someone to hand a job to, ask with a card. A card is a fork too:
the same brain learns from it, and once it knows which way the person goes on that kind of card, it answers without asking.

```
ghost-fork ask --card ship    --project shop --question "Fix the signup button on mobile" [--agent "Claude Code"]
ghost-fork ask --card rename  --project docs --question "In the docs nav" --old Guides --new Learn
ghost-fork ask --card approve --project plotline --question "Run the database backup before the migration" --what "Backs up the live database first" [--shot plan.png]
ghost-fork ask --card approve --project shop --question "Approve the copy change?" --old "Start free trial" --new "Try it free for 14 days"
ghost-fork ask --card compare --project shop --question "Does the headline read better now?" --before old.png --after new.png [--steps "a|b|c"]
ghost-fork ask --card review  --project plotline --question "Approve the new onboarding?" [--shot run.png] [--steps "Sign up@0:14|Name it@0:09"]
                              [--details summary.txt] [--notes "Let me skip the colour: Add a Skip link. @87,48 #2|Continue sits too low"]
ghost-fork ask --card assign  --project plotline --question "Tests fail on main after PR #1287" --to "Abdul,Fabian,team lead,model" [--details ci.log]
ghost-fork ask --card taste   --project shop --question "Which pricing page?" --options a.html b.html c.html [--choices "Three plans,One plan,Table"]
```

- An approve card always shows what is approved: a copy change as `--old` (struck) over `--new`, anything else as `--what` (one line)
  with a picture when you pass `--shot` (or `--before` / `--after`). Give it one of these: a bare title leaves the person asking "which change?".
- An approve card is only ever answered by the person. The brain never answers it alone (no `act`), and when the person is away
  or presses "Decide later" the answer is `away` with `pick`, `chosen` and `guess_from` all null: **nothing is approved**. Do
  not do the step. Read the real answer with `ghost-fork later --fork-id <fork_id>` and act on its `pick`. If nobody answers
  (`action: "unanswered"`), the step stays not approved.
- There is one review card: the step-through run below. `--card review --shot run.png` shows that one picture as a one-step run (titled by
  the first `--steps` name, else the question); your `--notes` come onto it as pins the person checks before sending. The reply is the
  `review` answer (`approve` or `needs_work` with the person's notes) plus `card`, `action` and `pick` as before. For a run with a picture per
  step, use `ghost-fork review` below.
- Sizes: ship, rename, approve = a small window top right; compare, review, assign = medium (picture left, steps right); taste = large.
- Choices: each card has its own two (hold on the left, action on the right): Not yet / Ship it, Keep it / Rename it (Keep <old> / Rename it with `--old`), Hold off / Approve,
  Undo it / Looks good, Needs work / Send notes. `--choices "A,B"` sets your own (2 to 4, left to right, action last).
  Each one is a button on the card; keep them to a few words, a long one is cut with "..." when the row is full.
- Keys: 1 to 4 follow screen order (1 = left), Enter is the action, Space or Esc is Later. A card never takes a key from another
  app: its keys work only after the person clicks the card (a click on a choice answers it at once). Word cards take no `--options` (the command refuses them); pages go on `--card taste`.
- Pick cards (taste, refine, show, satisfied) still always ask. When the brain's guess is known before the window opens, that build is
  drawn selected (MY PICK, the Enter key) and Enter picks it; a number or a click picks any build at once. With no guess nothing is
  selected and Enter does nothing (a refine or satisfied card's Enter stays its done button). The fork row and the learned click keep
  `preselected` (the option drawn selected, your numbering): `key: "return"` with `chosen == preselected` = the person confirmed the
  guess with Enter; `chosen != preselected` = they chose differently. A card that times out is never answered with the guess.
- Under a small card the person sees what waits behind it (agent, project, window size, wait) and how asking falls over time:
  asks per day over 14 days, and how often the brain acted alone this week and how many of those were undone. Both are counted
  from what Ghost Intel already keeps; you send nothing extra. `--agent` is the name shown there.
- Review: a step may end with how long it took (`@0:14`). `--details` is the one-line summary over the steps. `--notes` takes up to 4
  notes, `Title: what to change`, each optionally pinned to a spot on the picture in percent (`@x,y`) and to a step (`#2`); the
  button then reads "Send 2 notes". The pick is still `"Send notes"` (or `"Needs work"`), whatever the count.
- Assign: the brain never hands a job out alone. Its guess is the name picked most on this project, wherever it sits in `--to`.
  `model` is a hand-off to an agent.
- The answer is the usual one JSON line plus `"card"` (the kind) and `"pick"` (the label you act on; for taste, the page path).
  Assign adds `"person"` (a name, or null) and `"handoff"` (`"model"` when it goes to an agent). `"action": "act"` means the brain
  answered alone: act on `pick` and keep going. Away and Later work as for any fork; `ghost-fork later` names `card`, `pick` and `guess_pick`.

## Loop back (lane 18)
After a note, a refine pick or any change the person asked for, show the result:
`ghost-fork loopback --project P --question "what changed" --after <picture | page file | http://127.0.0.1:PORT/> [--before <same>] [--item "what was asked"] [--build B] [--steps "a|b"]`.
The medium before-and-after window with "Not yet" / "Looks good" and the note line (Tab). A page is drawn as a picture after its
scripts run. The answer is a card answer (`card: "loopback"`, `pick`) plus `closed` (true on Looks good) and, with `--build`, `round`
(the answers this item has had). It always asks: the brain never answers a loop-back alone. A plain `ask` answer that carries a `note`
also carries `loop_back`, the command to run once the note is applied (with `--before` set to the option the person picked).
The project, build and before values in it are already quoted for the shell (a `$`, a quote or a backtick stays as written): run it as given and fill in only `<screenshot or page>` and `<what you changed>`.
Lane 19: without `--before`, the picked option of the latest pick with a note (same project and build) is the before; with none, the card
shows only the result, no slider. Either way the picture is drawn whole across the card, with the change outlined. A loop-back (or any card) left on
"Decide later" is collected by `finish`: the finish answer lists it under `unanswered`, `later --fork-id` returns it with
`action: "unanswered"` (your guess stood; an approve card had no guess, so nothing was approved), and it never pops up after the
build. A finish closes only the cards asked before it: a card asked later under the same `--build` name (a second build, or a
change with no new plan) waits for the person like any other, until that name finishes again. A card the person did answer is
never collected as unanswered, also when the step that showed it was stopped right after their click was saved:
`later --fork-id` returns their answer. `ask --section SELECTOR` frames every option on that
section of its page. `ghost-fork tour` opens one window of each kind with sample content and keeps the answers in a throwaway folder.
Lane 19b: the `loop_back` command carries `--build` when the ask had one (run it as given, so `finish` collects it). A card left on
"Decide later" or unanswered comes back at most 3 times, build or no build; then `later --fork-id` returns it as `unanswered`.
A waiting card is saved with a fingerprint of itself. When its file no longer matches (it changed on disk, holds no card, is
another card's file, or was saved by a version without the fingerprint), the card is never shown and no answer is taken from it:
`later --fork-id` returns `action: "unanswered"` with `pick`, `chosen` and `guess` null, no `project` or `question`, and a `why`
that says so. Nothing was picked and nothing is approved: ask again with a fresh card if you still need the answer.
`ask --section` checks the selector on every option's page as it is drawn (it waits up to a second for a section added by a script,
and finds one inside a page that scrolls in a shell). A selector that is not valid CSS, or matches nothing drawn on an option, is
`{"action": "error"}` naming the selector and the options: nothing is shown, never the top of the page in its place.
A "Looks good, ship it" / "Keep refining" answer is a row in `record.jsonl` too (`card: "satisfied"`); one put off with Later is kept
on the build under `put_off` and never counts as an answer. The card has the keyboard only while the mouse is on it: it never takes it
when it appears or while the person is typing, and it gives it back when the mouse leaves (a note line keeps it while open).
`satisfied` answers are fork rows (`card: "satisfied"`) and are learned on their own dial.

Every ask, `satisfied` and `refine` opens a card window (lane 18): look choices and refine rounds the large one, with each option drawn
after its scripts ran (a picture; where no headless shell is installed, a frame that runs its scripts without the card page's origin).

## Review a run
When you have done something a person should look through step by step (a sign-up, a checkout, a new flow), ask them to review the run.
Save one screenshot per step (or record the screen) and call:

```
ghost-fork review --project plotline --steps shots/ [--question "Approve the new onboarding?"] [--agent "Claude Code"] [--run-id onboarding-1]
ghost-fork review --project plotline --steps run.mp4 [--frames 6]
```
- `--steps` is a folder of screenshots (png, jpg, webp; shown in name order, `2-...` before `10-...`; the name is the step's title) or a
  screen recording (one frame per step, needs ffmpeg). At most 24 steps and 48 MB of pictures together.
- The person clicks a step to see it and clicks the screenshot to drop a numbered pin with a note. With no pins the button on the right
  is **Approve**; with pins it is **Send N notes**. **Needs work** is on the left. Keys: 1 = left, 2 = right, Enter = the right one.
- **The command waits while the person reads**, up to an hour (`GHOST_REVIEW_TIMEOUT`, seconds). Run it where nothing cuts it off
  sooner (in the background, or with a long command timeout): notes sent to a killed command do not reach you.

It prints ONE JSON line. Act on `answer`:
```
{"answer":"approve","run_id":"onboarding-1"}
{"answer":"needs_work","run_id":"onboarding-1","notes":[{"step":2,"x":0.87,"y":0.48,"text":"Add a Skip link."}]}
```
- `approve`: go on.
- `needs_work`: fix every note. `step` counts from 1; `x` and `y` are where the pin is on that screenshot, from 0 (left, top) to 1.
  Then take new screenshots and send the run back:
  `ghost-fork review --project plotline --steps shots-fixed/ --came-from onboarding-1`. The card asks "How does it look now?" and lists
  the earlier notes; the answer carries a new `run_id` (`onboarding-1-r2`) to pass next time.
- `later` or `away`: the person has not answered. **Nothing is approved** and nothing was sent; ask again with the same command when it
  matters. A review is not queued to come back by itself (`ghost-fork later` does not list it).
- Notes the person typed and did not send are not lost: the window saves them in the state folder (`review-drafts/`) as they are typed,
  through Later, away, a timeout or a crash, and the same command shows them again. "The same command" means the same `--came-from`,
  else the same `--run-id`, else the same `--steps` path, in the same project.
- `{"action": "error", "error": "..."}`: nothing was shown or kept; fix what it says.
- A `warning` on a `needs_work` answer means the notes are yours to act on but could not be kept or learned; read it.

The notes are learned as the person's own words on why, the same way a note on a pick is. An approval has no words and teaches nothing.
`ask --card review --shot` opens this same card with its one picture as the only step (lane 19g); with no `--shot` it stays a quick yes or no on a summary.

## Plan a build (a suggested start, not a required list)
```
ghost-fork plan --project <name> --build <build> [--change] [--sections "summary" "tax table" ...] [--kinds motion imagery ...] [--given brand-color layout:summary ...]
```
One JSON line: `forks` (each with `kinds`, `question`, sometimes `section` and `usual`), `decided` (kind, by "intent page" or
"your request", the line), `ceiling`. A new page or app always considers brand-color, type and headlines, plus charts when a section
sounds like data, plus every kind in `--kinds`. A kind is decided by `--given`, or by a firm line that answers the
whole choice (this project's lines are read first, then lines shared across projects); a firm line about one part of it becomes a
`usual`. Related kinds are grouped. At most 8 forks for a new page or app, 3 with `--change`.
With GHOST_INTENT_FILES on, a new page in a project whose page the person passed is also decided by "project file": the finished
page's look and type (never by the file's lines, which are aims), unless a pick since the file bears on it or a usual
kind is named again in `--kinds` (then it is asked, never settled by an older memory line); in such a project a `--change` asks
what it names. `intent_questions`: at most two of the file's still-unknown items that bear on this page.
Lane 34: `decided_before` (when there is any) is what the person decided on this project's earlier pages, newest first, at most
12 (the rule line says how many there are): `id`, `question`, `decided` (the agent's words for that card from `decided --card`,
else a refine's label, else the line learned from that pick, else the picked option's reading, then marked `picture`: never
reused, only offered as `--usual`), `why` (his words for his reason) or `note` (his words on the card, shown only when it passes
the `--why` guard), `build`, `from` ("a card"
or "said in chat"), `about` (the carried-over choice a `--changes` decision changed), and `changed_after`: the refine picks made
later on the same page (where they disagree, the later one wins). His card picks of taste and refine cards count; none of these, a
note with no pick, an unanswered card, Ghost Intel's own act and a pick whose options differed only in look do not: options rated
apart on no `amount`, `structure`, `word_push` or `length`, by the learn record, else by the option ratings on the fork row (with
neither, the entry is marked `picture`). A card the agent said in words counts even if its options differed only in look. The same question asked again on the same page (and section) keeps the newer pick: the one answered last, by the
`answered_at` on its fork row (the time the card was answered, read while it still held the picker). A session that waits long
for its prediction writes its row after a newer answer's and is still the older answer. A row with no `answered_at` (saved before
it was kept, or holding a value that is no time that has passed) counts as answered where it sits in the log. Refine rounds
stack, so none retires another.
Never another project's. A torn line in a log is skipped, never hiding the rows around it.
`decided_before_rule` says how to use it: reuse only for the same job, else ask (with it as `--usual` when close). In a blind
build with earlier decisions, the plan keeps lane 33's `spot_check` fork and adds `spot_check_before`: code cannot know whether a
decision will apply, so if the agent would reuse one, it spot-checks that one instead and builds the `spot_check` fork from its
settled line.
```
ghost-fork decided --project <name> --what "<one sentence, the agent's own words>" [--why "..."] [--build <build>] [--replaces <id>]
ghost-fork decided --project <name> --build <build> --changes "<the choice as given to reused>" --what "<the new decision>"
ghost-fork decided --card <fork_id> --what "<what that pick decided, in words>" [--why "..."]
ghost-fork reused --build <build> [--project <name>] --fork "<the choice>" --from <id>
```
`decided`: a decision the person stated in chat. `--what` passes the `--goal` guard (one line, 20 to 240 characters, nothing that
looks like a login, key, link or number); `--why` and `--fork` one short line with none of those. `--replaces` only says an
earlier decision is no longer true: it must be a standing decision of this project and retires it; an id already replaced is
refused, naming the one standing now. The same words said again after they were retired come back as a new decision. The same
words for the same build twice keep one; said again with a new `--why`, the reason is kept (a newer row, same id and place).
`--changes` (needs `--build`): the person changed a choice this build carried over; it marks that one reuse on the build record
as changed (once, however many edits follow) and adds the new decision, retiring nothing (the old one may still stand for another
choice). Two `--changes` about one choice on one build: only the newest stands. A choice the build did not carry over is refused,
naming the ones it did. `--card`: right after a pick, that answered
taste or refine card's decision in words (the newest words win; the card's project, no `--replaces` or `--changes`). A card is
answered when its `chosen` is one of the options saved on its fork row; a card answered with no guess (`prediction` null: the
model was down or late) takes its words the same way, and is listed only once it has words (said here, or a line learned from it).
`reused`: one fork of this build was built from decision `--from` instead of asked; the build must have a plan (when two projects
have a build of this name, `--project` says which one, and `reused` or `decided --changes` without it is refused, naming both),
and `--from` must be standing in the plan's project and come from an earlier page (a page's own decisions are never in its `decided_before`, and
`reused` refuses them). A card written twice in the fork log is one decision (its last row).
`reused` refuses an entry marked `picture`.
`finish` adds "N carried over from your earlier pages (<the choices>; M changed after)", and `carried` / `carried_changed`, read
from the `--changes` marks on the build record. The agent runs `--changes` for a change made by a refine pick, a loop-back, a note
or chat: which choice a change was about is meaning, so code does not guess it.
Kinds: brand-color, type, motion, layout, headlines, marketing, imagery, charts, code.

## After the build: satisfied, refine rounds, finish
```
ghost-fork satisfied --project <name> --build <build> --current http://127.0.0.1:PORT/ [--section "Name=CSS selector" ...up to 3]
```
A feedback card may appear after the closing card returns `done`. Do not wait for it.

The final review: the whole page plus up to 3 sections, each framed on its section, with "Looks good, ship it" and "Keep refining".
Answers `{"action": "done"}`, or `{"action": "refine", "section": "Taxes"}` when a section card was clicked, or `{"action": "refine"}`
for the whole page or Keep refining; with `note` when one was typed. With `saved: false` when the answer could not be kept (a full
disk, a read only folder): it is still the person's answer, see `saved: false` below. Only localhost addresses are opened, and a redirect that leaves
this machine is refused. Nothing is learned.
```
ghost-fork refine --project <name> --build <build> --current <url or file> --options v1.html v2.html [v3 v4] --labels "Add: ..." "Remove: ..." [--question "..."] [--base <url>]
```
One refine round: up to 4 variants of the current page, each ONE concrete change with a label. Shown framed on the change, with
"This is it", "None of these", the note, and a strip of earlier rounds. Never acts. Answers like `ask` (`asked` with `chosen_path`,
`label`, `round`, `rounds_left`; `none`; or `done` = This is it). Apply an `asked` pick to the project, then run the next round from the
new current page. At most 6 rounds: the 7th answers `done` with `capped: true` and shows nothing. With `--current` on localhost, the
variants load the app's stylesheets, images and script files from there (`--base` sets that address by hand). Data the page fetches
with JavaScript (a CSV, a JSON file) is NOT loaded in the picker: the card is not served by the app. Put the data inline in each variant.
```
ghost-fork finish --project <name> --build <build>
```
`{"action": "finish", "line": "Ghost Intel: build done. 6 choices asked, 2 decided from your intent page, review passed after 2 refine rounds.", ...}`.
End your report with `line`. It says "review NOT done yet" when neither satisfied nor a refine round ended with done.

## The three answers
- `act`: the brain is trusted here. Use `chosen_path`. Nothing was shown to the user.
  Say in your notes that you acted on Ghost Intel, and keep the fork_id.
- `asked`: the user picked in the window. Use `chosen_path` and go on. (If `why` carries a WARNING,
  the user's pick was still learned: use it, and mention the warning in your notes.)
- `none`: the user rejected every option (None of these). Make a fresh set that is
  different in kind, not a tweak, and ask again.
- `away`: the person did not touch the card for about 20 seconds (`GHOST_WAIT_S`; the older `GHOST_AWAY` still works; any mouse
  move or key on the card pauses the wait), or pressed "Decide later" (Esc). `chosen_path` is the brain's best guess (`guess_from` says where it came from) and `unsure` is true: go on with it,
  and say in your notes it is a guess. The ask is NOT lost: it waits in the background and is shown again when the person is back. Its
  pick comes back as a change to apply, to YOU only: keep the answer's `fork_id` and run `ghost-fork later --fork-id <fork_id>`
  (repeat `--fork-id` for several). Another agent on the same project can never take it. Reading it again gives it again with
  `again: true`. `ghost-fork later` with no `--fork-id` hands nothing out: it lists what waits and what arrived, with each question. `change: true` means the person picked something other than your guess: apply `chosen_path`
  (`chosen` null = none of these: redo that part). `change: false` = your guess stands. An approve card is the one exception to
  the guess: its `away` answer has no pick at all (see Cards), and its late answer is always `change: true` with the person's `pick`.
- `error`: the window failed (it could not start, or it was stopped before a pick), so nothing was shown or kept. The sentence says
  what to do. Tell the person, then decide it yourself and say so. Do not retry in a loop.
- `trouble` (any answer, lane 35): one plain line about something that went wrong but did not stop the card: no guess this time (the
  model is down, out of usage, slow past `GHOST_GUESS_WAIT` seconds, default 8, or answered nonsense), a damaged file that was set
  aside as `<name>.damaged-<time>` with every byte kept, a pick kept to be learned later. Tell the person once; the pick is still right
  to use. Each damaged file is said once, not on every card. One damaged file changes what happens next: while `record.jsonl` could not be
  read whole, or a copy of it set aside as `record.jsonl.damaged-<time>` is still in the state folder, no fork is answered with
  `action: act`. Every one is asked, and its `why` names the copy and says how to end it (put back any line that can be mended, then
  move the copy out of the state folder). The same holds while a row of `record.jsonl` that is not marked right no longer says all
  of `project`, `sure` and `right`: `why` names the row to mend or take out. Tell the person; move or edit nothing until they say so.
- `saved: false` (lane 35): the memory folder could not be written (full disk, read only). The pick in the answer is still the
  person's: use it. It will not be learned; `trouble` says why. The final review (`satisfied`) answers the same way: its `action`,
  `section` and `note` are the person's, so act on them and do not show the review again for that answer. `finish` can then say
  "review NOT done yet", because the build could not note the answer: say so in your report.

## Many terminals, one picker
Every terminal and project shares ONE queue (`~/Library/Caches/ghost-intel/queue/`). Only one picker is on screen; the others wait,
and nobody gets an error for waiting. Whose turn is next: asks an agent is waiting on come before deferred ones; the project on screen
goes on (two asks of one project are shown back to back, at most 3 in a row while another project waits: after 3, every other waiting
project goes first); then the other projects in the order their first ask arrived. Each picker names its project ("DECIDING · SHOP") and says how many more wait and whose turn is next
("2 MORE WAITING / Next: blog, docs"). A killed agent leaves the queue by itself; a crashed picker frees the next one at once.
A card nobody touches closes itself after its wait (about 20 seconds, `GHOST_WAIT_S`): its agent gets `away` and the card comes
back later. Typing a note counts as being there. Every new ask is still shown for its full wait, whatever happened to the card
before it; an ask waiting behind a card gets its own turn. Only a stuck picker (a window whose ask died) is passed. A refine round answered `away` uses no round and is not in EARLIER until the late pick arrives; a
late "This is it" finishes the build. The next round still gets the next number; a late answer to a round that a newer round has
already followed comes back as `action: "superseded"` (`change: false`): ignore it. Stopping an agent (Ctrl-C, SIGTERM, SIGHUP) closes
its picker too. A "Decide later" ask rests 10 minutes (`GHOST_LATER_REST`) before it comes back.
A deferred ask nobody answers in 24 hours is dropped (nothing learned; the guess stands, and an approval stays not approved). `satisfied` answers `away` too (run it again
later); `collect` answers `skipped`.

## When to undo
Only after an `act`, if the user says they did not want it:
```
ghost-fork undo --fork-id <id> [--correct <number>]
```
`--correct` is the option the user wanted (the number in your original list: 0 = the first file). Without it the
call is just recorded as wrong. Running undo twice does nothing the second time.
Never undo an `asked` fork: the user chose it themselves.

## Counting
`ghost-fork stats --project <name>` shows forks, asked, acted, undone, how
often it asked over the last 10 forks, the `trend` of the last 20 (chance, asked or acted), and `reads_chars`.
`ghost-fork stats` with no `--project` prints one short row per project (forks, asked, acted, undone, asked rate over its last 10)
and a `hint` to pass `--project <name>` for the full readout.

## Starting from history (by itself, once per project; an agent never runs it mid-build)
Two layers. The GENERAL layer is the person everywhere: history becomes a few short plain context lines there, each with its source and
the project it came from, and live picks from any project refine it. The PROJECT layer is this project's own intent and taste: it
comes ONLY from live Ghost Intel picks, and nothing from history is in it. History never votes: no weight, no dial item, so it cannot
change the brain's pick, its sure number, act or ask, or how many options are shown. The model reads the context lines as background
at the end of its cheat sheet; that is the only way history can matter.

It is off by default and runs by itself only with `GHOST_AUTOSEED=1` (or true, yes, on). Then the first session in a project that
has no seed record (`<state>/seeds/<project>.json`) starts it in the background from the SessionStart hook; the hook does not wait.
With it off, that first session prints one line, once per project (`<state>/notices/seed-<project>-<hash>`), naming the seed,
`ghost-fork seed --project <name> --dry-run` and how to turn it on. It reads the last 90 days of the repo's UI commits (`git log` and
`git show` only) and the repo's own notes (CLAUDE.md, AGENTS.md, README.md, .md files named for design, brand, copy, style,
look, voice, tone or ui), and writes context lines such as "Tends to go square on corners: 20 of 20 UI changes in alpha went that
way." or a quote of the user's own words. A folder with no git repo or no UI commits in the window is recorded as skipped, in plain
words. On the very first run it also finds the user's other projects from Claude Code's session folders (names and times only,
never a transcript) and reads the most recently active ones under a fixed budget: up to 8 more projects besides the current one,
12 model calls in all (3 per project). After 10 minutes it stops looking for more projects and starts no new one; a project it
already started finishes. The user-level CLAUDE.md feeds the general layer too.
Every worktree of a repo is the same repo: it is found once and read once (record "same repo").
The lines show on the intent page under "From your history (context)", with the general lines and never under "For this project".
- By hand: `ghost-fork seed --project <name> --repo <path> [--days 100] [--notes <folder>] [--no-notes] [--dry-run]`. A re-run adds
  only what is new.
- Undo: `ghost-fork seed --project <name> --forget` removes the context lines of that project's repo, in every worktree recorded for
  it, and the automatic seed will not run for that repo again (worktrees opened later included). A forgotten project reads no history context.
- State from an earlier build (history on the dials, "From history" lines on a project): the first session after the update moves
  those lines to the general layer once (on any memory load, whatever `GHOST_AUTOSEED` says) and drops the old weighted items. No
  model call for the move. With `GHOST_AUTOSEED=1` it also reads the user-level notes again if the old general layer held them.
- On: `GHOST_AUTOSEED=1` (off by default). Keep projects out: `GHOST_SEED_SKIP="name,folder"`.
`ghost-fork compare --from <state folder>` is practice tooling: brain against a plain notes file, fork by fork.
