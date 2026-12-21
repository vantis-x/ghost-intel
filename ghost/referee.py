"""The referee: several voters, one answer. No model call.   decide(core, voters, diary_vote, state, project) / update(...)

The voters at a fork: "dials" (ghost/dials.py), "line" and "recent" (the model call of ghost/predict.py, when it rests on a line or on
the user's recent picks) and "diary" (ghost/diary.py). Each says which option the user will pick, or stays silent.
  - They all say the same option: that is the pick, agree = True.
  - They disagree: the pick is the voter with the better record ON THIS KIND OF THING when the voters disagreed before. A tie there goes
    to the record across all kinds, and a tie there to the brain's own call (the dials, or a line with more behind it, as before).
  - One voter or none: nothing to referee (agree = None), the brain's own call stands, unless the brain only guessed and the diary
    spoke: then the diary's pick, since it rests on the user's picks and the guess on nothing.
The record (referee.json, per project and kind of thing): for every voter, how often it was right on forks where the voters DISAGREED,
faded so newer forks count more. learn() updates it after the user's click, for every voter that made a call, followed or not. It is only ever
written after a click, so a fork never sees its own answer.
"""
from . import links

FILE = "referee.json"
FADE = 0.85            # each newer disagreement on a kind makes the older ones of that kind count this much less
ALL = "*all*"          # the record across every kind
NO_KIND = "unsorted"


def kind_of(core, question=None):
    k = ((core or {}).get("context") or {}).get("thing")
    return k or links.thing_of(question) or NO_KIND


def core_voters(core):
    """What each voter inside the brain's own call said. Read from the fields predict already returns, nothing re-computed."""
    v = {}
    dv = core.get("dial_view") or {}
    if dv.get("pick") is not None:
        v["dials"] = dv["pick"]
    used, c = core.get("used"), core.get("conflict")
    if c:
        v["recent" if c.get("line") == "recent" else "line"] = c.get("line_pick")
    elif used in ("line", "recent"):
        v[used] = core["pick"]
    elif used == "dial" and core.get("agrees_with_line"):
        v["line"] = core["pick"]
    return {k: p for k, p in v.items() if isinstance(p, int)}


def _rate(row):
    r, n = (row or [0.0, 0.0])
    return (r + 1.0) / (n + 2.0)


def _best(table, names, min_n=0.0):
    """The voter with the strictly best record among `names`, or None on a tie at the top. With min_n, a record counts only when every
    voter in `names` has at least that much (faded) disagreement behind it; else None (no record yet)."""
    if min_n and any((table.get(v) or [0.0, 0.0])[1] < min_n for v in names):
        return None
    scored = sorted(((_rate(table.get(v)), v) for v in names), reverse=True)
    if not scored or (len(scored) > 1 and abs(scored[0][0] - scored[1][0]) < 1e-9):
        return None
    return scored[0][1]


def table(state, project):
    if not hasattr(state, "read_json"):                   # a stand-in state with nothing on disk: an empty record
        return {}
    return (state.read_json(FILE, {}) or {}).get(project) or {}


def choose(picks, kind, tb, fallback, min_n=0.0):
    """Pure: which option wins when the voters disagree. picks = {voter: option}, tb = this project's table, fallback = the brain's own
    pick. -> (final, who, second). The rule, fully stated (no randomness anywhere): the voter with the strictly best faded record on this
    kind; a tie at the top -> the strictly best record across all kinds; a tie there -> the fallback ("brain"). second = the best-ranked
    voter's pick that is not the final one (ranked by kind record, then all-kinds record, then voter order: dials, line, recent, diary)."""
    order = [v for v in ("dials", "line", "recent", "diary") if v in picks] + sorted(v for v in picks if v not in ("dials", "line", "recent", "diary"))
    name = _best(tb.get(kind) or {}, order, min_n) or _best(tb.get(ALL) or {}, order, min_n)
    final, who = (fallback, "brain") if name is None else (picks[name], name)
    ranked = sorted(order, key=lambda v: (-_rate((tb.get(kind) or {}).get(v)), -_rate((tb.get(ALL) or {}).get(v)), order.index(v)))
    second = next((picks[v] for v in ranked if picks[v] != final), None)
    return final, who, second


def score(tb, kind, picks, chosen):
    """Pure (changes tb in place): one click scored for every voter that made a call, when they disagreed. Older rows fade first."""
    picks = {k: p for k, p in picks.items() if isinstance(p, int)}
    if chosen is None or len(picks) < 2 or len(set(picks.values())) < 2:
        return False
    for k in (kind, ALL):
        rows = tb.setdefault(k, {})
        for v in rows:
            rows[v] = [round(rows[v][0] * FADE, 4), round(rows[v][1] * FADE, 4)]
        for v, p in picks.items():
            r, n = rows.get(v, [0.0, 0.0])
            rows[v] = [round(r + (1.0 if p == chosen else 0.0), 4), round(n + 1.0, 4)]
    return True


def decide(core, voters, diary_vote, state, project, question=None):
    """core = the brain's own prediction; voters = {name: shown index, or None when that voter abstained}. -> the prediction with
    voters, agree, referee_used added (pick and second set by the referee; nothing renamed)."""
    picks = {k: p for k, p in voters.items() if isinstance(p, int)}
    out = dict(core, voters=dict(voters), agree=None, referee_used=None, brain_pick=core["pick"])
    if len(picks) < 2:
        if core.get("used") == "guess" and "diary" in picks:
            out.update(pick=picks["diary"], referee_used="diary",
                       second=(diary_vote or {}).get("second") if (diary_vote or {}).get("second") != picks["diary"] else None)
        return out
    if len(set(picks.values())) == 1:
        p = next(iter(picks.values()))
        out.update(agree=True, pick=p)
        if out.get("second") == p:
            out["second"] = None
        return out
    final, used, second = choose(picks, kind_of(core, question), table(state, project), core["pick"])
    out.update(agree=False, pick=final, second=second, referee_used=used)
    if final != core["pick"] and not core.get("conflict"):
        # the brain's own sure belongs to ITS pick, not this one: the voters pulling apart is a reason to ask (ghost/gate.py)
        out["conflict"] = {"line": "voters", "line_pick": final, "dial_pick": core["pick"], "voters": dict(picks)}
    return out


def updated(state, project, prediction, chosen):
    """The referee table after this click (for learn's journal), or None when there is nothing to learn: no disagreement between voters,
    or no pick. Every voter that made a call is scored, followed or not; a voter that abstained is not scored."""
    full = state.read_json(FILE, {}) or {}
    if not score(full.setdefault(project, {}), kind_of(prediction), (prediction or {}).get("voters") or {}, chosen):
        return None
    return full
