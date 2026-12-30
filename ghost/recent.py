"""Short-term memory: the last dozen picks of this project, word for word.   recent.block(state, project, question) -> (text, info)

The dials boil every pick down to a few numbers; a plain notes file keeps the sentence. This keeps the sentence too, so the brain can
never know less than the notes file does. Human-memory shape: recent things vivid (this), old things a gist (the lines and dials).

Built at predict time from what is already on disk, nothing new is stored:
  record.jsonl  which option the user picked, what the user was shown, the mouse reading (near miss, never looked at, fast or torn)
  forks.jsonl   what was asked and the options themselves
  see.json      the one-line description of each option that the see step cached (this module never makes a model call)
One plain sentence group per pick. Bounded two ways: at most RECENT_N picks, and the whole block never passes RECENT_CHARS.
Picks about the SAME kind of thing as this fork come first. When the budget bites, the oldest picks of OTHER kinds leave first,
then the oldest of the same kind. Picks whose question or options cannot be found are skipped (nothing to say about them).
"""
import re

from . import links, memory, see, signals as sig_mod

RECENT_N = 12          # how many past picks are read
RECENT_CHARS = 5000    # the hard ceiling on the whole block, headers included
DESC_CHARS = 110       # one option's description is cut to this
Q_CHARS = 90           # the question is cut to this (other kinds of picks)
Q_CHARS_SAME = 240     # a same-kind pick keeps more of its question, the budget loop below still guards the total

UNKNOWN = "unknown (no mouse readings were saved for this pick)"


def _cut(t, n):
    t = " ".join((t or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    if m and len(m.group(1)) >= 20:
        t = m.group(1)
    t = t if len(t) <= n else t[:n - 3].rstrip() + "..."
    return t.rstrip(".") if not t.endswith("...") else t        # a sentence adds its own full stop


def _words(t):
    return {x.rstrip("s") for x in re.findall(r"[a-z]{4,}", (t or "").lower())}


def _card(thing):
    return bool(thing) and thing.startswith("card:")


def same_kind(question, other):
    """Is `other` the same kind of thing as `question`? The kind-of-thing word list first; no kind on either side = a shared real word."""
    a, b = links.thing_of(question), links.thing_of(other)
    if _card(a) or _card(b):
        return False                                     # a card's history is its own dial (ghost/cards.py), never a "recent pick" of its kind
    if a and b:
        return a == b
    return bool(_words(question) & _words(other))


def _how(reading):
    how = (reading or {}).get("how") if isinstance(reading, dict) else None
    if how in ("direct", "fast"):
        return "fast"
    if how == "torn":
        return "torn"
    if how in ("plain", "slow"):
        return "neither fast nor torn" if how == "plain" else "slow, not torn"
    return None


def _desc(cache, html):
    e = cache.get(see.option_key(html)) if isinstance(cache, dict) else None
    t = e.get("text") if isinstance(e, dict) else None
    return _cut(t, DESC_CHARS) if t else "(no description saved)"


def _ok_index(i, n):
    return isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n


def reading_of(rec, n):
    """The mouse reading of a record row. ghost/learn.py saves it as rec["reading"] (what ghost/signals.reading() returned: near_miss,
    never_looked, how, pull, split). A row with the raw rec["signals"] but no saved reading (older rows) is read again by the same
    ghost/signals.reading(). None = no readings were saved at all."""
    rd = rec.get("reading")
    if isinstance(rd, dict) and rd.get("how") not in (None, "unknown"):
        return rd
    if isinstance(rec.get("signals"), dict):
        shown = rec.get("shown_order") if isinstance(rec.get("shown_order"), list) else None
        got = sig_mod.reading(n, rec.get("chosen"), rec["signals"], rec.get("ms_to_pick"), shown)
        return got if got.get("has_signals") else None
    return rd if isinstance(rd, dict) else None


def sentence(rec, fork, cache, q_chars=Q_CHARS):
    """One pick as plain words. `rec` is the record row, `fork` the fork row it belongs to."""
    opts = fork["options"]
    n = len(opts)
    d = [_desc(cache, h) for h in opts]
    c = rec["chosen"]
    rd = reading_of(rec, n)
    how = _how(rd)
    shown = rec.get("shown_order")
    on = [i for i in shown if _ok_index(i, n)] if isinstance(shown, list) and shown else list(range(n))
    on = on if c in on else list(range(n))
    others = [i for i in on if i != c]
    s = ['Asked: "%s".' % _cut(fork.get("question"), q_chars), "The user picked: %s." % d[c]]
    if how is None:                                           # signals were not saved: say so, never guess a near miss
        s.append("Near miss: %s. Never looked at: %s. Fast or torn: unknown." % (UNKNOWN, UNKNOWN))
        if others:
            s.append("Also shown: %s." % " | ".join(d[i] for i in others))
        return " ".join(s)
    nm = rd.get("near_miss")
    nl = [i for i in (rd.get("never_looked") or []) if _ok_index(i, n) and i != c]
    s.append("Near miss: %s." % (d[nm] if _ok_index(nm, n) and nm != c else "none stood out"))
    s.append("Never looked at: %s." % (" | ".join(d[i] for i in nl) if nl else "none (the user saw them all)"))
    s.append("Fast or torn: %s." % how)
    rest = [i for i in others if i != nm and i not in nl]
    if rest:
        s.append("Also shown: %s." % " | ".join(d[i] for i in rest))
    return " ".join(s)


def picks(state, project, question=None, exclude=None, n=RECENT_N):
    """Up to n real picks of this project, oldest first: [{"text", "same", "fork_id"}]. A real pick = the user chose an option.
    Same-kind picks are chosen from the WHOLE record first (newest first, up to n); the slots left fill with the newest picks of other kinds."""
    forks = {r.get("fork_id"): r for r in state.read_jsonl("forks.jsonl") if r.get("event") == "fork" and isinstance(r.get("options"), list)}
    cache = state.read_json("see.json", {})
    found = []
    for r in state.read_jsonl("record.jsonl"):
        f = forks.get(r.get("pick_id"))
        c = r.get("chosen")
        if not memory.same_project(r.get("project"), project) or f is None or r.get("pick_id") == exclude:
            continue
        if not _ok_index(c, len(f["options"])):
            continue
        if _card(links.thing_of(f.get("question"))) or _card(links.thing_of(question)):
            continue                                     # cards stay out of the recent picks both ways: a "Ship it" says nothing about a layout
        found.append((r, f, same_kind(question, f.get("question"))))
    same = [x for x in found if x[2]][-n:]
    other = [x for x in found if not x[2]][-(n - len(same)):] if n > len(same) else []
    chosen_rows = {id(x[0]) for x in same + other}
    return [{"fork_id": r["pick_id"], "same": sm, "text": sentence(r, f, cache, Q_CHARS_SAME if sm else Q_CHARS)}
            for r, f, sm in found if id(r) in chosen_rows]


def block(state, project, question=None, exclude=None, n=RECENT_N, chars=RECENT_CHARS):
    """The text for the predict prompt, and what is in it. -> (text or "", {"n": picks shown, "same": same-kind picks shown})
    Same-kind picks first, then the rest, each group oldest to newest. Over the budget: oldest other-kind picks leave, then oldest same-kind."""
    ps = picks(state, project, question, exclude, n)
    if not ps:
        return "", {"n": 0, "same": 0}
    head = ["YOUR LAST PICKS (the picks the user made most recently in this project, in the user's own words; newest last):"]

    def render(items):
        same = [p for p in items if p["same"]]
        diff = [p for p in items if not p["same"]]
        lines = list(head)
        if same:
            lines.append("Same kind of thing as this choice:")
            lines += ["- " + p["text"] for p in same]
        if diff:
            lines.append("Other kinds of things:")
            lines += ["- " + p["text"] for p in diff]
        return "\n".join(lines)

    keep = list(ps)
    while keep and len(render(keep)) > chars:
        drop = next((p for p in keep if not p["same"]), keep[0])      # oldest other-kind first, then oldest
        keep.remove(drop)
    if not keep:
        return "", {"n": 0, "same": 0}
    return render(keep), {"n": len(keep), "same": sum(1 for p in keep if p["same"])}
