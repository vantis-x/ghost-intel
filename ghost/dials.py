"""The general dials: a short fixed set of neutral 0 to 4 scales that apply to almost any fork. Pure functions, no model calls.

Why: a specific fact ("tiny uppercase table headers") only fits the fork it came from. A dial ("how loud the color is") is in play at
many forks, so every click on any fork is evidence about where the user sits on it, and that evidence carries over to the NEXT fork.

How (an ideal-point choice model, the plain version used in choice research):
- every option gets a position 0..4 on each dial that applies to it (None = does not apply), from the see step, cached.
  Which dials CAN apply depends on the kind of option (KIND_DIALS): a page, a piece of text (a title, a line of copy, a bill) or code.
  A wording fork therefore never moves the roundness dial.
- the user's position on a dial is unknown; we keep a belief over 0, 0.5, ..., 4 (GRID). A click among options that DIFFER on the dial
  (by at least MIN_GAP notches) is evidence: options near the user's position are likely picks, far ones unlikely, and the user sometimes picks
  for a reason the dial does not see (LAPSE). That makes "the middle, not either end" learnable, and a mixed history leaves the
  belief spread out, which lowers sure by itself.
- dials live on the SHEET (they are about the user, every project's clicks) and on the project LEAN (this project's own clicks).
  The lean counts fully, other projects' clicks count OTHER_PROJECT as much: the project still wins. History read by
  `ghost-fork seed` is NOT on the dials at all: it is plain context lines on the sheet (ghost/seed.py, lane 10), read as text only.
- sure = the chance the dials give the top option. Each dial's view is set to its SKILL: how often it predicted the user's OTHER picks
  (leave one out, by value, with a small prior), so a dial that only saw noise is a coin flip however many clicks it has. evidence =
  the PICKS behind the dials in play (each click at most one) times their skill; the gate's safety bound counts those picks.
  No fixed count: every click moves the skill, the belief and the evidence. With no evidence the dials have no opinion at all.
Nothing here knows anything about the person. The scales are neutral; their place on them comes only from clicks.
"""
import math, re

from . import memory

# (name, plain words for the scale, what 0 means, what 2 means, what 4 means). At most MAX_DIALS. Changing a name drops what was learned on it.
VISUAL = (
    ("amount", "how much is shown", "the bare minimum", "a moderate amount", "packed with content"),
    ("roominess", "how roomy the spacing is", "tight", "even", "very airy"),
    ("structure", "how much boxing, grouping and labelling", "flat and plain", "some boxes or groups", "heavily boxed and grouped"),
    ("decoration", "how many extras like icons, avatars, badges, dots or pictures", "none", "a few", "many"),
    ("color", "how loud the color is", "colorless or muted", "some color", "bright and saturated"),
    ("emphasis", "how hard the main thing shouts through size, weight and contrast", "flat and even", "a clear but calm lead", "one huge bold focal point"),
    ("roundness", "how round the corners are", "square", "moderately rounded", "pill shaped"),
    ("word_push", "how hard the words push", "terse labels", "friendly plain sentences", "a sales pitch"),
    ("lightness", "how light the page is", "dark", "mid", "light"),
)
WORDS = (                                    # word_push above doubles as claim strength for words
    ("length", "how long the words run", "a few words", "a sentence or two", "long paragraphs"),
    ("formality", "how formal the words are", "casual and chatty", "plain and neutral", "stiff and formal"),
    ("warmth", "how warm the words feel", "cold and factual", "polite", "very warm and personal"),
)
CODE = (
    ("terseness", "how terse the code is", "spelled out step by step", "balanced", "as short as it can be"),
    ("comments", "how much the code is commented", "no comments", "a few comments", "a comment on most lines"),
    ("naming", "how long the names in the code are", "one or two letters", "short words", "long descriptive names"),
)
DIALS = VISUAL + WORDS + CODE
MAX_DIALS = 16                               # the dials table never grows past this (sharper, not longer)
# The card dials (lane 14, ghost/cards.py): one per kind of card, never rated by a model. A card's choices sit at known places on its own
# dial (the left, hold choice at 0, the right, action choice at 4), so the same belief, skill and gate learn which way the person goes on
# that kind of card. They are not in DIALS (the table the picture model rates) and only ever apply to card options.
CARD = tuple(("verdict_" + k, "which way the person goes on a %s card" % k, "the left choice", "a middle choice", "the right choice")
             for k in ("ship", "rename", "approve", "compare", "review", "assign", "loopback", "satisfied"))
NAMES = tuple(d[0] for d in DIALS + CARD)
# which dials can apply to which kind of option. Anything else is "does not apply" (None) for that option, whatever a rater said.
KIND_DIALS = {"page": tuple(d[0] for d in VISUAL + WORDS),
              "text": ("word_push", "length", "formality", "warmth"),
              "code": tuple(d[0] for d in CODE),
              "card": tuple(d[0] for d in CARD)}
_KIND_RE = re.compile(r'<meta name="ghost-kind" content="(page|text|code|card)"')
LABEL = {d[0]: d[1] for d in DIALS + CARD}

# which dials a line's topic (memory.TOPICS) talks about: a specific line can only override the dials at a fork where its dials are in play
TOPIC_DIALS = {"density": ("amount", "roominess"), "spacing": ("roominess",), "copy_length": ("amount", "word_push"),
               "color": ("color",), "contrast": ("emphasis", "color"), "corners": ("roundness",), "type_size": ("emphasis",),
               "type_weight": ("emphasis",), "imagery": ("decoration",), "layout": ("structure",), "depth": ("decoration", "structure"),
               "background": ("lightness",), "other": ()}
TOPIC_DIALS["copy_length"] = ("amount", "word_push", "length")

# Plain stance words that point a line toward the low (0) or high (4) end of a dial. Used ONLY to tell whether a line agreed with a pick
# the dials made (so a line is not called "unused" when the dials simply got there first). Neutral words, nothing about any one person.
STANCE_WORDS = {
    "amount": ({"sparse", "minimal", "bare", "short", "less", "few", "simple", "terse", "slim", "light"},
               {"dense", "rich", "packed", "more", "full", "detailed", "long", "busy", "rich"}),
    "roominess": ({"tight", "compact", "dense", "cramped", "snug"}, {"airy", "roomy", "spacious", "generous", "loose", "open"}),
    "structure": ({"flat", "plain", "single", "unboxed", "ungrouped"}, {"grouped", "boxed", "cards", "sectioned", "split", "structured"}),
    "decoration": ({"plain", "bare", "undecorated", "text-only"}, {"icons", "avatars", "badges", "pills", "decorated", "glyph", "glyphs"}),
    "color": ({"muted", "quiet", "dim", "soft", "grey", "gray", "neutral", "low-contrast", "subdued", "navy"},
              {"bright", "saturated", "vivid", "loud", "colorful", "colored", "solid"}),
    "emphasis": ({"flat", "quiet", "small", "subtle", "dim", "calm", "tiny", "restrained"},
                 {"big", "bold", "large", "heavy", "huge", "loud", "giant", "oversized"}),
    "roundness": ({"square", "sharp", "crisp", "angular"}, {"round", "rounded", "pill", "soft", "curved"}),
    "word_push": ({"terse", "plain", "neutral", "factual"}, {"benefit", "sales", "salesy", "pitch", "hype", "promotional"}),
    "lightness": ({"dark"}, {"light", "white", "pale"}),
}


def _lean(name, stance):
    """+1 if the stance words point to the high end of this dial, -1 to the low end, 0 if they say nothing about it (or both)."""
    words = set(re.findall(r"[a-z][a-z-]*", (stance or "").lower()))
    low, high = STANCE_WORDS.get(name, (set(), set()))
    lo, hi = bool(words & low), bool(words & high)
    return 0 if lo == hi else (1 if hi else -1)


def stance_agrees(topic, stance, vectors, pick):
    """Did a line with this topic and stance agree with the option the dials picked? Only on a dial of its topic that is in play here:
    the pick must sit on the side of the options' middle that the stance points to."""
    if pick is None or not vectors or not all(vectors):
        return False
    play = set(in_play(vectors))
    for name in TOPIC_DIALS.get(topic, ()):
        if name not in play:
            continue
        lean = _lean(name, stance)
        vals = [v[name] for v in vectors if v[name] is not None]
        if not lean or vectors[pick][name] is None or len(vals) < 2:
            continue
        mid = sum(vals) / len(vals)
        side = (vectors[pick][name] > mid) - (vectors[pick][name] < mid)
        if side == lean:
            return True
    return False


# ---- the numbers. Set once from first principles, NOT tuned on the user's clicks. ----
GRID = tuple(i / 2.0 for i in range(9))   # where the user might sit: 0, 0.5, ... 4
BETA = 0.5            # how sharply the user prefers the nearest option (1 notch away = 0.61x as likely, 2 notches = 0.14x)
LAPSE = 0.25          # share of picks made for a reason this dial does not see
MIN_GAP = 1           # options must differ by at least this many notches for the dial to be in play
OTHER_PROJECT = 0.5   # a click from another project counts this much (the project wins)
SHRINK = 2.0          # evidence (weighted clicks) at which sure has moved halfway from plain chance to what the belief says
STEADY_SD = 0.75      # belief spread (notches) under this = "steady", else "mixed"
SHEET_OBS_MAX = 40    # clicks kept per dial on the sheet (oldest leave first)
LEAN_OBS_MAX = 20     # clicks kept per dial on a project lean
LINK_K = 0.35         # how hard a matching link tilts a dial's view, per unit of link strength (capped at LINK_CAP)
LINK_CAP = 4.0
KIND_MIN = 2          # a kind needs this many picks on a dial before it can be pooled with other kinds
DIR_MIN = 0.5         # a kind "leans" on a dial when its picks go the same way at least this share of the time (-1..1 scale)
GROUP_TRUST = 0.5     # a pool of kinds was chosen BECAUSE they agree, so it earns only this share of its skill


def trim_rows(rows, keep):
    """Keep at most `keep` rows on a dial. When over, the oldest row of the kind with the MOST rows leaves (rows with no kind are one
    kind), so a rare kind is not flushed by a common one. With one kind this is the old rule: the oldest leaves first."""
    while len(rows) > keep:
        n = {}
        for r in rows:
            n[r.get("k")] = n.get(r.get("k"), 0) + 1
        big = max(n.values())
        i = next(i for i, r in enumerate(rows) if n[r.get("k")] == big)
        del rows[i]
    return rows


def _lean_of(rows):
    """Which way a kind's picks go on one dial: -1..1 (share of picks, by weight, whose winner sat above the middle of the shown
    values minus the share below), and how many picks. [(obs, k)] -> (lean, n)."""
    num = den = 0.0
    for o, k in rows:
        v, c = o["v"], o["c"]
        if len(v) < 2 or not 0 <= c < len(v):
            continue
        w = min(1.0, float(o.get("w", 1.0)) * k)
        d = v[c] - sum(v) / len(v)
        num += w * ((d > 0) - (d < 0))
        den += w
    return (num / den if den else 0.0), len([1 for o, _ in rows if len(o["v"]) >= 2 and not o.get("none")])   # a "none" is never a pick


def levels(ev, kind):
    """The evidence for one dial at up to three levels for a fork of this KIND of thing: [(name, rows, trust)], most specific first.
    kind = this exact kind (button, empty state ...); group = this kind plus every other kind whose picks lean the SAME way on this dial
    (learned from the picks, never listed), only when this kind itself leans clearly; all = everything. A level with no rows is left
    out, and a level that adds nothing over the one below it is too. No kind (or no row tagged with it) = just `all`, as before."""
    out = [("all", ev, 1.0)]
    if not kind:
        return out
    own = [(o, k) for o, k in ev if o.get("k") == kind]
    if not own:
        return out
    by = {}
    for o, k in ev:
        if o.get("k"):
            by.setdefault(o["k"], []).append((o, k))
    mine, n = _lean_of(own)
    if n >= KIND_MIN and abs(mine) >= DIR_MIN:
        pool = list(own)
        for j, rows in by.items():
            lean, m = _lean_of(rows)
            if j != kind and m >= KIND_MIN and abs(lean) >= DIR_MIN and (lean > 0) == (mine > 0):
                pool += rows
        if len(pool) > len(own):
            out.insert(0, ("group", pool, GROUP_TRUST))
    out.insert(0, ("kind", own, 1.0))
    return [l for l in out if len(l[1]) < len(ev) or l[0] == "all"]


def kind_of(html):
    """'page', 'text' or 'code', from the marker ghost.fork puts on a wrapped option. Plain HTML is a page."""
    m = _KIND_RE.search(html or "")
    return m.group(1) if m else "page"


def mask(vec, kind):
    """Set every dial that cannot apply to this kind of option to None (does not apply)."""
    if not vec:
        return vec
    ok = KIND_DIALS.get(kind, KIND_DIALS["page"])
    return {n: (vec.get(n) if n in ok else None) for n in NAMES}


def rubric():
    """The scale text the see step is given. One line per dial."""
    return "\n".join("- %s: %s. 0 = %s, 2 = %s, 4 = %s." % d for d in DIALS)


def clean(vec):
    """A model's dial reply -> {name: 0..4 int or None} with every dial present. Anything unreadable is None (does not apply)."""
    out = {}
    src = vec if isinstance(vec, dict) else {}
    for n in NAMES:
        v = src.get(n)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
            out[n] = None
        else:
            out[n] = int(round(min(4.0, max(0.0, float(v)))))
    return out


def in_play(vectors, among=None):
    """Dials on which the options (only `among`, if given) differ by at least MIN_GAP. -> [names]"""
    idx = list(range(len(vectors))) if among is None else list(among)
    out = []
    for n in NAMES:
        vals = [vectors[i][n] for i in idx if vectors[i] and vectors[i].get(n) is not None]
        if len(vals) >= 2 and max(vals) - min(vals) >= MIN_GAP:
            out.append(n)
    return out


def observations(vectors, shown, chosen, weight, project, pick_id, reading=None, strong=False, thing=None, none=False):
    """What one click says on every dial in play among the options the user SAW. -> {dial: obs}. obs = {v: values of the shown options that
    have one, c: which of those the user picked, w, p: project, id: pick, close: True when this dial separated the two finalists of a torn pick}.
    w comes from ghost/signals.py: winner vs near miss counts most, winner vs a never-looked-at option least, a torn pick less, a strong
    correction more. `thing` = the kind of thing asked about (stored as k). Nothing when the pick has no place on the dial.
    "None of these" (chosen None AND none=True, lane 19e) is a signal too: see none_observations. Any other chosen None ("This is
    it", "Looks good, ship it", Later, away) is no pick and nothing is turned down: nothing (lane 19e round 2)."""
    from . import signals as sig_mod
    if chosen is None:
        return none_observations(vectors, shown, weight, project, pick_id, thing) if none else {}
    if not vectors or chosen >= len(vectors) or not vectors[chosen]:
        return {}
    on = list(range(len(vectors))) if shown is None else [i for i in shown if isinstance(i, int) and 0 <= i < len(vectors)]
    if chosen not in on:
        return {}
    close = sig_mod.close_dial(reading, vectors)
    out = {}
    for n in in_play(vectors, on):
        if vectors[chosen].get(n) is None:
            continue
        idx = [i for i in on if vectors[i] and vectors[i].get(n) is not None]
        o = {"v": [vectors[i][n] for i in idx], "c": idx.index(chosen), "p": project, "id": pick_id,
             "w": sig_mod.dial_weight(reading, vectors, n, chosen, on, float(weight), strong)}
        if n == close:
            o["close"] = True
        if thing:
            o["k"] = thing                   # the kind of thing this fork was about (ghost/links.thing_of): the per-kind levels read it
        out[n] = o
    return out


NONE_WEIGHT = 0.5     # lane 19e: turning every option down is weaker evidence than a pick (the reason may be one no dial sees)
CARD_NAMES = tuple(d[0] for d in CARD)


def none_observations(vectors, shown, weight, project, pick_id, thing=None):
    """"None of these": the person turned down every option they saw. On each taste dial where EVERY shown option has a place, that
    says "not here": the belief moves away from where the options sat (most where they all agreed, little where they spread over the
    whole scale). obs = {v: the shown values, c: -1, none: True, w, p, id}; c = -1 keeps it out of every reader that scores a pick
    (skill, a kind's lean). It never counts as a pick for acting alone (amount). Card dials are left alone: a card has no "none"."""
    if not vectors:
        return {}
    on = list(range(len(vectors))) if shown is None else [i for i in shown if isinstance(i, int) and 0 <= i < len(vectors)]
    if len(on) < 2 or not all(vectors[i] for i in on):
        return {}
    out = {}
    for n in NAMES:
        if n in CARD_NAMES:
            continue
        vals = [vectors[i].get(n) for i in on]
        if any(v is None for v in vals):
            continue
        o = {"v": vals, "c": -1, "none": True, "p": project, "id": pick_id, "w": round(float(weight) * NONE_WEIGHT, 3)}
        if thing:
            o["k"] = thing
        out[n] = o
    return out


def _none_ll(values, p, lapse=LAPSE):
    """log P(the person turns all of these down | they sit at p): likely when p is far from every option, unlikely near any of them."""
    near = max(math.exp(-BETA * (v - p) ** 2) for v in values)
    return math.log(lapse + (1 - lapse) * (1 - near))


def _choice_probs(values, p, lapse=LAPSE):
    """P(the user picks each of these values | the user sits at p)."""
    ex = [math.exp(-BETA * (v - p) ** 2) for v in values]
    s = sum(ex)
    k = len(values)
    return [(1 - lapse) * e / s + lapse / k for e in ex]


def _evidence(sheet_dials, lean_dials, project, name):
    """[(obs, how much it counts)] for one dial: this project's clicks fully, other projects' clicks OTHER_PROJECT. Live clicks only:
    history never reaches the dials (lane 10: it is context text on the sheet, ghost/seed.py)."""
    live = [(o, 1.0) for o in (lean_dials or {}).get(name, [])]
    live += [(o, OTHER_PROJECT) for o in (sheet_dials or {}).get(name, []) if not memory.same_project(o.get("p"), project)]
    return live


def amount(ev):
    """How much evidence, counted in PICKS: each click counts at most one (its weight shapes the belief, never the count), a click
    from another project counts its lower weight. So one fast, torn-free pick is one pick, not 2.76."""
    return sum(min(1.0, float(o.get("w", 1.0)) * k) for o, k in ev if not o.get("none"))     # a "none" is never a pick


def shrink(p_top, n, evidence):
    """Move from plain chance (1 in n) toward p_top by evidence / (evidence + SHRINK). With no evidence the answer IS chance."""
    base = 1.0 / max(1, n)
    e = max(0.0, float(evidence or 0.0))
    return base + (p_top - base) * e / (e + SHRINK)


def setting(v):
    """A dial value as a coarse setting for links: low (0-1), mid (2), high (3-4)."""
    return None if v is None else ("low" if v <= 1 else ("mid" if v == 2 else "high"))


SKILL_PRIOR = 2.0     # before a dial has shown it can predict the user, it counts as this many picks of a low skill (SKILL_START):
SKILL_START = 0.2     # a run of 4 or 5 lucky picks is not enough to look skilled; a real habit earns it over more picks


def _ll(o):
    v, c = o["v"], o["c"]
    if len(v) < 2 or not 0 <= c < len(v):
        return None
    return [math.log(_choice_probs(v, p)[c]) for p in GRID]


def skill_sums(ev):
    """(hits above chance, room above chance) over one dial's graded picks, each predicted from all the OTHER picks (leave one out, so a
    dial cannot grade itself on the answer it was fitted to), weighted. These are the raw sums skill() turns into a
    rate."""
    rows = [(o, float(o.get("w", 1.0)) * k, _ll(o)) for o, k in ev]
    rows = [r for r in rows if r[2] is not None]
    tot = [sum(w * ll[g] for _, w, ll in rows) for g in range(len(GRID))]
    num = den = 0.0
    for o, w, ll in rows:
        lp = [tot[g] - w * ll[g] for g in range(len(GRID))]
        m = max(lp)
        b = [math.exp(x - m) for x in lp]
        sb = sum(b)
        pr = [0.0] * len(o["v"])
        for bi, p in zip(b, GRID):
            cp = _choice_probs(o["v"], p)
            for j in range(len(pr)):
                pr[j] += bi / sb * cp[j]
        # a dial predicts a VALUE: options that share a value are one answer, so score values (chance = 1 in the distinct values)
        val = {}
        for j, x in enumerate(pr):
            val[o["v"][j]] = val.get(o["v"][j], 0.0) + x
        top = max(val.values())
        ties = [v for v, x in val.items() if x >= top - 1e-9]
        hit = (1.0 / len(ties)) if o["v"][o["c"]] in ties else 0.0
        base = 1.0 / len(val)
        num += w * (hit - base)
        den += w * (1 - base)
    return num, den


def skill(ev, others=None):
    """How well this dial has predicted the user's picks: hits above chance, 0 (no better than a coin) to 1 (always right), with a small prior.
    The prior is SKILL_PRIOR picks at the skill of the OTHER dials when they are given (others = their pooled (hits, room), see
    pooled_skill), else at SKILL_START. A dial that only ever saw random picks ends near 0, however many picks it has, and a user who
    is random everywhere pools to about 0 too, so borrowing never lends the user skill (a lucky run on one dial cannot look like skill)."""
    num, den = skill_sums(ev)
    start = SKILL_START
    if others is not None:
        on, od = others
        start = max(0.0, (SKILL_PRIOR * SKILL_START + on) / (SKILL_PRIOR + od))
    return max(0.0, min(1.0, (SKILL_PRIOR * start + num) / (SKILL_PRIOR + den)))


def pooled_skill(evs, name):
    """What the OTHER dials with picks say about how well the dials predict the user: their summed (hits above chance, room) without this one."""
    on = od = 0.0
    for k, ev in evs.items():
        if k != name:
            n_, d_ = skill_sums(ev)
            on, od = on + n_, od + d_
    return on, od


def calibrate(pr, values, sk):
    """A dial's view, set to its tested skill: every OPTION is pulled toward a flat 1 in n by (1 - skill), so a dial with little skill
    says little and a dial with full skill says what the belief says. It never reorders the options (the old version shared the leftover
    among the other options and at low skill the runner-up overtook the top option). `values` is kept for callers."""
    if len(set(values)) < 2:
        return pr
    return [(1.0 - sk) / len(pr) + sk * x for x in pr]


def belief(ev):
    """Belief over GRID from weighted clicks (uniform before any click)."""
    logp = [0.0] * len(GRID)
    for o, k in ev:
        v, c, w = o["v"], o["c"], float(o.get("w", 1.0)) * k
        if o.get("none") and v:                      # lane 19e: "None of these" pushes away from where the options sat
            for gi, p in enumerate(GRID):
                logp[gi] += w * _none_ll(v, p)
            continue
        if len(v) < 2 or not 0 <= c < len(v):
            continue
        for gi, p in enumerate(GRID):
            logp[gi] += w * math.log(_choice_probs(v, p)[c])
    m = max(logp)
    e = [math.exp(x - m) for x in logp]
    s = sum(e)
    return [x / s for x in e]


def summary(post):
    mean = sum(p * b for p, b in zip(GRID, post))
    sd = math.sqrt(sum(b * (p - mean) ** 2 for p, b in zip(GRID, post)))
    return round(mean, 2), round(sd, 2)


def _predictive(post, values, lapse=LAPSE):
    """P(each option) for one dial; an option with no place on the dial gets the average share."""
    idx = [i for i, v in enumerate(values) if v is not None]
    probs = [0.0] * len(values)
    if len(idx) < 2:
        return None
    vals = [values[i] for i in idx]
    for b, p in zip(post, GRID):
        cp = _choice_probs(vals, p, lapse)
        for j, i in enumerate(idx):
            probs[i] += b * cp[j]
    if len(idx) < len(values):
        avg = 1.0 / len(values)
        scale = 1.0 - avg * (len(values) - len(idx))
        probs = [avg if values[i] is None else probs[i] * scale for i in range(len(values))]
    return probs


def _combine(parts, n):
    """Mix each dial's view (already pulled toward a coin flip by its skill). Evidence is counted per PICK, not per dial: one click is
    recorded on every dial that was in play, so three dials that moved together all rest on the SAME picks. Each part is
    (weight, probs, picks) with picks = {pick id: how much that pick counts}. The strongest dial counts in full; every other dial counts
    by its weight relative to the strongest, times the share of its picks that no stronger dial already counted. Three dials built on
    the same twelve clicks therefore say what one dial says, never three times as much."""
    r = _combine_w(parts, n)
    return r[0] if r else None


def _combine_w(parts, n):
    """_combine, and also the weight each part really got (in the order the parts were given). -> (probs, weights) or None."""
    order = sorted(range(len(parts)), key=lambda i: -parts[i][0])
    top = parts[order[0]][0] if parts else 0.0
    if not parts or top <= 0:
        return None
    seen = {}
    wts = [0.0] * len(parts)
    for i in order:
        w, _, picks = parts[i]
        tot = sum(picks.values())
        new = sum(max(0.0, c - seen.get(k, 0.0)) for k, c in picks.items())
        for k, c in picks.items():
            seen[k] = max(seen.get(k, 0.0), c)
        wts[i] = (w / top) * (new / tot if tot > 0 else 1.0)
    logp = [sum(wt * math.log(max(1e-9, pr[i])) for wt, (_, pr, _) in zip(wts, parts)) for i in range(n)]
    m = max(logp)
    e = [math.exp(x - m) for x in logp]
    s = sum(e)
    return [x / s for x in e], wts


def _level_view(rows, vectors, name, link, trust=1.0, others=None):
    """One level's view of one dial -> (calibrated probs, weight = evidence x skill x trust, skill, evidence, belief) or None."""
    e = amount(rows)
    if e <= 0:
        return None
    post = belief(rows)
    pr = _predictive(post, [v[name] for v in vectors], lapse=0.0)   # how often the user strays is the dial's tested SKILL, applied below
    if pr is None:
        return None
    if link:
        k = LINK_K * min(LINK_CAP, float(link["s"]))
        pr = [x * (math.exp(k) if setting(v[name]) == link["set"] else 1.0) for x, v in zip(pr, vectors)]
        t = sum(pr)
        pr = [x / t for x in pr]
    sk = skill(rows, others)
    if e * sk <= 0:
        return None                                          # a level that has never beaten a coin says nothing here
    return calibrate(pr, [v[name] for v in vectors], sk), e * sk * trust, sk, e, post


def _blend(views):
    """Mix the levels' views of one dial, each by its own evidence x skill: a level that is split or absent has next to no weight, so the
    next level down decides (never a tie); one pick in a kind weighs little beside many agreeing picks overall."""
    tot = sum(v[1] for v in views)
    n = len(views[0][0])
    return [sum(v[1] * v[0][i] for v in views) / tot for i in range(n)]


def _pick_counts(ev):
    """{pick id: how much it counts, at most 1} over one dial's evidence. A pick with no id counts alone (its own key)."""
    out = {}
    for i, (o, k) in enumerate(ev):
        if o.get("none"):                            # lane 19e: a "None of these" moves the belief but is never a pick
            continue
        key = o.get("id") if o.get("id") is not None else "anon%d" % i
        out[key] = max(out.get(key, 0.0), min(1.0, float(o.get("w", 1.0)) * k))
    return out


def view(vectors, sheet_dials, lean_dials, project, tilt=None, kind=None):
    """What the dials say about this fork, before any line. -> {opinion, pick, probs, sure, raw_sure, evidence, dial, dials: [...], link}
    opinion False = no dial in play has any evidence behind it (the dials say nothing; never a free guess toward the middle).
    `tilt` = {dial: link} from ghost/links.py: links that match this fork's context lean the dial's view toward their setting first.
    `kind` = the kind of thing this fork is about (ghost/links.thing_of): each dial is then read at three levels (this kind, the kinds
    that lean the same way on it, everything), each with its own belief and skill, blended by how much each has earned (see levels).
    sure = the top option's chance, shrunk toward 1 in n by the evidence (no fixed count of clicks: every click moves it)."""
    n = len(vectors)
    none = {"opinion": False, "pick": None, "probs": None, "sure": None, "raw_sure": None, "evidence": 0.0, "live_evidence": 0.0, "dial": None,
            "dials": [], "link": None}
    if n < 2 or not all(vectors):
        return none
    parts, info, live_sets = [], [], []
    evs = {name: _evidence(sheet_dials, lean_dials, project, name) for name in NAMES}
    evs = {k: v for k, v in evs.items() if v}
    for name in in_play(vectors):
        ev = evs.get(name, [])
        link = (tilt or {}).get(name)
        seen = []
        for lvl, rows, trust in levels(ev, kind):
            r = _level_view(rows, vectors, name, link, trust, pooled_skill(evs, name))
            if r:
                seen.append((lvl, rows) + r)
        if not seen:
            continue
        top = max(seen, key=lambda x: x[3])                  # the level that carries the most weight: its numbers are the ones reported
        lvl, rows, _, w, sk, e, post = top[0], top[1], top[2], top[3], top[4], top[5], top[6]
        pr = _blend([(x[2], x[3]) for x in seen])
        mean, sd = summary(post)
        parts.append((w, pr, _pick_counts(rows)))
        live_sets.append(_pick_counts(rows))
        live = amount(rows)
        info.append({"dial": name, "picks": sum(1 for o, _ in rows if not o.get("none")), "nones": sum(1 for o, _ in rows if o.get("none")),
                     "evidence": round(w, 2), "live": round(live * sk, 2), "skill": round(sk, 2),
                     "level": lvl,
                     "mean": mean, "sd": sd, "steady": sd < STEADY_SD, "probs": [round(x, 3) for x in pr],
                     "link": link["key"] if link else None})
    combined = _combine_w(parts, n)
    if combined is None:
        return none
    probs, wts = combined
    union = {}
    for d in live_sets:                                    # the live picks behind this view, each counted ONCE however many dials it moved
        for k, c in d.items():
            union[k] = max(union.get(k, 0.0), c)
    picks = round(sum(union.values()), 2)
    best = max(probs)
    tied = [i for i in range(n) if probs[i] >= best - 1e-9]
    if len(tied) > 1:
        # an exact tie is NOT a pick: the chance is the tied share (so it asks), and the name it carries is drawn from the options'
        # own content, never "the lowest file index" (position must not decide anything)
        import random
        top = random.Random(repr([[sorted((k, x) for k, x in (v or {}).items() if x is not None)] for v in vectors])).choice(tied)
    else:
        top = tied[0]
    # the picks behind THIS call: a dial's live picks count by how much that dial carries the call, next to the dial that carries it most
    # (its weight in the mix times how far its own view leans to the top option). A dial that carries as much as the leader lends all
    # its picks; one that barely carries it lends barely any, so a lucky run on one dial cannot be propped up by another dial's many
    # near-useless picks. A pick that moved several dials still counts once (the most any one of them lends).
    pull = []
    for (_, pr, _), wt in zip(parts, wts):
        lg = [math.log(max(1e-9, x)) for x in pr]
        pull.append(wt * max(0.0, lg[top] - sum(lg) / n))
    lead_pull = max(pull)
    lent = {}
    if lead_pull > 0:
        for pl, ls in zip(pull, live_sets):
            for k, c in ls.items():
                lent[k] = max(lent.get(k, 0.0), c * pl / lead_pull)
    claim = sum(lent.values())
    for d in info:
        d["picks_all"] = picks                             # rides along on every dial's entry: every live pick behind the dials in play
        d["picks_claim"] = round(claim, 2)                 # ... and the picks behind THIS call, which is what the gate counts
    tot = sum(e for e, _, _ in parts)
    evidence = sum(e * e for e, _, _ in parts) / tot          # weighted by each dial's share: correlated dials do not stack up
    raw = probs[top]
    sure = 100.0 * raw          # already tested: every dial's view is its leave-one-out hit rate (with a prior); thin evidence is the gate's
                                # safety bound's job (it counts the picks), so it is not taken off twice
    # the dial that pulled hardest toward the top option, for the reason
    # (only among dials whose own top share is this option; if none is, no single dial carries it: "the dials together")
    holders = [d for d in info if d["probs"][top] >= max(d["probs"]) - 1e-9]
    lead = max(holders or info, key=lambda d: d["evidence"] * (math.log(max(1e-9, d["probs"][top])) - sum(math.log(max(1e-9, x)) for x in d["probs"]) / n))
    together = not holders
    return {"opinion": True, "pick": top, "probs": [round(x, 3) for x in probs], "sure": int(round(sure)), "raw_sure": int(round(100 * raw)),
            "evidence": round(evidence, 2), "live_evidence": round(sum(d["live"] for d in info), 2), "dial": lead["dial"], "dials": info,
            "link": lead["link"], "tie": len(tied) > 1, "together": together}


BEST_SUBSETS_MAX = 10      # best_case tries every group of dials when at most this many have picks; more than that, every dial at full weight


def _ceil2(x):
    return math.ceil(x * 100 - 1e-9) / 100.0


def best_case(sheet_dials, lean_dials, project, n, kind=None):
    """The MOST the dials could say about a fork of n options that has not been rated yet, from what is on file. A real fork has only
    some dials in play, so this is the best over EVERY group of dials, not one mix of all of them (a strong dial that is out of play
    must not hide a weaker pair that is). Each dial gets its best possible view (one option alone at the user's best value, the others far
    away: a dial's top answer never gets more than 1/2 + skill/2, at its best level), the group is mixed the way view() mixes it
    (correlated dials still count each pick once), and the largest group answer wins. The picks are every live pick on file at any
    level, the evidence the largest any one dial has (a group's is never more), both rounded UP. So the gate's own answer for a real
    fork can never be above this. Same keys as view() where the gate reads them; None when no dial has anything to say."""
    if n < 2:
        return None
    evs = {name: _evidence(sheet_dials, lean_dials, project, name) for name in NAMES}
    evs = {k: v for k, v in evs.items() if v}
    parts, live_all = [], {}
    live = top_e = 0.0
    for name, ev in evs.items():
        lv = [(amount(r), skill(r, pooled_skill(evs, name)), r) for _, r, t in levels(ev, kind)]
        lv = [x for x in lv if x[0] * x[1] > 0]
        if not lv:
            continue
        e, sk, rows = max(lv, key=lambda x: x[0] * x[1])         # the level that carries the most weight for this kind
        top = 0.5 + 0.5 * max(x[1] for x in lv)                  # ... but the top answer of whichever level is best
        pr = [top] + [(1.0 - top) / (n - 1)] * (n - 1)
        parts.append((e * sk, pr, _pick_counts(rows)))
        top_e = max(top_e, e * sk)
        live = max(live, max(amount(x[2]) * x[1] for x in lv))
        for x in lv:                                             # every live pick at any level: a real fork may rest on any of them
            for k, c in _pick_counts(x[2]).items():
                live_all[k] = max(live_all.get(k, 0.0), c)
    if not parts:
        return None
    best = max(p[1][0] for p in parts)
    if len(parts) <= BEST_SUBSETS_MAX:
        for mask in range(1, 1 << len(parts)):
            group = [parts[i] for i in range(len(parts)) if mask >> i & 1]
            probs = _combine(group, n)
            if probs is not None:
                best = max(best, probs[0])
    else:                                                        # too many groups to try: every dial at full weight (never lower than any group)
        logp = [sum(math.log(max(1e-9, p[1][i])) for p in parts) for i in range(n)]
        m = max(logp)
        e = [math.exp(x - m) for x in logp]
        best = max(best, e[0] / sum(e))
    picks = _ceil2(sum(live_all.values()))
    return {"opinion": True, "sure": int(math.ceil(100 * best - 1e-9)), "evidence": _ceil2(top_e),
            "live_evidence": round(live, 2), "picks": picks, "upper_bound": True}


def tally(d):
    """'2 picks', or '2 picks and 3 none of these': a "None of these" is never counted as a pick."""
    n, nones = d.get("picks", 0), d.get("nones", 0)
    return "%d pick%s%s" % (n, "" if n == 1 else "s", " and %d none of these" % nones if nones else "")


def reason(v):
    """One plain sentence for a dial-based call."""
    if v.get("together"):
        return "From the general dials taken together: no single dial picks this option on its own, but the dials added up point here."
    d = next(x for x in v["dials"] if x["dial"] == v["dial"])
    words = next(x for x in DIALS + CARD if x[0] == d["dial"])
    pr = d.get("probs") or []
    closest = bool(pr) and v.get("pick") is not None and pr[v["pick"]] >= max(pr) - 1e-9
    return "From the general dials: on %s you sit near %s of 4 (0 = %s, 4 = %s; %s, %s)%s" % (
        words[1], _fmt(d["mean"]), words[2], words[4], tally(d), "steady" if d["steady"] else "mixed",
        ", and this option sits closest." if closest else ", but other dials outweigh it here.")


def _fmt(x):
    return ("%.1f" % x).rstrip("0").rstrip(".")


def readout(sheet_dials, lean_dials=None, project=None):
    """Where the user sits on every dial that has clicks, in plain words (for stats and for a person reading the sheet)."""
    out = []
    for d in DIALS + CARD:
        ev = _evidence(sheet_dials, lean_dials, project, d[0]) if project else [(o, 1.0) for o in (sheet_dials or {}).get(d[0], [])]
        if not ev:
            continue
        mean, sd = summary(belief(ev))
        n, nones = sum(1 for o, _ in ev if not o.get("none")), sum(1 for o, _ in ev if o.get("none"))
        out.append({"dial": d[0], "picks": n, "sits_at": mean, "spread": sd, "steady": sd < STEADY_SD,
                    "text": "%s: near %s of 4 (0 = %s, 4 = %s), %d pick%s%s, %s" % (
                        d[1], _fmt(mean), d[2], d[4], n, "" if n == 1 else "s",
                        " and %d none of these" % nones if nones else "", "steady" if sd < STEADY_SD else "mixed")})
    return out
