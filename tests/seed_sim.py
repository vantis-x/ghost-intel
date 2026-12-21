"""Test helper, not a test: a made-up user clicks through forks one by one, through the real `ghost.fork.ask`, with a stubbed model.

The made-up user has a clear position on 3 dials (an ideal point) and picks the shown option nearest to it, with a little noise.
Every fork shows options that differ on some of those dials and on one dial the user does not care about. When the brain acts, the
user checks it: a wrong act is undone with the right answer (an honest record). The model is a stub: the dials decide or it guesses.
No window, no Chrome, no model calls. Writes only into a temp folder. Ported from the lab's bench/ghost_seed_sim.py.
"""
import json, os, random, shutil, sys, tempfile, uuid


from ghost import dials, fork, llm, see, seed as seed_mod
from ghost.state import State

PROJECT = "sim"
_uuid4 = uuid.uuid4
HABITS = {"color": 0.8, "roundness": 0, "roominess": 3.2}  # made up, not anybody's intent; off the whole numbers so the user never faces an exact tie
NOISE_DIAL = "decoration"


def stub_model(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None):
    kind = tag.split(":")[0]
    if kind == "learn":
        return json.dumps({"supports": [], "contradicts": [], "new": [], "rewrite": []})
    if kind == "predict":
        import re
        letters = re.findall(r"OPTION ([A-Z]):", prompt)
        return json.dumps({"pick": letters[0], "second": letters[1] if len(letters) > 1 else None, "line": "none",
                           "reason": "Nothing covers this yet.", "sure": 30})
    raise AssertionError("the simulation never needs a %s call" % kind)


def _opts(state, tmp, tag, vectors):
    """Option files whose dial positions are already in the see cache (so no picture call)."""
    cache = state.read_json("see.json", {})
    rated = state.read_json(see.DIALS_FILE, {})
    htmls, paths = [], []
    for j, v in enumerate(vectors):
        h = "<html><body><p>sim %s %d</p><!--%s--></body></html>" % (tag, j, json.dumps(v, sort_keys=True))
        cache[see.option_key(h)] = {"text": "Option %s-%d, a plain page." % (tag, j), "source": "picture"}
        htmls.append(h)
        p = os.path.join(tmp, "%s-%d.html" % (tag, j))
        with open(p, "w") as f:
            f.write(h)
        paths.append(p)
    rated[see.fork_key(htmls)] = {see.option_key(h): dict({n: None for n in dials.NAMES}, **v) for h, v in zip(htmls, vectors)}
    state.write_json("see.json", cache)
    state.write_json(see.DIALS_FILE, rated)
    return paths


def make_fork(rng, i, lopsided=False, two=False):
    """2 to 4 options that differ on one habit dial (two = two habit dials that may pull apart) and on the noise dial."""
    n = rng.choice((2, 3, 4))
    on = rng.sample(sorted(HABITS), 2 if two else 1)
    vecs = []
    for j in range(n):
        v = {d: rng.randint(0, 4) for d in on}
        v[NOISE_DIAL] = rng.randint(0, 4)
        vecs.append(v)
    if lopsided:                                      # one option sits right on the habits, the others far away
        vecs = [dict({d: int(round(HABITS[d])) for d in on}, **{NOISE_DIAL: 2})] + [dict({d: 4 if HABITS[d] < 2 else 0 for d in on},
                                                                          **{NOISE_DIAL: rng.randint(0, 4)}) for _ in range(n - 1)]
        rng.shuffle(vecs)
    return vecs


def habit_pick(vecs, idx, rng, lapse):
    if rng.random() < lapse:
        return rng.choice(idx)
    dist = lambda i: sum((vecs[i][d] - HABITS[d]) ** 2 for d in HABITS if d in vecs[i])
    return min(idx, key=lambda i: (dist(i), i))


def window_for(vecs, paths, picker, rng):
    """A fake window: the user looks, clicks. Signals in screen order."""
    texts = []
    for p in paths:
        with open(p) as f:
            texts.append(f.read())
    idx = {h: j for j, h in enumerate(fork._display(texts, paths))}      # the window shows each option framed on what differs

    def run(moment_path, timeout):
        with open(moment_path) as f:
            m = json.load(f)
        order = [idx[o["html"]] for o in m["options"]]
        orig = picker(vecs, order)
        pos = order.index(orig)
        k = len(order)
        dwell = [400] * k                               # the user looks at every card ...
        dwell[pos] = 1500                               # ... longest at the one the user takes
        others = [p for p in range(k) if p != pos]
        if others:
            dwell[rng.choice(others)] = 900             # and a while at one other (the near miss)
        hover = others + [pos]
        return {"chosen": pos, "none": False, "ms_to_pick": rng.choice((2500, 6000, 12000)), "hover_order": hover,
                "signals": {"dwell_ms": dwell, "visits": [1] * k, "first_hover": hover[0], "first_hover_ms": 400,
                            "first_move_ms": 200, "path": [[0, 0, 0], [300, 200, 100]]}}
    return run


def history_context(n_projects=3):
    """Made-up history in line with the habits, as it is stored now: plain context lines on the general layer (no weight, no dial
    item). lane 10: history is only text, so it cannot change what the brain does."""
    import time
    now = time.time()
    out = []
    for k in range(n_projects):
        for d, ideal in HABITS.items():
            way = "square" if d == "roundness" else "muted" if d == "color" else "airy"
            out.append(seed_mod._ctx("git", "Tends to go %s on %s: 14 of 15 UI changes in made-up-%d went that way." % (way, seed_mod.VERB[d], k),
                                     "git sim%04d" % k, "made-up-%d" % k, "2026-11-30", now - 86400 * k))
    return out


def run(forks=30, seeded=False, random_user=False, lapse=0.05, rng_seed=7, lopsided_first=False, two=False, *, root, history=None):
    """root: the calling test's own temp folder. Everything the run writes goes in a new folder inside it."""
    saved = (llm.call, llm.call_cap, llm.calls_made)
    llm.call, llm.call_cap, llm.calls_made = stub_model, None, 0
    tmp = tempfile.mkdtemp(prefix="ghost-sim-", dir=root)
    rows = []
    try:
        state = State(os.path.join(tmp, "ghost_state"))
        if seeded:
            seed_mod.apply(PROJECT, history if history is not None else history_context(), state)
        rng = random.Random(rng_seed)
        ids = random.Random(rng_seed + 1)
        fork.uuid.uuid4 = lambda: uuid.UUID(int=ids.getrandbits(128))     # repeatable fork ids, so repeatable shown orders
        for i in range(forks):
            vecs = make_fork(rng, i, lopsided=lopsided_first and i == 0, two=two)
            paths = _opts(state, tmp, "f%03d" % i, vecs)
            if random_user:
                picker = lambda v, idx: rng.choice(idx)
            else:
                picker = lambda v, idx: habit_pick(v, idx, rng, lapse)
            out = fork.ask(PROJECT, "which card", paths, state, runner=window_for(vecs, paths, picker, rng))
            want = picker(vecs, list(range(len(vecs))))
            right = None
            if out["action"] == "act":
                right = out["chosen"] == want
                if not right:
                    fork.undo(out["fork_id"], want, state)
            rows.append({"fork": i + 1, "options": len(vecs), "chance": out["chance"], "low": out["chance_low"],
                         "action": out["action"], "shown": 1 if out["action"] == "act" else len(state.read_jsonl("shown.jsonl")[-1]["display_order"]),
                         "wanted": out["wanted_n"], "right": right})
        return rows, fork.stats(PROJECT, state)
    finally:
        fork.uuid.uuid4 = _uuid4
        llm.call, llm.call_cap, llm.calls_made = saved
        shutil.rmtree(tmp, ignore_errors=True)

