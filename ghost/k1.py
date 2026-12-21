"""K1: the per-kind choice learner that scored best in testing, in pure Python. OFF unless GHOST_K1=1.

The model is research/2026-12-04/confirm/confirm_score.py (tag_feats + fit + run) with the same constants and no numpy.
research/2026-12-07-k1-live/replay.py proves the two give the same answers. Change nothing here without running it again.

  features(option_tags, kind) -> one {name: +1|0|-1} per option, or None when an option has no tags
  fit([(features, picked index), ...]) -> {name: weight}
  predict(weights, features) -> (indexes ranked best first, probability of each option)

Live use: live(moment, state) -> {k1_top, k1_p, k1_n}, learned test-then-learn from the picks already in the state's record.
The tags are the opposite pairs below. They are read from <state>/k1_tags.json, one entry per SET of options (a tag only means
something next to the others). The see step does NOT make these tags today, so until something calls save_tags() K1 has no opinion.
No tags, no learned picks, or a tie at the top = no opinion (None). It never guesses. It makes no model call.
"""
import math, os

from . import links, see

PAIRS = ("loud/quiet", "round/square", "tight/roomy", "plain/decorated", "formal/casual", "short/long", "boxed/open",
         "icon/no icon", "badge/no badge", "bold/regular", "light/dark")      # the order the research script uses
LAM = 1.0                 # frozen
KIND_PEN = 3.0            # per-kind features are held back this many times harder than the general ones
ITERS, LR = 300, 0.3      # frozen
TIE = 1e-9
TAGS_FILE = "k1_tags.json"
LOG_FILE = "k1_log.jsonl"


def on():
    return os.environ.get("GHOST_K1") == "1"


# ---------------------------------------------------------------- the model

def _tagged(tags):
    return isinstance(tags, dict) and any(p in tags for p in PAIRS)


def features(option_tags, kind):
    """option_tags = one {pair: word} per option; kind = links.thing_of(question) or "other". A pair that reads the same on every
    option says nothing here and is left out. None when there are no options or any option has no tags."""
    if not option_tags or not all(_tagged(t) for t in option_tags):
        return None
    out = [{} for _ in option_tags]
    for pair in PAIRS:
        a, b = pair.split("/")
        vals = [1.0 if t.get(pair) == a else -1.0 if t.get(pair) == b else 0.0 for t in option_tags]
        if len(set(vals)) == 1:
            continue
        for x, v in zip(out, vals):
            x["m:" + pair] = v
            x["k:%s:%s" % (kind, pair)] = v
    return out


def _softmax(scores):
    top = max(scores)
    e = [math.exp(s - top) for s in scores]
    total = sum(e)
    return [x / total for x in e]


def fit(rows):
    """Conditional logit by plain gradient steps from zero. rows = [(features of one fork, index the user picked)], in click order."""
    names = sorted({k for X, _ in rows for x in X for k in x})
    if not rows:
        return {}
    ix = {k: j for j, k in enumerate(names)}
    data = [([[(ix[k], v) for k, v in x.items() if v] for x in X], y) for X, y in rows]
    pen = [LAM * (KIND_PEN if k.startswith("k:") else 1.0) for k in names]
    w = [0.0] * len(names)
    step = max(1.0, len(data) ** 0.5)
    for _ in range(ITERS):
        g = [-p * x for p, x in zip(pen, w)]
        for options, y in data:
            scores = []
            for o in options:
                s = 0.0
                for j, v in o:
                    s += w[j] * v
                scores.append(s)
            probs = _softmax(scores)
            for a, o in enumerate(options):
                c = (1.0 if a == y else 0.0) - probs[a]
                for j, v in o:
                    g[j] += c * v
        w = [x + LR * d / step for x, d in zip(w, g)]
    return dict(zip(names, w))


def scores(weights, options):
    return [sum(weights[k] * v for k, v in x.items() if k in weights) for x in options]


def predict(weights, options):
    """options = features() of the fork. -> (indexes best first, probability per option in the options' own order). Equal scores
    keep their order in `ranked`: use tied() before calling the first one a guess."""
    s = scores(weights, options)
    return sorted(range(len(s)), key=lambda i: -s[i]), _softmax(s)


def tied(weights, options):
    """The indexes that share the top score."""
    s = scores(weights, options)
    best = max(s)
    return [i for i, x in enumerate(s) if abs(x - best) < TIE]


# ---------------------------------------------------------------- the live path

def save_tags(state, htmls, option_tags):
    """Keep the tags of one set of options, one {pair: word} per option in the same order."""
    if len(option_tags) != len(htmls):
        raise ValueError("one set of tags per option")
    with state.lock():
        got = state.read_json(TAGS_FILE, {})
        got[see.fork_key(htmls)] = {see.option_key(h): t for h, t in zip(htmls, option_tags)}
        state.write_json(TAGS_FILE, got)


def _tags_for(store, htmls):
    """One tags dict (or None) per option."""
    got = store.get(see.fork_key(htmls)) or {}
    return [got.get(see.option_key(h)) for h in htmls]


def history(state, exclude=None):
    """[(features, index the user picked)] from the state's own record, in click order (forks.jsonl). Only real picks with tags: "none of
    these", an act the user never compared, and a fork without tags teach nothing. When only some options were on screen, only those are
    in the row. Every project in the state counts, as in the tested script."""
    store = state.read_json(TAGS_FILE, {})
    rec = {r.get("pick_id"): r for r in state.read_jsonl("record.jsonl") if r.get("pick_id")}
    rows = []
    for f in state.read_jsonl("forks.jsonl"):
        fid = f.get("fork_id")
        r = rec.get(fid)
        if f.get("event") != "fork" or r is None or fid == exclude:
            continue
        htmls, chosen = f.get("options") or [], r.get("chosen")
        if not isinstance(chosen, int) or isinstance(chosen, bool) or not 0 <= chosen < len(htmls):
            continue
        if r.get("action") == "act" and r.get("source") != "override":
            continue
        seen = r.get("shown_order")
        on_screen = list(range(len(htmls)))
        if isinstance(seen, list) and seen:
            on_screen = sorted({i for i in seen if i in on_screen} | {chosen})
        if len(on_screen) < 2:
            continue
        tags = _tags_for(store, htmls)
        X = features([tags[i] for i in on_screen], links.thing_of(f.get("question")) or "other")
        if X is not None:
            rows.append((X, on_screen.index(chosen)))
    return rows


def live(moment, state):
    """K1's view of this fork before the user clicks: k1_top (option index or None), k1_p (its probability or None), k1_n (picks it
    learned from). It never breaks the fork: any problem is written to the log and comes back as no opinion."""
    none = {"k1_top": None, "k1_p": None, "k1_n": 0}
    try:
        rows = history(state, exclude=moment.get("pick_id"))
        none["k1_n"] = len(rows)
        X = features(_tags_for(state.read_json(TAGS_FILE, {}), moment["options"]),
                     links.thing_of(moment.get("question")) or "other")
        if X is None or not rows:
            return none
        w = fit(rows)
        if len(tied(w, X)) != 1:
            return none
        ranked, probs = predict(w, X)
        return {"k1_top": ranked[0], "k1_p": probs[ranked[0]], "k1_n": len(rows)}
    except Exception as e:                      # an experiment behind a flag must never take the live path down
        log(state, {"pick_id": moment.get("pick_id"), "error": "%s: %s" % (type(e).__name__, str(e)[:200])})
        return none


def log(state, row):
    try:
        state.append_jsonl(LOG_FILE, row)
    except Exception:
        pass
