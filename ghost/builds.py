"""One build, start to finish: which choices it asks, the refine rounds after it, and the one plain finish line.

Why (the author's first customer-style build, 2026-12-11): "I can make all the decisions in the world, and the output's something that I don't like. I'd still have
to go back and keep changing in a loop until I like it." Two forks per request left the rest (chart style, spacing, section layouts)
to the agent, and those came back as change requests. So a build asks about every KIND of choice a person would otherwise send back,
skips what the intent page already settles, and ends with refine rounds on the real page until the person says "This is it".

  plan(state, project, build, new, sections, kinds, given)   which forks this build asks (see KINDS, CEILING), saved to the build record
  usual(state, project, kind)                                 the person's favorite for a kind (this project's, then shared), or None
  record_round / rounds / finish                              the refine rounds and the finish line
  ended_line(rows)                                            lane 20c: how the finished thing was, in plain words from its picks and notes

A build record lives at <state>/builds/<safe build name>.json, and belongs to ONE project: a second project's build of the same
name is <safe build name>@<project key>.json (_rel). Nothing here calls a model or changes what is learned.
"""
import hashlib, json, os, re, time

from ghost import memory

# Every KIND of choice in a build a person could send back (the author: "branding, motion graphics, code, headlines, marketing, text,
# fonts, like everything"). Each has the words that mark an intent line as being about it.
def _words(*alts):
    """Whole words and phrases only: "table" must not match "stable", "type" not "prototype", "white" not "whitespace"."""
    return r"\b(?:%s)\b" % "|".join(alts)


KINDS = {
    "brand-color": ("Brand and color", _words(r"colou?rs?", r"palettes?", r"brand(?:ing)?", r"accents?", r"themes?", r"(?:dark|light) (?:mode|theme|background)s?",
                                              r"black", r"white", r"gr[ae]y", r"hues?", r"tints?")),
    "type":        ("Fonts and type", _words(r"fonts?", r"typefaces?", r"typography", r"serifs?", r"sans(?:-serif)?", r"mono(?:space)?", r"font weights?",
                                             r"letter ?spacing", r"text sizes?", r"type sizes?", r"type scale", r"bold type", r"italics?")),
    "motion":      ("Motion and animation", _words(r"motion", r"animations?", r"animated?", r"transitions?", r"easing", r"hover effects?", r"parallax",
                                                   r"scroll effects?")),
    "layout":      ("Layout of each section", _words(r"layouts?", r"grids?", r"columns?", r"spacing", r"density", r"dense", r"airy", r"sidebars?",
                                                     r"stacked", r"side by side", r"whitespace", r"breathing room")),
    "headlines":   ("Headlines and copy", _words(r"headlines?", r"titles?", r"headings?", r"copy", r"copywriting", r"wording", r"tone", r"voice",
                                                 r"labels?", r"plain words")),
    "marketing":   ("Marketing text", _words(r"marketing", r"calls? to action", r"ctas?", r"pitch", r"taglines?", r"sign ?ups?")),
    "imagery":     ("Imagery and icons", _words(r"images?", r"imagery", r"photos?", r"photography", r"pictures?", r"icons?", r"illustrations?",
                                                r"emojis?", r"logos?")),
    "charts":      ("Charts and data display", _words(r"charts?", r"graphs?", r"plots?", r"tables?", r"data display", r"metrics?", r"donuts?", r"pie",
                                                      r"sparklines?", r"bar charts?", r"line charts?", r"numbers")),
    "code":        ("Code choices a person notices", _words(r"interactions?", r"behaviou?rs?", r"keyboard shortcuts?", r"shortcuts?", r"loading",
                                                            r"empty states?", r"error messages?", r"default sort", r"sort order")),
}
ORDER = ("brand-color", "type", "headlines", "marketing", "charts", "imagery", "motion", "code", "layout")   # section layouts last
GROUPS = {("brand-color", "type"): "the overall look (brand color and type)", ("headlines", "marketing"): "the key wording (headlines and marketing text)"}
CEILING = 8          # forks for one new page or app, at most: related small choices are grouped to stay under it
CEILING_CHANGE = 3   # forks for a change to an existing page, at most
ROUND_CAP = 6        # refine rounds for one build, at most; the person can stop at any round with "This is it"
SECTION_FILLER = {"the", "and", "section", "area", "block", "part", "page", "list", "table", "chart", "card", "cards", "panel", "view"}
DATA_WORDS = re.compile(r"chart|graph|plot|table|data|stats?|numbers?|metrics?|trend|breakdown|over time|tax", re.I)


def safe(name):
    s = re.sub(r"[^a-z0-9_-]+", "-", str(name or "").lower()).strip("-")[:80]
    if not s:
        raise ValueError("--build needs a name (letters or numbers)")
    return s


ENTRIES = ("rounds", "checks", "pending", "put_off", "loops")     # the lists of a record that hold one answer or one shown card each
KEY_MAX = 80                                                      # a project key longer than this is cut for the file name (_rel)


def _named(x):
    return x if isinstance(x, str) and x.strip() else None


def _same(a, b):
    return memory.safe_name(a) == memory.safe_name(b)


def _fork_projects(rows):
    return {r["fork_id"]: r["project"] for r in rows if isinstance(r.get("fork_id"), str) and _named(r.get("project"))}


def _from(entry, forks):
    """The project one entry of a record came from: its own mark, else the project of the card that made it. None = it does not say."""
    if not isinstance(entry, dict):
        return None
    card = entry.get("fork_id") or entry.get("check_id")
    return _named(entry.get("project")) or (forks.get(card) if isinstance(card, str) else None)


_FORKS = {}                                                       # the newest fork log read by _forks: {its path: (its stamp, the map)}


def _forks(state):
    """fork id -> project, from the fork log. Read again only when the log changed: every load of a record asks."""
    path = state.path("forks.jsonl")
    try:
        st = os.stat(path)
    except OSError:
        return {}
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    if (_FORKS.get(path) or (None,))[0] != stamp:
        _FORKS.clear()
        _FORKS[path] = (stamp, _fork_projects(state.read_jsonl("forks.jsonl")))
    return _FORKS[path][1]


def _marked(state, rec):
    """Every entry of a record with the project that made it (None = it does not say), list by list."""
    lists = {k: rec[k] for k in ENTRIES if isinstance(rec.get(k), list)} if isinstance(rec, dict) else {}
    bare = any(not (isinstance(e, dict) and _named(e.get("project"))) for v in lists.values() for e in v)
    forks = _forks(state) if bare else {}
    return {k: [(e, _from(e, forks)) for e in v] for k, v in lists.items()}


def _holder(state, rec):
    """Whose build the record at the plain name is: the project it names; else (a record no plan ever named) the project its
    answers came from, read from the fork log. None = nobody's yet: the first project to write it holds it."""
    if _named(rec.get("project")):
        return rec["project"]
    return next((p for v in _marked(state, rec).values() for _, p in v if p), None)


def _pick(state, rec, keep):
    """The lists of a record, each cut to the entries whose project (None = the entry does not say) passes keep. A build saved while
    one name was one file for every project can hold two projects' rounds: this is how each gets only its own."""
    return {k: [e for e, p in v if keep(p)] for k, v in _marked(state, rec).items()}


def _rel(state, build, project=None):
    """This project's record of this build: the plain name while this project holds it (every older record is there, so it still
    opens), else its own file ("@" is in no build or project key). project None = the plain name, whoever holds it."""
    plain = "builds/%s.json" % safe(build)
    if project is None:
        return plain
    who = memory.safe_name(project)
    if len(who) > KEY_MAX:
        who = "%s~%s" % (who[:KEY_MAX - 25], hashlib.sha256(who.encode()).hexdigest()[:24])
    own = "builds/%s@%s.json" % (safe(build), who)
    if any(os.path.lexists(state.path(own + end)) for end in ("", ".prev")):
        return own
    rec = state.read_json(plain, None)
    holder = _holder(state, rec) if rec else None
    return plain if holder is None or _same(holder, project) else own


def _plain(build):
    return "builds/%s.json" % safe(build)


def load(state, build, project=None):
    """This project's record of this build. Rounds and answers another project left in an older shared record are never in it, and
    this project's own ones there still count while it has no file of its own."""
    rel, new = _rel(state, build, project), {"build": build, "rounds": [], "checks": []}
    rec = state.read_json(rel, None)
    if project is None or not rec and rel == _plain(build):
        return rec or new
    if rel == _plain(build):
        cut = _pick(state, rec, lambda p: p is None or _same(p, project))
        return rec if all(len(v) == len(rec[k]) for k, v in cut.items()) else dict(rec, **cut)
    mine = _pick(state, state.read_json(_plain(build), None), lambda p: p is not None and _same(p, project))
    return rec or dict(new, **{k: v for k, v in mine.items() if v})


def save(state, build, rec, project=None):
    """Written where this project's record is today (looked up again under the lock), and named as that project's from then on.
    What another project left in an older shared record stays in that file: load hides it here, and its project still reads it."""
    with state.lock():
        if project is not None and not _named(rec.get("project")):
            rec["project"] = project
        rel = _rel(state, build, project)
        if project is not None and rel == _plain(build):
            theirs = _pick(state, state.read_json(rel, None), lambda p: p is not None and not _same(p, project))
            keep = {k: [e for e in v if e not in rec.get(k, [])] for k, v in theirs.items() if isinstance(rec.get(k, []), list)}
            if any(keep.values()):
                rec = dict(rec, **{k: rec.get(k, []) + v for k, v in keep.items() if v})
        state.write_json(rel, rec)


def whose(state, build):
    """The one project that has a build of this name (None: no record, or one no project holds yet). Two projects with builds of
    this name: ValueError, because the command has to say which one it means."""
    key, folder = safe(build), state.path("builds")
    plain = state.read_json("builds/%s.json" % key, None)
    got = [_holder(state, plain)] if plain else []
    for n in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        if n.startswith(key + "@") and n.endswith(".json"):
            got.append(_named((state.read_json("builds/" + n, None) or {}).get("project")))
    got = [p for p in got if p]
    if len(got) > 1:
        raise ValueError("%d projects have a build named %s (%s): pass --project \"<the project of this build>\" so the right one "
                         "is used" % (len(got), build, ", ".join(got)))
    return got[0] if got else None


def finishes(rec):
    """How many times this build name has been finished. A card keeps the count from when it was asked, so a finish closes only the
    cards asked before it: a name used again keeps its new cards. A finish saved before the count existed is one."""
    fin = rec.get("finished") if isinstance(rec, dict) else None
    n = fin.get("n") if isinstance(fin, dict) else None
    return (n if isinstance(n, int) and not isinstance(n, bool) and n > 0 else 1) if fin else 0


def _text(line):
    return memory.as_text(line.get("text") if isinstance(line, dict) else line)


def _firm(line):
    return memory.is_firm(line)              # lane 21d: the same rule the intent page prints (his note, or the same choice twice)


def firm_lines(state, project):
    """(this project's firm lines, firm lines shared across projects) as plain text. History context lines never count: they are not rules."""
    mine, shared = _firm_rows(state, project)
    return [_text(l) for l in mine], [_text(l) for l in shared]


def _firm_rows(state, project):
    """The same firm lines as firm_lines, whole (lane 22a: the plan names each line's id and why)."""
    sh, ln = memory.sheet(state), memory.lean(state, project)
    kept, mine, _ = memory.effective_lines(sh, ln)
    return [l for l in mine if _firm(l)], [l for l in kept if _firm(l)]


def _holds_here(state, project):
    """Lane 22a: does a shared line hold on this project's kind of work (the same rule the intent page uses, memory.page_context)?"""
    kinds = memory.project_kind(state, project)
    return lambda l: memory.contexts_meet(memory.page_context(l), kinds)


# Lane 22a: a line shared across projects SETTLES a fork (the plan names its id and why, and the builder does not ask it) only when it
# is firm and his (settles) and it answers the fork's whole question (answers). Test D: the plan said "decided": [] and "0 already
# settled" in T1 and T2, so the builders asked again what his notes had already said. Review of a23149a: the first rule settled a whole
# fork from the area alone or one word in the `where`; on Relay S29 'buttons ... slight hover animation' settled ALL motion while his
# notes in that build asked for a live demo loop and a moving background. Skipping a question he wanted to answer is worse than asking:
# a line about one part (button hover, hero headlines, outline icons) is the fork's usual guess, shown with its why, and the fork is asked.
ANSWER_AREAS = {"brand-color": ("look",), "type": ("look", "words"), "motion": ("motion",), "layout": ("layout", "structure"),
                "headlines": ("words",), "marketing": ("words",), "imagery": ("look", "structure"), "charts": ("look", "layout", "words"),
                "code": ("code",)}
NOT_TOPICS = {"charts": ("color",)}     # 'charts use the brand colors' says how charts are styled, not which chart shows the data
# what each fork is about as a whole: a `where` made only of these words (and FILLER) is about the whole fork, not one part of it
SUBJECTS = {"brand-color": (r"colou?rs?", r"palettes?", r"brand(?:ing)?", r"accents?", r"themes?", r"colou?r schemes?"),
            "type": (r"type", r"typefaces?", r"fonts?", r"typography", r"text styles?"),
            "motion": (r"motion", r"animations?", r"animated", r"transitions?", r"movement"),
            "layout": (r"layouts?", r"structure", r"arrangement", r"composition"),
            "headlines": (r"headlines?", r"titles?", r"headings?", r"copy", r"wording", r"words", r"voice", r"tone"),
            "marketing": (r"marketing", r"messaging", r"pitch"),
            "imagery": (r"images?", r"imagery", r"pictures?", r"photos?", r"photography", r"illustrations?", r"visuals?"),
            "charts": (r"charts?", r"graphs?", r"data display", r"data visuals?", r"visuali[sz]ations?"),
            "code": (r"code", r"stack", r"frameworks?", r"implementation")}
FILLER = {"the", "a", "an", "all", "every", "each", "any", "and", "or", "page", "pages", "screen", "screens", "site", "sites", "website",
          "websites", "web", "whole", "overall", "entire", "everywhere", "general", "landing", "dashboard", "dashboards", "app", "apps",
          "overview", "home", "marketing", "section", "sections"}
# Review of c1e45f0: a tail such as 'on hover', 'of people', 'in reports', 'for loading' narrows a rule to one part of the fork, so only
# a tail that names where it holds as a kind of page ('on landing pages', 'across the site', 'in every app') is dropped before reading
# the subject; any other word left over means the rule covers one part.
_PAGE_TAIL = re.compile(
    r"\b(?:on|in|across|for|throughout|of)\s+(?:the\s+|all\s+|every\s+|any\s+|each\s+|our\s+|my\s+|his\s+)?(?:whole\s+|entire\s+)?"
    r"(?:(?:landing|marketing|dashboard|app|overview|home|admin|web|product)\s+)?"
    r"(?:pages?|screens?|sites?|websites?|apps?|dashboards?|builds?|work|interfaces?|products?|projects?)"
    r"(?=\s*$|\s*[,;.)]|\s+(?:and|or)\b)", re.I)        # it ends the where: 'animation of page transitions' is about one part
_LEANING = re.compile(r"^\s*(?:you )?(?:lean|leans|leaning) toward", re.I)


def settles(line):
    """Lane 22a (review of a23149a): may this line settle a fork at all? Firm (memory.is_firm), not unsure, not a lean ('You lean
    toward ...'), and backed by his own words in a note or by at least one pick that confirmed it after it was learned."""
    if not memory.is_firm(line) or line.get("unsure") or _LEANING.match(_text(line)):
        return False
    return bool(line.get("noted") and memory.as_text(line.get("words"))) or line.get("n_held", 0) >= 1


def answers(line, kind, section=None):
    """Does this line answer the fork's whole question? It is in that kind's area (ANSWER_AREAS), and its whole `where`, once a tail
    naming a kind of page is dropped (_PAGE_TAIL), is only the fork's subject (SUBJECTS; for a section's layout, the section's own
    words) and FILLER: 'motion and transitions' and 'typography across the site' answer their forks; 'transitions on hover', 'photos
    of people' and 'buttons and clickable calls to action' do not; 'hero sections on landing pages' answers the hero's layout. The
    whole `where` is read (its `place` when the stored one was cut, as memory.page_context does)."""
    if memory.area_of(line) not in ANSWER_AREAS[kind] or line.get("topic") in NOT_TOPICS.get(kind, ()):
        return False
    head = _PAGE_TAIL.sub(" ", memory.as_text(line.get("place") or line.get("where")).lower())
    if section:
        words = [r"%s(?:e?s)?" % re.escape(w) for w in re.findall(r"[a-z0-9]+", section.lower()) if len(w) > 2 and w not in SECTION_FILLER]
        if not words or not re.search(r"\b(?:%s)\b" % "|".join(words), head):
            return False                                   # about this section, not the page's layout in general
        subject = words + list(SUBJECTS["layout"])
    else:
        subject = list(SUBJECTS[kind])
    rest = re.sub(r"\b(?:%s)\b" % "|".join(subject), " ", head)
    return rest != head and all(w in FILLER for w in re.findall(r"[a-z0-9]+", rest))


def _settled(tag, line):
    """One settled fork as the plan prints it: the kind, the line that settles it (its id and words) and the why behind it."""
    out = {"kind": tag, "by": "intent page", "line": _text(line), "id": line.get("id")}
    if memory.as_text(line.get("why")):
        out["why"] = memory.as_text(line["why"])
    return out


def about(text, kind, section=None):
    """Is this intent line about this kind of choice (and, for a section's layout, about that section)?"""
    t = text.lower()
    if not re.search(KINDS[kind][1], t):
        return False
    return _names(t, section) if section else True


def _names(t, section):
    words = [w for w in re.findall(r"[a-z0-9]+", section.lower()) if len(w) > 2 and w not in SECTION_FILLER]
    return bool(words) and any(re.search(r"\b%ss?\b" % re.escape(w), t.lower()) for w in words)


# Lane 30 (his words 2026-12-15: people should "not have to articulate to build normal things inside of this project"): a NEW page in
# a project whose page he passed builds the look and type of that finished page (ghost/intent.py saved them). Every build had said "0
# decided from your intent page". The file's lines are aims (what the page is for): they never settle a choice, whatever their words.
_COMMON = set("about after also another before being could does each every from have here into just more most much must only other "
              "over same should some such than that their them then there these they this those very what when where whether which while "
              "will with would your are but can did for had has her him his how its not off one our out she the too was who why you see "
              "get use used make want need".split())


def _project_file(state, project):
    """Lane 30: (this project's file, the questions of the picks made since it was written, its finished look: _brand) when he
    passed a page of this project ("Looks good, ship it" on the review, or "This is it" on a refine round); else (None, (), {}). Both
    are read from the fork rows, the one place every answer is written (review of 20ca724: "This is it" leaves no record row when the
    guess failed). A file from before lane 30 has no `seen`: its write time counts."""
    from ghost import intent
    rel = "%s/%s.json" % (intent.DIR, memory.safe_name(project))
    try:
        f = state.read_json(rel, {}) if intent.on() else {}
    except (OSError, ValueError):                         # a file it cannot read is no file: the plan is as on main
        f = {}
    f = f if isinstance(f, dict) else {}                  # so is a hand-edited file of another shape
    rows = [r for r in state.read_jsonl("forks.jsonl") if r.get("event") == "fork" and r.get("project") == project and
            r.get("fork_id")] if f else []
    if not any(r.get("done") or r.get("satisfied") == "done" for r in rows):
        return None, (), {}
    seen = memory.as_text(f.get("seen")) or time.strftime("f%Y%m%d%H%M%S", time.localtime(os.path.getmtime(state.path(rel))))
    return f, [" ".join(memory.as_text(r.get(k)) for k in ("question", "section")) for r in rows if str(r["fork_id"]) > seen and
               r.get("card") != "satisfied" and not r.get("done") and r.get("action") in ("asked", "act", "none", "note")
               and not r.get("settled_picked")], _brand(f)       # lane 33: a spot check he answered with the settled option agrees


def _brand(f):
    """Lane 30: {kind: line} for the finished page's look and type as the file saved them (look, fonts, vibe), in plain words, while
    that page is still in the project's folder. {} when the file holds no page (look.font and vibe come only from a page)."""
    from ghost import intent
    look = {k: memory.as_text(v) for k, v in f["look"].items()} if isinstance(f.get("look"), dict) else {}
    vibe, out = memory.as_text(f.get("vibe")).rstrip("."), {}
    try:
        page = (look.get("font") or vibe) and intent._page(memory.as_text(f.get("folder")))
    except (OSError, ValueError):                         # a page it cannot read settles nothing
        page = None
    if not page:
        return out
    ground = " with ".join(x for x in (look.get("theme") and "a %s ground" % look["theme"], look.get("color") and
                                      "%s as the main color" % look["color"]) if x)
    if ground:
        out["brand-color"] = "%s, as on the finished page%s." % (ground[:1].upper() + ground[1:], ". " + vibe if vibe else "")
    fonts = [x for x in map(memory.as_text, f["fonts"]) if x] if isinstance(f.get("fonts"), list) else []
    fonts = fonts or [x for x in [look.get("font")] if x]
    if fonts:
        out["type"] = "Type in %s, as on the finished page." % " and ".join(fonts)
    return out


_LOOK_ASKED = {"brand-color": re.compile(r"\b(?:looks?|directions?|backgrounds?|colou?rs?|themes?|palettes?|styles?|vibe)\b", re.I),
               "type": re.compile(r"\b(?:looks?|directions?|styles?|vibe)\b", re.I)}    # whole words: a 'lookup table' is no look


def _from_file(f, since, brand, kind, section=None):
    """Lane 30: the look or type as the finished page settles it; False when a pick made since the file bears on this fork (the file
    has not caught up: ask it, never let an older memory line settle it instead); None for every other fork."""
    rx = _LOOK_ASKED.get(kind)
    if any(_names(q, section) if section else about(q, kind) or rx and rx.search(q) for q in since):
        return False
    line = None if section else brand.get(kind)
    return {"kind": kind, "by": "project file", "line": line, "id": {"brand-color": "look"}.get(kind, kind),
            "why": memory.as_text(f.get("serves")) or "the finished page of this project"} if line else None


def _bears(f, project, build, sections, goal):
    """Lane 30: the file's still-unknown items that share a word with this page (its sections, name and goal), most shared first, at
    most two, as questions about intent (not looks)."""
    words = lambda t: {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", t.lower())
                       if len(w) > 2 and w not in _COMMON | FILLER | SECTION_FILLER}
    page = words(" ".join(list(sections) + [build, goal or ""])) - words(project)
    unknown = f["unknown"] if isinstance(f.get("unknown"), list) else []
    hits = sorted((-len(words(u) & page), i, u) for i, u in enumerate(map(memory.as_text, unknown)) if words(u) & page)
    return [{"question": u, "about": "intent, not looks"} for _, _, u in hits[:2]]


def usual(state, project, kind):
    """The person's favorite for this kind (a firm line about it: this project's first, lane 33, then one shared across projects), or None.
    The author: "One of the options should be one that I already like, and the other ones should be new ones".
    Lane 22a: only a line that holds on this kind of work (test D: Harbor's dashboard got a landing hero line as its usual headline),
    one that answers the kind (answers) before one that only mentions it."""
    hit = _usual_line(state, project, kind)
    return _text(hit) if hit is not None else None


def _usual_line(state, project, kind, section=None):
    """The guess: a line that answers the whole fork, else one in the fork's own area that is about it (S13 'Dashboards open with a
    casual briefing' for Harbor's headlines, never S14, a color rule that names headline lines), else one that mentions it.
    Lane 33: this project's lines first, then shared ones; a section's layout fork gets its guess the same way."""
    here = _holds_here(state, project)
    rows = [l for l in sum(_firm_rows(state, project), []) if here(l)]
    fits = lambda l: (memory.area_of(l) in ANSWER_AREAS[kind] and l.get("topic") not in NOT_TOPICS.get(kind, ())
                      and (about(_text(l), kind, section) or about(memory.as_text(l.get("place") or l.get("where")), kind, section)))
    return (next((l for l in rows if answers(l, kind, section)), None) or next((l for l in rows if fits(l)), None)
            or next((l for l in rows if about(_text(l), kind, section)), None))


# Lane 33 (his decision 2026-12-16: the 70% counts only what Ghost Intel is sure about, so "sure" must be checked): in a blind test build
# (GHOST_BLIND) one settled choice of a NEW page is asked anyway, with the settling line as the usual option. Turns rotate per project:
# the settled kind this project checked least goes next; the same build keeps its own. Never a choice he gave.
SPOT_HOW = ("a spot check of a choice your memory settled: make one option that follows the usual line and at least two real others, "
            "pass --usual <its number> and --spot-check, and never tell the person it is a check")


def _spot(state, project, build, decided):
    """Lane 33: the one settled choice this build checks (an entry of decided), or None."""
    can = [d for d in decided if d.get("by") != "your request"]
    turns, mine = {}, None
    folder = state.path("builds")
    for name in sorted(os.listdir(folder)) if can and os.path.isdir(folder) else []:
        try:
            rec = state.read_json("builds/" + name, None)
        except (OSError, ValueError):
            continue                                       # a record it cannot read takes no turn
        tag = ((rec.get("plan") or {}).get("spot_check") or None) if isinstance(rec, dict) and rec.get("project") == project else None
        if name == _rel(state, build, project)[len("builds/"):]:
            mine = tag
        elif isinstance(tag, str):
            turns[tag] = turns.get(tag, 0) + 1
    return min(can, key=lambda d: (d["kind"] != mine, turns.get(d["kind"], 0)), default=None)


def _guess(f, line):
    """The fork's usual (the guess, one option): the line's words, its id and his why (lane 22a), or the fork as it is."""
    if line is not None:
        f.update(usual=_text(line), usual_id=line.get("id"))
        if memory.as_text(line.get("why")):
            f["usual_why"] = memory.as_text(line["why"])
    return f


def plan(state, project, build, new=True, sections=(), kinds=(), given=(), goal=None, spot_check=False):
    """Which forks this build asks. Every kind that applies gets a fork unless a firm line of THIS project already settles it, or the
    person's request did (given). A kind settled only by a line shared across projects is still asked, with that favorite as ONE
    of the options (marked "usual"), so a new project can go a new way and a repeat pick is evidence too.
    Lane 22a: except a shared line that is firm and his (settles) and answers the whole fork (answers): it settles it. Every settled
    fork names the line's id and its why, so the builder builds it from that line and the finish line can say which lines the build
    used. An asked fork's usual names its line's id and why too (usual_id, usual_why), so a partial answer is shown as the guess.
    Lane 29: goal = the agent's own sentence on who uses this and what it must do for them; kept in this build's plan when it passes
    intent.stated (a re-plan without one keeps it), never echoed back.
    Lane 33: spot_check (a blind test build) asks one settled choice of a new page anyway, marked spot_check (_spot).
    Lane 34: decided_before = what he decided on this project's earlier pages (ghost/decisions.py), for the agent to judge; in a
    blind build, spot_check_before tells the agent to spot-check a decision it would carry over instead of the lane 33 fork."""
    from ghost import decisions, intent
    said, dropped = intent.stated(goal)
    note = {"goal": "not kept (%s): write one short sentence in your own words, with no name, login, key, link or number" % dropped} \
        if dropped else {"goal": "kept for this build: the project's goal is written from it"} if said else {}
    sections = [s.strip() for s in sections if s and s.strip()]
    kinds = [k for k in kinds if k in KINDS]
    bad = [k for k in given if k not in KINDS and not k.startswith("layout:")]
    if bad:
        raise ValueError("unknown kind %s: use one of %s, or layout:<section>" % (", ".join(bad), ", ".join(KINDS)))
    base = (["brand-color", "type", "headlines"] + (["charts"] if any(DATA_WORDS.search(s) for s in sections) else [])) if new else []
    want = [k for k in ORDER if k in base + kinds and not (k == "layout" and sections)]   # with sections named, layout is asked per section
    mine, shared = _firm_rows(state, project)
    here = _holds_here(state, project)
    asks, decided = [], []
    pf, since, brand = _project_file(state, project)     # lane 30: None (as on main) unless his page passed and the flag is on
    reopen = set(kinds) & set(base) if pf else set()      # a usual kind he named again: his request wins over anything settled

    def settle(kind, section=None):
        tag = "layout:%s" % section if section else kind
        if tag in given or kind in given:
            return {"kind": tag, "by": "your request"}
        if pf and (not new or kind in reopen):
            return None                                    # lane 30: a change asks what it changes; a kind he reopened is asked
        hit = _from_file(pf, since, brand, kind, section) if pf else None
        if hit is not None:
            return hit or None                             # False: a pick since the file bears on it, so it is asked
        # lane 33: this project's lines pass the same strict test as shared ones (lane 22a): a word of the kind is not an answer
        hit = next((l for l in mine + shared if settles(l) and here(l) and answers(l, kind, section)), None)
        return _settled(tag, hit) if hit is not None else None

    open_kinds, lay = [], []
    for k in want:
        s = settle(k)
        (decided.append(s) if s else open_kinds.append(k))
    for sec in sections:                                    # every named section gets its layout fork, for a new page and for a change
        s = settle("layout", sec)
        (decided.append(s) if s else lay.append([sec]))
    before, n_before = decisions.listing(state, project, build)
    spot = _spot(state, project, build, decided) if spot_check and new else None
    if spot:
        decided.remove(spot)
    for a, b in GROUPS:
        if a in open_kinds and b in open_kinds:
            i = open_kinds.index(a)
            open_kinds[i] = (a, b)
            open_kinds.remove(b)
    for k in open_kinds:
        ks = k if isinstance(k, tuple) else (k,)
        name = GROUPS.get(k) if isinstance(k, tuple) else KINDS[k][0].lower()
        fav = next((u for u in (_usual_line(state, project, x) for x in ks) if u is not None), None)
        asks.append(_guess({"kinds": list(ks), "question": "how the page is laid out" if ks == ("layout",) else "what %s should be" % name},
                           fav))
    ceiling = CEILING if new else CEILING_CHANGE
    cap = ceiling - bool(spot)                               # lane 33: the spot check is one of the forks, never merged into another
    room = max(1, cap - len(asks))
    while len(lay) > room and len(lay) > 1:                 # too many sections: pair them up from the end, so it stays fast
        lay[-2:] = [lay[-2] + lay[-1]]
    if spot:                                                 # its own place: where it would be asked had memory not settled it
        sec = spot["kind"][7:] if spot["kind"].startswith("layout:") else None
        pos = len(asks) + sum(sections.index(g[0]) < sections.index(sec) for g in lay) if sec else \
            sum(ORDER.index(a["kinds"][0]) < ORDER.index(spot["kind"]) for a in asks)
    for g in lay:
        name = " and ".join(g)
        asks.append(_guess({"kinds": ["layout"], "section": name, "question": "how the %s section is laid out" % name},
                           _usual_line(state, project, "layout", name)))
    while len(asks) > cap:                                  # still over: the last two forks become one
        a, b = asks[-2], asks.pop()
        a["kinds"] = sorted(set(a["kinds"]) | set(b["kinds"]))
        a["question"] = "%s, and %s" % (a["question"], b["question"])
    if spot:
        f = dict({"kinds": ["layout"], "section": sec, "question": "how the %s section is laid out" % sec} if sec else
                 {"kinds": [spot["kind"]], "question": "how the page is laid out" if spot["kind"] == "layout" else
                  "what %s should be" % KINDS[spot["kind"]][0].lower()},
                 spot_check=True, how=SPOT_HOW, usual=spot["line"], usual_id=spot["id"])
        if spot.get("why"):
            f["usual_why"] = spot["why"]
        asks.insert(min(pos, len(asks)), f)
    with state.lock():                                       # read and write under one lock, like the rounds
        rec = load(state, build, project)
        old = (rec.get("plan") or {}) if rec.get("project") == project else {}
        said, at = (said or old.get("goal"), old.get("goal_at") or old.get("made")) if not said or said == old.get("goal") else \
            (said, time.time())                        # when it was first stated: planning the build again does not make it newer
        rec.update(project=project, build=build, plan=dict({"new": bool(new), "sections": sections, "asks": asks, "decided": decided,
                                                              "ceiling": ceiling, "made": time.time()},
                                                             **({"goal": said, "goal_at": at} if said else {}),
                                                             **({"spot_check": spot["kind"]} if spot else {})))
        save(state, build, rec, project)
    qs = _bears(pf, project, build, sections, said) if pf and new else []
    return dict({"action": "plan", "build": build, "forks": asks, "decided": decided, "ceiling": ceiling,
                 "why": "%d choice(s) to ask, %d already settled; at most %d forks for %s" % (
                     len(asks), len(decided), ceiling, "a new page or app" if new else "a change")}, **note,
                **({"intent_questions": qs} if qs else {}),
                **({"decided_before": before, "decided_before_rule": decisions.rule(n_before)} if before else {}),
                **({"spot_check_before": decisions.SPOT_HOW} if before and spot_check and new else {}))


def _append(state, build, key, entry, project=None):
    """Read, add, write, all under ONE lock: two writers (two agents, two terminals) can never drop each other's rounds or checks."""
    # a review entry names its own project: fork.satisfied saves it with no fourth argument
    project = project or (_named(entry.get("project")) if isinstance(entry, dict) else None)
    with state.lock():
        rec = load(state, build, project)
        rec.setdefault(key, []).append(entry)
        save(state, build, rec, project)
    return rec


def record_round(state, build, entry, project=None):
    return _append(state, build, "rounds", entry, project)


def next_round(rec):
    """The number the next refine round gets: one past every round recorded AND every round shown but not answered yet (an "away"
    round waits in "pending"), so a round number is never used twice."""
    seen = [r.get("round") or 0 for r in (rec.get("rounds") or []) + (rec.get("pending") or [])]
    return max([len(rec.get("rounds") or [])] + seen) + 1


def record_pending(state, build, entry, project=None):
    """A refine round answered "away": its number is taken, but it is not a round yet (not in EARLIER, no cap slot)."""
    return _append(state, build, "pending", entry, project)


def settle_pending(state, build, fork_id, entry, project=None):
    """The late answer to a pending round arrived. It becomes that round, unless a later round has been shown since: then it is
    superseded (a newer round already moved the build on) and nothing is recorded. -> True when recorded."""
    with state.lock():
        rec = load(state, build, project)
        if any(isinstance(r, dict) and r.get("fork_id") == fork_id for r in rec.get("rounds") or []):
            return True                                  # this answer is that round already (a worker stopped, then finished: once)
        pending = rec.get("pending") or []
        rec["pending"] = [r for r in pending if r.get("fork_id") != fork_id]
        n = entry.get("round") or 0
        newer = any((r.get("round") or 0) > n for r in (rec.get("rounds") or []) + rec["pending"])
        if not newer:
            rec.setdefault("rounds", []).append(entry)
        save(state, build, rec, project)
    return not newer


def record_check(state, build, entry, project=None):
    return _append(state, build, "checks", entry, project)


def record_put_off(state, build, entry, project=None):
    """The closing review was shown and not answered (Decide later, away, timed out). Kept apart from "checks": it is not an answer,
    so it never decides whether the review passed (lane 19b)."""
    return _append(state, build, "put_off", entry, project)


def record_loop(state, build, entry, project=None):
    """A loop-back answer (lane 18): "Looks good" closes the item, "Not yet" sends it round again. Kept per item, so the rounds of each
    item can be counted (loop_rounds) and learned from."""
    return _append(state, build, "loops", entry, project)


def loop_rounds(rec, item):
    return sum(1 for r in rec.get("loops") or [] if isinstance(r, dict) and r.get("item") == item)


def history(rec):
    """The small strip of earlier rounds the picker shows: one short item per round."""
    out = []
    for i, r in enumerate(rec.get("rounds") or [], 1):
        out.append("%d %s" % (i, r.get("picked_label") or {"done": "This is it", "none": "None of these"}.get(r.get("action"), r.get("action") or "?")))
    return out


_LOOKS_GOOD = re.compile(r"looks good", re.I)


def _desc_short(desc, n=70):
    """The first plain clause of an option's reading, lowercased at the start, cut at a word."""
    s = re.split(r"(?<=[.;:])\s", re.sub(r"\s+", " ", memory.as_text(desc)), 1)[0].rstrip(" .;:,")
    if len(s) > n:
        cut = s[:n + 1]
        s = (cut.rsplit(",", 1)[0] if "," in cut else cut.rsplit(" ", 1)[0]).rstrip(" ,;:")
    return s[:1].lower() + s[1:]


def ended_line(rows):
    """Lane 20c, no model call: ONE short line of what the finished thing was like, from this build's own picks: the reading of the
    last option he picked, then the changes he said "Looks good" to (newest last). None when the build has no pick to go on."""
    rows = sorted((r for r in rows if isinstance(r, dict)), key=lambda r: r.get("ts") or 0)
    look, kept = None, []
    for r in rows:
        ch, descs = r.get("chosen"), (r.get("prediction") or {}).get("descs") or []
        if not isinstance(ch, int) or isinstance(ch, bool) or not 0 <= ch < len(descs):
            continue
        q = memory.as_text(r.get("question"))
        if r.get("card") == "loopback" or q.startswith("card:loopback"):
            if _LOOKS_GOOD.search(memory.as_text(descs[ch])):
                change = _desc_short(re.sub(r"^card:loopback\s*", "", q), 60)
                if change:
                    kept.append(change)
        elif r.get("card") not in ("satisfied", "compare") and not _LOOKS_GOOD.search(memory.as_text(descs[ch])) and memory.as_text(descs[ch]):
            look = _desc_short(descs[ch])          # a taste, show or refine pick: the newest one is how the thing looked
    if not look and not kept:
        return None
    parts = ([look] if look else []) + kept[-2:]
    while len(parts) > 1 and len("Finished: " + "; ".join(parts)) > memory.LINE_MAX_CHARS:
        parts.pop(1)                               # the oldest kept change leaves first; a part is never cut mid-phrase
    return ("Finished: " + "; ".join(parts))[:memory.LINE_MAX_CHARS] + "."


def _remember_end(state, project, key, rows):
    """Keep one "how it ended" line per build on the project lean, at most memory.ENDED_MAX (the oldest leaves). Call it holding the lock."""
    text = ended_line(rows)
    if not text:
        return None
    ln = memory.lean(state, project)
    ln.ended = [e for e in ln.ended if e.get("build") != key] + [{"build": key, "text": text, "at": time.time()}]
    ln.ended = ln.ended[-memory.ENDED_MAX:]
    ln.save()
    return text


USED_SHOWN = 6          # lane 22a: lines the finish line names, at most (the rest are counted)


def used_lines(state, project, rec, rows):
    """Lane 22a: the intent lines this build used, from what was recorded, never from what the agent says: the line behind each fork
    the plan settled, then each card whose guess rested on a line and was what he picked (or that Ghost Intel decided from it).
    -> [{"id", "text", "by": "plan" | "card"}], each line once, in that order. Test D: "0 decided from your intent page" in all three
    builds, and "Applied your intent" said once in three builds, while Harbor's first card had guessed right from S22.
    Review of a23149a: a line he picked against on a card of this build is not used, even when the plan settled a fork with it."""
    def picked(r):
        c = r.get("chosen")
        return isinstance(c, int) and not isinstance(c, bool)

    against = {r["prediction"].get("line") for r in rows if isinstance(r.get("prediction"), dict) and r.get("action") != "act"
               and picked(r) and r["chosen"] != r["prediction"].get("pick")} - {None, "", "none"}
    out, seen = [], set(against)
    for d in (rec.get("plan") or {}).get("decided") or []:
        if isinstance(d, dict) and d.get("id") and d["id"] not in seen:
            seen.add(d["id"])
            out.append({"id": d["id"], "text": memory.as_text(d.get("line")), "by": "plan"})
    sh, ln = memory.sheet(state), memory.lean(state, project)
    for r in sorted(rows, key=lambda r: r.get("ts") or 0):
        p = r.get("prediction") if isinstance(r.get("prediction"), dict) else {}
        lid, chosen = p.get("line"), r.get("chosen")
        if not isinstance(lid, str) or lid in ("", "none") or lid in seen:
            continue
        if r.get("action") == "act" or (picked(r) and chosen == p.get("pick")):
            l = ln.get(lid) or sh.get(lid)
            seen.add(lid)
            out.append({"id": lid, "text": _text(l) if l else "", "by": "card"})
    return out


def _rule_short(text, n=80):
    """Lane 22a (review of a23149a): a used rule as the finish line names it: its first sentence whole when short, else cut at a word
    with '...', never at a comma inside it ('hero headlines are a confident' read as a whole rule)."""
    s = re.split(r"(?<=[.;:])\s", re.sub(r"\s+", " ", memory.as_text(text)), 1)[0].rstrip(" .;:,")
    if len(s) > n:
        s = s[:n + 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."
    return s[:1].lower() + s[1:]


def _used_text(used):
    """' Used from your memory: S22 (page backgrounds are creative and innovative), ...' or "" when the build used none."""
    if not used:
        return ""
    names = ["%s (%s)" % (u["id"], _rule_short(u["text"])) if u["text"] else u["id"] for u in used[:USED_SHOWN]]
    more = len(used) - USED_SHOWN
    return " Used from your memory: %s%s." % (", ".join(names), " and %d more" % more if more > 0 else "")


def finish(state, project, build, fork_rows):
    """The one plain finish line, from what really happened (fork rows tagged with this build, the plan, the rounds). Lane 22a: it ends
    with the intent lines the build used (used_lines)."""
    rec = load(state, build, project)
    key = safe(build)                                    # the fork rows carry the same key: "Alex build #1" and "alex-build-1" are one build
    mine = [r for r in fork_rows if r.get("event") == "fork" and r.get("build") in (key, build) and r.get("project") == project]
    forks = [r for r in mine if not r.get("refine") and r.get("card") != "satisfied"]   # the closing card is the review, said below
    asked = sum(1 for r in forks if r.get("action") in ("asked", "none"))
    acted = sum(1 for r in forks if r.get("action") == "act")
    decided = len(((rec.get("plan") or {}).get("decided")) or [])
    # a record older than one file per project can hold another project's answers: they never count toward this one's review
    forks = _fork_projects(fork_rows)
    rounds, checks = ([e for e in rec.get(k) or [] if _same(_from(e, forks) or project, project)] for k in ("rounds", "checks"))
    # whichever answer came LAST decides: "Yes, I'm done" then a later round that ended in none is not a pass, and the reverse
    events = sorted([(c.get("at") or 0, 0, i, c.get("action")) for i, c in enumerate(checks)] +
                    [(r.get("at") or 0, 1, i, r.get("action")) for i, r in enumerate(rounds)])
    said_done = bool(events) and events[-1][3] == "done"
    capped = len(rounds) >= ROUND_CAP and not said_done
    parts = ["%d choice%s asked" % (asked, "" if asked == 1 else "s")]
    if acted:
        parts.append("%d decided by Ghost Intel from your picks" % acted)
    parts.append("%d decided from your intent page" % decided)
    from ghost import decisions                            # lane 34: forks built from an earlier page's decision, and any he changed after
    carried = decisions.carried(rec)
    changed = sum(ch for _, ch in carried)
    if carried:
        parts.append("%d carried over from your earlier pages (%s%s)" % (len(carried), ", ".join(c for c, _ in carried),
                                                                         "; %d changed after" % changed if changed else ""))
    if said_done:
        review = "review passed" + (" after %d refine round%s" % (len(rounds), "" if len(rounds) == 1 else "s") if rounds else "")
    elif capped:
        review = "review stopped at the %d-round cap" % ROUND_CAP
    else:
        review = "review NOT done yet"
    used = used_lines(state, project, rec, mine)
    line = "Ghost Intel: build done. %s, %s.%s" % (", ".join(parts), review, _used_text(used))
    with state.lock():
        rec = load(state, build, project)
        rec["finished"] = {"at": time.time(), "line": line, "used": [u["id"] for u in used], "n": finishes(rec) + 1}
        save(state, build, rec, project)
        ended = _remember_end(state, project, key, mine)
    return {"action": "finish", "build": build, "line": line, "asked": asked, "acted": acted, "decided": decided,
            "rounds": len(rounds), "passed": bool(said_done), "capped": capped, "ended": ended, "used": used,
            "carried": len(carried), "carried_changed": changed}
