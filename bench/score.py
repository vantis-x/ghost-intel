#!/usr/bin/env python3
"""Scores predictors against one person's picks. Standard library only. Calls no model.

    python3 bench/score.py --clicks clicks.jsonl --pred mine=a.jsonl --pred other=b.jsonl --out results

Writes results/scoreboard.txt and results/chart.csv. File formats: bench/README.md.
"""
import argparse
import csv
import json
import math
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FORKS = os.path.join(HERE, "forks", "forks.json")
BOOT_B = 10000
BOOT_SEED = 0
SURE = 0.9      # "confident" line
ALPHA = 0.05    # below this, a result is called clear


class BadInput(Exception):
    pass


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def is_number(x):
    if not isinstance(x, (int, float)) or isinstance(x, bool):
        return False
    try:
        return math.isfinite(x)
    except OverflowError:       # a whole number too large to be a float
        return False


def read_forks(path):
    """{fork id: number of options}"""
    try:
        with open(path, encoding="utf-8") as fh:
            rows = json.load(fh)["forks"]
        out = {}
        for f in rows:
            if not isinstance(f["options"], list) or f["id"] in out or len(f["options"]) < 2:
                raise BadInput("%s: fork %r is repeated or has fewer than 2 options" % (path, f["id"]))
            out[f["id"]] = len(f["options"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as e:
        raise BadInput("cannot read forks file %s: %s" % (path, e))
    if not out:
        raise BadInput("%s holds no forks" % path)
    return out


def read_jsonl(path, forks):
    """Rows in file order, each with a known fork_id that appears once."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
    except (OSError, ValueError) as e:
        raise BadInput("cannot read %s: %s" % (path, e))
    rows, seen = [], set()
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        where = "%s line %d" % (path, number)
        try:
            row = json.loads(line)
        except (ValueError, RecursionError) as e:     # RecursionError: absurdly deep nesting
            raise BadInput("%s is not JSON: %s" % (where, e))
        if not isinstance(row, dict) or not isinstance(row.get("fork_id"), str):
            raise BadInput('%s needs a "fork_id" string' % where)
        if row["fork_id"] not in forks:
            raise BadInput("%s: unknown fork %r" % (where, row["fork_id"]))
        if row["fork_id"] in seen:
            raise BadInput("%s: fork %r appears twice. One line per fork." % (where, row["fork_id"]))
        seen.add(row["fork_id"])
        row["_where"] = where
        rows.append(row)
    return rows


def need_index(value, n, what, where):
    if not is_int(value) or not 0 <= value < n:
        raise BadInput("%s: %s must be a whole number from 0 to %d, got %r" % (where, what, n - 1, value))


def read_clicks(path, forks):
    rows = read_jsonl(path, forks)
    for r in rows:
        if "chosen" not in r:
            raise BadInput('%s needs "chosen" (an option number, or null for none)' % r["_where"])
        if r["chosen"] is not None:
            need_index(r["chosen"], forks[r["fork_id"]], "chosen", r["_where"])
        ms = r.get("ms_to_pick")
        if ms is not None and (not is_number(ms) or ms < 0):
            raise BadInput("%s: ms_to_pick must be 0 or more" % r["_where"])
    return rows


def read_predictions(path, forks):
    """{fork id: row}"""
    out = {}
    for r in read_jsonl(path, forks):
        n, where = forks[r["fork_id"]], r["_where"]
        if "guess" not in r:
            raise BadInput('%s needs "guess"' % where)
        need_index(r["guess"], n, "guess", where)
        c = r.get("confidence")
        if not is_number(c) or not 0 <= c <= 1:
            raise BadInput("%s: confidence must be a number from 0 to 1, got %r" % (where, c))
        top2 = r.get("top2")
        if top2 is not None:
            if not isinstance(top2, list) or len(top2) != 2:
                raise BadInput("%s: top2 must be a list of two option numbers" % where)
            for v in top2:
                need_index(v, n, "each top2 entry", where)
            if top2[0] == top2[1] or r["guess"] not in top2:
                raise BadInput("%s: top2 must be two different options and include the guess" % where)
        out[r["fork_id"]] = r
    return out


def interval(values, boot=BOOT_B):
    """90 percent bootstrap range of the mean."""
    rng = random.Random(BOOT_SEED)
    n = len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(boot))
    return means[int(0.05 * boot)], means[int(0.95 * boot) - 1]


def sign_test(wins, losses):
    """Two sided exact sign test on the forks where only one of the two was right."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, j) for j in range(min(wins, losses) + 1))
    return min(1.0, 2 * tail / 2 ** n)


def blind_tails(hits, chances):
    """(P(a blind guesser gets this many or more), P(this many or fewer)), exact."""
    dist = [1.0]
    for p in chances:
        new = [0.0] * (len(dist) + 1)
        for k, q in enumerate(dist):
            new[k] += q * (1 - p)
            new[k + 1] += q * p
        dist = new
    return min(1.0, sum(dist[hits:])), min(1.0, sum(dist[:hits + 1]))


def evaluate(forks, clicks, predictors, boot=BOOT_B):
    """forks {id: n}, clicks [rows in the order asked], predictors [(name, {id: row})]."""
    scored = [c for c in clicks if c["chosen"] is not None]
    if not scored:
        raise BadInput("no fork has a chosen option, so there is nothing to score")
    n = len(scored)
    chances = [1.0 / forks[c["fork_id"]] for c in scored]
    res = {
        "n": n, "answered": len(clicks), "none": len(clicks) - n, "total": len(forks), "scored": scored,
        "chances": chances, "blind": sum(chances), "first": sum(c["chosen"] == 0 for c in scored),
        "blind_top2": sum(min(2, forks[c["fork_id"]]) / forks[c["fork_id"]] for c in scored),
        "predictors": [], "pairs": [],
    }
    for name, preds in predictors:
        right, sure, top2, missing, gave_top2 = [], [], 0, 0, 0
        for c in scored:
            row = preds.get(c["fork_id"])
            if row is None:                       # no answer is a wrong answer
                missing += 1
                right.append(0)
                continue
            hit = int(row["guess"] == c["chosen"])
            right.append(hit)
            if row["confidence"] >= SURE:
                sure.append(hit)
            if row.get("top2") is not None:
                gave_top2 += 1
                top2 += c["chosen"] in row["top2"]
            else:
                top2 += hit                       # no second choice given: only the guess counts
        hits = sum(right)
        low, high = interval(right, boot)
        above, below = blind_tails(hits, chances)
        res["predictors"].append({
            "name": name, "right": right, "hits": hits, "low": low * n, "high": high * n,
            "p_above": above, "p_below": below,
            "verdict": "above" if above < ALPHA else "below" if below < ALPHA else "unclear",
            "sure_n": len(sure), "sure_hits": sum(sure), "top2": top2, "gave_top2": gave_top2,
            "missing": missing, "unused": len(set(preds) - {c["fork_id"] for c in scored}),
        })
    for i, a in enumerate(res["predictors"]):
        for b in res["predictors"][i + 1:]:
            diff = [x - y for x, y in zip(a["right"], b["right"])]
            low, high = interval(diff, boot)
            wins, losses = diff.count(1), diff.count(-1)
            p = sign_test(wins, losses)
            leader = None
            if p < ALPHA and low > 0:
                leader = a["name"]
            elif p < ALPHA and high < 0:
                leader = b["name"]
            res["pairs"].append({"a": a["name"], "b": b["name"], "diff": sum(diff), "low": low * n, "high": high * n,
                                 "wins": wins, "losses": losses, "p": p, "leader": leader})
    return res


def pct(part, whole):
    return "%.0f percent" % (100.0 * part / whole)


def fmt_p(p):
    return "under 0.001" if p < 0.001 else "%.3f" % p


def scoreboard(res):
    n = res["n"]
    L = ["SCOREBOARD", "",
         "Forks in the set: %d. Answered: %d. Picked an option: %d (these are scored). Said none of these: %d (not scored)." % (
             res["total"], res["answered"], n, res["none"]),
         "Blind guessing line: %.1f of %d right (%s). With two guesses: %s." % (
             res["blind"], n, pct(res["blind"], n), pct(res["blind_top2"], n)),
         "Always guessing the first option shown would have got %d of %d." % (res["first"], n)]
    if n < 30:
        L.append("WARNING: only %d scored forks. Treat every number here as rough." % n)
    for r in res["predictors"]:
        L += ["", "PREDICTOR: %s" % r["name"],
              "  Right: %d of %d (%s). 90 percent range: %.1f to %.1f of %d." % (
                  r["hits"], n, pct(r["hits"], n), r["low"], r["high"], n)]
        if r["hits"] in (0, n):
            L.append("  (Every fork came out the same way, so the range has no width. That is not proof of certainty.)")
        if r["verdict"] == "above":
            L.append("  Against blind guessing: CLEARLY BETTER (chance of luck: %s)." % fmt_p(r["p_above"]))
        elif r["verdict"] == "below":
            L.append("  Against blind guessing: CLEARLY WORSE (chance of luck: %s)." % fmt_p(r["p_below"]))
        else:
            L.append("  Against blind guessing: NO CLEAR EDGE (chance of doing this well by luck: %s)." % fmt_p(r["p_above"]))
        if r["sure_n"]:
            L.append("  When it said it was sure (confidence %.1f or more): right %d of %d (%s). It was that sure on %d of %d forks." % (
                SURE, r["sure_hits"], r["sure_n"], pct(r["sure_hits"], r["sure_n"]), r["sure_n"], n))
        else:
            L.append("  When it said it was sure (confidence %.1f or more): it never did (0 of %d forks)." % (SURE, n))
        if r["gave_top2"]:
            L.append("  Pick was in its top two: %d of %d (%s). It listed two on %d forks; elsewhere only its one guess counts." % (
                r["top2"], n, pct(r["top2"], n), r["gave_top2"]))
        else:
            L.append("  Pick was in its top two: not measured, it never listed two.")
        if r["missing"]:
            L.append("  WARNING: no prediction for %d scored forks. Each one is counted as wrong." % r["missing"])
        if r["unused"]:
            L.append("  Note: %d predictions were for forks that are not scored, and were ignored." % r["unused"])
    if res["pairs"]:
        L += ["", "HEAD TO HEAD (same forks, fork by fork)"]
        for q in res["pairs"]:
            L += ["", "  %s minus %s: %+d forks (%+.0f points per 100). 90 percent range: %+.1f to %+.1f forks." % (
                q["a"], q["b"], q["diff"], 100.0 * q["diff"] / n, q["low"], q["high"]),
                  "  Only %s right on %d forks, only %s right on %d. Sign test p: %s." % (
                      q["a"], q["wins"], q["b"], q["losses"], fmt_p(q["p"])),
                  "  Verdict: %s." % ("%s is CLEARLY AHEAD" % q["leader"] if q["leader"] else "NO CLEAR DIFFERENCE")]
        if len(res["pairs"]) > 1:
            L += ["", "  With several head to heads, one of them can look clear by luck alone."]
    L += ["", "HOW TO READ THIS",
          "  \"Clearly\" means luck alone would do it less than 1 time in 20 (head to head also needs the whole range on one side of zero).",
          "  \"No clear edge\" does not prove there is none. A small set can miss a small edge.",
          "  This scorer cannot tell whether a predictor saw an answer before guessing it."]
    return "\n".join(L) + "\n"


def write_chart(path, res):
    """Running hit rate after each scored fork, in the order the person was asked."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["step", "fork_id", "blind_line"] + [r["name"] for r in res["predictors"]])
        blind, totals = 0.0, [0] * len(res["predictors"])
        for i, c in enumerate(res["scored"]):
            blind += res["chances"][i]
            for j, r in enumerate(res["predictors"]):
                totals[j] += r["right"][i]
            w.writerow([i + 1, c["fork_id"], "%.4f" % (blind / (i + 1))] + ["%.4f" % (t / (i + 1)) for t in totals])


def parse_predictors(specs):
    out = []
    for spec in specs:
        name, sep, path = spec.partition("=")
        if not sep or not path or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise BadInput("--pred must look like NAME=FILE (name: letters, numbers, _ . -), got %r" % spec)
        if name in ("step", "fork_id", "blind_line") or name in [x for x, _ in out]:
            raise BadInput("--pred name %r is taken" % name)
        out.append((name, path))
    return out


def out_folder(argv):
    """The --out value, read by hand for when the command line itself is refused."""
    found = None
    for i, arg in enumerate(argv):
        if arg == "--out" and i + 1 < len(argv):
            found = argv[i + 1]
        elif arg.startswith("--out="):
            found = arg[len("--out="):]
    return found


def warn_old_scoreboard(out):
    """A refused run leaves an earlier scoreboard in place. Say so; never delete it."""
    if out is None:
        return
    path = os.path.join(out, "scoreboard.txt")
    if os.path.isfile(path):
        print("score.py: %s is left over from an earlier run. This run did not update it, "
              "so do not read it as the result of this run." % path, file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Score predictors against one person's picks.")
    ap.add_argument("--clicks", required=True, help="clicks.jsonl: what the person chose")
    ap.add_argument("--pred", action="append", required=True, metavar="NAME=FILE", help="repeat for each predictor")
    ap.add_argument("--out", required=True, help="folder for scoreboard.txt and chart.csv")
    ap.add_argument("--forks", default=DEFAULT_FORKS, help="forks.json (default: the kit's 48 forks)")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        if e.code:                                  # not --help
            warn_old_scoreboard(out_folder(sys.argv[1:] if argv is None else argv))
        raise
    try:
        specs = parse_predictors(a.pred)
        forks = read_forks(a.forks)
        res = evaluate(forks, read_clicks(a.clicks, forks), [(name, read_predictions(p, forks)) for name, p in specs])
    except BadInput as e:
        print("score.py: %s" % e, file=sys.stderr)
        warn_old_scoreboard(a.out)
        return 2
    text = scoreboard(res)
    replaced = False                                # True once the old scoreboard is overwritten
    try:
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, "scoreboard.txt"), "w", encoding="utf-8") as fh:
            replaced = True
            fh.write(text)
        write_chart(os.path.join(a.out, "chart.csv"), res)
    except OSError as e:
        print("score.py: cannot write results into %s: %s" % (a.out, e), file=sys.stderr)
        if not replaced:
            warn_old_scoreboard(a.out)
        return 2
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
