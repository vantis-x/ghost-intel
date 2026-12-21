"""Things that fire together wire together. A bounded table of LINKS between a context and a dial setting that showed up together in
the user's picks. Pure code, no model. Lives on the sheet (one table for every project; the project is part of the context).

context  = up to three keys: project, thing (what is being decided: a button, a table, an empty state, a headline ... read from the
           question with a plain word list) and surface (light or dark, from the options' lightness dial).
setting  = low (0-1), mid (2) or high (3-4) on one dial (ghost/dials.setting).
A link {ctx, dial, set, s, agree, against}:
  - strengthens by the pick's weight each time a pick in a matching context agrees with it (the winner sat at that setting),
  - weakens when a pick in a matching context goes against it,
  - fades by FADE per pick whether used or not,
  - the weakest leaves when the table is past LINKS_MAX.
Merging: two links that say the same thing (same dial and setting) and are both strong and mostly right become ONE link on the context
they share (fewer keys, or "everywhere"), holding both their counts. A specific link whose general version already exists (strong, mostly
right) folds into it. A habit that really depends on context keeps apart: links with different settings never merge, and a general link
that keeps being contradicted in one context loses its agreement and stops being used there.
That is how the table gets sharper, not longer: three real habits end as a handful of strong links, not hundreds of weak ones.
"""
import re

from . import dials as dials_mod

LINKS_MAX = 40
FADE = 0.98
AGAINST = 0.5            # a pick against a link takes off this share of its weight
MERGE_MIN = 2.0          # both links need at least this strength to merge
MERGE_AGREE = 0.75       # and at least this share of their picks agreeing
USE_MIN = 1.0            # a link under this strength does not tilt a prediction
TILT_AGREE = 0.65        # nor one that has agreed with fewer than this share of the picks it was tested on
KEYS = ("project", "thing", "surface")
THINGS = (                # plain words in the question -> the kind of thing being decided (first match wins)
    ("empty state", ("empty state", "empty list", "empty", "nothing here", "nothing yet", "no results", "no data", "zero state", "before any", "before anyone", "before anything", "nothing is on")),
    ("table", ("table", "grid of rows", "spreadsheet", "rows")),
    ("button", ("button", "cta", "call to action")),
    ("headline", ("headline", "title", "hero", "heading", "subject line")),
    ("nav", ("nav", "menu", "sidebar", "tab bar")),
    ("card", ("card", "tile")),
    ("form", ("form", "input", "field", "sign up", "login")),
    ("chart", ("chart", "graph", "plot")),
    ("list", ("list", "feed")),
    ("dialog", ("modal", "dialog", "popup", "sheet")),
    ("bill", ("invoice", "bill", "receipt", "quote")),
    ("copy", ("copy", "wording", "text", "message", "line", "email", "caption")),
    ("code", ("code", "function", "snippet", "class", "script")),
    ("page", ("page", "screen", "layout", "dashboard")),   # last on purpose: only when nothing more specific matched
)


CARD_RE = re.compile(r"^card:(ship|rename|approve|compare|review|assign|loopback|satisfied)\b")   # the question ghost/cards.py gives a card's fork
_THING_RES = [(name, re.compile(r"\b(?:%s)(?:s|es)?\b" % "|".join(re.escape(w) for w in words))) for name, words in THINGS]


def thing_of(question):
    """The kind of thing a question is about. WHOLE words only (a plural is fine): 'performance' is not a form, 'arrows' is not rows,
    'stable' is not a table. No match = None (the question gets no kind, and the links just do not tilt on it)."""
    q = (question or "").lower()
    m = CARD_RE.match(q)
    if m:                                                # a card (ghost/cards.py): its own kind of thing, whatever words follow
        return "card:" + m.group(1)
    for name, rx in _THING_RES:
        if rx.search(q):
            return name
    return None


def surface_of(vectors):
    vals = [v["lightness"] for v in vectors or [] if v and v.get("lightness") is not None]
    if not vals:
        return None
    m = sum(vals) / len(vals)
    return "light" if m >= 2.5 else ("dark" if m <= 1.5 else None)


def context(project, question, vectors):
    c = {"project": project, "thing": thing_of(question), "surface": surface_of(vectors)}
    return {k: v for k, v in c.items() if v}


def ctx_key(ctx):
    return "|".join("%s=%s" % (k, ctx[k]) for k in KEYS if ctx.get(k)) or "everywhere"


def link_key(l):
    return "%s -> %s %s" % (ctx_key(l["ctx"]), l["dial"], l["set"])


def matches(link_ctx, ctx):
    return all(ctx.get(k) == v for k, v in link_ctx.items())


def text(l):
    """One plain line a person can read: 'on a dark surface + a button -> quiet color (strength 3.1, right 5 of 6)'."""
    words = next(d for d in dials_mod.DIALS if d[0] == l["dial"])
    end = {"low": words[2], "mid": words[3], "high": words[4]}[l["set"]]
    where = " + ".join(("%s %s" % (k, l["ctx"][k])) for k in KEYS if l["ctx"].get(k)) or "everywhere"
    return "%s -> %s: %s (strength %.1f, agreed %g of %g)" % (where, words[1], end, l["s"], round(l["agree"], 1), round(l["agree"] + l["against"], 1))


def update(table, seen, ctx, obs, vectors, chosen, pick_id):
    """One pick. obs = the dial observations of this pick ({dial: {w, ...}}). Counted once per pick_id (seen = list of pick ids).
    Returns the table (changed in place)."""
    if pick_id and pick_id in seen:
        return table
    if pick_id:
        seen.append(pick_id)
        del seen[:-300]
    for l in table:
        l["s"] = round(l["s"] * FADE, 4)
    if chosen is None or not obs:
        return _trim(table)
    for name, o in obs.items():
        st = dials_mod.setting(vectors[chosen].get(name))
        if st is None:
            continue
        w = float(o.get("w", 1.0))
        mine = None
        for l in table:
            if l["dial"] != name or not matches(l["ctx"], ctx):
                continue
            if l["set"] == st:
                l["s"] = round(l["s"] + w, 4)
                l["agree"] = round(l["agree"] + w, 3)
                if l["ctx"] == ctx:
                    mine = l
            else:
                l["s"] = round(max(0.0, l["s"] - AGAINST * w), 4)
                l["against"] = round(l["against"] + w, 3)
        if mine is None:
            table.append({"ctx": dict(ctx), "dial": name, "set": st, "s": round(w, 4), "agree": round(w, 3), "against": 0.0})
    merge(table)
    return _trim(table)


def score(l):
    """How much a link is worth: strength times how often it agreed. A strong link on a dial the user ignores agrees about half the time and
    ranks low."""
    return l["s"] * _agree_rate(l)


def _trim(table):
    table.sort(key=lambda l: -score(l))
    del table[LINKS_MAX:]
    return table


def _agree_rate(l):
    t = l["agree"] + l["against"]
    return l["agree"] / t if t else 0.0


def _fold(into, l):
    into["s"] = round(into["s"] + l["s"], 4)
    into["agree"] = round(into["agree"] + l["agree"], 3)
    into["against"] = round(into["against"] + l["against"], 3)


def merge(table):
    """Merge links that keep being right together and say the same thing. Changes the table in place."""
    changed = True
    while changed:
        changed = False
        # a specific link whose more general version exists (same dial and setting) folds into the general one
        for l in list(table):
            for g in table:
                if g is not l and g["dial"] == l["dial"] and g["set"] == l["set"] and len(g["ctx"]) < len(l["ctx"]) \
                        and matches(g["ctx"], l["ctx"]) and g["s"] >= MERGE_MIN and _agree_rate(g) >= MERGE_AGREE:
                    _fold(g, l)
                    table.remove(l)
                    changed = True
                    break
            if changed:
                break
        if changed:
            continue
        strong = [l for l in table if l["s"] >= MERGE_MIN and _agree_rate(l) >= MERGE_AGREE and l["ctx"]]
        for i, a in enumerate(strong):
            for b in strong[i + 1:]:
                if a["dial"] != b["dial"] or a["set"] != b["set"]:
                    continue
                general = {k: v for k, v in a["ctx"].items() if b["ctx"].get(k) == v}    # what the two contexts share (maybe nothing)
                g = next((x for x in table if x["dial"] == a["dial"] and x["set"] == a["set"] and x["ctx"] == general), None)
                if g is None:
                    g = {"ctx": general, "dial": a["dial"], "set": a["set"], "s": 0.0, "agree": 0.0, "against": 0.0}
                    table.append(g)
                for x in (a, b):
                    if x is not g:
                        _fold(g, x)
                        table.remove(x)
                changed = True
                break
            if changed:
                break
    return table


def tilt(table, ctx, play):
    """{dial: link} for the dials in play here: the MOST SPECIFIC matching link that is strong enough and mostly right (ties: strongest).
    The link given to ghost/dials.view carries its key and strength."""
    out = {}
    for name in play:
        cands = [l for l in table or [] if l["dial"] == name and matches(l["ctx"], ctx) and l["s"] >= USE_MIN and _agree_rate(l) >= TILT_AGREE]
        if not cands:
            continue
        best = max(cands, key=lambda l: (len(l["ctx"]), score(l)))
        out[name] = {"set": best["set"], "s": best["s"], "key": link_key(best)}
    return out
