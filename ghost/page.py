"""The one-page intent page a building agent reads at the start of a session.   bin/ghost-page print|write

print --project NAME [--state FOLDER]   the page (markdown) on stdout; its first line is the receipt when there are picks
write --project NAME [--state FOLDER]   the page saved to <state>/pages/<project>.md; prints that path
install --project NAME --agent claude|codex|gemini|cursor|all [--dir FOLDER] [--state FOLDER]
                                        the page written into that agent's own memory file, inside one marked block (ghost/adapters.py)
uninstall --agent ... [--dir FOLDER]    that block taken out again; nothing else in the file changes

Reads the sheet and the project lean (ghost/memory.py), changes neither, makes no model call.
The page never passes MAX_LINES lines or MAX_CHARS characters; the weakest intent lines leave first.
Lane 21d: sharper means more exact, not fewer words. A line prints as plain Claude's memory does: the rule, his own words when he gave
any, and the why ("- [motion] Buttons answer the pointer with a slight lift (his words: "slight hover animations"); why: ..."). A line
with a why or his words is never squeezed into a joined line. MAX_CHARS went 3500 -> 6000 to hold the why (12 sheet lines of about 300
characters plus 8 project lines still fit); the lines that fit this kind of project print first, and a line about ANOTHER kind of work
prints only when it is firm (a dashboard greeting line, one quiet pick, is noise on a landing page).
Lane 20c: the sheet keeps room per area, and the page prints at most memory.SHEET_MAX of its lines, the ones that fit this project's
kind of work first (memory.project_kind). "How the last ones ended" shows the newest finished builds, this project's first.
Lane 22a: test D's dashboard and app pages sorted their own kind first and cut to 12, so every landing-taught line was dropped, S29
"buttons ... slight hover animation" included, and he asked for hover in all three builds. Now a line holds on every kind of work unless
its `where` names a kind of page (memory.page_context), the lines are chosen by how much they matter to this build (weight: holds here,
he taught it, this project's own, his note or names this kind, rank), at most PAGE_SHEET_MAX (12 plus 25%), and the caps cut a
line about another kind of work or from one quiet pick before the recent builds' section. MAX_LINES and MAX_CHARS are unchanged.
"""
import argparse, json, os, re, sys, tempfile, unicodedata


from ghost import memory
from ghost.state import State

from ghost.fork import DEFAULT_STATE, state_folder   # one rule for --state / GHOST_STATE / default across fork, page and sleep
MAX_LINES = 40
MAX_CHARS = 6000              # lane 21d: was 3500; the why and his words are the sharp part, not padding (see the module docstring)
HEADER = ("These are this person's intent rules, learned from their picks.\n"
          "Follow the firm ones; when you use a line, say once in chat: \"Applied your intent: <line>\". Ask with ghost-fork where unsure or uncovered.")
EMPTY = "No intent lines yet."
EVERY, PROJECT = "## For every project", "## For this project"     # the user-level lines (the sheet) first, then this project's
AREAS = ("look", "layout", "words", "motion", "code", "structure", "other")   # a line's "area" tag (lane 19r); "other" prints no tag
RECEIPT = "Ghost Intel so far: asked you %d things, decided %d for you."
HISTORY = "## From your history (context)"
HISTORY_NOTE = "Background about how you have built things before, from your commits and notes. Not a rule and not a pick: ask where unsure."
HISTORY_MAX = memory.CTX_SHOW_MAX   # context lines shown, at most; they leave the page before any intent line
ENDED = "## How the last ones ended"
UNSURE = " (unsure)"          # marks a weak line: the headings say where a line holds, this says how sure it is


def clean(text, limit=None):
    """A memory line as the inside of ONE markdown list item: one line, no hidden characters, nothing that opens a block,
    a code span, a link, an image or an HTML tag."""
    t = " ".join(memory.as_text(text).split())                     # every kind of newline and tab becomes one space
    t = "".join(c for c in t if c == "‍" or not unicodedata.category(c).startswith("C"))    # keep the emoji joiner
    t = " ".join(t.split())[:limit or memory.LINE_MAX_CHARS].strip()
    t = re.sub(r"([\\`<\[\]])", r"\\\1", t)
    t = re.sub(r"^([#>+*=_~|-])", r"\\\1", t)                      # heading, quote, nested list, rule, fence, table
    return re.sub(r"^(\d+)([.)])(?=\s|$)", r"\1\\\2", t)           # numbered list


def _is_firm(line):
    return memory.is_firm(line)              # lane 21d: firm when earned (his note, or the same choice twice); see memory.is_firm


def _src(line):
    src = str(line.get("source") or "")
    return os.path.basename(src) if "/" in src else src


PAGE_SHEET_MAX = 15            # lane 22a: taught sheet lines that hold here the page prints, at most: memory.SHEET_MAX (12) plus 25%
NAMED_BOOST = 1.5              # lane 22a: a line whose `where` names this kind of page counts this much more than its rank says


def weight(kind, now, lean=False):
    """Lane 22a: how much a line matters to THIS build, as a sort key (bigger first). In order: it holds on this kind of work
    (memory.page_context); he taught it (firm, or lasting: his note or two picks, marked unsure while a pick goes against it); it is
    this project's own line; his note is behind it or its `where` names this kind of page; then its rank (strength, use and how
    recent), NAMED_BOOST more when it names this kind of page. Measured on test D (lane 22a tests): the kind of build a line was learned
    on is not in it (the hover line lost to every dashboard-taught line that way), and 'firm' is not either (one break would sink
    S1 'Build dashboards dark' below every noted line; rank already weighs its breaks)."""
    def key(l):
        here = lean or memory.contexts_meet(memory.page_context(l), kind)
        named = lean or bool(kind and memory.page_context(l) & set(kind))
        return (here, here and (memory.is_firm(l) or memory.lasting(l)), lean, named or bool(l.get("noted")),
                memory.rank(l, now) * (NAMED_BOOST if named else 1.0))
    return key


def _rows(lines, now, from_lean, keep=None, standing=False):
    """One dict per usable line, strongest first (a shaky line, mostly contradicted, goes after one never tested). keep(line) = how much
    it matters to this build (weight): when the page is over its caps, the least of it leaves first (lane 22a)."""
    keep = keep or weight(set(), now, from_lean)
    rows = [{"text": clean(l.get("text")), "firm": _is_firm(l), "lean": from_lean, "where": str(l.get("where") or ""),
             "stance": str(l.get("stance") or ""), "area": area(l),
             "why": clean(l.get("why"), memory.WHY_MAX_CHARS), "words": clean(l.get("words"), memory.WORDS_MAX_CHARS),
             "order": (not memory.is_shaky(l), memory.rank(l, now), memory.strength(l)),
             "keep": keep(l), "standing": standing}
            for l in lines]
    return sorted((r for r in rows if r["text"]), key=lambda r: r["order"], reverse=True)


MERGED_MAX_WORDS = 24          # a merged line is one line (lane 21d: was 12; sharper means more exact, not fewer words)
_LEAD = re.compile(r"^(you(?:'d| would)?\s+(?:go for|want|like|prefer|keep|use|cut|pick)\s+)", re.I)


def area(line):
    """The line's area tag when it is one of AREAS, else "" (an old line, or a tag this page does not know, prints as before)."""
    a = str(line.get("area") or "").strip().lower()
    return a if a in AREAS else ""


def _tag(row):
    return "[%s] " % row["area"] if row.get("area") and row["area"] != "other" else ""


def _place(row):
    """Where a rule holds, as the key rules are joined on: the same words in any case and spacing. "" = it names no place."""
    return " ".join(str(row.get("where") or "").lower().split())


def _gist(text):
    """The heart of one line: without "You go for", up to its first "over ..." or comma."""
    t = _LEAD.sub("", (text or "").strip().rstrip("."))
    t = re.split(r",|\s+over\s+|\s+rather than\s+|\s+instead of\s+", t, maxsplit=1)[0].strip()
    return re.sub(r"^(a|an|the)\s+", "", t, flags=re.I)


def _joined(group):
    """The rows for one group of rules about the same place. Their gists are packed, in order, into lines of at most MERGED_MAX_WORDS
    words ("Place: gist; gist."), as many lines as it takes: no rule is ever left out or cut short (lane 19b). A rule that has a line
    to itself, or whose gist alone is too long for one, stays exactly as it was.
    The rules' texts are already escaped (clean() in _rows), so only the place is escaped here: once in all."""
    where = " ".join(group[0]["where"].split())
    head = clean(where[:1].upper() + where[1:] + ":")
    budget = MERGED_MAX_WORDS - len(head.split())
    out, line = [], []                                   # line = [(row, gist), ...] for the line being filled

    def flush():
        if len(line) == 1:
            out.append(line[0][0])
        elif line:
            out.append(dict(line[0][0], text="%s %s." % (head, "; ".join(g for _, g in line)), merged=len(line)))
        del line[:]
    for r in group:
        gist = _gist(r["text"])
        n = len(gist.split())
        if not gist or n > budget:
            flush()
            out.append(r)
            continue
        if sum(len(g.split()) for _, g in line) + n > budget:
            flush()
        line.append((r, gist))
    flush()
    return out


def merge(rows):
    """Rules about the same place become short joined lines (lane 19): the page gets sharper, not longer. Lane 19b: only rules whose
    `where` is the same place are joined (a shared word like "pricing" is not the same place), a firm rule is only joined with firm
    ones (so it stays firm, and a leaning one is never promoted), and every rule is still on the page afterwards. Rows come strongest
    first and stay in that order; a joined line keeps the place and weight of its strongest rule."""
    out, used = [], set()
    for i, r in enumerate(rows):
        if i in used:
            continue
        if _has_intent(r) or r.get("standing"):
            out.append(r)                                # lane 21d: a line with its why or his words stands alone, whole
            continue
        same = [j for j, x in enumerate(rows) if j > i and j not in used and _place(r) and _place(x) == _place(r)
                and x["lean"] == r["lean"] and x["firm"] == r["firm"] and x.get("area") == r.get("area") and not _has_intent(x)]
        used.update(same)
        out.extend(_joined([r] + [rows[j] for j in same]) if same else [r])
    return out


def history_rows(sheet_mem, lean_mem, now=None):
    """The "from your history" context lines (general layer only), one plain line each with its source and the project it came from.
    Never anything of this project's own: a project's intent comes only from live picks."""
    out = []
    for c in memory.context_lines(sheet_mem, lean_mem, HISTORY_MAX):
        src = str(c.get("src") or "")
        src = os.path.basename(src) if "/" in src else src
        where = "" if c.get("project") in (None, "", "(user notes)") else ", from project %s" % c["project"]
        out.append({"text": clean(c.get("text")) + " (%s%s)" % (clean(src) or "history", clean(where) if where else "")})
    return out


def _has_intent(row):
    return bool(row.get("why") or row.get("words"))


def _item(r):
    """One line as an agent reads it: the rule, then his own words and the why when the memory has them (lane 21d)."""
    out = "- " + _tag(r) + r["text"]
    extra = []
    if r.get("words"):
        extra.append("his words: \"%s\"" % r["words"].strip('"'))
    if r.get("why"):
        extra.append("why: " + r["why"].rstrip("."))
    if extra:
        out = out.rstrip(".") + " (" + "; ".join(extra) + ")."
    return out + (UNSURE if not r["firm"] else "")


def ended_rows(state, own):
    """Lane 20c: the newest "how it ended" lines, at most memory.ENDED_MAX: this project's first, then other projects' newest."""
    rows = []
    folder = state.path("lean")
    names = sorted(f[:-5] for f in os.listdir(folder) if f.endswith(".json")) if os.path.isdir(folder) else []
    for name in names:
        d = state.read_json("lean/%s.json" % name, {}) or {}
        for e in d.get("ended") or []:
            if isinstance(e, dict) and memory.as_text(e.get("text")):
                rows.append((name != own, -float(e.get("at") or 0), name, e))
    out = []
    for other, _, name, e in sorted(rows, key=lambda r: r[:2])[:memory.ENDED_MAX]:
        out.append({"text": clean(e["text"]) + (" (%s)" % clean(memory.key_label(name)) if other else "")})
    return out


def _layout(rows, hist=(), top=None, ended=()):
    first = (top + "\n") if top else ""
    if not rows and not hist and not ended:
        return "%s%s\n\n%s\n" % (first, HEADER, EMPTY)
    out = [first + HEADER]
    part = ([r for r in rows if r.get("standing")] + [r for r in rows if not r["lean"] and r["firm"] and not r.get("standing")]
            + [r for r in rows if not r["lean"] and not r["firm"]])      # lane 22e: his standing rules before every other line
    if part:                                                     # the user-level lines hold in every project: they come first
        out.append("\n".join([EVERY] + [_item(r) for r in part]))
    if hist:                                                     # the general layer's own section: it sits with the general lines, never under the project
        out.append("\n".join([HISTORY, HISTORY_NOTE] + ["- " + r["text"] for r in hist]))
    part = [r for r in rows if r["lean"]]
    if part:
        out.append("\n".join([PROJECT] + [_item(r) for r in part]))
    if ended:
        out.append("\n".join([ENDED] + ["- " + r["text"] for r in ended]))
    return "\n\n".join(out) + "\n"


def _fits(page):
    return len(page.splitlines()) <= MAX_LINES and len(page) <= MAX_CHARS


def receipt(state):
    """One line of what Ghost Intel has done so far, from record.jsonl (every project): picks the person made ("ask") against picks
    made for them ("act"). None when there are no such picks. A torn or odd row is skipped: the receipt never stops the page."""
    asked = acted = 0
    try:
        with open(state.path("record.jsonl"), encoding="utf-8", errors="replace") as f:
            for raw in f:
                try:
                    row = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                act = row.get("action", "ask")                  # learn.py writes "ask" when the click did not say
                asked += act == "ask"
                acted += act == "act"
    except OSError:
        return None
    return RECEIPT % (asked, acted) if asked or acted else None


def render(state, project, with_receipt=False):
    """The intent page for this project, as markdown. with_receipt=True puts the receipt line first (ghost-page print only: a saved page
    or a memory file would carry stale counts). The receipt counts toward the caps."""
    return _render(state, project, memory.safe_name(project), with_receipt)


def _render(state, project, key, with_receipt=False):
    top = receipt(state) if with_receipt else None
    sheet_mem, lean_mem = memory.sheet(state), memory.lean_at(state, key)
    kept, mine, _overridden = memory.effective_lines(sheet_mem, lean_mem, same_place=True)   # the project lean wins on the same topic and place
    kind = memory.project_kind(state, project, key)
    order = weight(kind, sheet_mem.pick_no)
    # lane 22a: the sheet lines that matter most to THIS build first (see weight): every line he taught that holds here, up to
    # PAGE_SHEET_MAX; the others (a line from one quiet pick, or a firm one about another kind of work, lane 21d) fill only up to
    # memory.SHEET_MAX lines in all, as before
    # lane 22e: a standing rule (memory.is_standing) takes its place first, on every project; it uses one of the PAGE_SHEET_MAX places
    # (all of them print even past it), and the others fill what is left in the order they had
    standing = [l for l in kept if memory.is_standing(l)]
    kept = [l for l in kept if not memory.is_standing(l)]
    ranked = sorted((l for l in kept if order(l)[0] or memory.is_firm(l)), key=order, reverse=True)
    fit = [l for l in ranked if order(l)[1]][:max(0, PAGE_SHEET_MAX - len(standing))]
    kept = fit + [l for l in ranked if not order(l)[1]][:max(0, memory.SHEET_MAX - len(fit) - len(standing))]
    rows = merge(_rows(standing, sheet_mem.pick_no, False, order, True) + _rows(kept, sheet_mem.pick_no, False, order)
                 + _rows(mine, lean_mem.pick_no, True, weight(kind, lean_mem.pick_no, True)))
    hist = history_rows(sheet_mem, lean_mem)
    ended = ended_rows(state, key)
    page = _layout(rows, hist, top, ended)
    while hist and not _fits(page):
        hist.pop()                                               # the history summary leaves before any intent line
        page = _layout(rows, hist, top, ended)
    # lane 22a: then a line about another kind of work or from one quiet pick, then the older "how it ended" lines (the newest stays),
    # then the weakest of the rest, and the last "how it ended" line only after every intent line it can spare. The section of recent
    # builds is never the first thing the cap takes.
    # lane 22e: a standing rule is never the one a cap takes while any other line is left to take
    while not _fits(page) and any(not (r["keep"][0] and r["keep"][1]) and not r["standing"] for r in rows):
        rows.remove(min((r for r in rows if not (r["keep"][0] and r["keep"][1]) and not r["standing"]), key=lambda r: r["keep"]))
        page = _layout(rows, (), top, ended)
    while len(ended) > 1 and not _fits(page):
        ended.pop()
        page = _layout(rows, (), top, ended)
    while not _fits(page) and any(not r["standing"] for r in rows):
        rows.remove(min((r for r in rows if not r["standing"]), key=lambda r: r["keep"]))
        page = _layout(rows, (), top, ended)
    while ended and not _fits(page):
        ended.pop()
        page = _layout(rows, (), top, ended)
    while rows and not _fits(page):
        rows.remove(min(rows, key=lambda r: r["keep"]))
        page = _layout(rows, (), top, ended)
    assert _fits(page), "the intent page is over its cap: %d lines, %d characters" % (len(page.splitlines()), len(page))
    return page


def write(state, project, *, by_key=False):
    """Save the page to <state>/pages/<project>.md (temp file, then rename). Returns the path."""
    name = memory.stored_key(project) if by_key else memory.safe_name(project)
    page = _render(state, memory.key_label(name) if by_key else project, name)
    folder = state.dirs(state.path("pages"))
    path = os.path.join(folder, name + ".md")
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(page)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return path


def session(raw, state_dir=None):
    """What hooks/session-start.sh asks at a session start, the hook's JSON in: (the project's name, its folder, its key, the name
    of its seed notice mark, the page). The name is read from the JSON as JSON, so a folder name with any character in it is that
    folder's own name; the key is ghost/memory.py's, so the hook cleans nothing itself. The mark is "" once an older version said
    the notice; the page is "" when it cannot be made."""
    try:
        told = json.loads(raw.decode("utf-8", "surrogateescape")) if raw.strip() else {}
    except ValueError:
        told = {}
    cwd = told.get("cwd") if isinstance(told, dict) else None
    folder = cwd if isinstance(cwd, str) and cwd else os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    name = os.environ.get("GHOST_PROJECT") or os.path.basename(folder.rstrip(os.sep))
    if not name.strip():
        return "", folder, "", "", ""
    key, mark, page = memory.safe_name(name), "", ""
    try:
        state = State(state_folder(state_dir))
        page = render(state, name, with_receipt=True)
        mark = "" if os.path.lexists(state.path("notices", memory.old_notice(name))) else "seed-" + key
    except Exception as e:                                   # the hook still gets the name and the key: the rule is said either way
        sys.stderr.write("ghost-page: %s\n" % (e.strerror if isinstance(e, OSError) and e.strerror else e))
    return name, folder, key, mark, page


def main(argv=None):
    from ghost import adapters
    ap = argparse.ArgumentParser(prog="ghost-page", description="The one-page intent page an agent loads.")
    ap.add_argument("command", choices=("print", "write", "install", "uninstall", "session"))
    ap.add_argument("--project", help="the project (needed by print, write and install)")
    ap.add_argument("--by-key", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--state", help="state folder (default: GHOST_STATE, else %s)" % DEFAULT_STATE)
    ap.add_argument("--agent", choices=adapters.CHOICES, help="install/uninstall: whose memory file (claude CLAUDE.md, codex AGENTS.md, "
                    "gemini GEMINI.md, cursor .cursor/rules/ghost-intel.mdc, or all)")
    ap.add_argument("--dir", default=".", help="install/uninstall: the folder holding that file (default: the current folder)")
    a = ap.parse_args(argv)
    if a.command == "session":
        sys.stdout.buffer.write(b"\0".join(x.encode("utf-8", "surrogateescape") for x in session(sys.stdin.buffer.read(), a.state)))
        return 0
    if a.command != "uninstall" and a.project is None:
        ap.error("the following arguments are required: --project")
    if a.command in ("install", "uninstall") and not a.agent:
        ap.error("the following arguments are required: --agent")
    try:
        if a.command == "uninstall":
            return _report(adapters.uninstall(a.agent, a.dir))
        if not a.project.strip():
            raise ValueError("--project is required")
        state = State(state_folder(a.state))
        if a.command == "install":
            return _report(adapters.install(state, a.project, a.agent, a.dir))
        out = render(state, a.project, with_receipt=True) if a.command == "print" else write(state, a.project, by_key=a.by_key) + "\n"
        sys.stdout.buffer.write(out.encode("utf-8"))        # UTF-8 even when the caller's locale is plain ASCII
    except Exception as e:                                   # nothing on stdout: an agent must not read an error as intent
        sys.stderr.write("ghost-page: %s\n" % (e.strerror if isinstance(e, OSError) and e.strerror else e))
        return 1
    return 0


def _report(results):
    """install / uninstall: one line per file on stdout ("<status> <file>"); a refused file also says why on stderr and exits 1."""
    bad = 0
    for r in results:
        sys.stdout.buffer.write(("%s %s\n" % (r["status"], r["file"])).encode("utf-8"))
        if r["status"] == "refused":
            bad += 1
            sys.stderr.write("ghost-page: refused %s: %s\n" % (r["file"], r.get("why", "")))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
