"""Turn one click into lessons, losers included.  Pure functions, no model calls.

A click on 1 of 4 gives 3 lessons: the winner beat each option the user did not pick.
Weights, from the signals the user gave:
  - the option the user looked at longest without picking is the RUNNER-UP: a close loss, its lesson counts more (CLOSE)
  - a fast pick counts more (FAST); a very slow one (the user was away, thinking of something else) counts less (SLOW)
  - "None of these": every option lost, nobody won: one lesson per option, each as a rejected option
  - an accepted act (the user did not override the brain's pick): the pick won, weaker evidence than a real click (ACCEPTED)
"""
# ---- ALL THE WEIGHT NUMBERS LIVE HERE. They are FIRST GUESSES, not tuned on real data. ----
FAST_MS = 8000        # about the quickest quarter of the user's saved picks
SLOW_MS = 30000       # the user was probably distracted
FAST = 1.5            # a quick pick counts 1.5x
SLOW = 0.6            # a slow pick counts 0.6x
LOW_WANDER_PX = 1500  # mouse travelled little before the click: sure of themselves
HIGH_WANDER_PX = 6000 # mouse roamed a lot: unsure
LOW_WANDER = 1.15
HIGH_WANDER = 0.85
CLOSE = 1.6           # the runner-up's lesson counts more when LEARNING a pattern (it separates near options)
CLOSE_LOSS_BREAK = 0.5  # but when the brain called the runner-up and lost, the line it used is weakened HALF as much
ACCEPTED = 0.5        # the user did not override an act: weaker evidence than a real click
TORN = 0.6            # a torn pick (back and forth between two, or very slow with a near miss) teaches a line less
NOTED = 1.5           # the user typed why: the strongest evidence there is, for any kind of content


def runner_up(chosen, signals):
    """index of the option the user looked at longest without picking, or None if there is no clear one."""
    dwell = (signals or {}).get("dwell_ms") or []
    cands = [(d, i) for i, d in enumerate(dwell) if i != chosen]
    if not cands:
        return None
    cands.sort(reverse=True)
    top = cands[0]
    if top[0] <= 0:
        return None
    if len(cands) > 1 and top[0] < 1.15 * cands[1][0]:      # no clear second look: do not invent a runner-up
        return None
    return top[1]


def speed_weight(ms):
    if ms is None:
        return 1.0
    if ms <= FAST_MS:
        return FAST
    if ms >= SLOW_MS:
        return SLOW
    return 1.0


def wander_weight(signals):
    px = (signals or {}).get("mouse_px")
    if px is None:
        return 1.0
    if px <= LOW_WANDER_PX:
        return LOW_WANDER
    if px >= HIGH_WANDER_PX:
        return HIGH_WANDER
    return 1.0


def pick_weight(ms_to_pick=None, signals=None, source="click"):
    """How much one finished call should move a line's counts: fast and low-wander pick = more, slow and roaming = less."""
    if source == "accepted":
        return ACCEPTED
    return round(speed_weight(ms_to_pick) * wander_weight(signals), 3)


def break_weight(predicted, chosen, signals, ms_to_pick=None, source="click"):
    """How hard a WRONG call breaks the line it used. A clear loss breaks it fully; if the option the brain called was the
    runner-up (the one the user looked at longest and passed on) it was a close loss and breaks the line only CLOSE_LOSS_BREAK as much."""
    w = pick_weight(ms_to_pick, signals, source)
    if chosen is not None and predicted is not None and runner_up(chosen, signals) == predicted:
        w *= CLOSE_LOSS_BREAK
    return round(w, 3)


def lessons(n_options, chosen, ms_to_pick=None, signals=None, source="click", shown=None):
    """-> list of {winner, loser, weight, kind}. winner is None when every option lost.
    `shown` = the options (original numbers) that were really on the user's screen. Only those are compared: an option the user never saw
    is neither beaten nor rejected, so it produces no lesson at all. None = all of them were in front of the user."""
    on_screen = list(range(n_options)) if shown is None else [i for i in shown if isinstance(i, int) and 0 <= i < n_options]
    base = speed_weight(ms_to_pick)
    if chosen is None:                                     # "None of these": every option the user SAW lost
        return [{"winner": None, "loser": i, "weight": round(base, 3), "kind": "all-lost"} for i in on_screen]
    if chosen not in on_screen:                            # a pick that was not on screen cannot beat anything the user saw
        return []
    ru = runner_up(chosen, signals)
    out = []
    for i in on_screen:
        if i == chosen:
            continue
        kind = "close" if i == ru else "beat"
        w = base * (CLOSE if kind == "close" else 1.0)
        if source == "accepted":
            w, kind = ACCEPTED, "accepted"
        out.append({"winner": chosen, "loser": i, "weight": round(w, 3), "kind": kind})
    return out


def line_weight(w, reading=None, note=False, near_miss_loss=False):
    """Lane 19r: the signals decide how much one click moves a LINE, for every kind of content (a page, a picture, text, code): `w` is
    pick_weight (fast and sure = more, slow and roaming = less); a torn pick counts TORN as much (learn passes the reading for holds only:
    the option the brain called lost either way), a typed note NOTED times more, and a
    wrong call on the option the user nearly picked (the near miss) breaks the line only CLOSE_LOSS_BREAK as much. A "None of these"
    has no near miss and no winner: it keeps w. `reading` = ghost.signals.reading(...)."""
    if reading and reading.get("how") == "torn":
        w *= TORN
    if note:
        w *= NOTED
    if near_miss_loss:
        w *= CLOSE_LOSS_BREAK
    return round(w, 3)
