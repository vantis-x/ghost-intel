"""What the user's mouse said at one fork, per option. Pure code, no model.

The window records, per card: how long the pointer rested on it (dwell_ms), how many separate times it came back (visits), which card
the pointer reached first (first_hover), the order of cards it passed over (hover_order), and the time to the click. ghost.fork
renumbers all of that to the options' own order before anything here sees it.

reading(...) turns that into, per fork:
  pull         per option 0..1: how much it drew the user (share of hover time, return visits, first stop, back-and-forth with the winner)
  winner       what the user clicked
  near_miss    the loser that drew the user most, when one clearly did (the difference between it and the winner is the most telling thing)
  never_looked losers the pointer never rested on (weakest evidence: the user may not have seen them)
  how          "direct" (fast, little roaming, no going back), "torn" (slow, or back and forth between two), "plain", or "unknown" (no signals)
These numbers are first guesses from first principles, NOT tuned on the user's clicks.
"""
from . import lessons

LOOK_MS = 250             # resting this long on a card counts as having looked at it
FAST_MS = lessons.FAST_MS # a pick this quick is fast
TORN_MS = 20000           # a pick this slow, with a near miss, is torn
NEAR_SHARE = 0.25         # a loser with at least this share of hover time can be the near miss
TORN_SPLIT = 0.40         # near miss holding this share of the two finalists' hover time = they were close
TORN_BOUNCES = 2          # going from winner to near miss and back this many times = torn

# how much one click teaches a dial, by WHICH loser the dial separates the winner from (ghost/learn.py uses these)
NEAR_MISS_W = 1.6         # winner vs near miss: the clearest evidence in the fork
SEEN_W = 1.0              # winner vs a loser the user looked at
UNSEEN_W = 0.4            # winner vs a loser the user never looked at
TORN_W = 0.6              # a torn pick teaches every dial less ...
# ... and a fast direct pick against a call the brain had made at low sure is the strongest correction there is
STRONGEST_CORRECTION = 2.0
LOW_SURE = 50
LIVE_MIN = 0.5            # a live click never counts less than this on a dial (one history item counts at most seed.HIST_ITEM_MAX, below even LIVE_MIN x OTHER_PROJECT)


def _list(v, n):
    if not isinstance(v, list):
        return None
    out = []
    for i in range(n):
        x = v[i] if i < len(v) else 0
        out.append(float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else 0.0)
    return out


def bounces(hover_order, a, b):
    """How many times the pointer went straight from a to b or from b to a."""
    ho = [h for h in (hover_order or []) if isinstance(h, int)]
    return sum(1 for x, y in zip(ho, ho[1:]) if {x, y} == {a, b})


def reading(n, chosen, signals, ms_to_pick=None, shown=None):
    on = list(range(n)) if shown is None else [i for i in shown if isinstance(i, int) and 0 <= i < n]
    sig = signals if isinstance(signals, dict) else {}
    dwell = _list(sig.get("dwell_ms"), n)
    visits = _list(sig.get("visits"), n)
    ho = sig.get("hover_order") if isinstance(sig.get("hover_order"), list) else None
    fh = sig.get("first_hover") if isinstance(sig.get("first_hover"), int) else None
    out = {"winner": chosen, "near_miss": None, "never_looked": [], "pull": None, "how": "unknown", "has_signals": dwell is not None}
    if dwell is None or chosen is None or chosen not in on:
        if ms_to_pick is not None and chosen is not None:
            out["how"] = "fast" if ms_to_pick <= FAST_MS else ("slow" if ms_to_pick >= TORN_MS else "plain")
        return out
    tot = sum(dwell[i] for i in on) or 1.0
    pull = [0.0] * n
    for i in on:
        share = dwell[i] / tot
        back = min(3.0, max(0.0, (visits[i] if visits else 0) - 1)) / 3.0
        first = 1.0 if fh == i else 0.0
        bb = min(4, bounces(ho, i, chosen)) / 4.0 if i != chosen else 0.0
        pull[i] = round(0.6 * share + 0.15 * back + 0.1 * first + 0.15 * bb, 3)
    out["pull"] = pull
    looked = {i for i in on if dwell[i] >= LOOK_MS or (ho and i in ho)}
    out["never_looked"] = [i for i in on if i != chosen and i not in looked]
    losers = sorted((i for i in on if i != chosen and i in looked), key=lambda i: -pull[i])
    if losers:
        top = losers[0]
        clear = len(losers) == 1 or pull[top] >= 1.15 * pull[losers[1]]
        if clear and (dwell[top] / tot >= NEAR_SHARE or bounces(ho, top, chosen) >= 1):
            out["near_miss"] = top
    nm = out["near_miss"]
    split = dwell[nm] / ((dwell[nm] + dwell[chosen]) or 1.0) if nm is not None else 0.0
    bb = bounces(ho, nm, chosen) if nm is not None else 0
    ms = ms_to_pick if isinstance(ms_to_pick, (int, float)) else None
    roam = len(set(h for h in (ho or []) if isinstance(h, int)))
    if nm is not None and (bb >= TORN_BOUNCES or (split >= TORN_SPLIT and (ms is None or ms >= FAST_MS)) or (ms is not None and ms >= TORN_MS)):
        out["how"] = "torn"
    elif ms is not None and ms <= FAST_MS and bb == 0 and roam <= 2:
        out["how"] = "direct"
    else:
        out["how"] = "plain"
    out["split"] = round(split, 3)
    return out


def is_torn(r):
    return bool(r) and r.get("how") == "torn"


def is_direct(r):
    return bool(r) and r.get("how") in ("direct", "fast")


def strong_correction(r, prediction, chosen):
    """A fast, direct pick of something other than what the brain called, when it had called it at low sure."""
    if not prediction or chosen is None or prediction.get("pick") == chosen:
        return False
    sure = prediction.get("chance", prediction.get("sure"))
    return is_direct(r) and sure is not None and sure < LOW_SURE


def dial_weight(r, vectors, name, chosen, on, base, strong=False):
    """How much this click counts on one dial: by the loser the dial separates the winner from, torn picks less, a strong correction
    more, never under LIVE_MIN."""
    vc = vectors[chosen].get(name)
    best = 0.0
    for i in on:
        if i == chosen or not vectors[i] or vectors[i].get(name) is None or abs(vectors[i][name] - vc) < 1:
            continue
        if r and r.get("near_miss") == i:
            s = NEAR_MISS_W
        elif r and i in (r.get("never_looked") or []) and not is_direct(r):    # a fast direct pick had every card in view: nothing was unseen
            s = UNSEEN_W
        else:
            s = SEEN_W
        best = max(best, s)
    if best == 0.0:
        best = SEEN_W
    w = base * best
    if is_torn(r):
        w *= TORN_W
    if strong:
        w *= STRONGEST_CORRECTION
    return round(max(LIVE_MIN, w), 3)


def close_dial(r, vectors):
    """When the pick was torn: the dial that separated the two finalists most (that is where it was a close call). None otherwise."""
    if not is_torn(r) or r.get("near_miss") is None or not vectors:
        return None
    a, b = vectors[r["winner"]], vectors[r["near_miss"]]
    if not a or not b:
        return None
    diffs = [(abs(a[k] - b[k]), k) for k in a if a.get(k) is not None and b.get(k) is not None and abs(a[k] - b[k]) >= 1]
    return max(diffs)[1] if diffs else None


def differs(vectors, a, b):
    """The dials on which options a and b differ, biggest first: [(dial, value of a, value of b)]."""
    if a is None or b is None or not vectors or not vectors[a] or not vectors[b]:
        return []
    va, vb = vectors[a], vectors[b]
    out = [(k, va[k], vb[k]) for k in va if va.get(k) is not None and vb.get(k) is not None and abs(va[k] - vb[k]) >= 1]
    return sorted(out, key=lambda t: -abs(t[1] - t[2]))
