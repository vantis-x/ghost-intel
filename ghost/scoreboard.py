"""The scoreboard: how many corrections a person still types after a build. The honest measure of Ghost Intel.

Why (agreed 2026-12-11): Ghost Intel exists to end the loop of "build, look, type corrections, repeat" ("I'd still have to go back
and keep changing in a loop until I like it"). How often the brain guessed a pick is not the point; the number of change requests
typed AFTER the build is. That number is also the only one a public chart may show, so it comes from real use, counted here.

Per build (from the state folder: builds/<build>.json, forks.jsonl, and prompt-times.jsonl written by hooks/prompt-nudge.sh):
  forks asked            fork rows of the build that a person answered (not refine rounds, not ones the brain decided alone)
  refine rounds          rounds of "change this part" on the real page
  corrections after      messages the person typed in this project AFTER the build ended (the "build done" line or a satisfied
                         pick) and before the next build started, that ask for a change. Questions, new features, approvals and
                         chores ("run the tests") are not corrections.
  minutes to satisfied   from the prompt that started the build to the "This is it" / "Looks good, ship it" that ended it

The "before" baseline: the same kind of count from this project's Claude Code sessions that ran WITHOUT Ghost Intel (sessions the
prompt hook never saw). There a build is "the first file the agent wrote", and every change request after it counts.

Where messages come from: Claude Code's own session files (~/.claude/projects/*/<session>.jsonl, or $CLAUDE_CONFIG_DIR/projects),
READ ONLY. Each message is classified in memory by plain rules (classify below, no model call) and dropped at once: nothing here
writes a file, and no message text is kept or printed, only counts and times. Nothing leaves the machine: this module imports no
networking library and starts no process.
"""
import argparse, json, os, re, statistics, sys, time
from datetime import datetime, timezone

from ghost import memory

PROMPT_TIMES = "prompt-times.jsonl"
PROMPT_TIMES_OLD = "prompt-times.1.jsonl"     # the hook moves the file here once it passes 1 MB (about 12,000 rows), so two files at most
# How good the rules are, measured ONCE on 120 messages a separate agent wrote without seeing them (tests/test_scoreboard.py pins it).
# Wrong both ways: some corrections are missed, some chores are counted. Any public chart of this count must say so.
MEASURED = {"set": "blind, 120 messages", "caught": [55, 60], "false_alarms": [3, 60]}
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
_SKIP_PREFIX = ("<command-", "<local-command", "<system-reminder", "<task-notification", "<bash-", "caveat:", "[request interrupted")

# ---- the classifier: plain rules, whole words only. Order of weight: correction > feature > question > approval > other.
_W = lambda *alts: re.compile(r"\b(?:%s)\b" % "|".join(alts))
_LEAD = re.compile(r"^(?:(?:ok(?:ay)?|hmm+|um+|so|and|but|also|actually|now|then|next|just|please|pls|yeah|yes|great|nice|cool|"
                   r"can you|could you|would you|will you|can we|could we|let'?s|i want(?: you)? to|i'?d like(?: you)? to|"
                   r"i would like(?: you)? to|go ahead and|try to)\b[\s,]*)+")
_STYLE = (r"padding|margins?|space|spacing|gaps?|whitespace|room|breathing room|shadows?|borders?|contrast|weight|radius|"
          r"rounding|rounded|emphasis|color|colou?r|saturation|motion|animation|blur|opacity|line height|letter ?spacing")
# STRONG: the verb alone says "change what you built" ("undo that", "swap the two columns").
_STRONG_VERB = _W(r"swap", r"shrink", r"enlarge", r"tweak", r"align", r"cent(?:er|re)", r"darken", r"lighten", r"bump", r"tone (?:it )?down",
                  r"revert", r"undo", r"redo", r"tighten", r"loosen", r"resize", r"recolou?r", r"restyle", r"rework", r"redesign",
                  r"reorder", r"space out", r"(?:left|right|top|bottom)[- ]align", r"widen", r"narrow", r"soften", r"brighten", r"unbold",
                  r"italici[sz]e", r"nudge", r"go back", r"bring back", r"bring (?:it|them|that|the \w+) back", r"get rid of")
# WEAK: these also start chores and setup steps ("make sure the tests pass", "use supabase for auth", "put it on github"), so they
# count only when the same clause names a part of the page or a look word ("remove the footer", "use a serif").
_WEAK_VERB = _W(r"make", r"change", r"move", r"switch", r"use", r"fix", r"remove", r"delete", r"drop", r"hide", r"increase", r"decrease",
                r"reduce", r"adjust", r"turn", r"put", r"rename", r"replace", r"round", r"simplify", r"shorten", r"lengthen", r"flip",
                r"stack", r"bold", r"lower", r"raise", r"try", r"kill")
_NEW_THING = re.compile(r"^make (?:a|an|another) (?:new )?(?:page|screen|section|feature|tab|view|app|component|endpoint|form)\b|"
                        r"^make (?:a|an|another) new\b")
_CHANGE_ANYWHERE = [
    _W(r"smaller", r"bigger", r"larger", r"wider", r"narrower", r"darker", r"lighter", r"brighter", r"bolder", r"thinner",
       r"thicker", r"taller", r"shorter", r"tighter", r"looser", r"softer", r"calmer", r"louder", r"quieter", r"denser", r"airier",
       r"cleaner", r"simpler", r"subtler", r"sharper", r"rounder"),
    re.compile(r"\btoo (?!please|pls|thanks|thank|bad|late|early|soon)\w+"),
    _W(r"should (?:be (?!fine|ok|okay|good|done|ready|working|enough)|look|feel|say|read|go|sit|match)", r"needs? to (?:be|look|feel|say|match)", r"needs? (?:more|less)",
       r"not quite", r"(?:does ?n[o']?t|do ?n[o']?t|is ?n[o']?t|are ?n[o']?t) (?:look|feel|seem|match|fit|line up|work|working)",
       r"not working", r"broken", r"(?:i )?(?:do ?n[o']?t|don'?t) like", r"i hate", r"ugly", r"(?:looks?|feels?|is|seems?) (?:off|wrong|weird|bad|cramped|busy|cluttered)",
       r"wrong (?:colou?r|font|size|place|spot)", r"hard to read", r"can'?t (?:see|read)", r"put (?:it|them) back"),
    re.compile(r"\b(?:more|less)\s+(?:\w+\s+)?(?:%s|rounded|bold|space|contrast|subtle|muted|vivid|compact|airy|playful|serious)\b" % _STYLE),
    re.compile(r"^(?:is|are) (?:the )?[\w ]+ (?:is |are )?(?:off|wrong|broken)\b"),
    # a complaint about how it looks or behaves, with no change verb: "the logo looks squished", "not a fan of the purple"
    _W(r"blurry", r"pixelated", r"clash(?:es|ing)?", r"squished", r"stretched", r"cramped", r"crowded", r"cluttered", r"busy",
       r"overlap(?:s|ping)?", r"cut off", r"clipped", r"overflow(?:s|ing)?", r"misaligned", r"off[- ]cent(?:er|re)(?:ed)?", r"uneven",
       r"inconsistent", r"invisible", r"unreadable", r"illegible", r"washed out", r"muddy", r"harsh", r"boring", r"bland", r"generic",
       r"dull", r"salesy", r"cheesy", r"weird", r"odd", r"janky", r"jumpy", r"laggy", r"sluggish", r"awkward", r"wrapping",
       r"a bit much", r"(?:way )?too much", r"not a fan", r"i (?:preferred|prefer|liked) the (?:old|first|previous|other|last|original)",
       r"i'?d rather", r"still (?:too|not|looks|feels|wrong|broken)", r"not (?:right|great|good|there)"),
    re.compile(r"\bshould (?!i\b|we\b|you\b|be (?:fine|ok|okay|good|done|ready|working|enough|it)\b|work\b|pass\b)\w+"),
    _W( r"dial (?:it |that |this )?(?:back|down|up)", r"punch (?:it |that |this )?up", r"clean (?:it |that |this )?up",
       r"polish", r"tidy", r"spice (?:it |that |this )?up", r"scale (?:it |that |this )?(?:down|up)", r"pull (?:it |that |this )?back",
       r"line (?:them |it )?up", r"give (?:it|them|the \w+(?: \w+)?) (?:some|more|less|a bit)"),
]
_ADD_STYLE = re.compile(r"^add (?:(?:a bit|a little|some|more|extra|less|a touch)(?: of)? )*(?:more )?(?:%s)\b|^add (?:a bit|a little|some) more\b" % _STYLE)
_FEATURE_START = re.compile(r"^(?:add|build|create|implement|set up|setup|(?:wire|hook) (?:it |this |that )?up|integrate|support|"
                            r"make (?:a|an|another) )\b")
_FEATURE_ANY = _W(r"collapsible", r"sortable", r"searchable", r"filterable", r"draggable", r"editable", r"resizable", r"exportable",
                  r"new (?:page|screen|section|feature|tab|view|endpoint|component|form)", r"also add", r"(?:we )?(?:also )?need (?:a|an)",
                  r"work on [\w ]+ next")
_CHORE = re.compile(r"^(?:commit|push|deploy|merge|open (?:the |a )?pr|run|install|continue|keep going|carry on|write (?:the )?tests?|"
                    r"test (?:it|this)|ship|make sure|ensure|double[- ]?check|check|verify|remember|don'?t forget|keep (?:it|that|this|going|in mind)|"
                    r"(?:put|push|upload|deploy) (?:it|this|that|everything) (?:on|to|up on|in)|stop|pause|wait|hold on)\b")
# the parts of a built page or app. A plain statement about one of them, typed after the build, that is not praise, a question, a
# new feature or a chore, is a remark on how it came out: "the shadows look dated", "the dates show in the wrong format".
_PART_NAMED = _W(r"header", r"nav(?:bar|igation)?", r"menu", r"footer", r"sidebar", r"hero", r"banner", r"buttons?", r"links?", r"logo",
           r"fonts?", r"type", r"text", r"copy", r"titles?", r"headlines?", r"headings?", r"taglines?", r"labels?", r"images?", r"photos?",
           r"icons?", r"cards?", r"charts?", r"graphs?", r"legend", r"axis", r"tables?", r"rows?", r"columns?", r"grid", r"lists?", r"pages?",
           r"screens?", r"sections?", r"modal", r"dialog", r"popup", r"tooltip", r"forms?", r"inputs?", r"fields?", r"dropdown", r"tabs?",
           r"layout", r"spacing", r"padding", r"margins?", r"gaps?", r"background", r"borders?", r"shadows?", r"corners?", r"gradient",
           r"colou?rs?", r"palette", r"theme", r"dark mode", r"light mode", r"animations?", r"transitions?", r"hover", r"loader", r"spinner",
           r"empty state", r"dates?", r"numbers?", r"prices?", r"pricing", r"badges?", r"avatar", r"search", r"toggle", r"checkbox",
           r"slider", r"carousel", r"cta", r"mobile", r"desktop", r"(?:first|second|third|last|other|old|previous|original) (?:one|option|version)",
           r"red", r"orange", r"yellow", r"green", r"teal", r"blue", r"purple", r"pink", r"grey", r"gray", r"black", r"white")
_PART = re.compile(_PART_NAMED.pattern + r"|\b(?:it|this|that)\b")
_LOOK = re.compile(r"\b(?:%s|serif|sans|bold|italic|rounded|outlined|filled|darker|lighter|bigger|smaller|wider|narrower|full width|"
                   r"two columns?|three columns?|left|right|cent(?:er|re)d?|above|below|top|bottom|instead)\b" % _STYLE)
_QUESTION_START = re.compile(r"^(?:why|what|how|where|when|which|who|whose|is|are|does|do|did|can|could|should|will|would|has|have|"
                             r"explain|tell me|show me|give me|let me see|walk me)\b")
_APPROVAL = _W(r"looks? (?:good|great|nice|perfect|right|amazing)", r"lgtm", r"i (?:really )?like (?:it|this|that)",
               r"(?:that'?s|this is|it'?s) (?:way |much |a lot |so )?better", r"much better", r"way better",
               r"that'?s (?:all|everything|fine|ok|okay|good)", r"(?:it'?s|it is|all|looks) fine", r"all good", r"no problem", r"no worries",
               r"(?:it|that|this) should be (?:fine|ok|okay|good)", r"perfect", r"love (?:it|this)", r"great", r"nice",
               r"awesome", r"ship it", r"this is it", r"that'?s it", r"good to go", r"works", r"thanks?", r"thank you", r"yes", r"yep",
               r"yeah", r"ok(?:ay)?", r"sounds good", r"done", r"approved?")


def _clauses(text):
    """Split a message into short clauses, keeping whether each ended in a question mark."""
    out = []
    for m in re.finditer(r"[^.!?\n;]+[.!?\n;]*", text):
        part = m.group(0)
        q = "?" in part
        body = re.sub(r"[^\w' -]+", " ", part.replace(",", " , ")).strip()
        for bit in re.split(r"\s*,\s*|\s+but\s+|\s+and then\s+", body):
            bit = re.sub(r"\s+", " ", bit).strip(" '")
            if bit:
                out.append((bit, q))
        if out:
            out[-1] = (out[-1][0], q)
    return out


def _clause_kind(c, q):
    core = _LEAD.sub("", c).strip()
    if not core:
        return "approval" if _APPROVAL.search(c) else "other"
    if _NEW_THING.search(core):
        return "feature"
    if _ADD_STYLE.search(core):
        return "correction"
    if _FEATURE_START.search(core) or _FEATURE_ANY.search(c):
        return "feature"
    if _CHORE.match(core):
        return "other"
    starts_change = bool(_STRONG_VERB.match(core)) or (bool(_WEAK_VERB.match(core)) and bool(_PART_NAMED.search(core) or _LOOK.search(core))
                                                        and not re.match(r"(?:use case|turn on|try again|lower case|move on|moving on)\b", core))
    if starts_change or any(p.search(core) for p in _CHANGE_ANYWHERE) or (core.startswith("what if") and _CHANGE_ANYWHERE[0].search(core)):
        if re.match(r"^(?:what|how|where|which|who) ", core) and not core.startswith("what if"):
            return "question"            # "what font is this?" asks; "what if it were smaller?" asks for a change
        return "correction"
    if q or _QUESTION_START.match(core):
        return "question"
    if _APPROVAL.search(c):
        return "approval"
    if _PART.search(core) and not re.match(r"^(?:i'?m|i am|i'?ll|i will|brb|here'?s|here is|fyi)\b", core):
        return "remark"
    return "other"


def classify(text):
    """correction | feature | question | approval | other, for one typed message. Plain rules, no model."""
    if not isinstance(text, str):
        return "other"
    t = text.strip().lower().replace("’", "'")
    if not t or t.startswith(_SKIP_PREFIX):
        return "other"
    kinds = {_clause_kind(c, q) for c, q in _clauses(t)}
    if "remark" in kinds:
        kinds.discard("remark")
        kinds.add("correction" if not kinds & {"approval", "feature", "question"} else "other")
    for k in ("correction", "feature", "question", "approval"):
        if k in kinds:
            return k
    return "other"


def is_correction(text):
    return classify(text) == "correction"


# ---- reading
def sessions_root():
    base = os.environ.get("CLAUDE_CONFIG_DIR", "").strip() or os.path.join("~", ".claude")
    return os.path.join(os.path.expanduser(base), "projects")


def _epoch(stamp):
    if isinstance(stamp, (int, float)) and not isinstance(stamp, bool):
        return float(stamp)
    if not isinstance(stamp, str):
        return None
    try:
        d = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def _jsonl(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


_REMINDER = re.compile(r"^\s*<system-reminder>.*?</system-reminder>\s*", re.S | re.I)


def _typed(text):
    """text without leading system-reminder blocks; None when nothing a person typed is left (commands, task notices, reminders)."""
    while True:
        m = _REMINDER.match(text)
        if not m:
            break
        text = text[m.end():]
    t = text.strip().lower().replace("’", "'")
    return None if not t or t.startswith(_SKIP_PREFIX) else text


def _user_text(row):
    """The text a person typed, or None for anything else (tool results, meta rows, side agents, commands, task notices)."""
    if row.get("type") != "user" or row.get("isMeta") or row.get("isSidechain"):
        return None
    c = (row.get("message") or {}).get("content") if isinstance(row.get("message"), dict) else None
    if isinstance(c, str):
        return _typed(c)
    if isinstance(c, list):
        if any(isinstance(p, dict) and p.get("type") == "tool_result" for p in c):
            return None
        parts = [_typed(p["text"]) for p in c if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str)]
        parts = [x for x in parts if x]
        return "\n".join(parts) if parts else None
    return None


def _wrote_file(row):
    if row.get("type") != "assistant" or row.get("isSidechain") or not isinstance(row.get("message"), dict):
        return False
    c = row["message"].get("content")
    return isinstance(c, list) and any(isinstance(p, dict) and p.get("type") == "tool_use" and p.get("name") in EDIT_TOOLS for p in c)


def _hint(name):
    return re.sub(r"[^A-Za-z0-9]", "-", str(name))


def read_session(path):
    """One session file, reduced at once to (session id, project, [(time, kind)], [times a file was written], (first, last time)). No text survives."""
    sid = os.path.basename(path)[:-len(".jsonl")]
    cwd, msgs, edits, seen = None, [], [], []
    for row in _jsonl(path):
        if cwd is None and isinstance(row.get("cwd"), str):
            cwd = row["cwd"]
        t = _epoch(row.get("timestamp"))
        if t is None:
            continue
        seen.append(t)
        text = _user_text(row)
        if text is not None:
            msgs.append((t, classify(text)))          # the text goes no further than this line
        elif _wrote_file(row):
            edits.append(t)
    project = os.path.basename(cwd.rstrip("/")) if cwd else None
    return sid, project, sorted(msgs), sorted(edits), (min(seen), max(seen)) if seen else None


def sessions(root, project=None, owner=None):
    """Every top-level session file under root (side-agent files in nested folders are skipped), as read_session tuples.
    owner maps session id -> the project the prompt hook recorded; it wins over the folder name (GHOST_PROJECT)."""
    owner = owner or {}
    try:
        dirs = sorted(os.listdir(root))
    except OSError:
        return
    for d in dirs:
        full = os.path.join(root, d)
        if not os.path.isdir(full):
            continue
        try:
            names = sorted(os.listdir(full))
        except OSError:
            continue
        for n in names:
            if not n.endswith(".jsonl"):
                continue
            sid = n[:-len(".jsonl")]
            if project is not None and not memory.same_project(owner.get(sid), project) and not d.endswith("-" + _hint(project)):
                continue                                       # cheap skip: neither the hook nor the folder name points here
            sid, proj, msgs, edits, span = read_session(os.path.join(full, n))
            proj = owner.get(sid, proj)
            if project is None or memory.same_project(proj, project):
                yield {"session": sid, "project": proj, "messages": msgs, "edits": edits, "span": span}


# ---- builds
def _builds(state_dir, rows=()):
    """Build records. One written without "project" (a "Refine later" build) takes it from its forks.jsonl rows."""
    fork_project = {}
    for r in rows:
        if r.get("event") == "fork" and r.get("build") and r.get("project"):
            fork_project.setdefault(r["build"], r["project"])
    out = []
    folder = os.path.join(state_dir, "builds")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for n in names:
        if n.endswith(".json"):
            rec = _json(os.path.join(folder, n))
            if rec:
                rec["_key"] = n[:-len(".json")]
                rec["project"] = rec.get("project") or fork_project.get(rec["_key"]) or fork_project.get(rec.get("build"))
                if rec["project"]:
                    out.append(rec)
    return out


def _ended(rec):
    """(satisfied, satisfied_at, ended_at). Whichever answer came LAST decides satisfied (same rule as builds.finish)."""
    events = sorted([(c.get("at") or 0, 0, i, c.get("action")) for i, c in enumerate(rec.get("checks") or []) if isinstance(c, dict)] +
                    [(r.get("at") or 0, 1, i, r.get("action")) for i, r in enumerate(rec.get("rounds") or []) if isinstance(r, dict)])
    sat = bool(events) and events[-1][3] == "done"
    sat_at = events[-1][0] if sat else None
    fin = (rec.get("finished") or {}).get("at") if isinstance(rec.get("finished"), dict) else None
    if fin and events and max(e[0] for e in events) > fin:
        fin = None                       # a continued build: that finish is from an earlier round
    ends = [t for t in (sat_at, fin) if t]
    return sat, sat_at, (min(ends) if ends else None)


def _start(rec, forks):
    ts = [t for t in [(rec.get("plan") or {}).get("made")] + [f.get("ts") for f in forks] +
          [r.get("at") for r in rec.get("rounds") or [] if isinstance(r, dict)] +
          [c.get("at") for c in rec.get("checks") or [] if isinstance(c, dict)] if isinstance(t, (int, float))]
    return min(ts) if ts else None


PROMPT_LOOKBACK = 3600      # a build's first prompt is looked for at most this many seconds before its plan


def _owner_session(start, sess):
    """The session a build ran in: of the sessions that were active at its start, the one whose latest typed message before it is the
    newest (the prompt that asked for it). None when no session can be told apart (then every session of the project is pooled)."""
    best, best_t = None, None
    for x in sess:
        if start is None or not x["span"] or x["span"][1] < start:
            continue
        before = [t for t, _ in x["messages"] if t <= start]
        if before and (best_t is None or before[-1] > best_t):
            best, best_t = x, before[-1]
    return best


def score(state_dir, sessions_dir=None, project=None, with_baseline=True):
    """The whole scoreboard as a dict (counts and times only). Reads; never writes."""
    sessions_dir = os.path.expanduser(sessions_dir) if sessions_dir else sessions_root()
    rows = list(_jsonl(os.path.join(state_dir, "forks.jsonl")))
    times = [r for f in (PROMPT_TIMES_OLD, PROMPT_TIMES) for r in _jsonl(os.path.join(state_dir, f)) if isinstance(r.get("ts"), (int, float))]
    owner = {r.get("session"): r.get("project") for r in times if r.get("session") and r.get("project")}
    recs = [r for r in _builds(state_dir, rows) if project is None or memory.same_project(r.get("project"), project)]
    names = sorted({memory.safe_name(r["project"]): r["project"] for r in reversed(recs)}.values())     # one row per project
    board = {"projects": [], "made": time.time(), "classifier": "plain rules (ghost/scoreboard.py classify), no model", "measured": MEASURED}
    for p in names:
        sess = list(sessions(sessions_dir, p, owner))
        allmsgs = sorted(m for s in sess for m in s["messages"])
        mine = sorted(([r, [f for f in rows if f.get("event") == "fork" and memory.same_project(f.get("project"), p) and f.get("build") == r["_key"]]]
                       for r in recs if memory.same_project(r["project"], p)), key=lambda x: _start(*x) or 0)
        starts = [_start(*x) for x in mine]
        homes = [_owner_session(st_, sess) for st_ in starts]       # the session each build ran in (None: unknown)
        out = []
        for i, (rec, forks) in enumerate(mine):
            start, home = starts[i], homes[i]
            msgs = home["messages"] if home else allmsgs
            hook = {r["ts"] for r in times if memory.same_project(r.get("project"), p) and (home is None or r.get("session") == home["session"])}
            prompts = sorted(hook | {t for t, _ in msgs})
            first = max((t for t in prompts if start is not None and start - PROMPT_LOOKBACK <= t <= start), default=None)
            sat, sat_at, end = _ended(rec)
            # the next build of the SAME session (a build in another terminal does not end this one's corrections)
            nxt = min((s for j, s in enumerate(starts) if j != i and s is not None and end is not None and s > end and
                       (home is None or homes[j] is None or homes[j] is home)), default=None)
            if nxt is not None:                               # the next build starts at the prompt that asked for it
                nxt = max((t for t in prompts if end < t <= nxt), default=nxt)
            corr = None
            if end is not None and sess:
                corr = sum(1 for t, k in msgs if k == "correction" and end < t and (nxt is None or t < nxt))
            base = first if first is not None else start
            normal = [f for f in forks if not f.get("refine")]
            out.append({
                "build": rec.get("build") or rec["_key"],
                "started": start, "first_prompt": first, "first_prompt_from": "prompt" if first is not None else "build",
                "forks_asked": sum(1 for f in normal if f.get("action") in ("asked", "none")),
                "forks_acted": sum(1 for f in normal if f.get("action") == "act"),
                "refine_rounds": len([r for r in rec.get("rounds") or [] if isinstance(r, dict)]),
                "satisfied": sat, "ended": end,
                "minutes_to_satisfied": round((sat_at - base) / 60.0, 1) if sat and base is not None else None,
                "corrections_after": corr,
            })
        entry = {"project": p, "builds": out, "session_files": len(sess)}
        if with_baseline:
            # never "before": a session the hook saw, or one that was active while a build ran (Ghost Intel ran there even if the
            # hook kept no time row: before lane 13, after a log rotation, or with GHOST_TRIGGER=off)
            spans = [(b["first_prompt"] if b["first_prompt"] is not None else b["started"], b["ended"] or float("inf")) for b in out
                     if b["started"] is not None]
            plain = [x for x in sess if x["session"] not in owner and
                     not (x["span"] and any(x["span"][0] <= z and a <= x["span"][1] for a, z in spans))]
            entry["before"] = baseline(sessions_dir, p, set(owner), _read=plain)
        board["projects"].append(entry)
    return board


def baseline(sessions_dir, project, ghost_sessions, _read=None):
    """The "before" numbers: this project's sessions the Ghost Intel hook never saw. In each, the build is the first file the agent
    wrote; every change request typed after it is a correction. Sessions that wrote no file are not builds and are left out."""
    sess = _read if _read is not None else [s for s in sessions(sessions_dir, project) if s["session"] not in ghost_sessions]
    corrections, minutes = [], []
    for s in sess:
        if not s["edits"] or not s["messages"]:
            continue
        built = s["edits"][0]
        after = [t for t, k in s["messages"] if k == "correction" and t > built]
        corrections.append(len(after))
        minutes.append(round(((after[-1] if after else built) - s["messages"][0][0]) / 60.0, 1))
    return {"sessions": len(corrections), "corrections": corrections, "minutes_to_last_correction": minutes}


# ---- printing
def _n(x, word):
    return "%s %s%s" % (x, word, "" if x == 1 else "s")


def render(board):
    if not board["projects"]:
        return "No builds yet. A build is counted once ghost-fork plan has run for it."
    lines = []
    for p in board["projects"]:
        lines.append("%s" % p["project"])
        for b in p["builds"]:
            corr = "corrections after: unknown (no session files)" if b["corrections_after"] is None and b["ended"] is not None else (
                "not ended yet" if b["corrections_after"] is None else _n(b["corrections_after"], "correction") + " after")
            mins = ("%g min to satisfied%s" % (b["minutes_to_satisfied"], "" if b["first_prompt_from"] == "prompt" else " (from the plan)")
                    if b["minutes_to_satisfied"] is not None else "not satisfied yet")
            lines.append("  %s: %s, %s, %s, %s" % (b["build"], _n(b["forks_asked"], "fork") + " asked",
                                                   _n(b["refine_rounds"], "refine round"), corr, mins))
        bf = p.get("before")
        if bf is not None:
            if bf["sessions"]:
                lines.append("  before (sessions without Ghost Intel): %s, median %g corrections, median %g min to the last one" % (
                    _n(bf["sessions"], "build session"), statistics.median(bf["corrections"]), statistics.median(bf["minutes_to_last_correction"])))
            else:
                lines.append("  before: no session files without Ghost Intel for this project")
    m = MEASURED
    lines.append("Corrections are counted by plain rules on this machine, no message text stored or printed. Approximate, wrong both ways: "
                 "on a %s set they caught %d of %d corrections and counted %d of %d other messages." % (
                     m["set"].split(",")[0], m["caught"][0], m["caught"][1], m["false_alarms"][0], m["false_alarms"][1]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ghost-score", description="Corrections typed after each build, per project. Read only.")
    ap.add_argument("--project", help="one project (default: all)")
    ap.add_argument("--state", help="the Ghost Intel state folder (default: GHOST_STATE or ~/.vantis/ghost_state)")
    ap.add_argument("--sessions", help="Claude Code's session folder (default: $CLAUDE_CONFIG_DIR/projects or ~/.claude/projects)")
    ap.add_argument("--json", action="store_true", help="print the numbers as JSON")
    ap.add_argument("--no-before", action="store_true", help="skip the baseline from sessions without Ghost Intel")
    a = ap.parse_args(argv)
    st = os.path.expanduser(a.state or os.environ.get("GHOST_STATE", "").strip() or os.path.join("~", ".vantis", "ghost_state"))
    board = score(st, a.sessions, a.project, with_baseline=not a.no_before)
    print(json.dumps(board, indent=1) if a.json else render(board))
    return 0


if __name__ == "__main__":
    sys.exit(main())
