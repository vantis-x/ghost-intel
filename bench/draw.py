#!/usr/bin/env python3
"""Seeded draw of the 48 benchmark forks. `python3 draw.py` prints the plan.

Everything about the make-up of the set comes from random.Random(SEED), nothing else:
  * 48 forks, 8 kinds of screen piece, each kind exactly 6 times, order shuffled.
  * option counts 2, 3, 4 drawn evenly (16 forks each), shuffled.
  * each fork differs on ONE look, and each option takes a different value of that look.
  * per kind, from its 2nd appearance on: with probability 1/2 REPEAT a look that kind
    already used (so a predictor has something to learn from), else take a NEW one.
  * a screen (of 5 made-up ones) is drawn per fork.
  * no two forks may share kind + screen + look + the same set of values (redrawn if so).
"""
import random

SEED = 20261207
KINDS = ["button", "empty state", "form field", "message or toast",
         "nav item", "page title or header", "stat card", "table row"]
LOOKS = {  # look -> its 4 possible values
    "color": ["grey", "tint", "outline", "solid"],
    "corners": ["sharp", "round", "very round", "leaf"],
    "spacing": ["tight", "snug", "airy", "very airy"],
    "edge": ["none", "hairline", "thick", "dashed"],
    "depth": ["flat", "soft shadow", "deep shadow", "offset shadow"],
    "weight": ["regular", "medium", "bold", "heavy"],
    "icon": ["none", "before", "after", "in a circle"],
    "badge": ["none", "dot", "count", "word"],
    "words": ["formal", "plain", "friendly", "excited"],
}
# Text size is deliberately NOT a look: when a page is shown as a small card (a laptop screen with
# several options), some web views hold small text at a minimum size and every size looks the same.
SCREENS = ["Today", "Projects", "Team", "Reports", "Files"]
PER_KIND = 6
OPTION_COUNTS = (2, 3, 4)


def make_plan(seed=SEED):
    rng = random.Random(seed)
    kinds = [k for k in KINDS for _ in range(PER_KIND)]
    rng.shuffle(kinds)
    counts = [n for n in OPTION_COUNTS for _ in range(len(kinds) // len(OPTION_COUNTS))]
    rng.shuffle(counts)
    used = {k: [] for k in KINDS}
    seen = set()
    plan = []
    for i, (kind, n) in enumerate(zip(kinds, counts)):
        history = used[kind]
        if history and rng.random() < 0.5:
            look, repeat = rng.choice(history), True
        else:
            look, repeat = rng.choice([x for x in LOOKS if x not in history]), False
        while True:
            screen = rng.choice(SCREENS)
            values = rng.sample(LOOKS[look], n)
            sig = (kind, screen, look, frozenset(values))
            if sig not in seen:
                break
        seen.add(sig)
        history.append(look)
        plan.append({"id": "f%02d" % (i + 1), "kind": kind, "screen": screen, "look": look,
                     "repeat": repeat, "first_of_kind": len(history) == 1, "values": values})
    return plan


def render(plan, seed=SEED):
    out = ["Benchmark fork plan, seed %d" % seed, ""]
    for f in plan:
        tag = "first of kind" if f["first_of_kind"] else ("REPEAT" if f["repeat"] else "new")
        out.append("%s | %-20s | %-8s | %d options | %-7s | %-13s | %s" % (
            f["id"], f["kind"], f["screen"], len(f["values"]), f["look"], tag, ", ".join(f["values"])))
    later = [f for f in plan if not f["first_of_kind"]]
    out += ["", "repeats: %d of %d later appearances" % (sum(f["repeat"] for f in later), len(later))]
    return "\n".join(out)


if __name__ == "__main__":
    print(render(make_plan()))
