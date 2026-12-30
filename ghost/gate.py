"""Know when to ask.  gate(moment, project, state) -> {action: act|ask, show_n, show, display_order, sure, chance, chance_low, wanted_n,
torn_expected, why}

No fixed count of calls before it may act. ONE continuous number, the chance its top option is right for THIS fork, built from:
  - the prediction's own sure (dials: the belief, already shrunk toward 1 in n by the evidence behind it; a line: the model's sure,
    shrunk here by the clicks the line has held or broken; a guess: no evidence, so plain chance),
  - the per-project record of right and wrong: past calls that CLAIMED about as much as this one (a smooth kernel, no bands, no
    minimum count) say how often such a claim came true. The record may only pull a claim DOWN, never up: luck is not evidence.
  - shrunk toward "unsure" when evidence is thin: it acts only when the LOWER bound of that chance (Wilson, z = Z, over the PICKS
    behind the claim, at most CLAIM_MAX; never the record, never weights) clears NEED. With no evidence it cannot clear it, so "no count" never
    means "guess blind", and a brain whose claims keep failing is pulled back to what it really scores.
Every click moves the evidence and the record, so the number moves on every click, and asking drops as soon as it knows enough,
at click 3 or click 30.
A record that did not read whole never acts (record_gap): the row that is missing may be the correction.
How many options to show comes from the same number: unsure shows the most, then fewer, then it acts. `wanted_n` = how many it would
have liked to show if the window allowed more than WINDOW_MAX.
Being torn is a prediction target too: when it expects the user to be torn between its top two, it asks even at a fairly high chance
(unless the lower bound clears TORN_NEED), and shows those two.
"""
import math, random

from . import blind, dials as dials_mod, k1 as k1_mod, learn as learn_mod, memory, predict as predict_mod

Z = 1.645              # the lower bound is a 95 percent one-sided bound: a run of lucky picks must not reach the bar
NEED = 0.70            # lower bound of the chance it is right has to clear this (the one bar)
TORN_NEED = 0.85       # ... or this, when it expects the user to be torn between its top two
CONFLICT = 0.5         # when a line and the dials in play disagree, the claim keeps only this share of its lift over a coin flip
CLAIM_W = 3.0          # against the record, the claim weighs like this many similar calls at most (a prior, not a count)
CLAIM_PRIOR = 1.0      # ... plus this, so a record of calls that are not alike at all never takes over
CLAIM_MAX = 40.0       # in the safety bound, the picks behind the claim count for at most this many
M_K = 1.0              # the picks behind a claim count for at most this many times its skill-weighted evidence (a lucky skill has little behind it; was 2.0:
                       # a random clicker's lucky 18-pick run at skill 0.8 still cleared the bar, so no more than the evidence itself counts)
RECORD_HALF_LIFE = 30.0  # in the record, a call counts half as much for every this many newer calls (old failures of fixed code fade; the newest count most)
KERNEL = 0.10          # past calls whose claim was within about this much of this one's are the ones that check it
TORN_HOLD = 0.70       # ... and (3+ options) the top two hold at least this much of the chance: near-chance forks are unsure, not torn
TORN_GAP = 0.15        # top two options this close in chance = it expects a torn pick
CLOSE_SHARE = 0.34     # or: the dial that separates the top two was a close call in this share of the user's recent picks on it
WINDOW_MAX = 4         # the window's limit (not changed here)
WANT_MAX = 8           # with no evidence at all, how many it would like to show
WANT_SHRINK = 2.0      # evidence at which that wish has halved
COVER = 0.85           # show enough options that the shown ones hold this much of the chance
BANDS = (90, 80, 70, 60, 50, 0)     # only for reading the record by band in stats and tests; the gate never uses bands
RECORD = "record.jsonl"  # every finished call of every project, right or wrong: what record_check reads
ESTIMATES_WITH_CLAIM = ("chance", "chance_low", "wanted_n", "torn_expected")
K1_ACT = 0.9           # the tested acting line for K1 (ghost/k1.py). Only logged: it decides nothing here


def k1_would_act(p, n):
    """Would K1 act on its own? p = its probability for its top option (None = no opinion), n = picks it learned from."""
    return p is not None and bool(n) and p >= K1_ACT


def band_of(sure):
    for b in BANDS:
        if sure >= b:
            return b
    return 0


def wilson_lower(hits, n, z=Z):
    if n == 0:
        return 0.0
    p = hits / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - m) / (1 + z * z / n)


def _percent(value):
    return type(value) in (int, float) and 0 <= value <= 100


def _claim(r):
    claim = r.get("claim", r["sure"])
    # learn() also accepts a prediction made without the gate. It writes all the gate's estimates as null together.
    if claim is None and all(k in r and r[k] is None for k in ESTIMATES_WITH_CLAIM):
        return r["sure"]
    return claim


def _intact(r):
    sure, right, project = r.get("sure"), r.get("right"), r.get("project")
    predicted, chosen = r.get("predicted"), r.get("chosen")
    if not isinstance(project, str) or not project.strip():
        return False
    if sure is None and right is None:
        # A show, closing card or collected pick can have a choice without a prediction.
        return "chosen" in r and predicted is None and not any(k in r for k in ("claim", "used", "evidence", "overrode"))
    if not isinstance(right, bool) or (right and r.get("overrode")):
        return False
    if "claim" not in r and any(k in r for k in ESTIMATES_WITH_CLAIM):
        return False
    weight_n = _n_of(r)
    n = r.get("n", weight_n)
    if type(n) is not int or not 1 <= n <= len(blind.LABELS) or weight_n > len(blind.LABELS):
        return False
    order = r.get("blind_order")
    if isinstance(order, list) and len(order) != n:
        return False
    for pick in (predicted, chosen):
        if pick is not None and (type(pick) is not int or not 0 <= pick < n):
            return False
    if predicted is not None and "chosen" in r and right != (chosen == predicted):
        return False
    if right and sure is None:
        return True
    if not _percent(sure) or not _percent(_claim(r)):
        return False
    # A learned call records its source with its evidence. Older calls and a plain undo can have neither.
    if "evidence" in r:
        used, evidence = r.get("used"), r["evidence"]
        if type(evidence) not in (int, float) or not 0 <= evidence < math.inf:
            return False
        if not isinstance(used, str) or not used.strip() or (used == "guess" and evidence):
            return False
    return True


def _read_record(state, project):
    """Score only intact calls. Damage can hide the project itself, so check before filtering by project."""
    rows, damaged = [], []
    for i, r in enumerate(state.read_jsonl(RECORD), 1):
        if not _intact(r):
            pid = r.get("pick_id") or r.get("kept_for")
            damaged.append((i, pid if isinstance(pid, str) else None))
        elif memory.same_project(r.get("project"), project) and r.get("sure") is not None:
            rows.append(r)
    return rows, damaged


def record_rows(state, project):
    return _read_record(state, project)[0]


def record_at(state, project, sure):
    """(calls, right) among this project's finished calls in the SAME band of sure (90-100, 80-89, ...). For reading the record
    (stats, tests); the gate itself does not use bands."""
    b = band_of(sure)
    rows = [r for r in record_rows(state, project) if band_of(r["sure"]) == b]
    return len(rows), sum(1 for r in rows if r["right"])


def record_gap(state, damaged):
    """Why it asks though the claim clears the bar, or None when the record read whole. A row that could not be read may be a
    correction, and without it the same claim scores higher: damage must never be what carries a call over the bar."""
    copies = state.set_aside(RECORD)
    if copies is None:
        return ("the state folder could not be listed, so a damaged part of the record of right and wrong may be set aside in it: "
                "it asks until the folder can be read")
    if copies:
        more = " and %d more" % (len(copies) - 1) if len(copies) > 1 else ""
        return ("a damaged part of the record of right and wrong was set aside as %s%s and a correction may be in it, so it asks. "
                "To let it decide alone again, put any line you can mend back into %s, then move every such copy out of %s"
                % (copies[0], more, RECORD, state.root))
    if RECORD in state.damaged:
        return ("the record of right and wrong (%s) could not be read whole this time and a correction may be in the part that is "
                "missing, so it asks" % RECORD)
    if damaged:
        n, pid = damaged[0]
        more = " and %d more" % (len(damaged) - 1) if len(damaged) > 1 else ""
        return ("row %d of the record of right and wrong%s%s could not be read whole this time, "
                "and it may be a correction, so it asks. To let it decide alone again, mend or take out "
                "each such row of %s in %s" % (n, " (pick %s)" % pid[:60] if pid else "", more, RECORD, state.root))
    return None


def choose_shown(prediction, n, k):
    """WHICH options to show (a set, as sorted indexes): the expected pick, its runner-up, then the rest in a seeded random order.
    Which ones are shown says nothing about where they will sit."""
    chosen = [prediction["pick"]]
    if prediction.get("second") is not None:
        chosen.append(prediction["second"])
    rest = [i for i in range(n) if i not in chosen]
    random.Random("rest|%s" % prediction.get("pick_id")).shuffle(rest)
    return sorted((chosen + rest)[:k])


def display_order(state, pick_id, prediction, show):
    """The order the options sit in on screen. NOT the gate's own ranking: seeded per pick_id, and balanced so the expected pick
    lands on each position equally often IN EACH PROJECT (position k of m for the n-th gate of that project with m options shown is n mod m). The user's first-slot
    habit therefore cannot turn into 'right' calls. Saved to shown.jsonl so the same pick always gets the same order."""
    rows = state.read_jsonl("shown.jsonl")
    if pick_id:
        prev = next((r for r in rows if r["pick_id"] == pick_id), None)
        if prev:
            return prev["display_order"]
    m = len(show)
    project = prediction.get("project")
    target = sum(1 for r in rows if len(r["display_order"]) == m and memory.same_project(r.get("project"), project)) % m   # per project: the act record is per project too
    others = [i for i in show if i != prediction["pick"]]
    random.Random("display|%s" % pick_id).shuffle(others)
    order = others[:]
    order.insert(target, prediction["pick"])
    state.append_jsonl("shown.jsonl", {"pick_id": pick_id, "project": prediction.get("project"), "display_order": order,
                                       "predicted_position": target})
    return order


def _n_of(r):
    for k in ("n", "blind_order", "shown_order"):
        v = r.get(k)
        if isinstance(v, int) and v >= 2:
            return v
        if isinstance(v, list) and len(v) >= 2:
            return len(v)
    return 4


def lift(p, n):
    """How far above a coin flip: 0 = plain chance (1 in n), 1 = certain. Calls with 2 and with 4 options compare on this scale."""
    base = 1.0 / n
    return (p - base) / (1.0 - base)


def record_check(state, project, claim_lift):
    """What the record says about a call that claims this lift in this project: its past calls are weighted by how close their own
    claimed lift was (a smooth kernel, KERNEL wide: no bands, no minimum count), and scored by the lift they really had (right = 1,
    wrong = below a coin). -> (weight of record, lift it really had among it, calls, right)"""
    return _score_record(record_rows(state, project), claim_lift)


def _score_record(rows, claim_lift):
    kw = ko = 0.0
    for i, r in enumerate(rows):
        if r.get("used") in (None, "guess") or r.get("evidence") == 0:
            continue                              # a blind guess, or a row from before any call said what it rested on, says nothing about a call with evidence behind it
        n = _n_of(r)
        c = _claim(r) / 100.0
        k = math.exp(-((lift(c, n) - claim_lift) / KERNEL) ** 2) * 0.5 ** ((len(rows) - 1 - i) / RECORD_HALF_LIFE)
        kw += k
        ko += k * lift(1.0 if r.get("right") else 0.0, n)
    return kw, (ko / kw if kw else 0.0), len(rows), sum(1 for r in rows if r.get("right"))


def _probs(pred, n):
    pr = pred.get("probs")
    if isinstance(pr, list) and len(pr) == n:
        return [float(x) for x in pr]
    p = max(0.0, min(1.0, float(pred["sure"]) / 100.0))
    rest = (1.0 - p) / (n - 1) if n > 1 else 0.0
    return [p if i == pred["pick"] else rest for i in range(n)]


def _close_calls(state, project, dial):
    """Share of the user's recent picks on this dial that were a close call (the dial that separated the two finalists of a torn pick)."""
    rows = (memory.lean(state, project).dials.get(dial) or []) + (memory.sheet(state).dials.get(dial) or [])
    rows = [r for r in rows if not r.get("none")][-20:]      # a "None of these" is not a pick, so it is never a close call either
    return (sum(1 for r in rows if r.get("close")) / len(rows)) if rows else 0.0


def _claim_picks(pred, ev):
    """How many PICKS stand behind this claim. A dial call: the live picks behind the dials in play, each dial's picks weighted by how much
    that dial carries the call (dials.view works it out: a pick that moved three dials is one pick, and a dial that barely carries the
    call lends its picks barely at all). A save from before that count existed: the picks of the dial that has the most, never the
    picks of every dial in play. Anything else, or a call without a count: its evidence."""
    if pred.get("picks") is not None:
        return max(0.0, float(pred["picks"]))
    if pred.get("used") == "dial":
        ds = [d for d in ((pred.get("dial_view") or {}).get("dials") or []) if isinstance(d, dict)]    # a save or caller may hold dial NAMES here, not rows
        v = [d["picks_claim"] for d in ds if d.get("picks_claim") is not None]
        if v:
            return max(0.0, float(max(v)))
        v = [d["picks_all"] for d in ds if d.get("picks_all") is not None]
        if v:
            own = [d["picks"] for d in ds if d.get("picks") is not None]
            return max(0.0, float(min(max(v), max(own)) if own else max(v)))
    return ev


def estimate(pred, n, state, project):
    """The chance its top option is right, its lower bound, how many it wants to show, and whether it expects the user to be torn."""
    base = 1.0 / max(1, n)
    ev = max(0.0, float(pred.get("evidence") or 0.0))
    raw = max(0.0, min(1.0, float(pred["sure"]) / 100.0))
    if pred.get("used") == "line" and pred.get("line_strength") is not None:
        # a line never claims more than its own track record: held as often as it broke = a coin flip, whatever the model says
        raw = min(raw, base + max(0.0, 2 * float(pred["line_strength"]) - 1) * (1 - base))
    # a dial sure is already shrunk by its evidence (skill, in dials.view); a recent-picks sure is already capped by how many same-kind picks stand
    # behind it (predict.py), and the bound below counts those same picks: shrinking by the same count a third time is shrinking it three times
    p = raw if pred.get("used") in ("dial", "recent") else dials_mod.shrink(raw, n, ev)
    # the claim, checked against how past calls that claimed about as much came out: the claim weighs like CLAIM_W similar calls at most
    # (its own evidence, if less), the record by how many similar calls it holds. Thin record = the claim; long record = the record,
    # whether the brain was too sure or too shy.
    if pred.get("conflict"):
        p = 1.0 / n + (p - 1.0 / n) * CONFLICT          # a line and the dials pulling apart: halfway back to a coin flip
    lp = lift(p, n) if n >= 2 else 0.0
    rows, damaged = _read_record(state, project)
    kw, real, calls, right = _score_record(rows, lp)
    if ev <= 0:                                   # nothing behind this call: it is a coin flip, whatever other calls did. Never acts.
        kw = real = 0.0
    a = min(ev, CLAIM_W) + CLAIM_PRIOR
    lc = min(lp, (kw * real + a * lp) / (kw + a))  # the record may only pull a claim DOWN: past luck never stands in for evidence
    if pred.get("upper_bound"):
        lc = lp                                   # the pre-check's best case: the record could pull a real, lower claim down less, so it never pulls this one
    chance = max(base, min(0.99, base + lc * (1.0 - base))) if n >= 2 else 1.0     # never shown as worse than a coin flip
    m = min(_claim_picks(pred, ev), M_K * ev, CLAIM_MAX)    # the bound counts the picks behind THIS claim, never the record, never skill-shrunk weights
    low = wilson_lower(chance * m, m) if m > 0 else 0.0
    # the whole spread, shrunk the same way: for how many to show and for "torn"
    pr = _probs(pred, n)
    f = (chance - base) / (pr[pred["pick"]] - base) if pr[pred["pick"]] > base else 0.0
    sp = sorted((base + (x - base) * f for x in pr), reverse=True)
    torn, why_torn = False, None
    if n >= 2 and ev > 0 and pred.get("second") is not None and sp[0] - sp[1] < TORN_GAP and (n == 2 or sp[0] + sp[1] >= TORN_HOLD):
        torn, why_torn = True, "its top two are close"
    vecs = pred.get("option_dials")
    if not torn and vecs and pred.get("second") is not None and all(vecs):
        from . import signals as sig_mod
        diffs = sig_mod.differs(vecs, pred["pick"], pred["second"])
        if diffs and _close_calls(state, project, diffs[0][0]) >= CLOSE_SHARE and (n == 2 or sp[0] + sp[1] >= TORN_HOLD):
            torn, why_torn = True, "the user's picks on %s have been close calls" % diffs[0][0]
    k, cum = 0, 0.0
    for x in sp:
        k += 1
        cum += x
        if cum >= COVER:
            break
    unsure = int(math.ceil(WANT_MAX * WANT_SHRINK / (ev + WANT_SHRINK)))
    wanted = max(2, k, unsure)
    return {"chance": chance, "claim": p, "low": low, "evidence": round(ev, 2), "record_weight": round(kw, 2), "calls": calls, "right": right,
            "wanted_n": wanted, "torn_expected": torn, "why_torn": why_torn, "damaged_rows": damaged}


def gate(moment, project, state, prediction=None):
    n = len(moment["options"])
    learn_mod.recover(state)                      # finish a learn that was cut off after its commit, so the record is complete
    pred = prediction or predict_mod.predict(moment, project, state)
    if pred.get("project") is None:
        pred = dict(pred, project=project)
    e = estimate(pred, n, state, project)
    c, low = int(round(100 * e["chance"])), int(round(100 * e["low"]))
    said = "chance it is right %d in 100 (it claims %d; similar calls on record weigh %.1f), at least %d with %.1f clicks of evidence" % (
        c, int(round(100 * e["claim"])), e["record_weight"], low, e["evidence"])
    if pred.get("conflict"):
        action, why = "ask", "%s: a line and the general dials disagree here, so it asks" % said
    elif pred.get("used") == "dial" and not pred.get("live_evidence", pred.get("evidence")):
        action, why = "ask", "%s: nothing live is behind this call yet (click first)" % said
    elif e["low"] >= NEED and not (e["torn_expected"] and e["low"] < TORN_NEED):
        action, why = "act", "%s: clears %d, acts" % (said, int(100 * NEED))
    elif e["low"] >= NEED:
        action, why = "ask", "%s: clears %d, but it expects you to be torn (%s), so it asks" % (said, int(100 * NEED), e["why_torn"])
    else:
        action, why = "ask", "%s: under %d, asks" % (said, int(100 * NEED))
    gap = record_gap(state, e["damaged_rows"]) if action == "act" else None
    if gap:
        action, why = "ask", "%s: clears %d, but %s" % (said, int(100 * NEED), gap)
    wanted = 1 if action == "act" else e["wanted_n"]
    k = max(1, min(n, WINDOW_MAX, wanted))
    if action == "ask" and e["torn_expected"] and n >= 2:
        k = max(2, min(k, 2))                    # torn between two: put exactly those two in front of the user
    show = choose_shown(pred, n, k)
    must = moment.get("must_show")                # the person's usual for this kind: it is never the option left out
    if action == "ask" and isinstance(must, int) and not isinstance(must, bool) and 0 <= must < n and must not in show:
        others = [i for i in show if i not in (pred.get("pick"), pred.get("second"))] or [i for i in show if i != pred.get("pick")] or show
        show = sorted([i for i in show if i != others[-1]] + [must])
    if k1_mod.on() and "k1_p" in pred:               # K1 beside the real decision, so real use shows how often they agree
        would = k1_would_act(pred["k1_p"], pred.get("k1_n"))
        k1_mod.log(state, {"pick_id": moment.get("pick_id"), "project": project, "action": action, "pick": pred["pick"],
                           "k1_top": pred.get("k1_top"), "k1_p": pred["k1_p"], "k1_n": pred.get("k1_n"), "k1_would_act": would,
                           "agree": would == (action == "act")})
    pred = dict(pred, chance=c, chance_low=low, claim=int(round(100 * e["claim"])), torn_expected=e["torn_expected"], wanted_n=wanted)
    return {"action": action, "show_n": k, "show": show, "display_order": display_order(state, moment.get("pick_id"), pred, show),
            "sure": pred["sure"], "chance": c, "chance_low": low, "wanted_n": wanted, "torn_expected": e["torn_expected"],
            "why": why, "prediction": pred}
