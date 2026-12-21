"""See what the user saw. Each option's HTML becomes a picture (headless Chrome, same viewport as ghost/render.py),
and the model describes the picture in plain design words. Cached by a hash of the option's exact text.

Drawing uses ONLY the headless-shell build of Chromium (a plain command-line program, macOS type "UIElement"):
no Dock icon, no window, nothing on the user's screen. It never starts the Google Chrome app (that one shows a Dock icon
every time, even headless). If no headless shell is installed, drawing raises RenderError and the description is
built from the option's code instead (source = "code"), so nobody mistakes it for sight.
"""
import base64, glob, hashlib, html as html_mod, json, math, os, re, shutil, subprocess, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor

from . import dials as dials_mod, focus as focus_mod, render

_LOCK = threading.Lock()     # one read-modify-write of see.json at a time, in this process
fallback_count = 0          # how many options were described from code because a picture could not be made (never cached)

DESCRIBE_SYS = (
    "You describe web page screenshots in plain design words for a design memory. You will be given picture files "
    "to open with the Read tool. They are the options of ONE design choice. For each picture write 40 to 70 words covering: "
    "layout (one column, split, grid, centered), density (sparse, medium, dense), light or dark, type size and weight, spacing "
    "(tight, even, airy), copy length (short, medium, long), and the one thing the eye lands on first. Describe only what is visible. "
    "Never mention which number the picture is beyond the key. Then place every picture on these scales, a whole number 0 to 4, or null "
    "when a scale does not apply (for example no words to judge). Rate the pictures against each other AND against the scale words, so "
    "two options that differ get different numbers on the scale they differ on:\n%s\n"
    "Reply with only a JSON object whose keys are the file names and values are {\"text\": the description, \"dials\": {scale: number or null}}."
    % dials_mod.rubric())

DIALS_SYS = (
    "You place web page options on fixed design scales from plain descriptions of what each one looks like. "
    "Use a whole number 0 to 4, or null when a scale does not apply to that option. Rate the options against each other "
    "AND against the scale words, so the same look gets the same number on any page. The scales:\n%s\n"
    "Reply with only a JSON object whose keys are the option keys and values are {scale: number or null}." % dials_mod.rubric())


def option_key(html):
    return hashlib.sha1(("v1|" + html).encode("utf-8", "replace")).hexdigest()[:20]


def _doc(text):
    return render._doc(text)


def headless_shell():
    """Path of the headless-shell program, or None. GHOST_SHELL overrides. Never returns the Chrome app."""
    env = os.environ.get("GHOST_SHELL")
    if env:
        return env if os.path.exists(env) else None
    hits = sorted(glob.glob(os.path.expanduser(
        "~/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell")))
    return hits[-1] if hits else None


def render_png(html_text, out_path):
    """Draw one option at 1280x800 with the headless shell and save a PNG. Raises RenderError if it cannot."""
    shell = headless_shell()
    if not shell:
        raise render.RenderError("no headless shell installed (the Chrome app is never used: it shows a Dock icon)")
    work = tempfile.mkdtemp(prefix="ghost-shot-")
    try:
        page = os.path.join(work, "p.html")
        with open(page, "w") as f:
            f.write(_doc(html_text).replace("</head>", "<style>%s</style></head>" % render.SETTLE_CSS, 1))
        cmd = [shell, "--disable-gpu", "--no-first-run", "--hide-scrollbars", "--disable-extensions",
               "--user-data-dir=" + os.path.join(work, "profile"), "--window-size=%d,%d" % (render.VIEW_W, render.VIEW_H),
               "--virtual-time-budget=3000", "--screenshot=" + out_path, "file://" + page]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise render.RenderError("headless shell took too long")
        if not os.path.exists(out_path) or os.path.getsize(out_path) < 500:
            raise render.RenderError("headless shell saved no picture")
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---- lane 19k: a choice about one section is read on that section
# A section fork's options are the same page except one part further down (the Alex v3 build, 2026-12-13: #subs, #taxes). Drawn from the
# top at 1280x800 the three pictures were the same bytes, so the reading said "described identically" and nothing was learned. Now the
# part that differs is found (in the HTML, else in the page as its scripts drew it) and every option is drawn framed on that part.

_STRIP = re.compile(r"<!--.*?-->|<script\b.*?</script\s*>|<style\b.*?</style\s*>|<title\b.*?</title\s*>|<template\b.*?</template\s*>",
                    re.S | re.I)
_TAG = re.compile(r"<(/?)([a-zA-Z][\w:-]*)([^>]*)>")
_ID = re.compile(r"""(?:^|\s)id\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.I)
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_SAFE_ID = re.compile(r"^[A-Za-z][\w-]*$")
# the reading sees the section lit and the rest of the page dimmed (as on its card), with no blue outline or tags to describe
SECTION_CSS = ".ghost-chip,#ghost-lost{display:none!important}#ghost-spot{outline:none!important}"


def _body(doc):
    doc = _STRIP.sub("", doc)
    m = re.search(r"<body\b[^>]*>(.*)</body\s*>", doc, re.S | re.I)
    return m.group(1) if m else doc


def _id_spans(doc):
    """{id: (start, end)} of every element with an id that appears once, by a plain tag scan (a missing close tag ends at its parent's)."""
    stack, spans, seen = [], {}, set()
    for m in _TAG.finditer(doc):
        close, name, attrs = m.group(1), m.group(2).lower(), m.group(3)
        if close:
            k = next((k for k in range(len(stack) - 1, -1, -1) if stack[k][0] == name), None)
            if k is None:
                continue
            for _, start, ident in stack[k:]:
                if ident:
                    spans[ident] = (start, m.end())
            del stack[k:]
            continue
        hit = _ID.search(attrs)
        ident = next((g for g in hit.groups() if g is not None), None) if hit else None
        if ident is not None:
            if ident in seen:
                spans.pop(ident, None)
                ident = None
            else:
                seen.add(ident)
        if name in _VOID or attrs.rstrip().endswith("/"):
            if ident:
                spans[ident] = (m.start(), m.end())
            continue
        stack.append((name, m.start(), ident))
    return {k: v for k, v in spans.items() if k in seen}


def _norm(t):
    return re.sub(r"\s+", " ", t).strip()


def _section_in(docs):
    """The smallest element (by id) whose content differs between the options while the rest of the page is the same. None if none."""
    bodies = [_body(d) for d in docs]
    spans = [_id_spans(b) for b in bodies]
    common = set(spans[0]).intersection(*spans[1:])
    best = None
    for ident in common:
        if not _SAFE_ID.match(ident):
            continue
        parts = [_norm(b[sp[ident][0]:sp[ident][1]]) for b, sp in zip(bodies, spans)]
        if len(set(parts)) < 2:
            continue
        rest = {_norm(b[:sp[ident][0]] + b[sp[ident][1]:]) for b, sp in zip(bodies, spans)}
        size = max(len(p) for p in parts)
        if len(rest) == 1 and (best is None or size < best[0]):
            best = (size, ident)
    return "#" + best[1] if best else None


# ---- lane 19o: a section switched by CSS on the <html> tag
# The shop-tracker build of 2026-12-13 14:23: the options of #trend, #best and #tax were the same page except data-l-best="b" on <html>,
# and the CSS did the rest ([data-l-best="b"] #best .body {...}). Body and drawn page were identical, so no part was found and nothing
# was learned. The part is the element every rule keyed on the changed attribute styles.
_ROOT = re.compile(r"<html\b([^>]*)>", re.I)
_ATTR = re.compile(r"""([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")
_CSS = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.S | re.I)
_IDSEL = re.compile(r"#(-?[A-Za-z_][\w-]*)")


def _root_attrs(doc):
    m = _ROOT.search(doc)
    return {a.group(1).lower(): next(g for g in a.groups()[1:] if g is not None) for a in _ATTR.finditer(m.group(1))} if m else {}


def _section_by_style(docs):
    """'#id' when the options differ only in attributes on <html> and every CSS rule keyed on those attributes styles inside one element
    (the outermost such element). None for a whole-page switch (a rule with no id, or rules on two separate parts) or anything else."""
    docs = list(dict.fromkeys(docs))
    if len(docs) < 2 or len({_norm(_ROOT.sub("", d, 1)) for d in docs}) != 1:
        return None
    attrs = [_root_attrs(d) for d in docs]
    names = {k for a in attrs for k in a if len({x.get(k) for x in attrs}) > 1}
    if not names:
        return None
    css = re.sub(r"/\*.*?\*/", "", " ".join(_CSS.findall(docs[0])), flags=re.S)
    keyed = re.compile(r"\[\s*(?:%s)\s*(?:[~|^$*]?=|\])" % "|".join(re.escape(n) for n in sorted(names)), re.I)
    spans = _id_spans(_body(docs[0]))
    hits = set()
    for sel in re.findall(r"([^{}]+)\{", css):
        for part in sel.split(","):
            m = keyed.search(part)
            if not m:
                continue
            ident = next((i for i in _IDSEL.findall(part[m.end():]) if i in spans and _SAFE_ID.match(i)), None)
            if ident is None:
                return None                # a rule on the page as a whole, or on a part with no id: not one section
            hits.add(ident)
    outer = [h for h in hits if all(spans[h][0] <= spans[o][0] and spans[o][1] <= spans[h][1] for o in hits)]
    return "#" + outer[0] if outer else None


def dump_dom(html_text):
    """The page as its scripts drew it (headless shell --dump-dom). Raises RenderError if it cannot."""
    shell = headless_shell()
    if not shell:
        raise render.RenderError("no headless shell installed")
    work = tempfile.mkdtemp(prefix="ghost-dom-")
    try:
        page = os.path.join(work, "p.html")
        with open(page, "w") as f:
            f.write(_doc(html_text))
        cmd = [shell, "--disable-gpu", "--no-first-run", "--disable-extensions",
               "--user-data-dir=" + os.path.join(work, "profile"), "--window-size=%d,%d" % (render.VIEW_W, render.VIEW_H),
               "--virtual-time-budget=3000", "--dump-dom", "file://" + page]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
        except subprocess.TimeoutExpired:
            raise render.RenderError("headless shell took too long")
        if "<" not in out:
            raise render.RenderError("headless shell gave no page")
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def differing_section(htmls):
    """'#id' of the one part of the page the options differ in, or None (one option, a whole-page change, or no shell to look with).
    Read from the HTML first (no browser); a page whose parts are drawn by its scripts is read as drawn."""
    htmls = list(dict.fromkeys(htmls))
    if len(htmls) < 2:
        return None
    hit = _section_in(htmls) or _section_by_style(htmls)
    if hit or _norm(_body(htmls[0])) != _norm(_body(htmls[1])) or not headless_shell():
        return hit                         # the HTML itself differs outside any one part: a whole-page change
    try:
        with ThreadPoolExecutor(max_workers=len(htmls)) as ex:
            return _section_in(list(ex.map(dump_dom, htmls)))
    except render.RenderError:
        return None


# ---- lane 21b: look-alike options are told apart by what differs
# Test C (Tally landing, 2026-12-13): both refine rounds were four variants of ONE page, each with one change in a DIFFERENT part (a bigger
# first quote, a price toggle, a three-step strip, a blue closing panel). No single part differed between all of them, so nothing was
# framed, the four top-of-page pictures were the same, and the reading wrote the same words four times. Now each option's own change is
# found in its code (what it has that the others share, what it lacks), named in plain hints for the reading, and drawn framed on it.
VARIANT_MAX_SHARE = 0.25      # an option is a variant when its own change is at most this share of its page...
VARIANT_MIN_CHUNKS = 40       # ...and the page is a real page (a handful of boxes is not "a page with one change")
CHANGE_ID = "ghost-change"
_PIECE = re.compile(r"(<script\b.*?</script\s*>)|<style\b[^>]*>(.*?)</style\s*>|<!--.*?-->|(<[^>]*>)|([^<]+)", re.S | re.I)
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_SECTIONISH = {"section", "header", "footer", "nav", "aside", "article", "form"}
_PAGEWIDE = re.compile(r"^\s*(?:html|body|:root|\*)\b", re.I)


def _pieces(doc):
    """The page as (kind, text, start) pieces: whole scripts, CSS rules, tags and runs of words. Whitespace does not count."""
    out = []
    for m in _PIECE.finditer(doc):
        if m.group(1):
            out.append(("script", _norm(m.group(1)), m.start()))
        elif m.group(2) is not None:
            for r in _RULE.finditer(m.group(2)):
                sel = _norm(re.sub(r"^.*\{", "", r.group(1)))       # a rule inside @media keeps its own selector
                out.append(("css", "%s{%s}" % (sel, _norm(r.group(2))), m.start(2) + r.start()))
        elif m.group(3):
            out.append(("tag", _norm(m.group(3)), m.start()))
        elif m.group(4) and m.group(4).strip():
            out.append(("text", _norm(m.group(4)), m.start()))
    return out


def _count(pieces):
    c = {}
    for k, t, _ in pieces:
        c[(k, t)] = c.get((k, t), 0) + 1
    return c


def _words(t, n):
    w = t.split()
    return " ".join(w[:n]) + (" ..." if len(w) > n else "")


def _hint(added, removed):
    """What the code of one option changes, in short plain parts (the picture stays the truth)."""
    parts = []
    text = [t for k, t in added if k == "text"]
    if text:
        parts.append('adds the words "%s"' % _words(" ".join(text), 14))
    tags = [re.sub(r"\s+style\s*=\s*(\"[^\"]*\"|'[^']*')", "", t) for k, t in added if k == "tag" and not t.startswith("</")]
    if tags:
        parts.append("adds or changes the element %s" % ", ".join(tags[:2])[:160])
    css = [t for k, t in added if k == "css"]
    if css:
        parts.append("adds or changes the styles %s" % "; ".join(c[:110] for c in css[:3]))
    if any(k == "script" for k, _ in added):
        parts.append("adds a script (something moves or reacts)")
    gone = [t for k, t in removed if k in ("text", "tag", "css") and not t.startswith("</")]
    if gone:
        parts.append("drops %s" % "; ".join(g[:90] for g in gone[:2]))
    return "; ".join(parts) or "no change in the code from the others"


def _open_at(doc, pos):
    """The elements open at `pos`, outermost first, as (name, start of the start tag, its attributes)."""
    stack = []
    for m in _TAG.finditer(doc, 0, pos + 1):
        if m.start() > pos:
            break
        close, name, attrs = m.group(1), m.group(2).lower(), m.group(3)
        if close:
            k = next((k for k in range(len(stack) - 1, -1, -1) if stack[k][0] == name), None)
            if k is not None:
                del stack[k:]
        elif name not in _VOID and not attrs.rstrip().endswith("/"):
            stack.append((name, m.start(), attrs))
    return stack


def _region_start(doc, pos):
    """The start of the part of the page a change at `pos` belongs to: the outermost section-like element around it, else the outermost
    element inside <body> (and <main>). None when it is the page itself."""
    stack = [s for s in _open_at(doc, pos) if s[0] not in ("html", "head", "body", "main")]
    if pos < len(doc) and doc[pos] == "<":                       # a start tag itself: the element it opens counts as around the change
        m = _TAG.match(doc, pos)
        if m and not m.group(1) and m.group(2).lower() not in _VOID and (not stack or stack[-1][1] != pos):
            stack.append((m.group(2).lower(), pos, m.group(3)))
    if not stack:
        return None
    hit = next((s for s in stack if s[0] in _SECTIONISH), None)       # the outermost section-like part: a page part, not one row of it
    return (hit or stack[0])[1]


def _class_pos(doc, sel):
    """Where the first element a CSS selector's first class or id names starts in the body. None when it names none (a page-wide rule)."""
    if _PAGEWIDE.match(sel):
        return None
    body = re.search(r"<body\b", doc, re.I)
    start = body.start() if body else 0
    for kind, name in re.findall(r"([.#])(-?[A-Za-z_][\w-]*)", sel):
        pat = (r"""<[a-zA-Z][^>]*\bclass\s*=\s*["'][^"']*(?<![\w-])%s(?![\w-])""" if kind == "." else
               r"""<[a-zA-Z][^>]*\bid\s*=\s*["']?%s(?![\w-])""") % re.escape(name)
        m = re.compile(pat, re.I).search(doc, start)
        if m:
            return m.start()
    return None


def _mark_region(doc, start):
    """The page with the element starting at `start` given an id to frame on -> (page, '#id')."""
    m = _TAG.match(doc, start)
    hit = _ID.search(m.group(3))
    ident = next((g for g in hit.groups() if g is not None), None) if hit else None
    if ident and _SAFE_ID.match(ident) and len(re.findall(r"""\bid\s*=\s*["']?%s(?![\w-])""" % re.escape(ident), doc)) == 1:
        return doc, "#" + ident
    if ident:
        return doc, None
    end = m.start() + 1 + len(m.group(2))
    return doc[:end] + ' id="%s"' % CHANGE_ID + doc[end:], "#" + CHANGE_ID


def variant_changes(htmls, labels=None):
    """When the options are variants of one page (each the same page with its own small change), per option:
    {"hint": what its code changes, in plain parts (led by the agent's label when one was given), "region": the start of the part of
    the page it changes (None = page-wide), "page": the option with that part given an id, "frame": '#id' to frame on (None = draw the
    page from the top)}. None when the options are not variants of one page (directions, a handful of boxes, one option)."""
    if len(htmls) < 2 or len(set(htmls)) < 2:
        return None
    pieces = [_pieces(h) for h in htmls]
    counts = [_count(p) for p in pieces]
    if len(htmls) > 2:              # the shared page: what most options have (each variant changes its own part, the rest agree)
        every = set().union(*counts)
        shared = {k: sorted(c.get(k, 0) for c in counts)[(len(counts) - 1) // 2] for k in every}
    out = []
    for j, h in enumerate(htmls):
        if len(pieces[j]) < VARIANT_MIN_CHUNKS:
            return None
        base = shared if len(htmls) > 2 else counts[1 - j]
        added = [k for k in counts[j] for _ in range(counts[j][k] - base.get(k, 0))]
        removed = [k for k in base for _ in range(base[k] - counts[j].get(k, 0))]
        size = sum(len(t) for _, t in added) + sum(len(t) for _, t in removed)
        if size > VARIANT_MAX_SHARE * max(1, sum(len(t) for _, t, _ in pieces[j])):
            return None
        hint = _hint([k for k in added if not base.get(k)] or added, removed)      # pieces new to the page say more than one more <span>
        label = (labels[j] if labels and j < len(labels) else None) or ""
        if label.strip():
            hint = "the agent named it \"%s\"; its code %s" % (" ".join(label.split())[:120], hint)
        new = {k for k in added if not base.get(k)} or set(added)
        starts = set()                     # every part of the page the change touches: things new to the body, then the parts its rules name
        for k, t, pos in pieces[j]:
            if (k, t) in new and k in ("tag", "text") and re.search(r"<body\b", h[:pos], re.I):
                starts.add(_region_start(h, pos))
        for k, t in added + removed:
            if k == "css":
                p = _class_pos(h, t.split("{", 1)[0])
                starts.add(_region_start(h, p) if p is not None else None)
        start = starts.pop() if len(starts) == 1 else None             # one part: framed on it; several, or the page itself: page-wide
        page, frame = _mark_region(h, start) if start is not None else (h, None)
        out.append({"hint": hint, "region": start, "page": page, "frame": frame})
    if all(c["hint"].endswith("no change in the code from the others") for c in out):
        return None
    return out


def _lead(text):
    """The opening words of a description, the part that must differ between look-alike options."""
    return re.sub(r"[^a-z0-9 ]", "", " ".join(str(text or "").lower().split()))[:60]


def framed(html_text, section):
    """One option as the reader draws it: framed on its section (as its card in the window is), without the card's outline and tags."""
    page = focus_mod.section(_doc(html_text), section)
    return page.replace("</head>", "<style>%s</style></head>" % SECTION_CSS, 1) if "</head>" in page else "<style>%s</style>" % SECTION_CSS + page


def code_description(html_text):
    """Crude plain words from the option's code, no browser at all. Used only when pictures cannot be drawn."""
    t = html_text
    words = len(re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)).split())
    boxes = len(re.findall(r"<(?:div|section|li|article|td)\b", t, re.I))
    bg = re.search(r"body\s*\{[^}]*background(?:-color)?\s*:\s*#([0-9a-fA-F]{6})", t)
    dark = bool(bg) and sum(int(bg.group(1)[i:i + 2], 16) for i in (0, 2, 4)) < 300
    return "(from the code, not from sight) %s page, about %d words of copy, %d boxes, %s" % (
        "dark" if dark else "light or unknown", words, boxes, "dense" if boxes > 25 else ("medium" if boxes > 10 else "sparse"))


# ---- lane 22c: what moves, seen without a model
# Test D (Relay, 2026-12-14 18:31:10): four "chat rain" backgrounds that differ only in how they move were shown as stills, every pair was
# called "look nearly the same" and the card took him 66.9 s; later he approved a still picture of a moving background and 33 s on asked
# where the movement went. Now each page is drawn twice, about 1 s apart, and the two frames are compared pixel by pixel; the page itself
# says which of its animations move what, which way and how fast. No model call; cached by the page's exact text, so a repeat costs nothing.
# Timing: the headless shell runs a page on a virtual clock (it skips the waiting), so a frame "1 s in" takes about 0.2 s to draw. Every
# CSS animation is held at the frame's moment (the shell does not advance them by itself), and requestAnimationFrame runs on the same
# clock, so the two frames are exactly MOTION_GAP apart and the same page always gives the same reading.
MOTION_AT = 1000          # ms after load of the first frame
MOTION_GAP = 1170         # ms to the second: about 1 s, not a whole second, so a loop of 1 s or 0.5 s is never caught at the same point twice
MOTION_W = 320            # the frames are compared at this width (one pixel = 4 x 4 page pixels)
MOTION_STEP = 24          # a pixel changed when a channel moved more than this (of 255), as the look-alike check counts (cardcheck.PIXEL_STEP)
MOTION_PIXELS = 8         # fewer changed pixels than this is still (a blinking caret is not motion)
MASK_W, MASK_H = 64, 40   # where it moves, kept as a grid of cells (5 x 5 frame pixels each)
MOVE_PX = 0.5             # an element moved when its middle moved this far (page px) between the frames: a slow CSS drift is still CSS
MASK_APART = 0.3          # two pages move in different places when more than this share of their moving cells is not shared
MOTION_KEEP = 400         # readings kept on disk (the oldest leave first)
MOTION_VERSION = 4        # 2: both loads draw the same random numbers and clock (v1 read a page that places things at random as moving)
                          # 3: a slow CSS drift is measured as the page's own animation (v2 said "a script changes it")
                          # 4: the page clock is a 10 ms tick on the virtual timers (v3 read performance.now, which counts real
                          #    loading time on a busy machine: a page placed by the clock read as moving 8 of 8 under load)
# The two frames come from two loads of the page. Review of lane 22c: a still page that places a box or picks a quote at random on load
# read as moving (3 of 3 and 2 of 3 runs), and the wrong reading was cached for good. So both loads get the same Math.random (a fixed
# seed), the same crypto.getRandomValues, and one clock (Date and performance.now) that starts at the same fixed moment and moves only
# with the shell's virtual timers: a page then differs between the frames only by what really changes over time.
MOTION_JS = r"""(function(){
  var T=%(t)d, GAP=%(gap)d, READ=%(read)s, d=document, seed=0x2545F491, RealDate=Date, EPOCH=1767225600000;
  Math.random=function(){seed=seed+0x6D2B79F5|0;var t=Math.imul(seed^seed>>>15,1|seed);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296;};
  if(window.crypto&&crypto.getRandomValues)crypto.getRandomValues=function(a){for(var i=0;i<a.length;i++)a[i]=Math.random()*4294967296>>>0;return a;};
  var tick=0;setInterval(function(){tick+=10;},10);performance.now=function(){return tick;};
  var now=function(){return EPOCH+tick;};
  var Fixed=function(){if(!(this instanceof Fixed))return new RealDate(now()).toString();
    return arguments.length?new(Function.prototype.bind.apply(RealDate,[null].concat([].slice.call(arguments)))):new RealDate(now());};
  Fixed.now=now;Fixed.UTC=RealDate.UTC;Fixed.parse=RealDate.parse;Fixed.prototype=RealDate.prototype;window.Date=Fixed;
  window.requestAnimationFrame=function(cb){return setTimeout(function(){cb(performance.now());},16);};
  window.cancelAnimationFrame=function(id){clearTimeout(id);};
  function all(){return d.getAnimations?d.getAnimations():[];}
  function pin(t){all().forEach(function(a){try{a.pause();a.currentTime=t;}catch(e){}});}
  setInterval(function(){pin(T);},40);
  if(!READ) return;
  function look(e){var r=e.getBoundingClientRect(),s=getComputedStyle(e);
    return [r.left+scrollX,r.top+scrollY,r.width,r.height,+s.opacity,s.transform,s.backgroundPosition,s.color,s.backgroundColor,s.filter,s.boxShadow];}
  setTimeout(function(){
    var list=all().slice(0,80), out=[], at=function(){return list.map(function(x){var e=x.effect&&x.effect.target;return e?look(e):null;});};
    pin(T); var a=at(); pin(T+GAP); var b=at(); pin(T);
    list.forEach(function(x,i){
      if(!a[i]) return;
      var e=x.effect.target, tm=x.effect.getTiming();
      out.push({name:String(x.animationName||x.transitionProperty||x.id||''), tag:e.tagName.toLowerCase(),
                cls:(typeof e.className==='string'?e.className:'').trim().split(/\s+/)[0]||'', dur:+tm.duration||0,
                loop:tm.iterations===Infinity, a:a[i], b:b[i]});
    });
    var media=[].slice.call(d.querySelectorAll('canvas,video')).map(function(e){var r=e.getBoundingClientRect();return [e.tagName.toLowerCase(),r.width*r.height];});
    d.documentElement.setAttribute('data-ghost-motion',JSON.stringify({vw:innerWidth,vh:innerHeight,anims:out,media:media}));
  },T-150);
})();"""
_MOTION_ATTR = re.compile(r'data-ghost-motion="([^"]*)"')
_MOVE_WORDS = re.compile(r"\b(mov|animat|drift|float|scroll|slid|rise|rising|fall|spin|turn|pulse|blink|flow|glid|bounc|rotat)", re.I)
_motion_mem = {}
_motion_disk = None


def _first_script(doc, js):
    """The page with `js` running before any script of its own: first thing in <head> (or right after <html> when there is no head)."""
    tag = "<script>%s</script>" % js
    m = re.search(r"<head\b[^>]*>", doc, re.I) or re.search(r"<html\b[^>]*>", doc, re.I)
    return doc[:m.end()] + tag + doc[m.end():] if m else tag + doc


def _motion_key(html_text):
    return hashlib.sha1(("motion%d|%d|%d|" % (MOTION_VERSION, MOTION_AT, MOTION_GAP) + html_text).encode("utf-8", "replace")).hexdigest()


def _motion_file():
    return os.path.join(render.cache_root(), "motion-v%d.json" % MOTION_VERSION)


def _disk():
    """The readings on disk (~/Library/Caches/ghost-intel), read once per process. It is a cache: a file that cannot be read is started
    again (every reading in it can be drawn again)."""
    global _motion_disk
    if _motion_disk is None:
        try:
            with open(_motion_file()) as f:
                got = json.load(f)
            _motion_disk = got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            _motion_disk = {}
    return _motion_disk


def _keep(key, rec):
    """Save one reading: read the file again, add ours, keep the newest MOTION_KEEP, replace the file in one step."""
    global _motion_disk
    with _LOCK:
        _motion_mem[key] = rec
        p = _motion_file()
        try:
            with open(p) as f:
                latest = json.load(f)
            if not isinstance(latest, dict):
                latest = {}
        except (OSError, ValueError):
            latest = {}
        latest.pop(key, None)
        latest[key] = rec
        for k in list(latest)[:max(0, len(latest) - MOTION_KEEP)]:
            del latest[k]
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = "%s.%d.%d.tmp" % (p, os.getpid(), threading.get_ident())
            with open(tmp, "w") as f:
                json.dump(latest, f)
            os.replace(tmp, p)
        except OSError:
            pass                                             # the reading still counts in this process; the next one tries the disk again
        _motion_disk = latest


def _frame(shell, work, name, page, budget, dom):
    """One frame of the page `budget` ms in, as a bitmap MOTION_W wide (and the page as its scripts left it, when dom). Raises RenderError."""
    path, png, bmp = (os.path.join(work, name + ext) for ext in (".html", ".png", ".bmp"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    cmd = [shell, "--disable-gpu", "--no-first-run", "--hide-scrollbars", "--disable-extensions",
           "--user-data-dir=" + os.path.join(work, "p-" + name), "--window-size=%d,%d" % (render.VIEW_W, render.VIEW_H),
           "--virtual-time-budget=%d" % budget, "--screenshot=" + png] + (["--dump-dom"] if dom else []) + ["file://" + path]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise render.RenderError("headless shell took too long")
    if not os.path.exists(png) or os.path.getsize(png) < 200:
        raise render.RenderError("headless shell saved no frame")
    try:
        subprocess.run(["sips", "-s", "format", "bmp", "--resampleWidth", str(MOTION_W), png, "--out", bmp], capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        raise render.RenderError("sips could not read the frame")
    if not os.path.exists(bmp):
        raise render.RenderError("sips could not read the frame")
    from .cardcheck import Skip, _bmp                       # here: cardcheck imports this module
    try:
        pic = _bmp(bmp)
    except Skip as e:
        raise render.RenderError(str(e))
    return pic, (run.stdout if dom else "")


def _diff(a, b):
    """(changed pixels, mask bytes, box (x0, y0, x1, y1) or None) between two frames: a pixel changed when a channel moved more than
    MOTION_STEP. Frames of different sizes are all changed."""
    w, h, sa, ra = a
    if (w, h) != b[:2]:
        return w * h, bytes([1]) * (MASK_W * MASK_H), (0, 0, w - 1, h - 1)
    sb, rb = b[2], b[3]
    mask = bytearray(MASK_W * MASK_H)
    n, x0, y0, x1, y1 = 0, w, h, -1, -1
    for r in range(h):
        x, y = ra[r], rb[r]
        if x == y:
            continue
        row = (r * MASK_H // h) * MASK_W
        for p in range(w):
            i, j = p * sa, p * sb
            if abs(x[i] - y[j]) > MOTION_STEP or abs(x[i + 1] - y[j + 1]) > MOTION_STEP or abs(x[i + 2] - y[j + 2]) > MOTION_STEP:
                n += 1
                mask[row + p * MASK_W // w] = 1
                x0, y0, x1, y1 = min(x0, p), min(y0, r), max(x1, p), max(y1, r)
    return n, bytes(mask), ((x0, y0, x1, y1) if x1 >= 0 else None)


def _where(box, w, h):
    """Where on the first screen the change is, in words."""
    x0, y0, x1, y1 = box
    wide, tall = (x1 - x0 + 1) >= 0.7 * w, (y1 - y0 + 1) >= 0.7 * h
    if wide and tall:
        return "across the whole screen"
    cx, cy = (x0 + x1) / 2.0 / w, (y0 + y1) / 2.0 / h
    v = "top" if cy < 1 / 3.0 else "bottom" if cy > 2 / 3.0 else "middle"
    hz = "left" if cx < 1 / 3.0 else "right" if cx > 2 / 3.0 else "middle"
    if wide:
        return "across the %s of the screen" % v
    if tall:
        return "down the %s of the screen" % hz
    if v == "middle" and hz == "middle":
        return "in the middle of the screen"
    return "in the %s of the screen" % " ".join(x for x in (v, "" if hz == "middle" else hz) if x)


def _way(dx, dy):
    if abs(dy) >= 2 * abs(dx):
        return "up" if dy < 0 else "down"
    if abs(dx) >= 2 * abs(dy):
        return "left" if dx < 0 else "right"
    return "%s and %s" % ("up" if dy < 0 else "down", "left" if dx < 0 else "right")


def _pace(px_s):
    return "very slowly" if px_s < 25 else "slowly" if px_s < 90 else "steadily" if px_s < 300 else "fast"


def _matrix(t):
    """(angle in degrees, scale) of a computed CSS transform ("none", "matrix(...)" or "matrix3d(...)")."""
    v = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", t or "")] if (t or "none") != "none" else []
    a, b = (v[0], v[1]) if len(v) in (6, 16) else (1.0, 0.0)
    return math.degrees(math.atan2(b, a)), math.hypot(a, b)


def _median(v):
    v = sorted(v)
    return v[len(v) // 2] if v else 0.0


def _parts(facts):
    """The page's own animations that visibly change something in MOTION_GAP, grouped by animation and element kind, biggest first:
    [{"what", "way" (or None), "speed" (page px a second), "change" (moves, fades, grows and shrinks, turns, slides its background,
    changes color, changes its glow), "loop" (seconds, or None), "area" (share of the first screen)}]. The way and pace are the middle
    element's, so one element that wraps round to the start of its loop between the two frames does not turn the whole group round."""
    vw, vh = float(facts.get("vw") or render.VIEW_W), float(facts.get("vh") or render.VIEW_H)
    groups = {}
    for x in facts.get("anims") or []:
        a, b = x.get("a"), x.get("b")
        if not isinstance(a, list) or not isinstance(b, list) or len(a) < 11 or len(b) < 11:
            continue
        size = max(a[2] * a[3], b[2] * b[3])
        if size < 16 or max(a[4], b[4]) < 0.02:
            continue                                         # nothing anyone can see
        dx, dy = (b[0] + b[2] / 2.0) - (a[0] + a[2] / 2.0), (b[1] + b[3] / 2.0) - (a[1] + a[3] / 2.0)
        moved = math.hypot(dx, dy) >= MOVE_PX
        (ra, sa), (rb, sb) = _matrix(a[5]), _matrix(b[5])
        change = set()
        if moved:
            change.add("moves")
        if abs(b[4] - a[4]) >= 0.05:
            change.add("fades")
        if abs(rb - ra) >= 0.5:
            change.add("turns")
        elif sa and abs(sb / sa - 1) >= 0.01:
            change.add("grows and shrinks")
        if a[6] != b[6]:
            change.add("slides its background")
        if a[7] != b[7] or a[8] != b[8]:
            change.add("changes color")
        if a[9] != b[9] or a[10] != b[10]:
            change.add("changes its glow")
        if not change and a[5] != b[5]:
            change.add("shifts slightly")                    # its transform changed, by less than any measure above
        if not change:
            continue
        g = groups.setdefault((x.get("name") or "", x.get("tag") or ""), {"n": 0, "area": 0.0, "dx": [], "dy": [], "change": set(),
                                                                          "cls": {}, "dur": x.get("dur") or 0, "loop": bool(x.get("loop"))})
        g["n"] += 1
        g["area"] += size / (vw * vh)
        g["change"] |= change
        if moved:
            g["dx"].append(dx)
            g["dy"].append(dy)
        if x.get("cls"):
            g["cls"][x["cls"]] = g["cls"].get(x["cls"], 0) + 1
    out = []
    for (name, tag), g in groups.items():
        cls = max(g["cls"], key=g["cls"].get) if g["cls"] else ""
        what = "%d %s element%s%s" % (g["n"], tag, "" if g["n"] == 1 else "s", " (.%s)" % cls if cls else "")
        if name and not name.startswith("ghost"):
            what = 'animation "%s" on %s' % (name[:30], what)
        dx, dy = _median(g["dx"]), _median(g["dy"])
        speed = int(round(math.hypot(dx, dy) * 1000.0 / MOTION_GAP))
        g["moved"] = speed > 0 and bool(g["dx"])
        out.append({"what": what, "way": _way(dx, dy) if g["moved"] else None, "speed": speed, "change": sorted(g["change"]),
                    "loop": round(g["dur"] / 1000.0, 1) if g["loop"] and g["dur"] else None, "area": round(min(g["area"], 1.0), 3)})
    out.sort(key=lambda p: -p["area"])
    return out


def _say_part(p):
    bits = []
    if p["way"]:
        bits.append("moves %s %s (about %d px a second)" % (p["way"], _pace(p["speed"]), p["speed"]))
    bits += [c for c in p["change"] if c != "moves"]
    if p["area"] >= 0.6:
        bits.append("over most of the screen")
    if p["loop"]:
        bits.append("looping every %g s" % p["loop"])
    return "%s %s" % (p["what"], ", ".join(bits))


def _fact(moves, share, where, parts, media, running=()):
    """The motion in one short plain line (empty for a still page): what moves, which way, how fast, where. running = the names of the
    page's own CSS animations on something visible: when the pixels changed but none of them measured as a part, the words name them
    (review fix 2: a slow CSS drift was said as "a script changes it")."""
    if not moves:
        return ""
    head = "It moves (two frames %.1f s apart" % (MOTION_GAP / 1000.0)
    pct = "%d%%" % round(100 * share) if share >= 0.005 else "under 1%"
    head += ": %s of the first screen changed, %s)" % (pct, where) if where else ": the first screen hardly changes)"
    if parts:
        return (head + ": " + "; ".join(_say_part(p) for p in parts[:3]) + ".")[:420]
    names = [n for n in dict.fromkeys(running) if n][:3]
    if names:
        return head + ": its CSS animation%s %s change%s it." % ("s" if len(names) > 1 else "", " and ".join('"%s"' % n[:30] for n in names),
                                                                "" if len(names) > 1 else "s")
    big = {m[0] for m in media if isinstance(m, list) and len(m) == 2 and (m[1] or 0) >= 0.05 * render.VIEW_W * render.VIEW_H}
    what = "a canvas drawing" if "canvas" in big else "a video" if "video" in big else "a script"
    return head + ": %s changes it (no CSS animation)." % what


def motion(html_text):
    """What moves on this page, read from two frames MOTION_GAP apart and from the page's own animations, without a model:
    {"moves": bool, "share": share of the first screen that changed, "where": words, "mask": base64 MASK_W x MASK_H cells that changed,
    "parts": the animations that change something (_parts), "fact": one plain line (empty when still)}.
    None when it cannot be told (no headless shell or sips, GHOST_MOTION=0, a drawing that failed): never a guess, never cached."""
    key = _motion_key(html_text)
    with _LOCK:
        got = _motion_mem.get(key) or _disk().get(key)
    if got is not None:
        _motion_mem[key] = got
        return got
    if os.environ.get("GHOST_MOTION", "1").strip() == "0":
        return None
    shell = headless_shell()
    if not shell or not shutil.which("sips"):
        return None
    doc = _doc(html_text)
    page = lambda t, read: _first_script(doc, MOTION_JS % {"t": t, "gap": MOTION_GAP, "read": "true" if read else "false"})
    work = tempfile.mkdtemp(prefix="ghost-motion-")
    try:
        with ThreadPoolExecutor(max_workers=2) as ex:
            first = ex.submit(_frame, shell, work, "a", page(MOTION_AT, True), MOTION_AT, True)
            second = ex.submit(_frame, shell, work, "b", page(MOTION_AT + MOTION_GAP, False), MOTION_AT + MOTION_GAP, False)
            (a, dom), (b, _) = first.result(), second.result()
    except (render.RenderError, OSError, subprocess.SubprocessError):
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    n, mask, box = _diff(a, b)
    m = _MOTION_ATTR.search(dom or "")
    try:
        facts = json.loads(html_mod.unescape(m.group(1))) if m else {}
    except ValueError:
        facts = {}                                           # the page drew, but said nothing readable: the frames still count
    facts = facts if isinstance(facts, dict) else {}
    parts = _parts(facts)
    moves = n >= MOTION_PIXELS or bool(parts)
    share = n / float(a[0] * a[1])
    where = _where(box, a[0], a[1]) if box and n >= MOTION_PIXELS else ""
    running = [x.get("name") for x in facts.get("anims") or [] if isinstance(x, dict) and isinstance(x.get("a"), list) and len(x["a"]) > 4
               and x["a"][2] * x["a"][3] >= 16 and x["a"][4] > 0.02 and not str(x.get("name") or "").startswith("ghost")]
    rec = {"moves": moves, "share": round(share, 4), "where": where, "mask": base64.b64encode(mask).decode("ascii"), "parts": parts,
           "fact": _fact(moves, share, where, parts, facts.get("media") or [], running)}
    _keep(key, rec)
    return rec


def moving(html_text):
    """True / False when this page's motion was read before (in this process or on disk), None when it never was. Draws nothing."""
    key = _motion_key(html_text)
    with _LOCK:
        got = _motion_mem.get(key) or _disk().get(key)
    return None if got is None else bool(got.get("moves"))


def _gist(rec):
    return sorted((p.get("way") or "", _pace(p.get("speed") or 0) if p.get("way") else "", tuple(p.get("change") or ()))
                  for p in rec.get("parts") or [])


def moves_apart(html_a, html_b):
    """Do these two pages MOVE differently (so they are not "the same" even when a still of each looks the same)? One moves and the other
    does not; they move in different places; or their animations move another way, at another pace, or change something else.
    False when either cannot be read (no claim either way)."""
    a, b = motion(html_a), motion(html_b)
    if not a or not b:
        return False
    if a["moves"] != b["moves"]:
        return True
    if not a["moves"]:
        return False
    ma, mb = base64.b64decode(a["mask"]), base64.b64decode(b["mask"])
    union = sum(1 for x, y in zip(ma, mb) if x or y)
    if union and sum(1 for x, y in zip(ma, mb) if x != y) > MASK_APART * union:
        return True
    return _gist(a) != _gist(b)


def _entry(got, name):
    """One picture's part of a reply -> {"text", "dials"}. A bare description (no dials) is accepted: the fork then has no dial positions."""
    v = got.get(name) if isinstance(got, dict) else None
    if isinstance(v, str):
        return {"text": v, "dials": None}
    if isinstance(v, dict) and isinstance(v.get("text"), str):
        return {"text": v["text"], "dials": v.get("dials") if isinstance(v.get("dials"), dict) else None}
    return None


DIALS_FILE = "dials.json"
DIAL_RETRY_AFTER = 600   # seconds before a failed dial call for the same set of options is tried again
DIAL_SETS_MAX = 200      # rated sets of options kept in dials.json (the oldest leave first)


def fork_key(htmls):
    """The dial positions belong to the SET of options rated together (a rating only means something next to the others)."""
    return hashlib.sha1("|".join(sorted(set(option_key(h) for h in htmls))).encode()).hexdigest()[:20]


def _store_set(state, htmls, value):
    """Save one set's ratings (or a failure marker) as the newest entry, then prune: expired failure markers leave, and only the newest
    DIAL_SETS_MAX sets stay (an old fork's ratings are cheap to make again if those options ever come back)."""
    with _LOCK:
        latest = state.read_json(DIALS_FILE, {})
        k = fork_key(htmls)
        latest.pop(k, None)
        latest[k] = value                                    # newest last: the file's order is the age order
        now = time.time()
        latest = {kk: v for kk, v in latest.items() if not (isinstance(v, dict) and "failed_at" in v and now - v["failed_at"] >= DIAL_RETRY_AFTER)}
        for kk in list(latest)[:max(0, len(latest) - DIAL_SETS_MAX)]:
            del latest[kk]
        state.write_json(DIALS_FILE, latest)


def _draw_all(htmls, keys, shots, section=None, variants=None):
    """Draw every option at the same time (each is its own headless-shell process), framed on `section` when there is one, or (lane
    21b) each variant framed on its own change. -> {file name: option index}"""
    first = {}
    for i, k in enumerate(keys):
        first.setdefault(k, i)
    names = {"option-%s.png" % k[:8]: i for k, i in first.items()}
    if variants:
        page = lambda i: framed(variants[i]["page"], variants[i]["frame"]) if variants[i]["frame"] else htmls[i]
    else:
        page = (lambda i: framed(htmls[i], section)) if section else (lambda i: htmls[i])
    with ThreadPoolExecutor(max_workers=len(names)) as ex:
        list(ex.map(lambda n: render_png(page(names[n]), os.path.join(shots, n)), names))
    return names


def _variant_prompt(names, variants):
    lines = ["%s: %s" % (n, variants[i]["hint"] + ("" if variants[i]["frame"] else " (a page-wide change: the picture shows the page top)"))
             for n, i in sorted(names.items())]
    return (". These options are variants of the same page: each is that page with ONE change of its own, and each picture is framed "
            "on the part that option changes. START each description with what makes that option different from the others, in plain "
            "design words (like \"Adds a three-step strip under the hero\" or \"Swaps the plain white for two soft corner glows\"), then "
            "describe that changed part. Never describe two options with the same opening words, and never call them identical. What each "
            "option's code changes (a hint: describe what you see):\n- " + "\n- ".join(lines))


def _check_variants(got, names):
    """Look-alike options described the same way teach nothing: their opening words must differ, and none may say 'identical'."""
    texts = [str((_entry(got, n) or {}).get("text") or "").lower() for n in names]
    leads = [_lead(t) for t in texts]
    if len(set(leads)) < len(leads) or any(re.search(r"identical|same as the other", t) for t in texts):
        raise ValueError("look-alike options described the same way")


def _variant_fallback(variants, i):
    return "(from the code, not from sight) This option %s." % variants[i]["hint"]


def _entries(htmls, state, labels=None):
    """(cache entries per option, dial positions per option or None). When an option is new, ALL the options of the fork are drawn at the
    same time and described in ONE call that also places them on the dials side by side (so two options that differ get different numbers).
    One picture call per fork, as before the dials existed. Safe to call from several threads. Only real picture descriptions are cached;
    a code-based fallback is returned but never saved, so a passing glitch cannot stick (the next fork with these options tries again).
    Lane 21b: variants of one page with a change each in a different part are drawn each on its own change and described by what differs;
    such a reading is saved for that set of options only (next to other options the same page differs in other ways)."""
    global fallback_count
    from . import llm
    keys = [option_key(h) for h in htmls]
    with _LOCK:
        cache = state.read_json("see.json", {})
    section = _section_of(htmls)
    variants = None if section else variant_changes(htmls, labels)
    vset = fork_key(htmls) if variants else None
    cache = {k: e for k, e in cache.items() if _fits(e, section, vset)}    # lane 19o: a reading counts only for the part it was drawn on
    need = [k for k in dict.fromkeys(keys) if k not in cache]
    # lane 22c: what each option does over 1 s (motion: no model, cached by input), read while its picture is drawn. A word card's
    # choice is a fixed page that never moves: not read
    pool = ThreadPoolExecutor(max_workers=max(1, len(set(htmls))))
    reads = {h: pool.submit(motion, h) for h, k in dict.fromkeys(zip(htmls, keys))
             if not (isinstance(cache.get(k), dict) and cache[k].get("source") == "card")}
    moves = lambda: [_read(reads.get(h)) for h in htmls]
    if not need:
        try:
            return _with_motion([cache[k] for k in keys], moves()), option_dials_cached(htmls, state)
        finally:
            pool.shutdown(wait=False)
    shots = tempfile.mkdtemp(prefix="ghost-pics-")           # holds nothing but these option pictures
    names = {}
    try:
        names = _draw_all(htmls, keys, shots, section, variants)
        prompt = "Open, describe and rate each of these picture files in the current folder: %s" % ", ".join(sorted(names))
        if section:
            prompt += (". Each picture is zoomed onto the %s part of the page, shown lit with the rest dimmed: the options are the "
                       "same everywhere else, so describe and rate only the lit part." % section)
        elif variants and len(names) > 1:
            prompt += _variant_prompt(names, variants)
        if labels and not variants and any(labels):
            prompt += ". The agent's own names for them: " + "; ".join(
                "%s: %s" % (n, " ".join(str(labels[i]).split())[:120]) for n, i in sorted(names.items()) if i < len(labels) and labels[i])
        prompt += _motion_prompt(names, moves())
        check = ((lambda o: (_check(llm.parse_json(o), names), _check_variants(llm.parse_json(o), names))) if variants and len(names) > 1
                 else (lambda o: _check(llm.parse_json(o), names)))
        out = llm.ask(DESCRIBE_SYS, prompt, state, "see:" + ",".join(sorted(n[7:15] for n in names)), r"\{", image_dir=shots,
                      validate=check)
        got = llm.parse_json(out)
        ents = {keys[i]: _entry(got, n) for n, i in names.items()}
    except llm.CallCapReached:
        raise
    except Exception as e:                                   # fall back to the code, say so, and do NOT cache it
        with _LOCK:
            fallback_count += len(need)
        say = (lambda k: _variant_fallback(variants, keys.index(k))) if variants else (lambda k: code_description(htmls[keys.index(k)]))
        local = {k: {"text": say(k), "source": "code", "why": str(e)[:160]} for k in need}
        return _with_motion([cache.get(k) or local[k] for k in keys], moves()), [None] * len(htmls)
    finally:
        shutil.rmtree(shots, ignore_errors=True)
        pool.shutdown(wait=False)
    where = dict({"section": section} if section else {}, **({"variant": vset} if vset else {}))
    fresh = {k: dict({"text": re.sub(r"\s+", " ", ents[k]["text"]).strip(), "source": "picture"}, **where) for k in need}
    with _LOCK:                                              # read again, add ours, write: nobody else's entries are lost
        latest = state.read_json("see.json", {})
        latest.update(fresh)
        state.write_json("see.json", latest)
    vecs = None
    if all(ents[k]["dials"] is not None for k in ents):
        rated = {k: dials_mod.clean(ents[k]["dials"]) for k in ents}
        _store_set(state, htmls, rated)
        vecs = [rated[k] for k in keys]
    return _with_motion([cache.get(k) or fresh[k] for k in keys], moves()), vecs or [None] * len(htmls)


def _read(future):
    """A motion reading from its future: None when there is none or it failed (motion only ever adds words; it never stops a reading)."""
    try:
        return future.result() if future is not None else None
    except Exception:
        return None


def _apart(moves):
    """Lane 22c: the motion readings the describer path tells (the prompt and the readings both read this). A motion fact that every
    option on the card shares is no difference between them (four backgrounds that all carry the same toast): it is left out, since it
    tells no option apart and only changes what memory learns. A fact only some options have is kept; so is a single option's (nothing is
    compared), and an option whose motion is unknown is not counted as sharing it."""
    facts = [m.get("fact") if m and m.get("moves") else None for m in moves]
    if len(facts) > 1 and all(facts) and len(set(facts)) == 1:
        return [None] * len(moves)
    return moves


def _motion_prompt(names, moves):
    """Lane 22c: what the describer is told about the options that move (each picture is a still). Empty when none moves, so the
    prompt of a fork of still pages is exactly what it was."""
    moves = _apart(moves)
    lines = ["%s: %s" % (n, moves[i]["fact"]) for n, i in sorted(names.items()) if moves[i] and moves[i].get("moves") and moves[i].get("fact")]
    if not lines:
        return ""
    return (". Each picture is a still, but these pages MOVE (read from two frames about 1 s apart, not guessed): in the description of "
            "each one, say what moves, which way and how fast, in plain design words. What moves:\n- " + "\n- ".join(lines))


def _with_motion(ents, moves):
    """Lane 22c: a moving option's reading says how it moves, so memory can learn motion in words: the describer's own words when they
    do, else the motion fact (no model) added to the end. Nothing is saved: an older reading gets the same words every time."""
    out = []
    for e, m in zip(ents, _apart(moves)):
        if (m and m.get("moves") and m.get("fact") and isinstance(e, dict) and e.get("source") != "card"
                and not _MOVE_WORDS.search(str(e.get("text") or ""))):
            e = dict(e, text="%s %s" % (str(e.get("text") or "").rstrip(), m["fact"]))
        out.append(e)
    return out


_SECTIONS = {}           # in this process: fork key -> the part its options differ in (a script-drawn page costs a browser pass to find)


def _section_of(htmls):
    """The part the options differ in (differing_section), remembered per set of options in this process."""
    k = fork_key(htmls)
    if k not in _SECTIONS:
        if len(_SECTIONS) > 500:
            _SECTIONS.clear()
        _SECTIONS[k] = differing_section(htmls)
    return _SECTIONS[k]


def _fits(entry, section, variant=None):
    """A saved reading fits a fork when it was drawn on the same part of the page (no part = the page from the top). The base page is an
    option on every section card of a build, so a reading drawn on #trend must not stand in for #best. A card's own words always fit.
    Lane 21b: a reading of a variant (described by how it differs from the others) fits only the same set of options."""
    return isinstance(entry, dict) and (entry.get("source") == "card" or (entry.get("section") == section and entry.get("variant") == variant))


def _masked(htmls, vecs):
    """Dials that cannot apply to an option's kind (a text option has no corners) are 'does not apply', whatever the rater said."""
    return [dials_mod.mask(v, dials_mod.kind_of(h)) if v else v for h, v in zip(htmls, vecs)]


def describe_options(htmls, state, labels=None):
    """One plain description per option, in order. labels = the agent's own short names for the options, when it gave any (lane 21b)."""
    return [e["text"] for e in _entries(htmls, state, labels)[0]]


def describe_with_dials(htmls, state, labels=None):
    """(descriptions, dial positions) per option, in order. Dial positions come from the same picture call; options all described
    before (an older save) get them from option_dials."""
    ents, vecs = _entries(htmls, state, labels)
    texts = [e["text"] for e in ents]
    return texts, _masked(htmls, vecs) if all(vecs) else option_dials(htmls, texts, state, ents)


def option_dials_cached(htmls, state):
    """Dial positions from the cache only (no model call). None for every option when this set of options was never rated together."""
    with _LOCK:
        got = state.read_json(DIALS_FILE, {}).get(fork_key(htmls))
    if not got or "failed_at" in got:
        return [None] * len(htmls)
    return _masked(htmls, [dials_mod.clean(got[option_key(h)]) if isinstance(got.get(option_key(h)), dict) else None for h in htmls])


def option_dials(htmls, descs, state, ents=None):
    """Dial positions for a fork whose options were all described BEFORE (so the picture call that rates them did not run): ONE text call
    rates them side by side from their saved descriptions, cached per set of options. No call at all when an option was described from its
    code (the dials then say nothing rather than guess), and a failed call is not tried again for DIAL_RETRY_AFTER seconds."""
    from . import llm
    have = option_dials_cached(htmls, state)
    if all(have):
        return have
    if ents is None:
        with _LOCK:
            cache = state.read_json("see.json", {})
        ents = [cache.get(option_key(h)) or {"source": None} for h in htmls]
    if any(e.get("source") != "picture" for e in ents):
        return [None] * len(htmls)
    with _LOCK:
        mark = state.read_json(DIALS_FILE, {}).get(fork_key(htmls)) or {}
    if time.time() - mark.get("failed_at", 0) < DIAL_RETRY_AFTER:
        return [None] * len(htmls)
    keys = [option_key(h) for h in htmls]
    uniq = list(dict.fromkeys(keys))
    text = {keys[i]: descs[i] for i in range(len(keys))}
    prompt = "\n\n".join("OPTION %s: %s" % (k[:8], text[k]) for k in uniq)
    try:
        got = llm.parse_json(llm.ask(DIALS_SYS, prompt, state, "dials:" + ",".join(k[:8] for k in uniq), r"\{",
                                     validate=lambda o: _check_dials(llm.parse_json(o), [k[:8] for k in uniq])))
    except llm.CallCapReached:
        raise
    except Exception:
        _store_set(state, htmls, {"failed_at": time.time()})
        return [None] * len(htmls)
    fresh = {k: dials_mod.clean(got[k[:8]]) for k in uniq}
    _store_set(state, htmls, fresh)
    return _masked(htmls, [fresh[k] for k in keys])


def _check_dials(got, names):
    if not isinstance(got, dict) or not all(isinstance(got.get(n), dict) for n in names):
        raise ValueError("dial reply missing an option")


def _check(got, names):
    """Every picture has a description (its dials may be missing: then the fork simply has no dial positions)."""
    if not all((_entry(got, n) or {}).get("text") and len(_entry(got, n)["text"]) > 15 for n in names):
        raise ValueError("picture reply missing a description")


def sources(htmls, state):
    cache = state.read_json("see.json", {})
    return [cache.get(option_key(h), {}).get("source") for h in htmls]
