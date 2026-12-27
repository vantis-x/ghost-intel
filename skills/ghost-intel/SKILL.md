---
name: ghost-intel
description: Use when the person asks to see options or variations of anything ("give me 10 variations of the background"), and whenever you are about to decide something that is a matter of the person's intent (how it looks, reads, feels or is organised), not fact, in ANY kind of work - pages and UI, ads, copy, motion, code structure, file layout - or when the person says "refine this page with Ghost Intel". Shows the person real options and follows their pick instead of guessing or asking in chat. A tool, not a checklist - what the person asks for directly always wins.
---

# Ghost Intel: options instead of guesses

Ghost Intel is a tool you reach for, not a checklist you must finish. It learns what the person wants from HOW they pick, so it
works for any content: pages, ads, copy, code, file layouts. Make real options, call one command, and do what it says.

`ghost-fork` is on your PATH while the Ghost Intel plugin is on. If the command is not found, Ghost Intel is not set up:
tell the person once, then decide yourself and say so.

## The rules, in this order of priority
a. **What the person asks for directly wins.** "Give me 10 variations of the background" = make 10, then `ghost-fork show`
   (step 2b). No plan needed, no questions first, never refused for the count. A direct instruction ("make the header blue")
   is done as said, with no fork.
b. **When you face a choice that is the person's intent**, how it looks, reads, feels, or is organised, in ANY kind of work
   (design, ads, copy, motion, code structure, file layout), show options instead of guessing, with `ghost-fork ask` (step 3)
   or `ghost-fork show` (step 2b). Technical choices the person never sees (a library, a data shape) you decide yourself.
c. **The plan is a suggested starting set** for a brand new page or app, not a required list (step 1). Its `decided` list names
   the intent line (`id` and `why`) that already answers a fork: build that part from the line, do not ask it, and say
   "Applied your intent: <line>" once.
d. **The person can always just say what they want in the terminal.** Ghost Intel never replaces that and never caps them: do
   what they say, and show options only where a choice is still theirs.
e. **How to work** (these keep a build smooth):
- Use the Edit and Write tools for every file change. Never edit files with long shell scripts (a python heredoc, `sed -i` with
  a long pattern): Claude Code stops the build to ask "Do you want to proceed?" and the person has to answer. Keep shell
  commands short: run a script file, start the server, take a screenshot.
- Work in the project folder, not a staging copy in a scratch folder.
- Do NOT screenshot each option yourself before asking. `ghost-fork` already draws every option and refuses blank or identical
  ones, so trust its error. Take at most ONE screenshot per change you made (the loop-back's `--after`) and ONE for the final
  self check, always headless, one Chrome launch per command, never a loop of launches.
- Desktop only: no phone-width work unless the person asks for phones.
- Build it properly. A first draft that looks like a wireframe or a one-shot template is the failure this tool exists to stop.

## 0. Start from directions, not from one thin page (anything with a look)
Before the first card of a page, a dashboard or an app, find references for the kind of thing you are building:
```
ghost-refs list --project "<project>" --kind landing|dashboard|app [--domain finance] [--tags dark dense] --n 3
```
`--domain` is what the thing is FOR (finance, ads, analytics, health, devtools, ecommerce, crm, education, productivity, media,
ai, or any word): a money app gets the money references first. It prints `{"refs": [{"id", "kind", "source", "tags", "domain",
"card", "picture"}], "total": N, "playbook": text or null, "premium": text or null}` and sometimes a `note`.
Read `premium` FIRST (what makes a page premium, not AI slop) and hold every option and the final page to it.
Before the finish card, check the page against premium's "Tells of AI slop" list and fix every tell it finds.
Then read the playbook (what the best ones of this kind share, and the schools of thought), then open each `picture` (when
there is one) and read each `card` (layout, type, color, motion, why it is good). `ghost-refs domains` shows what the
libraries cover.
- Make the FIRST card three clearly different whole directions, each built properly toward a different reference: real
  hierarchy, real spacing, real type, a finished-looking hero, not a wireframe. Each option is named after its direction
  ("Warm paper editorial", "Night terminal", "Poster type": `--choices` with `ghost-fork ask`, `--labels` with `show`).
- Take structure and technique from a reference; never copy a reference's text, logo or pictures.
- Then tell Ghost Intel what happened, so the ranking learns this person:
  `ghost-refs picked --project "<project>" --shown <id> <id> <id> --chosen <id>|none [--near-miss <id>]`
- Every later set of options must differ enough that a person sees it at a glance: a different idea, not a shade or a 1 px
  nudge. "Push it further" (`"further"`) on a direction: `ghost-refs list --bolder-than <id>` and build toward those.
- No references come back (`"total": 0`)? Still make three far-apart directions of your own.
- The person said what they want ("make it dark and dense like a terminal")? Build that. Use references only for the choices
  still open.

## 1. The plan: a suggested start for a new page or app (optional)
Pick a build name (for example the folder name plus the date) and pass it as `--build` to every command below.
```
ghost-fork plan --project "<project>" --build "<build>" --goal "<who uses this and what it must do for them>" \
  --sections "summary" "transactions table" "subscriptions" "taxes"
```
Add `--goal "<one sentence>"`: who uses this and what it must do for them, in your own words (for example "Barbers see who is
booked today and what to restock before opening"). Never a copy of the person's message, and never a name, login, key, link or
number from it. Ghost Intel never stores what the person typed; this sentence is how the project's goal is written ("stated at
the start"); without it the goal stays inferred. A new page in an existing project gets its own goal too (that page's goal): it belongs to that build,
informs that page's lines, and never replaces the project's goal. A goal under 20 letters or over 240 characters, on more than
one line, or that looks like it holds a secret is not kept (the plan says so): write it again in your own words.
Add `--change` for a change to an existing page (only the kinds you pass with `--kinds` and the sections you name).
When the plan's answer has `blind`, it is a test build: do what that line says until each pick is made.
A fork with `spot_check` in a test build is a choice memory settled, asked to check it: do what its `how` says.
`decided_before` is what the person already decided on earlier pages of THIS project, newest first (`id`, `question`, what was
`decided`, their `why` or `note`, the `build` it came from). Do what `decided_before_rule` says: for each open fork, if one of them
already answers the same job for the person using this page, build it that way and do not ask; say once "Same as your <page>:
<decision>" and run `ghost-fork reused --build "<build>" --project "<project>" --fork "<the choice>" --from <id>`. Close but a different job: ask, with
it as one option (`--usual`). Unsure: ask. A brand new kind of choice is always asked. An entry with `changed_after` was changed
later on its page by those ids: where they disagree the later one wins. An entry marked `picture` is never reused: offer it only
as one option (`--usual`). (`spot_check_before`, test builds only: if you would reuse one of these, spot-check that one instead,
as it says, and build the `spot_check` fork from its settled line.) `decided_before` never holds this page's own decisions.
After every pick that settles more than the look, say its decision in words: `ghost-fork decided --card <fork_id> --what "<one
sentence in your own words>" [--why "<their reason>"]`.
When the person states a decision in chat ("links are made and tracked in one place"), run `ghost-fork decided --project
"<project>" --what "<one sentence in your own words>" [--why "<their reason>"] [--build "<build>"]`: never a copy of their message,
no name, login, key, link or number. When they change a choice you carried over, by a refine pick, a loop-back, a note or in chat,
run it with `--build "<build>" --changes "<the choice as you gave it to reused>"`: that carry-over counts as changed (once) and the
new decision says which choice it is about. `--replaces <id>` only says an earlier decision is no longer true.
Add `--kinds motion imagery marketing code` for kinds this build has beyond the usual ones, and `--given brand-color layout:summary`
for kinds the person's own request already decided. It prints the forks to ask and the ones already settled (`decided`), each
with the line that settles it: its `id`, its words (`line`) and the intent behind it (`why`).

It is a suggested starting set, not a list you must finish. The kinds of choice a build often has (a checklist to think with,
not a quota):
- brand and color
- fonts and type
- motion and animation
- the layout of each major section
- headlines and copy
- marketing text
- imagery and icons
- charts and data display
- code choices a person notices (what an empty state says, the default sort, loading, keyboard shortcuts)

Rules:
- The plan settles a kind when a firm line of THIS project's intent page answers it, when the person's own firm rule shared across
  projects (his words in a note, or a pick that confirmed it; never a "you lean toward" or unsure line) is about that WHOLE choice
  on this kind of work (a rule about button hover does not settle all motion), or when the person's request did. Build that part
  from the line in `decided` and skip the question; say "Applied your intent: <line>" once. Lines marked "(unsure)" mean ask.
  History context lines are background, never a reason to skip.
- A new page in a project whose page the person already passed builds the finished page's look and type
  (`by: "project file"`) and does not ask them; to reopen one the person wants changed,
  name it with `--kinds` (`--kinds brand-color`) or plan a `--change`. `intent_questions` (at most two) are what that file still
  does not know about this page: ask them as questions about what the page is for, not about its look.
- Any other favorite shared across projects, or a rule about one part of the choice, is still ASKED, with that line as ONE of the
  options (see "your usual" below: `usual`, its `usual_id` and the person's why in `usual_why`), so the person can go a new way.
- Small related choices are grouped into one fork (brand color with type as "the overall look", headlines with marketing text as
  "the key wording"). At most 8 forks for a new page or app, at most 3 for a change; sections are paired up to stay under it.
- Existing pages are past picks, not a reason to skip a new kind of piece.
- A Ghost Intel reminder on a write is a guide, not a stop: if the person asked for this directly, go on; if it settles their
  intent and they did not say, show options first. (Only with GHOST_STRICT=1 is a write ever denied.)

## 2. Make 2 to 4 real options
- Each option is a real, finished-looking take, and they differ enough that a person sees it at a glance. For a choice about one
  part (a header, the wording), the rest of the page can stay the same; the part itself must be clearly different each time.
- A page option is one complete, standalone HTML file that looks right opened on its own (inline CSS, no build step). Your
  build script writes these files; the person never sees the script.
- WORDING FOR A PAGE GOES ON THE PAGE. A headline, a label, a call to action: make each option the real page with that wording
  in place, not a .txt card. Ghost Intel frames every card on the part that differs, large, with the changed words marked, and
  the full page shows when the person rests the mouse on a card. `.txt`, `.md` or code options are only for things with no page
  (a bill, a commit message, a function). Do not mix kinds in one fork.
- Options a person could not tell apart are refused: only whitespace, comments or the tab title differ, or, drawn at card size,
  fewer than 8 pixels change (a 1 px nudge, a color one step off). Make them differ where it shows.
- YOUR USUAL: when the plan gives a fork a `usual` (the person's favorite for that kind, shared across projects), make exactly
  ONE option that favorite and the others fresh and different from it, then pass `--usual <number>` (0 = the first file). That card
  is quietly labelled "Your usual". Picking it again is more evidence for it everywhere; picking a new one is learned for this
  project. The answer says `usual_picked`.
- The build script saves them in a new folder like `/tmp/ghost-fork-<something>/` as `a.html`, `b.html`, ... ; pass FULL
  paths. Only these option files go there: the page itself stays in the project folder.

## 2b. Show: the person asked to see options
When the person asks to see options ("give me 10 variations of the background", "show me some headlines"), make exactly what
they asked for and show them. No plan, no build, no questions first; `show` is never refused for the count or for being unplanned.
```
ghost-fork show --project "<project>" --question "<what am I choosing, one plain line>" \
  --options /tmp/ghost-fork-<something>/a.html /tmp/ghost-fork-<something>/b.png /tmp/ghost-fork-<something>/c.py \
  [--labels "Soft grid" "Night sky" ...] [--summaries "Calm, reads as premium" "Darker, the text pops" ...] [--build "<build>"]
```
- 2 to 12 options. Each FILE is an `.html` page, a picture (`.png .jpg .jpeg .webp .gif .svg`), or any text or code file
  (`.md .txt .py .js .ts .tsx .rs .json .css ...`). Pass FULL paths.
- `--labels`: a short name per option, in the order of `--options`.
- `--summaries`: one plain line per option saying what it means for the person ("Loads faster, but the list is not sorted").
  Required for text and code options; optional for pages and pictures.
- The answer is one JSON line like ask: `{"fork_id", "chosen": index or null, "note", "action", "warnings": [...]}`.
  - `"picked"`: use option `chosen` (0 = the first file), apply the `note` if there is one, and say what you used.
  - `"none"`: none of these. Make a fresh set, different in kind, and call show again.
  - `"later"`: the person will pick later. Go on with your best guess, say so, and read the pick before you finish.
  - `"more"`: the person wants more options like the chosen one. Make a new set close to option `chosen` and call show again.
  - `"further"`: keep the chosen one but push it bolder. Make new options that take option `chosen` further and call show again.
  - `warnings`: mention each one to the person in a line; they never stop you. `push_apart` (when there) names the pairs that
    looked alike and the axes nobody used: make the next set that far apart.

**Variations are as far apart as directions.** "Five background variations" means five that a person tells apart at a glance, not
five tints of one idea. Spread them across named axes: light to dark, quiet to loud, flat to textured, warm to cool, every one still
true to what was asked, and make one clearly bolder than the rest (the one that goes further than the person would have dared). Before
you show page variations, check them (no window, about 1 second):
```
ghost-fork spread --options /tmp/ghost-fork-<something>/a.html /tmp/ghost-fork-<something>/b.html ... [--labels "Soft grid" ...]
```
`far_apart: false` names the pairs that look nearly the same at card size and the axes not used yet (`advice`): push those apart,
then run spread again. It is advice, never a block: show whatever you decide to show.

## 3. Ask
```
ghost-fork ask --project "<project>" --build "<build>" \
  --question "<what this decides, one plain line>" \
  --options /tmp/ghost-fork-<something>/a.html /tmp/ghost-fork-<something>/b.html [--usual 1] \
  --choices "Dark dashboard,Light cards"
```
`--choices` gives each option a short name of what it is, in the order of `--options`; it shows under its card. Always pass it.
When the choice is about ONE section of the page (subscriptions, taxes), add `--section "#subs"` (a CSS selector): each option is drawn
framed on that section wherever it sits on the page. Never move the section to the top to make it show. The selector must be on every
option's page: if it is not (or is not valid CSS) the answer is an `error` that names the options it missed, and nothing is shown.
`<project>` is `$GHOST_PROJECT` if it is set, otherwise the base name of the folder the session started in.
The command can wait several minutes for the person, so run it with a long timeout (600000 ms).
It prints one JSON line with `action`, `chosen` (0 = the first file you listed), `chosen_path`, `fork_id`, `why`, and sometimes
`note`. Keep the `fork_id`.

Follow the answer:
- `act`: Ghost Intel is confident and showed nothing. Use `chosen_path`. Say that you acted on Ghost Intel and give the fork_id.
- `asked`: the person picked. Use `chosen_path`. If `why` carries a WARNING, still use the pick and mention the warning.
- `none`: they rejected every option. Make a fresh set that is different in kind, not a tweak, and ask again.
- `error`: nothing was learned. Tell the person, decide it yourself and say so. Do not retry in a loop.
- `away`: the person is away or pressed Decide later. Go on with `chosen_path` (a guess, `unsure`: say so in your notes). Before you finish, and on later asks, run `ghost-fork later --fork-id <the away answer's fork_id>` (keep that id; picks go only to the agent that asked): apply every pick with `change: true`.
  An `away` answer to `--card approve` has no pick (`pick` is null): nothing is approved. Do not do that step until `ghost-fork later` returns the person's own `pick`.

The note: every picker shows "Add a note" (Tab). When the answer carries `"note"`, the person said "this one, but...". Apply that
tweak to the chosen option BEFORE you go on, and say what you changed. The note is a design tweak only.

## 3b. Loop back: show the result of every note or change
After you apply a note, a refine pick, or any change the person asked for, show them the result:
```
ghost-fork loopback --project "<project>" --build "<build>" --item "<what was asked>" \
  --question "<what you changed, one line>" --after <screenshot, page file or http://127.0.0.1:PORT/> [--before <screenshot>]
```
Leave out `--before` to use the option the person picked with the note; the `loop_back` line already names it. Run the `loop_back`
line as given: it carries `--build`, which is how `finish` collects a loop-back the person left on Decide later.
`closed: true` ("Looks good") closes that item. "Not yet" comes back with a `note`: apply it and loop back again (`round` counts).

Show the scope the person is working on. Working on ONE section (the hero, pricing): add `--section "#pricing"` (a CSS selector, or an
anchor id as `#id`) and the before and after show that section at the card's full width, readable. After the person picked a section
on the `satisfied` card, loopback with `--build` frames it by itself, for the first `--item` looped back after that pick only: it
stops when that item closes, when another item or a newer pick comes, and without `--build`. Pass `--whole` when the change was to
the whole page (a background through the page). When the section looks the same before and after, the whole page is shown
(`section_fallback`). Working on the whole page: leave `--section` out; the page is shown at full width and the card scrolls
through it (O opens it in the browser). A selector that is not on the page falls back to the whole page. `refine` takes `--section`
too; without it, a variant whose change sits inside one section is framed on that section by itself.

## When each window fits in a normal build

Every ask opens a solid card window (never the old see-through picker). Use them at these moments:
- a look choice (layout, copy, colors, a whole new look): `ask --options` (the large taste window, real pictures of each page)
- after you apply a note, a refine pick or any change the person asked for: `ghost-fork loopback` (see 3b)
- before you say done: `satisfied` (it ends on "Looks good, ship it"), then `--card ship` for the release itself
- after changing a page that already existed: `--card compare` with before and after screenshots
- after a flow is built (sign up, checkout): `ghost-fork review --steps <screenshots folder>`
- a naming choice: `--card rename`; a risky step (delete, migrate, send, pay): `--card approve`
- a failed check with someone to hand it to: `--card assign --to "..."`

## Cards (yes or no, rename, approve, hand it to someone)

For a decision that is not a look, ask with a card instead of drawing options:
`ghost-fork ask --card ship|rename|approve|compare|review|assign --project "<project>" --question "<what>"`
(assign needs `--to "Abdul,Fabian,team lead,model"`; compare takes `--before` and `--after` pictures; no `--options`, a word card's choices are words). Act on `"pick"` in the answer;
`"action": "act"` means the brain answered alone (never on an approve card: only the person answers it). Full flags: docs/agent-protocol.md, section Cards.

## 4. Before you say the build is done: check, ask, refine
1. One self check, right after the last pick: check your own result against every pick and note of this build (a headless
   screenshot at desktop width that you read yourself, or the app on 127.0.0.1) and fix only what does not match a pick or a
   note, and anything that still looks unfinished. Never show the person a page you have not looked at.
2. Then the finish card. Run the app (e.g. `python3 -I -u -m http.server 0 --bind 127.0.0.1` in the project folder, in the background). Replace PORT with the printed port:
   ```
   ghost-fork satisfied --project "<project>" --build "<build>" --current http://127.0.0.1:PORT/ \
     --section "Spending=#spending" --section "Taxes=#taxes" --section "Subscriptions=#subs"
   ```
   (`--current` also takes the page file.) Stop that server once the card is answered. This is the final review: the whole page plus up to 3 main sections (name = CSS
   selector), each card framed on its section, with "Looks good, ship it" and "Keep refining".
   `done` = go to step 5. `refine` with `section` = the person picked that part to change: apply their `note` to it, then run
   refine rounds on that section (`refine --section "<its selector>"`; the answer's `section_selector`), and loop back on it.
   `refine` without `section` = refine rounds on the page as a whole.
3. A refine round: make up to 4 variants of the CURRENT page, each ONE concrete change a person might ask for next: an add-on
   (a summary line, a due-date banner), a removal, a wording change, a layout change. Each variant is the whole current page with
   that one change, saved as its own file, with a short label that says WHAT the change is and WHY you propose it, in a few words:
   "Monthly / Yearly switch: yearly billing is an easy upsell", not just "Add: a Monthly / Yearly switch". The card shows the label,
   and the why is what Ghost Intel learns his intent from. Keep it under about 15 words; no sentences, no chat.
   ```
   ghost-fork refine --project "<project>" --build "<build>" --current http://127.0.0.1:PORT/ \
     --options /tmp/ghost-refine-1/a.html /tmp/ghost-refine-1/b.html \
     --labels "Due-date banner: late invoices get seen first" "Remove the intro line: the headline already says it"
   ```
   The picker shows each variant framed on its change, with "This is it", "None of these", the note, and a strip of the picks of
   earlier rounds. Pages that link stylesheets, images or script files from the running app work when `--current` is the printed address;
   data the page fetches with JavaScript (a CSV, a JSON file) does not load in the picker, so put the data inline in each variant.
   - `asked`: apply that change (and its note) to the PROJECT, reload, and run the next round from the new current page.
   - `none`: make different changes and run the round again.
   - `done` ("This is it"): the build is finished. At most 6 rounds; the 7th answers `done` with `capped`.
4. Refine later: when the person says "refine this page with Ghost Intel" on a build that already exists, start at step 3 with
   a new `--build` name (or the old one to continue its rounds).

## 5. The finish line
```
ghost-fork finish --project "<project>" --build "<build>"
```
End your report with its `line`, word for word, for example
"Ghost Intel: build done. 6 choices asked, 2 decided from your intent page, review passed after 2 refine rounds. Used from your
memory: S13 (dashboards open with a casual, personal briefing kept to one short line), S22 (page backgrounds are creative and
innovative)."
The lines it names come from what was recorded (the forks the plan settled, and the cards whose guess rested on a line the person
then picked; a line the person picked against on a card is never named), never from what you said: pass `--build` to every card, and for a new page or app start with `ghost-fork plan`
(step 1).

## Is it a fork?
Yes: how something looks, reads, feels or is organised, in any kind of work (the kinds in step 1, ads, copy, code structure,
file layout), when the person has not already said.
No: the person asked for it directly (do it, rule a), one option is simply broken, a firm line of this project already settles
it, or it is a technical choice the person never sees (a library, a data shape). Decide those yourself.

## Undo
Only after an `act`, when the person says they did not want it:
```
ghost-fork undo --fork-id <id> [--correct <number>]
```
`--correct` is the option they wanted (0 = the first file). Never undo an `asked` fork.
