"""The two memories. ONE sheet for the user (room per area: at most AREA_MAX lines per area, SHEET_ROOM in all; the page prints at
most SHEET_MAX of them) and ONE lean per project (at most 8 lines).

Rules (BRIEF + MEMORY-RESEARCH.md section C):
- Fixed slots. A new line gets in only by replacing the weakest, and only if it is stronger than that one.
- A click that goes against a line is a BREAK on that line. It never turns the line into its opposite in the same learn.
  When the evidence conflicts the brain NARROWS: the old line keeps where it held (same stance, with a `where`) and the new pick
  becomes its own line with its own `where`. A rewrite that only narrows or rewords keeps the line's held/broke history.
- A line is replaced outright only after it broke more than it held, with at least REPLACE_MIN_BREAKS breaks (see can_replace).
- A line keeps counts: held (the click agreed with it) and broke (the click went against it); n_held / n_broke count the clicks.
  A line that keeps breaking is weakened, then dropped. Dropped lines go to archive.jsonl with the reason.
- Lane 19r: a line about the person in GENERAL (not tied to this project's content) goes to the sheet on its FIRST pick, marked `unsure`,
  and gets firmer with every later pick that agrees, in any project (the unsure mark goes once SHEET_MIN_PICKS picks agree). A line that
  only makes sense for this project's content (its sections, its data) stays on the lean. Each line says which it is (`general`).
- Every line carries an `area` (AREAS: look, layout, words, motion, code, structure, other) so it applies to any kind of work, not only
  pages. A line from an older save has none: area_of() reads it from the topic.
- Lane 21d: sharper means MORE EXACT, not fewer words. A line is the rule (`text`), the intent behind it (`why`), where it holds
  (`where`) and his own words when he gave any (`words`), in plain Claude's memory shape. `noted` = his note backs it; `evidence` = the
  picks behind it. A line backed by his note, or by the same choice twice, is firm (is_firm); one quiet pick with no note is unsure.
- On the sheet, a new line that says the same thing as a line already there (same topic and stance, or nearly the
  same words) is that line seen again, never a second line. Older lean lines that look general are offered to the sheet once (carry_once).
- Rank = strength x how often it was needed x how recent. A surprise (it was wrong) earns a small bonus.
- A line is never about position (first slot, left option...). Position is a habit, not intent.
- When the sheet and a project lean disagree on the same topic, the project lean wins (effective_lines).
- Two levels: the lines above are specific facts; `dials` (see ghost/dials.py) are where the user sits on a few general scales. Dial clicks are kept
  on the sheet (every project) and on the lean (this project, it wins). Dials are not lines: the 12 / 8 line caps are unchanged.
- Lane 20c: new work cannot erase old. A sheet line is pushed out ONLY by a line that competes with it: the same area AND an
  overlapping kind of work (context_of: landing pages, app screens / dashboards, or anything). A landing-page build can never push
  out what two dashboard builds taught. A line keeps the kind of work it was learned on (`ctx`). The lean also keeps `ended`: one
  plain line per finished build ("how the last one ended"), at most ENDED_MAX.
- A WEAK lean line (held no more than broke) that has not been used for STALE_AFTER picks is the first to leave when the lean is full
  (one-off facts make room). "Used" = a prediction rested on it, or the dials made the pick at a fork where its topic was in play and its
  stance agreed with that pick. A strong line is never evicted for being unused.
- Lane 22a: a line holds on every kind of work's page unless its whole `where` names a kind of page (page_context, scope_of; `place`
  keeps the whole `where` when the stored one is cut), whatever build taught it.
- Lane 22a: a LASTING sheet line (his note behind it, or two picks: lasting) never leaves for room, whatever kind of work the new line
  came from. It leaves only when he goes against it (should_drop, retire_broken, can_replace) or the build writer removes it with the
  cards that show it; sharpening keeps it in place. A new line that finds no line it may push out lands on the project lean with a
  sheet candidate (lane 21a), as before. What ONE build sees is cut by the intent page (ghost/page.py).
"""
import contextlib, functools, hashlib, math, os, re, unicodedata

SHEET_MAX = 12          # sheet lines the intent page prints, at most (lane 20c: the sheet itself keeps more, see SHEET_ROOM)
SHEET_ROOM = 30         # sheet lines kept in all
AREA_MAX = 6            # sheet lines kept per area
# Lane 22a: room limits belong to what the page shows for one build (ghost/page.py), not to what memory keeps. A lasting line (his note
# or two picks: lasting) is never turned away or pushed out for room; the sheet keeps it past AREA_MAX / SHEET_ROOM, a lean past
# LEAN_MAX, up to these hard limits (so memory never grows without end). Test D's real sheet already had look 6 of 6 lasting, so every
# new look rule he typed went to one project's lean and never reached his other builds.
# Raised before memory ships (coordinator, 2026-12-14) so his next few builds never meet a refusal: test D's T3 replay alone takes look
# from 6 to 11. The learn and writer prompts read every line, so their cost grows with his real memory (T3: +12% / +18% vs main); a
# follow-up lane bounds it by reading only the lines related to this pick or this build, as predict already does.
AREA_KEEP_MAX = 30      # sheet lines per area, at most, lasting ones included
SHEET_KEEP_MAX = 100    # sheet lines in all, at most
LEAN_KEEP_MAX = 24      # lines on one project's lean, at most
ENDED_MAX = 3           # "how the last one ended" lines kept per project
LEAN_MAX = 8
LINE_MAX_CHARS = 240     # the rule itself (lane 21d: was 160; a rule names what AND where, exactly)
WHY_MAX_CHARS = 200      # the intent behind it (lane 21d)
WORDS_MAX_CHARS = 200    # his own words, quoted (lane 21d)
EVIDENCE_MAX = 12        # pick ids kept behind one line (lane 21d)
WEAK_BELOW = 0.5        # strength under this (with enough evidence) = "shaky"
DROP_BELOW = 0.35       # strength under this (with enough evidence) = dropped
WEAK_MIN_N = 2
DROP_MIN_N = 4
RECENCY = 0.98          # per pick since the line was last needed
SURPRISE_BONUS = 1.2    # a line written because the brain was wrong
NEW_LINE_PRIOR = 0.55
REPLACE_MIN_BREAKS = 2  # a line is replaced outright only when it has broken at least this many clicks AND more clicks than it held
SHEET_MIN_PICKS = 2     # a new line for the all-projects sheet needs this many different picks behind it
WHERE_MAX_CHARS = 40
CANDIDATES_MAX = 24
BROKEN_MIN = 2          # a line that broke at least this many clicks AND more than it held leaves at the next learn
STALE_AFTER = 10        # a weak lean line not used in this many picks leaves first when the lean is full

AREAS = ("look", "layout", "words", "motion", "code", "structure", "other")
TOPIC_AREA = {"density": "layout", "spacing": "layout", "layout": "layout", "copy_length": "words", "other": "other"}   # the rest: look
SIMILAR = 0.6           # two lines whose plain words overlap this much say the same thing
UNSURE_RANK = 0.8       # an unsure sheet line (one pick so far) leaves before a firm one when the sheet is full
CARRY_MARKER = "seeds/_carried-lane19r.json"

TOPICS = ("density", "background", "spacing", "type_size", "type_weight", "copy_length", "layout", "color",
          "corners", "depth", "contrast", "imagery", "other")

# SECOND guard only. The real protection is ghost/blind.py: the model never sees the shown order, so it cannot know position.
# This refuses lines that talk about WHERE an option sat; it must not refuse ordinary words ("a quiet second button").
_POSITION = re.compile(
    r"\b(shown|listed|displayed|presented)\s+(first|last|second|third|fourth|on the (left|right|top|bottom))\b"
    r"|\b(first|last|second|third|fourth)\s+(shown|listed|displayed|presented)\b"
    r"|\b(the\s+)?(first|second|third|fourth|last|1st|2nd|3rd|4th)\s+(option|slot|choice|card|position|variant)\b"
    r"|\boptions?\s+(on|at)\s+the\s+(left|right|top|bottom)\b"
    r"|\b(the\s+)?(top|bottom|left|right)(-hand)?\s+(one|option|card|choice|variant)\b"
    r"|\bthe\s+one\s+(on|at)\s+the\s+(left|right|top|bottom)\b"
    r"|\bthe\s+(first|last)\s+one\b"
    r"|\b(leftmost|rightmost|topmost|bottommost)\b"
    r"|\b(option|slot|choice|position)\s*#?\s*[1-4]\b", re.I)


def as_text(x):
    """A usable piece of text, or "" (a number, a list or None is never text)."""
    return x.strip() if isinstance(x, str) else ""


# Ordinary design talk that happens to use a position word. Taken out BEFORE the check, so a line like
# "the first card in a grid larger" or "the left column narrower than the right one" is intent, not shown order.
_NOT_POSITION = re.compile(
    r"\b(?:than|as)\s+(?:the\s+)?(?:top|bottom|left|right)(?:-hand)?\s+(?:one|option|card|choice|variant)\b"            # "narrower than the right one"
    r"|\b(?:(?:top|bottom|left|right)(?:-hand)?[\s-]+){1,2}card\s+(?:corner|edge|border|radius|shadow|padding|margin|header|footer)s?\b"   # "top right card corner"
    r"|\b(?:the\s+)?(?:first|second|third|fourth|last|1st|2nd|3rd|4th)\s+(?:card|slot)\s+(?:in|of|inside|within)\s+(?:a|an|the|each|every)\s+(?:grid|row|list|column|section|layout|carousel|stack|hero|page)\b"   # "the first card in a grid"
    r"|\b(?:the\s+)?(?:first|second|third|fourth|last|1st|2nd|3rd|4th)\s+(?:card|slot)\s+to\s+(?:stand|be|look|feel|have|catch|lead|pop)\b",   # "the first card to stand out"
    re.I)


def about_position(text):
    text = _NOT_POSITION.sub(" ", text or "")
    return bool(_POSITION.search(text))


def norm_topic(t):
    t = re.sub(r"[^a-z_]", "", (as_text(t) or "other").lower().replace(" ", "_"))
    return t if t in TOPICS else "other"


def norm_area(a, topic="other"):
    """One of AREAS. A missing or unknown area is read from the topic (topic 'other' -> 'other', a look topic -> 'look')."""
    a = re.sub(r"[^a-z]", "", as_text(a).lower())
    return a if a in AREAS else TOPIC_AREA.get(norm_topic(topic), "look")


def area_of(line):
    """The area of a line; an older line has none and reads from its topic."""
    return norm_area(line.get("area"), line.get("topic"))


_WORD_SKIP = {"you", "your", "go", "for", "like", "want", "pick", "the", "a", "an", "and", "or", "of", "in", "on", "to", "over",
              "than", "with", "is", "are", "be", "it", "one", "that", "this"}      # negation words are NEVER skipped: they flip a line


def _words(text):
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in re.findall(r"[a-z0-9]+", (text or "").lower())} - _WORD_SKIP


def similar_text(a, b):
    """Do two lines say nearly the same thing in nearly the same words? (overlap of their plain words, SIMILAR or more)"""
    wa, wb = _words(a), _words(b)
    if len(wa) < 3 or len(wb) < 3:
        return False
    neg = set(_NEGATORS) | {"none", "nothing", "without"}
    if (wa & neg) != (wb & neg):                      # one says 'never' or 'no' and the other does not: opposites, never the same
        return False
    return len(wa & wb) / float(len(wa | wb)) >= SIMILAR


def same_line(a, b):
    """Two lines say the same thing only when their topic AND stance agree (same_stance) AND their words match (similar_text).
    Word overlap alone is never enough: 'headings big and bold' and 'headings small and bold' share most words."""
    return (norm_topic(a.get("topic")) == norm_topic(b.get("topic")) and bool(norm_stance(a.get("stance")))
            and same_stance(a.get("stance"), b.get("stance")) and similar_text(a.get("text"), b.get("text")))


def norm_stance(s):
    return re.sub(r"\s+", " ", as_text(s).lower())[:40]


_NEGATORS = ("not", "no", "never", "without", "less", "non")
_FILLER = {"and", "or", "with", "very", "more", "a", "an", "the", "to", "of", "over", "than", "too", "quite", "plenty"}


def _stance_words(st):
    """(words it says, words it says NO to): 'sparse, not dense' -> ({sparse}, {dense})."""
    pos, neg, no = set(), set(), False
    for w in re.findall(r"[a-z]+", (st or "").lower()):
        if w in _NEGATORS:
            no = True
        elif w in _FILLER:
            continue
        else:
            (neg if no else pos).add(w)
            no = False
    return pos, neg


def same_stance(a, b):
    """Two stance words from the model that mean the same thing: equal, or one holds the other's words ('sparse' / 'sparse, airy rows' /
    'sparse, not dense') and neither one rules out a word the other says ('dense' and 'not dense' are opposites). Stances are free text,
    and a different spelling of the same idea must never read as the opposite fact."""
    a, b = norm_stance(a), norm_stance(b)
    if a == b:
        return True
    pa, na = _stance_words(a)
    pb, nb = _stance_words(b)
    if not pa or not pb or (na & pb) or (nb & pa):
        return False
    return pa <= pb or pb <= pa


# Lane 21a: a reworded stance is not the opposite fact. Test C: the seams note came back as a rewrite of 'subtly textured' with the
# stance 'subtle backdrop' and was thrown away as a flip. Two stances reword each other only when ONE CONTAINS THE OTHER: every
# stance word of one (by stem, the first STEM_CHARS letters; element nouns like 'backdrop' or 'headline' name WHAT, not the stance,
# and are left out) is also a word of the other, said the same way (both plain or both negated). Sharing one word is never enough
# ('thin borders' / 'thick borders', 'slow fade' / 'fast fade'). _OPPOSITES is a second guard on top, not the main one.
STEM_CHARS = 5
_SUBJECT_WORDS = {"headline", "heading", "title", "page", "card", "button", "text", "copy", "section", "screen", "layout", "chart", "list",
                  "row", "column", "image", "picture", "color", "colour", "font", "type", "background", "backdrop", "line", "label", "hero"}
_OPPOSITES = [("big", "small"), ("large", "small"), ("dark", "light"), ("dark", "white"), ("dense", "airy"), ("dense", "sparse"),
              ("compact", "airy"), ("compact", "spacious"), ("tight", "loose"), ("tight", "airy"), ("bold", "thin"), ("bold", "light"),
              ("warm", "cool"), ("short", "long"), ("round", "square"), ("round", "sharp"), ("flat", "deep"), ("loud", "quiet"),
              ("wide", "narrow"), ("busy", "calm"), ("plain", "rich"), ("static", "moving"), ("serif", "sans")]


def _stem(w):
    w = w[:-1] if w.endswith("s") and len(w) > 3 else w
    return w[:STEM_CHARS]


def _stance_stems(st):
    """(plain stems, negated stems) of a stance, element nouns left out."""
    pos, neg = _stance_words(norm_stance(st))
    keep = lambda ws: {_stem(w) for w in ws if (w[:-1] if w.endswith("s") else w) not in _SUBJECT_WORDS}
    return keep(pos), keep(neg)


def rewords(a, b):
    """Do two stances say the same thing in other words? ('subtle backdrop' / 'subtly textured', 'no avatars unless real photos' /
    'no avatars'). Only when one holds every stance word of the other. Never for opposites ('thin borders' / 'thick borders',
    'big headline' / 'small headline', 'sparse' / 'not sparse')."""
    pa, na = _stance_stems(a)
    pb, nb = _stance_stems(b)
    if not (pa or na) or not (pb or nb) or (na & pb) or (nb & pa):
        return False
    for x, y in _OPPOSITES:
        if (_stem(x) in pa and _stem(y) in pb) or (_stem(y) in pa and _stem(x) in pb):
            return False
    return (pa <= pb and na <= nb) or (pb <= pa and nb <= na)


def norm_where(w, limit=WHERE_MAX_CHARS):
    """Where a line holds ('in stat cards'), as short lowercase words. "" = everywhere. limit: lane 22a's `place` keeps more of it."""
    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ,/&-]", "", as_text(w).lower())).strip(" ,")
    return re.sub(r"^(in|on|for|when|with|inside)\s+", "", t)[:limit]


# Lane 20c: the kind of work a line is about. Whole words only. "" / empty set = any kind of work.
_LANDING = re.compile(r"\b(landing|heroe?s?|home ?pages?|marketing|pitch(?:es)?|sign ?ups?|pricing pages?|web ?sites?|sites?|launch pages?|"
                      r"splash|promo)\b", re.I)
_APP = re.compile(r"\b(dashboards?|apps?|screens?|charts?|graphs?|tables?|cards?|panels?|sidebars?|status|greetings?|stats?|metrics?|"
                  r"trackers?|lists?|forms?|settings|admin|inbox(?:es)?|finance|tools?|portals?)\b", re.I)


def context_of(text):
    """The kinds of work these words name: {'landing'}, {'app'}, both, or set() (any kind). What follows a 'not' is left out
    ('app screens, not landing pages' -> {'app'})."""
    t = re.split(r"\b(?:not|outside|except|other than|beyond)\b", as_text(text), 1)[0]      # lane 21a: 'outside landing ...' is not landing
    return ({"landing"} if _LANDING.search(t) else set()) | ({"app"} if _APP.search(t) else set())


def line_context(line):
    """A line's kind of work: what its `where` names, else what it was learned on (`ctx`), else any kind (set())."""
    return context_of(line.get("where")) or set(line.get("ctx") or [])


def contexts_meet(a, b):
    return not a or not b or bool(set(a) & set(b))


def competes(a, b):
    """Lane 20c: can line b push line a out? Only about the same area AND the same kind of work. A line with no known kind (an older
    save, no `ctx`, a `where` naming no kind) competes only with another line of no known kind: an old line is never treated as
    'any kind of work' and pushed out by a landing-page line."""
    if area_of(a) != area_of(b):
        return False
    ka, kb = line_context(a), line_context(b)
    return (not ka and not kb) or bool(ka & kb)


# Lane 22a: a line holds on EVERY kind of work unless its `where` names a kind of page. Test D: S29 "Buttons and action links ...
# answer the pointer with a slight hover animation" (where: "buttons and clickable calls to action") was learned on a landing page,
# so the dashboard and app pages left it out, and he asked for hover in all three builds. A first fix listed what every page has
# (buttons, backgrounds, ...); review found 24 of 34 unseen wheres missed ('motion and transitions', 'spacing between sections',
# 'focus states'). So the default is flipped: only a short closed list of the page kinds Ghost Intel knows (context_of's two) scopes
# a line, read from the whole `where` (`place` keeps it when the stored `where` was cut at WHERE_MAX_CHARS). The kind of build a line
# was learned on never scopes it here: it only orders (ghost/page.py).
KINDS_OF_PAGE = {
    "landing": re.compile(r"\b(?:landing|marketing|home ?pages?|web ?sites?|sites?|sign ?up pages?|pricing pages?|launch pages?|splash|"
                          r"promo|heroe?s?)\b", re.I),
    "app": re.compile(r"\b(?:dashboards?|apps?|admin|overview pages?|portals?|inbox(?:es)?|data views?|sidebars?|side ?nav\w*)\b", re.I)}
_ANY_PAGE = re.compile(r"\b(?:any|every|all|whole)[\s-]+(?:pages?|screens?|builds?|work|interface)\b|\boverall\b|\beverywhere\b", re.I)
_EXAMPLES = re.compile(r"\b(?:including|especially|such as|like|e\.g\.|for example)\b", re.I)
_NOT = re.compile(r"\b(?:not|outside|except|other than|beyond)\b", re.I)
PLACE_MAX_CHARS = 160


def _kinds_named(text):
    return {k for k, rx in KINDS_OF_PAGE.items() if rx.search(text)}


def scope_of(where):
    """Lane 22a: the kinds of page a `where` names ({'landing'}, {'app'}, or both), or set() = every kind of work. 'buttons and
    clickable calls to action', 'focus states', 'charts on any page' -> set(); 'page and card backgrounds on dashboards' -> {'app'};
    'hero headlines on marketing pages' -> {'landing'}. What follows 'including', 'especially' or 'such as' names examples, not the
    place ('page width, especially phone app screens' -> set()); a kind after a 'not' is the one it leaves out ('everywhere outside
    dashboards' -> {'landing'})."""
    head, *tail = _NOT.split(as_text(where), 1)
    head = _EXAMPLES.split(head, 1)[0]
    kinds = set() if _ANY_PAGE.search(head) else _kinds_named(head)
    if kinds or not tail:
        return kinds
    left = set(KINDS_OF_PAGE) - _kinds_named(tail[0])
    return left if left != set(KINDS_OF_PAGE) else set()


def every_page(where):
    """Lane 22a: does a line with this `where` hold on every kind of work? (it names no kind of page: scope_of)"""
    return not scope_of(where)


_NOPLACE_FILLER = re.compile(r"\b(?:in|on|for|at|of|the|a|an|and|to|with|all|any|every|each|my|his|our|your|always|generally|general|everything|"
                     r"everywhere|overall|whole|build|builds|work|project|projects|page|pages|screen|screens|interface|thing|things)\b", re.I)


def names_no_place(where):
    """Lane 22e: a `where` that narrows the line to nothing: empty, or only words like 'every build', 'any page', 'everywhere'. 'page
    backgrounds' or 'buttons' is a place (every_page is true for them, since no KIND of page is named, but they are narrowed)."""
    w = as_text(where)
    return every_page(w) and not re.sub(r"[^a-z0-9]+", " ", _NOPLACE_FILLER.sub(" ", _EXAMPLES.split(w.lower(), 1)[0])).strip()


def is_standing(line):
    """Lane 22e: a standing rule, a line from his own note that applies to every build: noted, general (the sheet's kind), its whole
    `where` names no kind of page and no place, and not gone against (is_firm: broke more than held, or shaky, ends it). An archived
    line is no longer in the sheet. The page prints these on every project, first, whatever their age or picks (ghost/page.py)."""
    return bool(line.get("noted") and line.get("general") and names_no_place(line.get("place") or line.get("where")) and is_firm(line))


def page_context(line):
    """Lane 22a: the kinds of work whose intent page and plan carry this line (scope_of its whole `where`); set() = every kind.
    Storage (competes) and the guess (ghost/predict.py) keep line_context."""
    return scope_of(line.get("place") or line.get("where"))


def set_place(line, where):
    """Lane 22a: keep the whole `where` (up to PLACE_MAX_CHARS) as `place` when the stored `where` was cut, so a kind of page named
    near its end still scopes the line (page_context). No `place` when the `where` fits."""
    full = norm_where(where, PLACE_MAX_CHARS)
    if full and full != line.get("where"):
        line["place"] = full
    else:
        line.pop("place", None)
    return line


def lasting(line):
    """Lane 22a: a line he taught: his note is behind it, or two picks are (held once, or two picks in its evidence). Room never pushes
    it out (Memory._insert_sheet, Memory._insert, reflect._make_room, sleep's nightly cap: may_leave); only he does, by going against
    it. Test D: S1 'Build dashboards dark' (three picks behind it, one break) and S22 (his note) were pushed out to make room for new
    lines from an app screen."""
    return bool(line.get("noted") or line.get("n_held", 0) >= 1 or len(line.get("evidence") or []) >= 2)


def has_note(line):
    return bool(line.get("noted"))


def may_leave(lines, room, keep, guard=lasting):
    """Lane 22a: the lines room may take when `lines` are over `room`: never a guarded one (on the sheet a lasting line; on a project
    lean a line his note is behind) while they are no more than `keep` (the hard limit: AREA_KEEP_MAX, SHEET_KEEP_MAX, LEAN_KEEP_MAX).
    Over `keep`, any of them, the weakest first, as before lane 22a."""
    if len(lines) <= room:
        return []
    return list(lines) if len(lines) > keep else [l for l in lines if not guard(l)]


def project_kind(state, project, key=None):
    """The kinds of work this project is about, from its name, its lean's wheres and its build records. set() = not known."""
    require_keys(state)
    out = context_of(re.sub(r"[-_]", " ", project or ""))
    try:
        d = state.read_json("lean/%s.json" % (key or safe_name(project)), {}) or {}
        for l in d.get("lines") or []:
            if isinstance(l, dict):
                out |= context_of(l.get("where"))
    except Exception:
        pass
    return out


def _overlap(a, b):
    """Can two lines with these wheres be talking about the same screens? Yes if equal, or if either one holds everywhere."""
    return a == b or not a or not b


def new_line(line_id, text, topic, stance, pick_no, surprise=False, where="", area=None, general=False, unsure=False, ctx=None, noted=False,
             place=None):
    line = {"id": line_id, "text": text.strip()[:LINE_MAX_CHARS], "topic": norm_topic(topic), "stance": norm_stance(stance),
            "where": norm_where(where), "held": 0.0, "broke": 0.0, "n_held": 0, "n_broke": 0,
            "born": pick_no, "touched": pick_no, "surprise": bool(surprise), "rewrites": 0, "challenger": None, "used": pick_no,
            "area": norm_area(area, topic), "general": bool(general)}
    set_place(line, where if place is None else place)       # lane 22a: the whole `where` when it was cut (place = before the cut)
    if unsure:
        line["unsure"] = True                     # how he picked (torn, one quiet pick); his note still makes it firm (is_firm)
    if noted:
        line["noted"] = True                      # lane 21d: his note is behind it, so it is firm (is_firm) and wins a tie
    kinds = context_of(line["where"]) or set(ctx or [])
    if kinds:
        line["ctx"] = sorted(kinds)
    return line


def set_intent(line, why=None, words=None, noted=None, evidence=None):
    """Lane 21d: the intent behind a line, kept beside the rule. Only what is given changes: why (the reason he wants it), words (his own
    words, quoted), noted (his note backs it: firm from then on), evidence (pick ids behind it; added, never dropped)."""
    if line is None:
        return None
    w = " ".join(as_text(why).split())[:WHY_MAX_CHARS]
    q = " ".join(as_text(words).split())[:WORDS_MAX_CHARS]
    if w:
        line["why"] = w
    if q:
        line["words"] = q
    if noted:
        line["noted"] = True                     # his own words back it: firm (is_firm), whatever the pick's mouse said
    ev = [e for e in (evidence or []) if isinstance(e, str) and e]
    if ev:
        have = list(line.get("evidence") or [])
        line["evidence"] = (have + [e for e in ev if e not in have])[-EVIDENCE_MAX:]
    return line


def is_firm(line):
    """Lane 21d: firm when earned. A line backed by his note, or by the same choice twice (born from one pick and held by another, or a
    rewrite citing two picks), is firm, unless it has broken more than it held or is shaky. Only one quiet pick with no note is unsure."""
    if is_shaky(line) or float(line.get("broke", 0)) > float(line.get("held", 0)):
        return False
    if line.get("noted") or line.get("n_held", 0) >= 1 or len(line.get("evidence") or []) >= 2:
        return True
    return float(line.get("held", 0)) > float(line.get("broke", 0)) and not line.get("unsure")


def clearer(old, text, why=None, words=None, where=None, evidence=None):
    """Lane 21d (F4): may this new wording replace the old line in place? Only when it is clearer or better backed: it cites a pick the
    line does not have yet, adds his words or a why the line lacks, or names a narrower place. Equal or vaguer evidence never swaps a
    line, so two equally unsure wordings cannot churn pick after pick."""
    if not as_text(text):
        return False
    have = set(old.get("evidence") or [])
    if any(isinstance(e, str) and e and e not in have for e in (evidence or [])):
        return True
    if as_text(words) and not as_text(old.get("words")):
        return True
    if as_text(why) and not as_text(old.get("why")):
        return True
    w_new, w_old = norm_where(where), old.get("where", "")
    return bool(w_new) and not w_old


def is_weak(line):
    """Held no more than it broke. A strong line is never thrown out just for being unused (the dials may have got there first)."""
    return line.get("held", 0) <= line.get("broke", 0)


def last_used(line):
    """The pick number when a prediction last rested on this line (its birth if never; an older save has neither: 0)."""
    return line.get("used", line.get("born", 0))


def strength(line):
    return (line["held"] + 1.0) / (line["held"] + line["broke"] + 2.0)


def is_shaky(line):
    n = line["held"] + line["broke"]
    return n >= WEAK_MIN_N and strength(line) < WEAK_BELOW


def should_drop(line):
    n = line["held"] + line["broke"]
    return n >= DROP_MIN_N and strength(line) < DROP_BELOW


def can_replace(line):
    """The ONE rule for throwing a line's stance away: it broke at least REPLACE_MIN_BREAKS clicks and broke more clicks than it held.
    Counted in clicks (n_broke, n_held), not in weights, so a half-weight break is still one break. A line from an older save has no counts: 0."""
    nb, nh = line.get("n_broke", 0), line.get("n_held", 0)
    return nb >= REPLACE_MIN_BREAKS and nb > nh


def rank(line, now):
    """higher = keeps its slot. strength x how often needed x how recent, plus a bonus for a surprise."""
    n = line["held"] + line["broke"]
    s = strength(line) if n else NEW_LINE_PRIOR
    age = max(0, now - line["touched"])
    r = s * (1.0 + math.log1p(n)) * (RECENCY ** age)
    if line.get("surprise"):
        r *= SURPRISE_BONUS
    if is_shaky(line):
        r *= 0.7
    if line.get("unsure"):
        r *= UNSURE_RANK
    return r


class Memory:
    """One memory (the sheet, or one project's lean) saved as JSON in the state folder."""

    def __init__(self, state, rel, cap, scope):
        self.state, self.rel, self.cap, self.scope = state, rel, cap, scope
        d = state.read_json(rel, {"lines": [], "next": 1, "pick_no": 0, "learned": []})
        self.lines, self.next_id, self.pick_no, self.learned = d["lines"], d["next"], d["pick_no"], d.get("learned", [])
        self.candidates = d.get("candidates", [])      # sheet only: what one pick has said so far about a would-be sheet line
        self.dials = d.get("dials", {})                # {dial: [click evidence]} see ghost/dials.py
        self.links = d.get("links", [])                # sheet only: context -> dial setting links, see ghost/links.py
        self.links_seen = d.get("links_seen", [])      # picks already counted into the links (a pick counts once)
        self.ended = d.get("ended", [])                # lean only (lane 20c): how the last builds ended, newest last
        self.ctx = d.get("ctx", [])                    # sheet only: "from your history" CONTEXT lines (ghost/seed.py). Plain text with a source and the
                                                       # project each came from; read as background, never counted as a pick (lane 10)
        self._legacy = {k: d[k] for k in ("seed", "seeded") if k in d}   # lane 8 dial items, kept untouched until seed.migrate turns them into ctx
        self.buffer = False          # True: archive rows wait in `pending` until flush(), so a failed learn leaves no trace
        self.pending = []
        self.prefix = "S" if scope == "sheet" else "P"

    def snapshot(self):
        """What save() would write, as plain data (learn puts it in its journal first)."""
        d = {"lines": self.lines, "next": self.next_id, "pick_no": self.pick_no, "learned": self.learned[-500:]}
        if self.candidates:
            d["candidates"] = self.candidates[-CANDIDATES_MAX:]
        if self.dials:
            d["dials"] = self.dials
        for k in ("links", "links_seen", "ctx", "ended"):
            if getattr(self, k):
                d[k] = getattr(self, k)
        d.update(self._legacy)
        return d

    def save(self):
        self.state.write_json(self.rel, self.snapshot())

    def flush(self):
        for row in self.pending:
            self.state.append_jsonl("archive.jsonl", row)
        self.pending = []

    def tick(self):
        self.pick_no += 1

    def get(self, line_id):
        return next((l for l in self.lines if l["id"] == line_id), None)

    def mark_used(self, line_id):
        """A prediction rested on this line: it is not stale."""
        l = self.get(line_id)
        if l:
            l["used"] = self.pick_no

    def add_dial_click(self, name, obs, keep):
        """One click's evidence on one dial. The same pick is counted once; only the newest `keep` clicks stay."""
        rows = self.dials.setdefault(name, [])
        if obs.get("id") and any(r.get("id") == obs["id"] for r in rows):
            return False
        rows.append(obs)
        from . import dials as dials_mod
        dials_mod.trim_rows(rows, keep)                 # over the cap: the oldest row of the most common kind leaves
        return True

    def _archive(self, line, reason, extra=None):
        row = {"scope": self.scope, "memory": self.rel, "reason": reason, "at_pick": self.pick_no, "line": dict(line)}
        if extra:
            row.update(extra)
        if self.buffer:
            self.pending.append(row)
        else:
            self.state.append_jsonl("archive.jsonl", row)

    # ----- scoring -----
    def score(self, line_id, held, weight=1.0):
        """The click agreed (held) or went against (broke) this line, by `weight` (see ghost/lessons.py).
        Weakened, then dropped, if it keeps breaking."""
        l = self.get(line_id)
        if not l:
            return None
        l["held" if held else "broke"] = round(l["held" if held else "broke"] + weight, 3)
        k = "n_held" if held else "n_broke"
        l[k] = l.get(k, 0) + 1
        l["touched"] = self.pick_no
        if held and l.get("unsure") and l["n_held"] >= SHEET_MIN_PICKS - 1:
            l["unsure"] = False                         # a later pick agreed: the line is firm now
        if should_drop(l):
            self.lines.remove(l)
            self._archive(l, "kept being contradicted (held %g, broke %g)" % (l["held"], l["broke"]))
            return "dropped"
        return "shaky" if is_shaky(l) else "ok"

    # ----- writing -----
    def rewrite(self, line_id, text, topic=None, stance=None, where=None, area=None):
        """Replace a line outright (the old words go to the archive, the counts start again). Only propose_change calls this for a
        changed stance, and only after can_replace says so. Empty or missing text is refused."""
        l = self.get(line_id)
        text = as_text(text)
        if not l or not text:
            return False
        if about_position(text):
            self._archive({"text": text}, "refused: about position, not intent")
            return False
        self._archive(l, "rewritten: the fact changed")
        l["text"] = text[:LINE_MAX_CHARS]
        if topic:
            l["topic"] = norm_topic(topic)
        if stance:
            l["stance"] = norm_stance(stance)
        if where is not None:
            l["where"] = norm_where(where)
            set_place(l, where)
        if area:
            l["area"] = norm_area(area, l["topic"])
        l["held"], l["broke"], l["n_held"], l["n_broke"], l["touched"], l["challenger"] = 0.0, 0.0, 0, 0, self.pick_no, None
        l["rewrites"] += 1
        return True

    def narrow(self, line_id, text, topic=None, where=None, area=None):
        """Same stance, new words or a tighter `where` ('in lists and empty states'). The line keeps its held/broke history:
        nothing about what it was right or wrong about has changed, only how precisely it says it."""
        l = self.get(line_id)
        text = as_text(text)
        if not l or not text:
            return False
        if about_position(text):
            self._archive({"text": text}, "refused: about position, not intent")
            return False
        self._archive(l, "narrowed: same stance, words or scope changed (history kept)")
        l["text"] = text[:LINE_MAX_CHARS]
        if topic:
            l["topic"] = norm_topic(topic)
        if where is not None:
            l["where"] = norm_where(where)
            set_place(l, where)
        if area:
            l["area"] = norm_area(area, l["topic"])
        l["touched"] = self.pick_no
        return True

    def sharpen(self, line_id, text, why=None, words=None, where=None, evidence=None, topic=None, area=None, noted=False):
        """Lane 21d (R4): newer, clearer evidence sharpens a line IN PLACE: same id, same stance, history kept, the old words archived.
        Never held back to protect a vaguer wording, never swapped for an equally vague one (clearer). -> 'sharpened:ID' or 'kept:ID'."""
        l = self.get(line_id)
        if not l or not as_text(text):
            return "refused-empty"
        if about_position(text):
            self._archive({"text": text}, "refused: about position, not intent")
            return "refused-position"
        if not clearer(l, text, why, words, where, evidence) and not (noted and not l.get("noted")):
            self._archive({"text": as_text(text), "why": as_text(why)}, "kept %s: the new wording is not clearer or better backed" % line_id)
            return "kept:" + line_id
        self._archive(l, "sharpened: newer, clearer evidence (history kept)")
        l["text"] = as_text(text)[:LINE_MAX_CHARS]
        if topic:
            l["topic"] = norm_topic(topic)
        if where is not None and norm_where(where):
            l["where"] = norm_where(where)
            set_place(l, where)
            kinds = context_of(l["where"])
            if kinds:
                l["ctx"] = sorted(kinds)
        if area:
            l["area"] = norm_area(area, l["topic"])
        set_intent(l, why, words, noted, evidence)
        l["touched"] = self.pick_no
        l["rewrites"] = l.get("rewrites", 0) + 1
        return "sharpened:" + line_id

    def propose_change(self, line_id, text, topic=None, stance=None, where=None, broke=None, held_now=None, area=None, **tags):
        """Someone says this line should now read `text`.
        - Same stance (or none given): it only narrows or rewords. The line keeps its history ("narrowed:ID").
        - A different stance is the opposite fact, and ONE click never makes it true. The click counts as a break on the line
          (once per learn: `broke` holds the ids already broken this learn, by `contradicts` or by this very proposal) and the line is replaced outright only if can_replace
          says it has now broken enough ("rewrote:ID"). Otherwise the proposal goes to the archive and the line stays ("kept:ID").
          A line this same click SUPPORTED (`held_now`) is not broken by it at all."""
        l = self.get(line_id)
        text = as_text(text)
        if not l or not text:
            return "refused-empty"
        if about_position(text):                      # a rewrite about shown order must not even weaken a line that has a record
            self._archive({"text": text}, "refused: about position, not intent")
            return "refused-position"
        new_stance = norm_stance(stance) or l["stance"]
        if same_stance(new_stance, l["stance"]) or rewords(new_stance, l["stance"]):     # lane 21a: other words, same stance
            return "narrowed:" + line_id if self.narrow(line_id, text, topic, where, area) else "refused"
        if held_now is not None and line_id in held_now:
            self._archive({"text": text, "topic": topic, "stance": new_stance}, "held back: this click supported %s, so it is not a break" % line_id)
            return "kept:" + line_id
        if broke is None:
            broke = set()                              # called outside a learn: this proposal is the click
        if line_id not in broke:                       # an opposite proposal IS the click going against the line: one break per learn
            broke.add(line_id)                         # (a different wording of the SAME stance never gets here: same_stance sent it to narrow)
            if self.score(line_id, held=False, weight=1.0) == "dropped":
                return self._insert(text, topic, new_stance, where, surprise=True, area=area, **tags)     # the line is gone: the new fact starts fresh
        l = self.get(line_id)
        if l and can_replace(l):
            return "rewrote:" + line_id if self.rewrite(line_id, text, topic, new_stance, where, area) else "refused"
        self._archive({"text": text, "topic": norm_topic(topic), "stance": new_stance, "where": norm_where(where)},
                      "held back: %s broke %d, held %d (a line is replaced after %d breaks and more breaks than holds)" % (
                          line_id, l.get("n_broke", 0) if l else 0, l.get("n_held", 0) if l else 0, REPLACE_MIN_BREAKS))
        return "kept:" + line_id

    def add(self, text, topic, stance, surprise=False, changed=None, where=None, broke=None, held_now=None, area=None, general=None, unsure=False,
            ctx=None, noted=False, evidence=None):
        """A new line gets in by taking an empty slot, or by replacing the weakest if it is stronger. Returns what happened.
        The same topic and `where` with another stance is an OPPOSITE claim about the same screens: see propose_change.
        The same topic with a different `where` is not a clash: that is exactly how the brain narrows."""
        text = as_text(text)
        if not text:
            return "empty"
        if about_position(text):
            self._archive({"text": text, "topic": topic, "stance": stance}, "refused: about position, not intent")
            return "refused-position"
        place = where                                  # lane 22a: the whole `where`, kept as `place` when the stored one is cut
        topic, stance, where = norm_topic(topic), norm_stance(stance), norm_where(where)
        real_topic = topic != "other"
        mine = [l for l in self.lines if not l.get("from_history")]     # a history line (lane 8 state not yet moved) never absorbs a live lesson
        same = next((l for l in mine if real_topic and l["topic"] == topic and same_stance(l["stance"], stance) and l.get("where", "") == where), None)
        if same:                                      # the same fact again is evidence, not a new line
            same["touched"] = self.pick_no
            return "already-known:" + same["id"]
        clash = next((l for l in mine if real_topic and l["topic"] == topic and not same_stance(l["stance"], stance)
                      and _overlap(l.get("where", ""), where)), None)
        if clash:
            if changed is not None:
                if clash["id"] in changed:            # this line was already changed by this click: once is enough
                    return "skipped-already-changed:" + clash["id"]
                changed.add(clash["id"])
            return self.propose_change(clash["id"], text, topic, stance, where, broke, held_now, area=area, general=general, unsure=unsure,
                                       ctx=ctx, noted=noted)
        if self.scope == "sheet":                     # checked AFTER the clash: sharper, not longer, the sheet never says one thing twice
            same = next((l for l in mine if same_line(l, {"text": text, "topic": topic, "stance": stance})), None)
            if same:
                same["touched"] = self.pick_no
                return "already-known:" + same["id"]
        return self._insert(text, topic, stance, where, surprise, changed, area=area, general=general, unsure=unsure, ctx=ctx, noted=noted,
                            place=place, evidence=evidence)

    def _insert(self, text, topic, stance, where, surprise=False, changed=None, area=None, general=None, unsure=False, ctx=None, noted=False,
                place=None, evidence=None):
        if general is None:
            general = self.scope == "sheet"
        line = new_line("%s%d" % (self.prefix, self.next_id), text, topic, stance, self.pick_no, surprise, where, area, general, unsure, ctx,
                        noted, place)
        set_intent(line, evidence=evidence)           # lane 22a: the picks behind it count before room is judged (lasting)
        if changed is not None:
            changed.add(line["id"])                   # a line born in this learn is not changed again in the same learn
        if self.scope == "sheet":
            return self._insert_sheet(line, changed)
        if len(self.lines) < self.cap:
            self.lines.append(line)
            self.next_id += 1
            return "added:" + line["id"]
        # lane 22a: room never takes a line his note is behind from a project's lean, and keeps a new one past LEAN_MAX (up to
        # LEAN_KEEP_MAX). Test D T3: lines turned away from the sheet filled Fieldnote's lean and pushed out seven of his notes.
        free = may_leave(self.lines + [line], self.cap, LEAN_KEEP_MAX, has_note)
        stale = [l for l in free if l is not line and self.pick_no - last_used(l) >= STALE_AFTER and is_weak(l)]
        if stale:                                     # a WEAK one-off fact nothing has used lately makes room first, whatever its rank
            old = min(stale, key=lambda l: (last_used(l), rank(l, self.pick_no)))
            self.lines.remove(old)
            self._archive(old, "not used by a prediction in %d picks: made room" % (self.pick_no - last_used(old)))
            self.lines.append(line)
            self.next_id += 1
            return "replaced:%s->%s" % (old["id"], line["id"])
        weakest = min((l for l in free if l is not line), key=lambda l: rank(l, self.pick_no), default=None)
        if weakest is not None and rank(line, self.pick_no) > rank(weakest, self.pick_no):
            self.lines.remove(weakest)
            self._archive(weakest, "pushed out by a stronger new line")
            self.lines.append(line)
            self.next_id += 1
            return "replaced:%s->%s" % (weakest["id"], line["id"])
        if line in free:
            self._archive(line, "not stronger than the weakest line (%s)" % (weakest or min(self.lines, key=lambda l: rank(l, self.pick_no)))["id"])
            return "archived-new"
        self.lines.append(line)                       # lasting, and nothing here may leave for it: kept past LEAN_MAX
        self.next_id += 1
        return "added:" + line["id"]

    def _insert_sheet(self, line, changed=None):
        """Lane 20c: room per area (AREA_MAX each, self.cap in all). When there is no room, the new line may only push out a line it
        competes with (same area AND an overlapping kind of work), and only one weaker than itself. New work never erases old.
        Lane 22a: and never a lasting line (his note or two picks behind it): room never pushes one out. A new lasting line with no line
        it may push out is kept past the room (up to AREA_KEEP_MAX in its area and SHEET_KEEP_MAX in all), so a rule he gave once
        reaches every build; the page picks what one build sees. Only past those limits, or for a line one quiet pick taught, is the new
        line archived-new, and the learn puts it on the project lean with a sheet candidate (lane 21a), as before."""
        mine = [l for l in self.lines if area_of(l) == area_of(line)]
        if len(self.lines) < self.cap and len(mine) < AREA_MAX:
            self.lines.append(line)
            self.next_id += 1
            return "added:" + line["id"]
        # lane 21a: a line born in this same learn is never the one pushed out (a note's asks do not evict each other), and a tie goes
        # to the newer line: in Test C his "a face beside each name" tied an older unsure line, lost, and was never learned.
        # `changed` = the ids this learn wrote: never pushed out by the same learn (no fallback: no rival = archived-new, and the learn
        # then puts the line on the project lean)
        competing = [l for l in mine if competes(l, line) and l["id"] not in (changed or ())]
        rivals = [l for l in competing if not lasting(l)]
        weakest = min(rivals, key=lambda l: rank(l, self.pick_no)) if rivals else None
        # lane 21d (F4): a tie goes to the new line only when it is better backed (his note behind it, none behind the old one), so
        # two equally unsure lines never swap places pick after pick
        r_new = rank(line, self.pick_no)
        if weakest is not None and (r_new > rank(weakest, self.pick_no) or (r_new == rank(weakest, self.pick_no) and line.get("noted")
                                                                             and not weakest.get("noted"))):
            self.lines.remove(weakest)
            self._archive(weakest, "pushed out by a new line at least as strong, about the same area and kind of work")
            self.lines.append(line)
            self.next_id += 1
            return "replaced:%s->%s" % (weakest["id"], line["id"])
        if lasting(line) and len(mine) < AREA_KEEP_MAX and len(self.lines) < SHEET_KEEP_MAX:
            self.lines.append(line)                   # lane 22a: kept past the room; nothing he taught leaves for it
            self.next_id += 1
            return "added:" + line["id"]
        if weakest is not None:
            self._archive(line, "not stronger than the weakest line it competes with (%s)" % weakest["id"])
        elif competing and r_new <= min(rank(l, self.pick_no) for l in competing):
            self._archive(line, "not stronger than the weakest line it competes with (%s)" % min(
                competing, key=lambda l: rank(l, self.pick_no))["id"])
        else:
            self._archive(line, "no room in %s and no line there it may push out (about the same kind of work, and not one his notes "
                                "or two picks taught): kept nothing out" % area_of(line))
        return "archived-new"

    def note_candidate(self, pick_id, topic, stance, where, text):
        """Sheet only. Write down that THIS pick said this about the user in general. Returns how many different picks have now said it.
        A sheet line is only made when SHEET_MIN_PICKS picks agree; until then the line starts on the project lean."""
        key = (norm_topic(topic), norm_stance(stance), norm_where(where))
        c = next((c for c in self.candidates if (c["topic"], c["where"]) == (key[0], key[2]) and same_stance(c["stance"], key[1])), None)
        if c is None:
            c = {"topic": key[0], "stance": key[1], "where": key[2], "text": as_text(text)[:LINE_MAX_CHARS], "picks": []}
            self.candidates.append(c)
            del self.candidates[:-CANDIDATES_MAX]
        if pick_id and pick_id not in c["picks"]:
            c["picks"].append(pick_id)
        c["text"] = as_text(text)[:LINE_MAX_CHARS] or c["text"]
        return len(c["picks"]) if pick_id else 1

    def note_project(self, topic, stance, where, text, project):
        """Sheet only (lane 20c). Write down that this PROJECT asked for this one-element thing. -> how many different projects have."""
        key = (norm_topic(topic), norm_stance(stance), norm_where(where), "element")
        c = next((c for c in self.candidates if c.get("element") and (c["topic"], c["where"]) == (key[0], key[2])
                  and (same_stance(c["stance"], key[1]) or similar_text(c["text"], as_text(text)))), None)
        if c is None:
            c = {"topic": key[0], "stance": key[1], "where": key[2], "text": as_text(text)[:LINE_MAX_CHARS], "picks": [], "element": True,
                 "projects": []}
            self.candidates.append(c)
            del self.candidates[:-CANDIDATES_MAX]
        p = safe_name(project)
        if p not in c["projects"]:
            c["projects"].append(p)
        return len(c["projects"])

    def link_candidate(self, topic, stance, where, ref):
        """Remember which project-lean line a one-pick candidate started on (ref = 'lean/alpha.json:P3'), so a later pick that
        SUPPORTS that lean line counts as the second pick behind the sheet line."""
        key = (norm_topic(topic), norm_stance(stance), norm_where(where))
        for c in self.candidates:
            if (c["topic"], c["where"]) == (key[0], key[2]) and same_stance(c["stance"], key[1]) and not c.get("done"):
                c["lean"] = ref
                return True
        return False

    def candidate_for(self, ref):
        return next((c for c in self.candidates if c.get("lean") == ref and not c.get("done")), None)

    def has(self, topic, stance, where):
        t = norm_topic(topic)
        return any(t != "other" and l["topic"] == t and same_stance(l["stance"], stance) and l.get("where", "") == norm_where(where) for l in self.lines)

    def retire_broken(self, keep=()):
        """A line that broke more clicks than it held, at least BROKEN_MIN times, leaves (to the archive). It must not sit on the sheet
        being used fork after fork. `keep` = ids written this click (a line is never judged on the click that wrote it)."""
        out = []
        for l in list(self.lines):
            if l["id"] in keep:
                continue
            if l.get("n_broke", 0) >= BROKEN_MIN and float(l["broke"]) > float(l["held"]):
                self.lines.remove(l)
                self._archive(l, "broke more than it held (held %g, broke %g)" % (l["held"], l["broke"]))
                out.append(l["id"])
        return out

    def ordered(self):
        return sorted(self.lines, key=lambda l: -rank(l, self.pick_no))


# ---------------------------------------------------------------- the one key maker
# Every file, folder and tag named after a project or a build gets its name here, and every comparison of two project names goes
# through same_project. scripts/static_check.py (project-key) fails on a second cleaner or a raw comparison in ghost/ or hooks/.
KEY_MAX = 80                 # characters in a key: the longest file name made from one (a build's own file, its temp copy) stays under 255
_KEY_HASH = 24
_PLAIN = re.compile(r"[a-z0-9_-]+")
_HASHED = re.compile(r"[a-z0-9_-]{1,%d}~[0-9a-f]{%d}" % (KEY_MAX - _KEY_HASH - 1, _KEY_HASH))
RESERVED = ("general",)      # intent/general.json. Every other file Ghost Intel keeps beside the project files starts with "_".


def _fold(name):
    """A name as it is compared: one Unicode form and no case, so an accent typed two ways or a capital is the same name."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", name).casefold())


def _key(ident, reserved=()):
    """The file name of one folded name: the name itself while it is plain (a-z 0-9 _ -), short and not a name Ghost Intel keeps
    for itself; else the plain start of it, "~" and a hash of ALL of it. "~" is in no plain key, so two names never share one."""
    mine = ident in reserved or bool(reserved) and ident.startswith("_") and re.search(r"[a-z0-9]", ident)
    if _PLAIN.fullmatch(ident) and len(ident) <= KEY_MAX and not mine:
        return ident
    read = "".join(_PLAIN.findall(unicodedata.normalize("NFKD", ident)))[:KEY_MAX - _KEY_HASH - 1]
    return "%s~%s" % (read if re.search(r"[a-z0-9]", read) else "id",
                      hashlib.sha256(ident.encode("utf-8", "surrogatepass")).hexdigest()[:_KEY_HASH])


@functools.lru_cache(maxsize=4096)
def _project_key(name):
    return _key(_fold(name).replace(" ", "") or "unknown", RESERVED)


def safe_name(project):
    """The one project key: the lean file's name, and the name of everything else kept per project. Capitals, plain spaces and the
    Unicode form do not count ("My App", "myapp" and "MyApp" are one project, and so is "Café" typed either way); every other
    character does ("north+shop" is not "north=shop", "Café" is not "Cafe"). A key is never a name: do not pass one back in."""
    return _project_key(project if isinstance(project, str) and project else str(project or "unknown"))


def same_project(a, b):
    """Are these two spellings one project? The only way two project names are compared."""
    if not (isinstance(a, str) and a.strip() and isinstance(b, str) and b.strip()):
        return a == b                                    # a missing name is no project: it matches only another missing one
    return safe_name(a) == safe_name(b)


def among(name, names):
    """Is this project one of these, however each was spelled?"""
    return any(same_project(name, n) for n in names)


@functools.lru_cache(maxsize=4096)
def build_key(name):
    """Keep the aliases used in build commands without losing punctuation inside a name or splitting an emoji."""
    ident = _fold(name).strip().rstrip("!?").rstrip()
    if _HASHED.fullmatch(ident):
        return ident
    if not any(c == "_" or unicodedata.category(c)[0] in "LMNS" for c in ident):
        return ""
    # A standalone number in "Build #1" can also be written "Build 1" or "build-1".
    ident = re.sub(r"(?<!\S)#(?=[0-9]+(?: |$))", "", ident)
    return _key(re.sub(" +", "-", ident))


def key_label(key):
    """A key as a person reads it: its plain start."""
    return key.split("~", 1)[0]


def stored_key(key):
    """Allow only an actual key when a command already has a file name."""
    if not (_HASHED.fullmatch(key) or key and key == safe_name(key)):
        raise ValueError("--project is required")
    return key


def _legacy_plain(name):
    return "".join(_PLAIN.findall(name.lower()))


def plain_letters(name):
    """Only the a-z and 0-9 of a name, to find it as a word in a file name. Never a storage key."""
    return _legacy_plain(name or "").replace("-", "").replace("_", "")


def old_keys(project):
    """The keys older versions gave this name, without today's: what the one-time move (rekey_once) looks for."""
    name = project or "unknown"
    first = _legacy_plain(name)
    whole = " ".join(unicodedata.normalize("NFC", name).lower().split())
    second = first if re.search(r"[a-z0-9]", first) or first == whole else "id~" + hashlib.sha256(whole.encode("utf-8", "surrogatepass")).hexdigest()[:24]
    long = "%s~%s" % (second[:55], hashlib.sha256(second.encode()).hexdigest()[:24])     # its part of a build's own file name
    return [k for k in dict.fromkeys((second or "unknown", first or "unknown", long)) if k != safe_name(project)]


def old_notice(project):
    """The mark older versions left in <state>/notices/ once this project was told about the history seed."""
    first = _legacy_plain(project)
    return "seed-%s-%s" % (first if re.search(r"[a-z0-9]", first) else "",
                           hashlib.sha256(project.encode("utf-8", "surrogateescape")).hexdigest()[:16])


def old_build_key(name):
    """The key older versions gave a build name: cut at 80, every character but a-z 0-9 _ - turned into a dash."""
    return "-".join(_PLAIN.findall(str(name or "").lower())).strip("-")[:80]


REKEYED = "keys.json"        # <state>/keys.json: the one-time move below has run


def known_names(state, pending=()):
    """{key: [every spelling of that project the logs and records hold]}. Read by the one-time jobs only: it reads both logs."""
    out = {}

    def add(rec):
        name = rec.get("project") if isinstance(rec, dict) else None
        if isinstance(name, str) and name.strip() and name not in out.setdefault(safe_name(name), []):
            out[safe_name(name)].append(name)
    for rel in ("forks.jsonl", "record.jsonl"):
        for r in state.read_jsonl(rel):
            add(r)
    for r in pending:
        add(r)
    for folder in ("seeds", "builds", "review-pending"):
        for stem in _stems(state, folder):
            add(_record(state, "%s/%s.json" % (folder, stem)))
    for rel in _review_files(state):                     # a kept review names its project in full
        add(_record(state, rel))
    return out


ENDS = ("", ".prev")         # a file of the state and its last good copy: each is found and moved on its own


def _listed(state, *parts):
    """The names in one folder of the state: [] when it is not there or is a link (nothing is moved through one). A folder that
    is there and cannot be read raises, so the move is not marked as done over files it never saw."""
    p = state.path("/".join(parts))
    if os.path.islink(p):
        return []
    try:
        return sorted(os.listdir(p))
    except (FileNotFoundError, NotADirectoryError):
        return []


def _stems(state, folder, ext=".json"):
    """Every file in one folder of the state, without its ending. A save that was cut off can leave only the last good copy."""
    return sorted({f[:-len(e)] for f in _listed(state, folder) for e in (ext, ext + ".prev") if f.endswith(e)})


def _review_files(state):
    """review/<key>/<run>.json and review/<key>/approved/<run>.json, as paths in the state."""
    return [folder + "/" + stem + ".json" for key in _listed(state, "review")
            if not os.path.islink(state.path("review/" + key))
            for folder in ("review/" + key, "review/" + key + "/approved") for stem in _stems(state, folder)]


def _record(state, rel):
    """Some older records have a backup even though State no longer keeps one for this folder."""
    rec = state.read_json(rel, None)
    if rec is None and os.path.lexists(state.path(rel + ".prev")):
        rec = state.read_json(rel + ".prev", None)
    return rec


def _move(state, old, new):
    """A backup belongs to its own primary. Never fill a hole in a different spelling's pair."""
    if old == new:
        return False
    a, b = state.path(old), state.path(new)
    # Keep the primary at both names until its backup has moved. A retry can recognize its own unfinished pair by identity.
    if os.path.isfile(a) and os.path.isfile(b) and not os.path.islink(a) and not os.path.islink(b) and os.path.samefile(a, b):
        if os.path.lexists(a + ".prev") and not os.path.lexists(b + ".prev"):
            os.replace(a + ".prev", b + ".prev")
        os.remove(a)
    elif os.path.lexists(b) or os.path.lexists(b + ".prev"):
        return True
    elif os.path.lexists(a) and os.path.lexists(a + ".prev"):
        os.link(a, b, follow_symlinks=False)
        os.replace(a + ".prev", b + ".prev")
        os.remove(a)
    elif os.path.lexists(a):
        os.replace(a, b)
    elif os.path.lexists(a + ".prev"):
        os.replace(a + ".prev", b + ".prev")
    return False


def _aside(state, rel):
    """Take a file no single project can be shown to own out of every project's reach, whole: <state>/unowned/<its old path>."""
    state.dirs(state.path("unowned/" + os.path.dirname(rel)))
    for end in ENDS:
        a, b, n = state.path(rel + end), state.path("unowned/" + rel + end), 0
        if os.path.lexists(a):
            while os.path.lexists(b):
                n += 1
                b = state.path("unowned/%s.%d%s" % (rel, n, end))
            os.replace(a, b)


def _drop(state, rel):
    for end in reversed(ENDS):
        path = state.path(rel + end)
        if os.path.lexists(path):
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)


def _union(first, second):
    rows = list(first or [])
    for item in second or []:
        if item not in rows:
            rows.append(item)
    return rows


def _joined(mine, theirs, intent=False):
    """A retry can see the merged file and either input. Match by content and return the ids the sheet must follow."""
    out, lines, ids = {**theirs, **mine}, [], {}
    fields = ("what", "why") if intent else ("text", "topic", "stance", "where")
    prefix = "I" if intent else "P"
    n = max([int(mine.get("next") or 1)] + [int(d) + 1 for l in mine.get("lines") or [] for d in re.findall(r"\d+$", str(l.get("id")))])
    have = {}
    for source in (mine, theirs):
        for row in source.get("lines") or []:
            signature = tuple(as_text(row.get(k)) for k in fields)
            kept = have.get(signature) if source is theirs else None
            if kept is None:
                kept = dict(row)
                if source is theirs or not kept.get("id"):
                    kept["id"] = "%s%d" % (prefix, n)
                    n += 1
                have[signature] = kept
                lines.append(kept)
            elif row.get("evidence"):
                kept["evidence"] = _union(kept.get("evidence"), row["evidence"])
            if source is theirs and row.get("id"):
                ids[row["id"]] = kept["id"]
    out["lines"] = lines
    if intent:
        if mine.get("left_out") or theirs.get("left_out"):
            out["left_out"] = {**(theirs.get("left_out") or {}), **(mine.get("left_out") or {})}
        for k in ("fonts", "unknown"):
            if mine.get(k) or theirs.get(k):
                out[k] = _union(mine.get(k), theirs.get(k))
        return out, ids
    out.update(next=n, pick_no=max(int(mine.get("pick_no") or 0), int(theirs.get("pick_no") or 0)))
    for k in ("learned", "ended"):
        both = _union(mine.get(k), theirs.get(k))
        if both:
            out[k] = both
    a, b = mine.get("dials") or {}, theirs.get("dials") or {}
    dials = {k: _union(a.get(k), b.get(k)) for k in {**a, **b}}
    if dials:
        out["dials"] = dials
    return out, ids


def rekey_once(state, journal=None):
    """Return a failed attempt's error without marking it complete. The next use must try again, even on this State."""
    root = getattr(state, "root", None)
    if root is None or getattr(state, "_rekeyed", False):
        return
    if not os.path.exists(os.path.join(root, REKEYED)):
        try:
            with state.lock():
                if not os.path.exists(os.path.join(root, REKEYED)):
                    _rekey(state, journal)
                    if not os.access(root, os.W_OK):
                        return  # The scan succeeded. Only the marker must wait for a writable open.
                    state.write_json(REKEYED, {"version": 1})
        except OSError as error:
            return error
    state._rekeyed = True


def require_keys(state, journal=None):
    """A legacy path can belong to a different project until the whole scan succeeds."""
    error = rekey_once(state, journal)
    if error:
        raise error


def _unowned_snapshot(rel, journal):
    return "unowned/journal/%s.json" % _key("%s@%s" % (rel, journal.get("jid")))


def journal_files(state, journal):
    """An older process may have committed a snapshot after the move. Only redirect what it saved, never the new owner's file."""
    require_keys(state, journal)
    files = dict(journal["files"])
    for row in journal.get("record") or []:
        name = row.get("project")
        if not isinstance(name, str) or not name:
            continue
        key = safe_name(name)
        to = "lean/%s.json" % key
        if to in files:
            continue
        for old in old_keys(name):
            rel = "lean/%s.json" % old
            if rel not in files:
                continue
            mine, theirs = state.read_json(to, None), files.pop(rel)
            files[to], ids = _joined(mine, theirs) if mine is not None else (theirs, {})
            if isinstance(files.get("sheet.json"), dict):
                _redirect(files["sheet.json"], "sheet.json", {key: [name]}, {old: key}, {old: ids})
    for rel in list(files):
        if rel.startswith("lean/") and rel.endswith(".json") and len(rel[5:-5]) > KEY_MAX:
            files[_unowned_snapshot(rel, journal)] = files.pop(rel)
    return files.items()


def _rekey(state, journal=None):
    """A file goes only to the ONE project known to have made it: the full name stored in it (a seed record, a build, a review),
    else the one project in the logs an older version gave that key. Two old files of one project are joined. A file two
    projects made, or one whose key a known project now has, is set aside whole (_aside): no project reads it by its name."""
    if journal is None:
        journal = state.read_json("journal.json", None)
    journal = journal if isinstance(journal, dict) else {}
    pending = dict(journal.get("files") or [])
    names = known_names(state, journal.get("record") or [])
    owner = {}                                           # an old key -> the one project that made it (None: more than one did)
    for key, spellings in names.items():
        for old in {o for n in spellings for o in old_keys(n)}:
            owner[old] = key if owner.get(old, key) == key and old not in names else None
    fallback = owner.get("unknown")
    if fallback and not any(_legacy_plain(n) for n in names[fallback]):
        del owner["unknown"]                             # a single unnamed fallback does not establish ownership
    line_ids, obsolete = {}, []
    for folder, ext in (("lean", ".json"), ("intent", ".json"), ("pages", ".md")):
        stems = set(_stems(state, folder, ext))
        if folder == "lean":
            stems.update(rel[5:-5] for rel in pending if rel.startswith("lean/") and rel.endswith(".json"))
        for old in sorted(stems):
            if old not in owner or folder == "intent" and old in RESERVED:     # intent/general.json is everyone's, never a project's
                continue
            rel, to = "%s/%s%s" % (folder, old, ext), "%s/%s%s" % (folder, owner[old], ext)
            if not owner[old]:
                _aside(state, rel)
                if rel in pending:
                    pending[_unowned_snapshot(rel, journal)] = pending.pop(rel)
                continue
            if rel not in pending and to not in pending and not _move(state, rel, to):
                continue
            if folder == "pages":
                _aside(state, rel)
                continue
            mine = pending[to] if to in pending else state.read_json(to, None)
            theirs = pending[rel] if rel in pending else state.read_json(rel, None)
            try:
                both, ids = _joined(mine, theirs, folder == "intent") if mine is not None else (theirs, {})
            except (AttributeError, TypeError, ValueError):
                _aside(state, rel)
                continue
            if folder == "lean":
                line_ids[old] = ids
            state.write_json(to, both)
            if rel in pending:
                # The original journal can still replay the newer snapshot if cleanup stops halfway.
                _drop(state, rel)
                del pending[rel]
                pending[to] = both
            else:
                if to in pending:
                    pending[to] = both
                obsolete.append(rel)
    seeds = {}                                           # a seed record names its project in full
    for stem in _stems(state, "seeds"):
        rec = _restore_record(state, "seeds/%s.json" % stem)
        name = rec.get("project") if isinstance(rec, dict) else None
        if isinstance(name, str) and name.strip() and stem in old_keys(name) + [safe_name(name)]:
            seeds.setdefault(safe_name(name), []).append((stem, rec))
    for key, got in seeds.items():
        old = [stem for stem, _ in got if stem != key]
        if old and (len(got) > 1 or _move(state, "seeds/%s.json" % old[0], "seeds/%s.json" % key)):
            # two records of one project: the newest says what the person chose last, and of two as new an opt-out stands
            when = lambda rec: rec.get("at") if isinstance(rec.get("at"), (int, float)) and not isinstance(rec.get("at"), bool) else 0
            last = max((rec for _, rec in got), key=lambda rec: (when(rec), rec.get("status") == "forgotten"))
            state.write_json("seeds/%s.json" % key, last)
            for stem in old:
                _drop(state, "seeds/%s.json" % stem)
    for stem in _stems(state, "builds"):                 # a build record names its build and its project in full
        rec = state.read_json("builds/%s.json" % stem, None)
        if not isinstance(rec, dict):
            continue
        b, at, p = stem.partition("@")
        build, name = rec.get("build"), rec.get("project")
        if isinstance(build, str) and b == old_build_key(build) and build_key(build):
            b = build_key(build)
        if p and isinstance(name, str) and p in old_keys(name):
            p = safe_name(name)
        if _move(state, "builds/%s.json" % stem, "builds/%s%s%s.json" % (b, at, p)):
            _aside(state, "builds/%s.json" % stem)
    for stem in _stems(state, "review-pending"):         # a waiting review names its project and its run
        rec = _restore_record(state, "review-pending/%s.json" % stem)
        if isinstance(rec, dict) and isinstance(rec.get("project"), str) and isinstance(rec.get("run_id"), str):
            if _move(state, "review-pending/%s.json" % stem, review_marker(rec["project"], rec["run_id"])):
                _drop(state, "review-pending/%s.json" % stem)
    emptied = set()
    for rel in _review_files(state):                     # a kept review names its project in full: each run goes to its own
        rec = _restore_record(state, rel)
        name = rec.get("project") if isinstance(rec, dict) else None
        folder, key, rest = rel.split("/", 2)
        if isinstance(name, str) and name.strip() and key in old_keys(name):
            to = "/".join((folder, safe_name(name), rest))
            state.dirs(state.path(os.path.dirname(to)))
            if _move(state, rel, to):
                _aside(state, rel)
            emptied.update(("%s/%s/approved" % (folder, key), "%s/%s" % (folder, key)))
    for rel in sorted(emptied, key=len, reverse=True):   # a folder left empty goes; one that still holds a run stays
        with contextlib.suppress(OSError):
            os.rmdir(state.path(rel))
    for rel in ("reflect.json", "sheet.json"):
        current = state.read_json(rel, None)
        if isinstance(current, dict):
            before = repr(current)
            _redirect(current, rel, names, owner, line_ids)
            if repr(current) != before:
                state.write_json(rel, current)
        if isinstance(pending.get(rel), dict):
            _redirect(pending[rel], rel, names, owner, line_ids)
    if pending:
        journal["files"] = [[rel, data] for rel, data in pending.items()]
        state.write_json("journal.json", journal)
    # Keep the inputs until the sheet and any committed snapshot can find their new line ids, even after a crash.
    for rel in obsolete:
        _drop(state, rel)


def _restore_record(state, rel):
    rec = _record(state, rel)
    if isinstance(rec, dict) and not os.path.lexists(state.path(rel)) and os.path.lexists(state.path(rel + ".prev")):
        os.replace(state.path(rel + ".prev"), state.path(rel))
    return rec


def _redirect(sheet_, rel, names, moved, line_ids):
    if rel == "reflect.json":
        for old, key in moved.items():
            if old in sheet_:
                sheet_.setdefault(key or "unowned/" + old, sheet_.pop(old))
        return

    def ref(r):                                          # "lean/<key>.json:P3", the line a sheet line or candidate started on
        f, sep, line = r.partition(".json:") if isinstance(r, str) else ("", "", "")
        old = f[5:]
        if not sep or not f.startswith("lean/") or old not in moved:
            return r
        if not moved[old]:
            return "unowned/" + r
        return "lean/%s.json:%s" % (moved[old], line_ids.get(old, {}).get(line, line))
    for c in sheet_.get("candidates") or []:         # how many projects asked for a thing: one project is never counted twice
        if isinstance(c, dict) and isinstance(c.get("projects"), list):
            keys = (moved.get(p, p) for p in c["projects"] if isinstance(p, str))
            c["projects"] = list(dict.fromkeys(k for k in keys if k))
        if isinstance(c, dict) and "lean" in c:
            c["lean"] = ref(c["lean"])
    for l in sheet_.get("lines") or []:
        if isinstance(l, dict) and "from_lean" in l:
            l["from_lean"] = ref(l["from_lean"])
    for c in sheet_.get("ctx") or []:                # a history line tagged with a file's name is tagged with the project's name
        tag = c.get("project") if isinstance(c, dict) else None
        key = moved.get(tag) or (tag if "~" in tag and tag in names else None) if isinstance(tag, str) else None
        if key and safe_name(tag) not in names:
            c["project"] = names[key][0]


def review_marker(project, run_id):
    """<state>/review-pending/<project key>@<run id>.json. "@" is in no key and no run id, so no two reviews share a marker."""
    return "review-pending/%s@%s.json" % (safe_name(project), run_id)


_migrating = False


def _ensure_migrated(state):
    """The one-time move of lane 8 history (lines marked from_history on a lean, dial items in a `seed` bucket) to the general
    context (ghost/seed.migrate_once), on EVERY path that loads a memory: GHOST_AUTOSEED=0 and a hand `ghost-fork seed` included. Once
    it has run, this is one stat. It never raises: a failed move leaves the old state alone and is tried again next time."""
    require_keys(state)
    if _migrating or getattr(state, "root", None) is None or os.path.exists(os.path.join(state.root, "seeds", "_migrated-lane10.json")):
        return
    try:
        from . import seed as _seed
        _seed.migrate_once(state)                  # it sets _migrating itself while it works, so its own loads do not start it again
    except Exception:
        pass


# A line names this project's own CONTENT (its data, its subject) when it uses one of these words or the project's own name.
# Used ONLY by the one-time carry of older lean lines (no model call there); live lines are sorted by the learn call itself.
_CONTENT = re.compile(
    r"\b(categor(?:y|ies)|regulars?|customers?|clients?|orders?|money|spending|spend|budgets?|totals?|revenue|sales|income|expenses?|"
    r"transactions?|invoices?|accounts?|products?|inventory|stock|prices?|pricing|finances?|financial|payments?|subscriptions?|members?|"
    r"students?|patients?|bookings?|tickets?|today's)\b", re.I)


def _name_words(key, names=()):
    """How a project's name can appear in a line: each word of every spelling the logs hold, and each part of its key with anything
    but letters between its letters (the key "bluefinch" is the name "Blue Finch": a key is not the name)."""
    words = [w for n in names for w in re.findall(r"[^\W_]+", _fold(n)) if len(w) >= 3]
    parts = [t for t in re.split(r"[-_]", key_label(key)) if len(t) >= 3]
    whole = [r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(_fold(n).strip()) for n in names if n.strip()]      # the name itself, however short
    return whole + [r"\b%s\b" % re.escape(w) for w in dict.fromkeys(words)] + [r"\b%s\b" % r"[\W_]*".join(map(re.escape, t)) for t in parts]


def _names_project(text, key, names=()):
    low = _fold(text or "")
    return bool(_CONTENT.search(low)) or any(re.search(w, low) for w in _name_words(key, names))


def _strip_project(where, key, names=()):
    """A `where` with this project's own content words and name taken out ('category card progress bars' -> 'card progress bars')."""
    w = _CONTENT.sub(" ", where or "")
    for t in _name_words(key, names):
        w = re.sub(t, " ", w, flags=re.I)
    return norm_where(w)


def looks_general(line, key, names=()):
    """An older lean line (no `general` tag) that reads as the person's taste in general: it does not name this project's content
    or the project itself (its key, and every spelling of its name in `names`), it is not history, and it did not break more than
    it held."""
    if "general" in line or line.get("from_history") or float(line.get("broke", 0)) > float(line.get("held", 0)):
        return False
    return bool(as_text(line.get("text"))) and not _names_project(line.get("text"), key, names)


def carry_once(state):
    """Lane 19r, once per state: lean lines written before lines said general/project are offered to the sheet when they look general,
    as weak (`unsure`) lines, strongest first, through Memory.add (so the 12-line cap and the same-thing check hold, and anything pushed
    out goes to archive.jsonl). The lean keeps its lines. The project's content words are taken out of a `where` ('finance
    dashboards' -> 'dashboards'). A carried line that clashes with one already there is held back and never counts as a break on it. Never raises; a failure leaves everything as it was and is tried again on the next load."""
    require_keys(state)
    root = getattr(state, "root", None)
    if root is None or _migrating or os.path.exists(os.path.join(root, CARRY_MARKER)):
        return None
    folder = os.path.join(root, "lean")
    files = sorted(f for f in os.listdir(folder) if f.endswith(".json")) if os.path.isdir(folder) else []
    if not files:
        return None
    try:
        with state.lock():
            if os.path.exists(os.path.join(root, CARRY_MARKER)):
                return None
            sh = Memory(state, "sheet.json", SHEET_ROOM, "sheet")
            offers, names = [], known_names(state)
            for f in files:
                project = f[:-5]
                d = state.read_json("lean/" + f, {}) or {}
                for l in d.get("lines") or []:
                    if isinstance(l, dict) and looks_general(l, project, names.get(project, ())):
                        offers.append((project, l))
            out = []
            for project, l in sorted(offers, key=lambda x: -rank(x[1], x[1].get("touched", 0))):
                where = _strip_project(l.get("where", ""), project, names.get(project, ()))
                res = sh.add(l["text"], l.get("topic"), l.get("stance"), where=where, area=l.get("area"), general=True, unsure=True,
                             broke={x["id"] for x in sh.lines})       # an old line offered once is never a break on a line already there
                nid = res.split(":", 1)[1].split("->")[-1] if res.startswith(("added:", "replaced:")) else None
                if nid and sh.get(nid):
                    sh.get(nid)["from_lean"] = "lean/%s.json:%s" % (project, l.get("id"))
                out.append(res)
            if offers:
                sh.save()
            state.write_json(CARRY_MARKER, {"offered": len(offers), "results": out})
            return out
    except Exception:
        return None


def sheet(state):
    _ensure_migrated(state)
    carry_once(state)
    return Memory(state, "sheet.json", SHEET_ROOM, "sheet")


def lean(state, project):
    return lean_at(state, safe_name(project))


def lean_at(state, key):
    """The lean kept under this key (a lean file's name without .json): for code that walks the files, which holds keys, not names."""
    _ensure_migrated(state)
    return Memory(state, "lean/%s.json" % key, LEAN_MAX, "lean:" + key)


def project_rel(state, folder, project):
    """<folder>/<this project's key>.json, once any file an older version left under another key has moved (rekey_once)."""
    require_keys(state)
    return "%s/%s.json" % (folder, safe_name(project))


CTX_SHOW_MAX = 5      # context lines the page and the model prompt show, at most (short and plain: history is only a little background)


def history_status(lean_mem):
    """The seed record's status for this project ('seeded', 'same repo', 'forgotten', ...) or None."""
    if getattr(lean_mem, "state", None) is None:
        return None
    rec = lean_mem.state.read_json(os.path.join("seeds", os.path.basename(lean_mem.rel)), None)
    return rec.get("status") if isinstance(rec, dict) else None


def context_lines(sheet_mem, lean_mem, limit=CTX_SHOW_MAX):
    """The "from your history" context lines a project reads (the general layer only: they live on the sheet), at most `limit`: the
    user-level notes first, then the newest, one project at a time in turn so one busy repo cannot fill the list. A project whose
    history was forgotten (`ghost-fork seed --forget`) reads none. They are TEXT: they never touch a dial, a pick, `sure` or the gate."""
    if history_status(lean_mem) == "forgotten":
        return []
    rows = sorted((c for c in getattr(sheet_mem, "ctx", []) if as_text(c.get("text"))),
                  key=lambda c: (c.get("kind") != "user", -int(c.get("ts") or 0), c.get("id", "")))
    by = {}
    for c in rows:
        by.setdefault(c.get("project", ""), []).append(c)
    out = []
    while by and len(out) < limit:
        for k in list(by):
            out.append(by[k].pop(0))
            if not by[k]:
                del by[k]
            if len(out) >= limit:
                break
    return out


def reads_chars(state, project):
    """The size (characters) of everything a prediction for this project actually reads: the lines, the dial evidence, the history
    bucket and the links. The raw record and archive are never read by a prediction, so they are not counted."""
    import json as _json
    sh, ln = sheet(state), lean(state, project)
    part = {"sheet_lines": sh.lines, "lean_lines": ln.lines, "sheet_dials": sh.dials, "lean_dials": ln.dials, "context": context_lines(sh, ln), "links": sh.links}
    return len(_json.dumps(part, separators=(",", ":")))


def effective_lines(sheet_mem, lean_mem, same_place=False):
    """What the brain reads for this project. When the sheet and the project lean disagree on a topic,
    THE PROJECT LEAN WINS: the sheet line for that topic is left out here (and flagged in `overridden`).
    same_place=True (lane 21d: the intent page and the build writer): only when they also talk about the same place (_overlap of their
    `where`), so a project line about the hero visual's shadow never hides a sheet line about the recommended plan's glow.
    A line a lane 8 seed wrote ("from_history") is never read here: history is context text now (context_lines), and
    seed.migrate moves those lines there; until it has run they are simply skipped."""
    mine = [l for l in lean_mem.ordered() if not l.get("from_history")]
    lean_topics = {l["topic"]: l for l in mine if l["topic"] != "other"}
    kept, overridden = [], []
    for l in sheet_mem.ordered():
        if l.get("from_history"):
            continue
        m = lean_topics.get(l["topic"])
        if m is not None and same_place:
            m = next((x for x in mine if x["topic"] == l["topic"] and _overlap(x.get("where", ""), l.get("where", ""))), None)
        if m is not None:
            overridden.append((l, m))
            continue
        kept.append(l)
    return kept, mine, overridden
