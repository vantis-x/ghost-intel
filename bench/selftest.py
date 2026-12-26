#!/usr/bin/env python3
"""Proves the scorer is honest, with made-up people and made-up predictors. No window, no model.

Three fake people: FIRM (always follows one intent), NOISY (follows it about half the time,
otherwise picks anything), RANDOM (no intent at all). Two fake predictors: KNOWS (is told the
intent) and BLIND (guesses at random).
"""
import csv
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
SCORE_S = 120        # one scoring run takes under a second
HERE = os.path.dirname(os.path.abspath(__file__))
import draw
import score

os.environ.update(GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1")

NOISY_FOLLOWS = 0.5
TRIALS = 400

checks = []


def expect(ok, what):
    checks.append(ok)
    print("%s  %s" % ("PASS" if ok else "FAIL", what))


def load():
    with open(os.path.join(HERE, "forks", "forks.json"), encoding="utf-8") as fh:
        forks = json.load(fh)["forks"]
    with open(os.path.join(HERE, "forks", "key.json"), encoding="utf-8") as fh:
        key = json.load(fh)
    return forks, key


def simulate(forks, key, kind_of_person, seed):
    """(clicks, knows predictions, blind predictions) for one fake person."""
    rng = random.Random(seed)
    taste = {look: {v: rng.random() for v in values} for look, values in draw.LOOKS.items()}
    guesser = random.Random(seed + 1000003)       # BLIND never shares dice with the person
    clicks, knows, blind = [], [], []
    for f in forks:
        k = key[f["id"]]
        n = len(f["options"])
        liked = sorted(range(n), key=lambda i: -taste[k["look"]][k["values"][i]])
        follows = {"firm": 1.0, "noisy": NOISY_FOLLOWS, "random": 0.0}[kind_of_person]
        chosen = liked[0] if rng.random() < follows else rng.randrange(n)
        clicks.append({"fork_id": f["id"], "chosen": chosen, "ms_to_pick": rng.randrange(800, 9000)})
        knows.append({"fork_id": f["id"], "guess": liked[0], "confidence": 0.95, "top2": liked[:2]})
        two = guesser.sample(range(n), 2)
        blind.append({"fork_id": f["id"], "guess": two[0], "confidence": round(1.0 / n, 3), "top2": two})
    return clicks, knows, blind


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(r) + "\n" for r in rows))
    return path


def run_score(folder, clicks, preds, extra=()):
    """Runs score.py as a stranger would. Returns (exit code, scoreboard text, chart rows, stderr)."""
    os.makedirs(folder, exist_ok=True)
    cmd = [sys.executable, "-B", os.path.join(HERE, "score.py"),
           "--clicks", write_jsonl(os.path.join(folder, "clicks.jsonl"), clicks), "--out", os.path.join(folder, "out")]
    for name, rows in preds:
        cmd += ["--pred", "%s=%s" % (name, write_jsonl(os.path.join(folder, name + ".jsonl"), rows))]
    done = subprocess.run(cmd + list(extra), capture_output=True, text=True, timeout=SCORE_S)
    text, chart = "", []
    if done.returncode == 0:
        with open(os.path.join(folder, "out", "scoreboard.txt"), encoding="utf-8") as fh:
            text = fh.read()
        with open(os.path.join(folder, "out", "chart.csv"), newline="", encoding="utf-8") as fh:
            chart = list(csv.DictReader(fh))
    return done.returncode, text, chart, done.stderr


def block(text, name):
    return text.split("PREDICTOR: %s\n" % name, 1)[1].split("\n\n", 1)[0]


def hits(text, name):
    return int(re.search(r"Right: (\d+) of", block(text, name)).group(1))


def three_people(tmp, forks, key):
    boards = {}
    # Seeds follow the kit's own seed. A first version used 1, 2, 3, and seed 3 happened to hand the
    # random person a 1 in 360 lucky run (27 of 48). That is chance, not a scorer fault: one person is
    # only a demonstration, and many_people() below is the real test of false alarms.
    for who, seed in (("firm", draw.SEED + 1), ("noisy", draw.SEED + 2), ("random", draw.SEED + 3)):
        clicks, knows, blind = simulate(forks, key, who, seed)
        code, text, chart, err = run_score(os.path.join(tmp, who), clicks, [("knows", knows), ("blind", blind)])
        expect(code == 0, "%s person: score.py ran %s" % (who, err.strip()))
        if code:
            continue
        boards[who] = text
        print("      %s person: knows %d of 48, blind %d of 48" % (who, hits(text, "knows"), hits(text, "blind")))
        expect(len(chart) == 48 and abs(float(chart[-1]["knows"]) - hits(text, "knows") / 48) < 1e-3,
               "%s person: chart.csv has 48 steps and ends on the scoreboard's hit rate" % who)
        expect("NO CLEAR EDGE" in block(text, "blind"), "%s person: the blind predictor gets no edge" % who)
    if len(boards) != 3:
        return
    for who in ("firm", "noisy"):
        t = boards[who]
        expect("CLEARLY BETTER" in block(t, "knows"), "%s person: the knowing predictor beats blind guessing" % who)
        expect(hits(t, "knows") > hits(t, "blind") and "knows minus blind: +" in t,
               "%s person: head to head puts the knowing predictor in front" % who)
    # "Clearly ahead" is demanded of one firm person. A single noisy person can honestly come out
    # unclear on 48 forks, so for them many_people() asks how often it is called.
    expect("knows is CLEARLY AHEAD" in boards["firm"], "firm person: the lead is called clear")
    expect(hits(boards["firm"], "knows") == 48, "firm person: knowing the intent gets all 48")
    expect(hits(boards["firm"], "knows") > hits(boards["noisy"], "knows") > hits(boards["random"], "knows"),
           "firm beats noisy beats random for the knowing predictor")
    expect("NO CLEAR EDGE" in block(boards["random"], "knows"), "random person: no fake edge for the knowing predictor")
    expect("Verdict: NO CLEAR DIFFERENCE" in boards["random"], "random person: no fake gap between the two predictors")


def many_people(forks, key):
    """One lucky seed proves little, so repeat each kind of person many times."""
    sizes = {f["id"]: len(f["options"]) for f in forks}
    rates = {}
    for who in ("firm", "noisy", "random"):
        edge = {"knows": 0, "blind": 0}
        ahead = {"knows": 0, "blind": 0}
        for t in range(TRIALS):
            clicks, knows, blind = simulate(forks, key, who, 10000 + t)
            res = score.evaluate(sizes, clicks, [("knows", {r["fork_id"]: r for r in knows}),
                                                 ("blind", {r["fork_id"]: r for r in blind})], boot=200)
            for r in res["predictors"]:
                edge[r["name"]] += r["verdict"] == "above"
            if res["pairs"][0]["leader"]:
                ahead[res["pairs"][0]["leader"]] += 1
        rates[who] = ({k: v / TRIALS for k, v in edge.items()}, {k: v / TRIALS for k, v in ahead.items()})
        print("      %d %s people: edge over blind called for knows %.1f%%, blind %.1f%%; knows ahead %.1f%%, blind ahead %.1f%%" % (
            TRIALS, who, 100 * rates[who][0]["knows"], 100 * rates[who][0]["blind"],
            100 * rates[who][1]["knows"], 100 * rates[who][1]["blind"]))
    expect(rates["firm"][0]["knows"] == 1 and rates["firm"][1]["knows"] == 1, "every firm person is told apart")
    expect(rates["noisy"][0]["knows"] >= 0.95 and rates["noisy"][1]["knows"] >= 0.85, "nearly every noisy person is told apart")
    expect(max(rates["random"][0].values()) <= 0.08, "random people: a false edge shows up 8 times in 100 at most")
    expect(sum(rates["random"][1].values()) <= 0.08, "random people: a false head to head win shows up 8 times in 100 at most")
    expect(max(rates[w][0]["blind"] for w in rates) <= 0.08, "the blind predictor is almost never credited, whoever it guesses")


def edge_cases(tmp, forks, key):
    clicks, knows, blind = simulate(forks, key, "firm", draw.SEED + 1)

    code, text, _, _ = run_score(os.path.join(tmp, "swap"), clicks, [("blind", blind), ("knows", knows)])
    expect(code == 0 and "blind minus knows: -" in text and "knows is CLEARLY AHEAD" in text,
           "listing the predictors the other way round does not flip the winner")

    some = [dict(c) for c in clicks]
    some[0]["chosen"] = None
    code, text, chart, _ = run_score(os.path.join(tmp, "gaps"), some, [("partial", knows[:25])])
    expect(code == 0 and "Picked an option: 47" in text and len(chart) == 47, "a none answer is not scored")
    expect(code == 0 and hits(text, "partial") == 24 and "no prediction for 23 scored forks" in text,
           "a skipped prediction counts as wrong, so skipping hard forks cannot help")
    expect(code == 0 and "Note: 1 predictions were for forks that are not scored, and were ignored." in block(text, "partial"),
           "a prediction for a fork that is not scored is mentioned, not silently dropped")

    code, text, chart, _ = run_score(os.path.join(tmp, "order"), clicks[::-1], [("knows", knows)])
    expect(code == 0 and chart[0]["fork_id"] == clicks[-1]["fork_id"], "chart.csv follows the order the person was asked")

    bare = [{"fork_id": r["fork_id"], "guess": r["guess"], "confidence": 0.5} for r in knows]
    code, text, _, _ = run_score(os.path.join(tmp, "bare"), clicks, [("bare", bare)])
    expect(code == 0 and "it never did" in text and "it never listed two" in text,
           "no confident guesses and no top two are reported as such")

    expect(score.sign_test(5, 5) == 1.0 and abs(score.sign_test(8, 0) - 2 / 256) < 1e-12, "sign test matches hand values")
    low, high = score.blind_tails(2, [0.5, 0.5])
    expect(abs(low - 0.25) < 1e-12 and abs(high - 1.0) < 1e-12, "blind guessing odds match hand values")


def binomial_quantile(n, p, q):
    """Smallest k with P(X <= k) >= q. Worked out exactly, to check the scorer's bootstrap against."""
    total = 0.0
    for k in range(n + 1):
        total += math.comb(n, k) * p ** k * (1 - p) ** (n - k)
        if total >= q:
            return k
    return n


def known_answers(tmp):
    """A small set made by hand, so every printed number is known before the scorer runs.

    20 forks: the first 12 have 2 options, the last 8 have 4. The person picks position 0 on the
    first 15 and position 1 on the last 5. Predictor a is right on the first 10 only; b is never right.
    """
    sizes = [2] * 12 + [4] * 8
    ids = ["k%02d" % i for i in range(20)]
    forks_file = os.path.join(tmp, "known_forks.json")
    with open(forks_file, "w", encoding="utf-8") as fh:
        json.dump({"forks": [{"id": i, "options": ["x"] * n} for i, n in zip(ids, sizes)]}, fh)
    chosen = [0] * 15 + [1] * 5
    clicks = [{"fork_id": i, "chosen": c} for i, c in zip(ids, chosen)]
    a, b = [], []
    for k, (fid, n, c) in enumerate(zip(ids, sizes, chosen)):
        miss = (c + 1) % n
        row = {"fork_id": fid, "guess": c if k < 10 else miss, "confidence": 0.2}
        if k < 6:
            row["confidence"] = 0.9               # exactly on the line: counts as sure, and is right
        elif k < 10:
            row["confidence"] = 0.89              # just under the line: must not count
        elif k < 12:
            row["confidence"] = 0.95              # sure and wrong
        if 10 <= k < 14:
            row.update(guess=1, top2=[1, 0])      # wrong guess, pick is the second choice
        elif 14 <= k < 16:
            row.update(guess=2, top2=[2, 3])      # pick is in neither
        a.append(row)
        b.append({"fork_id": fid, "guess": miss, "confidence": 0.1})
    code, text, chart, err = run_score(os.path.join(tmp, "known"), clicks, [("a", a), ("b", b)], ["--forks", forks_file])
    expect(code == 0, "hand made set: score.py ran %s" % err.strip())
    if code:
        return
    low, high = binomial_quantile(20, 0.5, 0.05), binomial_quantile(20, 0.5, 0.95)
    expect((low, high) == (6, 14), "exact 90 percent range for 10 right of 20 is 6 to 14")
    for what, line, where in (
            ("blind guess line and two guess line", "Blind guessing line: 8.0 of 20 right (40 percent). With two guesses: 80 percent.", text),
            ("always first option", "would have got 15 of 20.", text),
            ("right out of N and its 90 percent range", "Right: 10 of 20 (50 percent). 90 percent range: %.1f to %.1f of 20." % (low, high), block(text, "a")),
            ("hit rate and coverage at confidence 0.9 or more", "right 6 of 8 (75 percent). It was that sure on 8 of 20 forks.", block(text, "a")),
            ("top two hit rate", "Pick was in its top two: 14 of 20 (70 percent). It listed two on 6 forks", block(text, "a")),
            ("a predictor that is never right", "Right: 0 of 20 (0 percent). 90 percent range: 0.0 to 0.0 of 20.", block(text, "b")),
            ("paired difference and its range", "a minus b: +10 forks (+50 points per 100). 90 percent range: +%.1f to +%.1f forks." % (low, high), text),
            ("sign test counts and p", "Only a right on 10 forks, only b right on 0. Sign test p: 0.002.", text)):
        expect(line in where, "known value: %s" % what)
    # at 20 forks a 90 and a 95 percent range happen to agree, so also take a size where they differ
    ends = tuple(binomial_quantile(36, 0.5, q) for q in (0.05, 0.95))
    got = tuple(round(36 * v) for v in score.interval([1] * 18 + [0] * 18))
    expect(ends == (13, 23) and got == ends and binomial_quantile(36, 0.5, 0.025) == 12,
           "known value: the range is 90 percent (13 to 23 of 36), not 95 (12 to 24)")
    rows = [(r["blind_line"], r["a"], r["b"]) for r in chart]
    expect(len(rows) == 20 and rows[0] == ("0.5000", "1.0000", "0.0000") and rows[12] == ("0.4808", "0.7692", "0.0000")
           and rows[19] == ("0.4000", "0.5000", "0.0000"), "known value: running rates in chart.csv")
    expect("Against blind guessing: CLEARLY WORSE" in block(text, "b") and "CLEARLY BETTER" not in block(text, "b"),
           "a predictor that is never right is called clearly worse than blind guessing")

    # the same 20 answers, after 4 forks of 3 options where the person said none of these
    skipped = ["z%d" % i for i in range(4)]
    with open(forks_file, "w", encoding="utf-8") as fh:
        json.dump({"forks": [{"id": i, "options": ["x"] * n} for i, n in zip(skipped + ids, [3] * 4 + sizes)]}, fh)
    code, text, chart, err = run_score(os.path.join(tmp, "known_none"), [{"fork_id": i, "chosen": None} for i in skipped] + clicks,
                                       [("a", a)], ["--forks", forks_file])
    expect(code == 0 and "Picked an option: 20 (these are scored). Said none of these: 4 (not scored)." in text
           and "Blind guessing line: 8.0 of 20 right (40 percent). With two guesses: 80 percent." in text,
           "known value: none answers do not count in the blind guess lines %s" % err.strip())
    expect(len(chart) == 20 and (chart[0]["blind_line"], chart[-1]["blind_line"]) == ("0.5000", "0.4000"),
           "known value: none answers do not count in the chart's blind line")


def range_rule():
    """A head to head win needs the sign test AND a range wholly on one side of zero.

    With real data the sign test is the stricter of the two, so the range is replaced here to make
    the second rule the only thing that can stop the call.
    """
    sizes = {"h%d" % i: 2 for i in range(10)}
    clicks = [{"fork_id": i, "chosen": 0} for i in sizes]
    good = ("good", {i: {"fork_id": i, "guess": 0, "confidence": 0.5} for i in sizes})
    bad = ("bad", {i: {"fork_id": i, "guess": 1, "confidence": 0.5} for i in sizes})
    real = score.interval
    try:
        for order, one_side, touching in (([good, bad], (0.2, 0.9), (-0.1, 0.9)),
                                          ([bad, good], (-0.9, -0.2), (-0.9, 0.1))):
            first = order[0][0]
            for ends, leader in ((one_side, "good"), (touching, None)):
                score.interval = lambda values, boot=0, ends=ends: ends
                res = score.evaluate(sizes, clicks, order)
                expect(res["pairs"][0]["p"] < score.ALPHA and res["pairs"][0]["leader"] == leader,
                       "head to head, %s listed first, range %s: %s" % (
                           first, ends, "a leader is named" if leader else "no leader, although the sign test passes"))
    finally:
        score.interval = real


def same_twice(tmp):
    """The same input must give the same bytes every time.

    15 right of 21 is picked on purpose: the low end of its range sits on the edge between two
    values, so an unseeded bootstrap lands on either one about half the time. Twelve such
    predictors make two unseeded runs matching by luck about 1 chance in 4000 or less.
    """
    ids = ["s%02d" % i for i in range(21)]
    forks_file = os.path.join(tmp, "same_forks.json")
    with open(forks_file, "w", encoding="utf-8") as fh:
        json.dump({"forks": [{"id": i, "options": ["x", "y"]} for i in ids]}, fh)
    clicks = [{"fork_id": i, "chosen": 0} for i in ids]
    rows = [{"fork_id": i, "guess": 0 if k < 15 else 1, "confidence": 0.5} for k, i in enumerate(ids)]
    outputs = []
    for turn in ("same1", "same2"):
        code, text, chart, _ = run_score(os.path.join(tmp, turn), clicks, [("p%d" % j, rows) for j in range(12)],
                                         ["--forks", forks_file])
        if code == 0:
            files = []
            for name in ("scoreboard.txt", "chart.csv"):
                with open(os.path.join(tmp, turn, "out", name), "rb") as fh:
                    files.append(fh.read())
            outputs.append(files)
    expect(len(outputs) == 2 and outputs[0] == outputs[1], "two runs on the same input give byte identical results")


def old_scoreboard(tmp, click, pred):
    """A refused run into a folder that holds an earlier scoreboard must say it is old, and keep it."""
    folder = os.path.join(tmp, "old")
    code = run_score(folder, [click], [("x", [pred])])[0]
    board = os.path.join(folder, "out", "scoreboard.txt")
    expect(code == 0 and os.path.isfile(board), "old scoreboard: the first run writes one")
    if code:
        return
    with open(board, "rb") as fh:
        before = fh.read()

    def check(what, done_code, err, says_old=True):
        with open(board, "rb") as fh:
            kept = fh.read() == before
        expect(done_code == 2 and ("left over from an earlier run" in err) == says_old and (board in err or not says_old)
               and "Traceback" not in err and kept, "old scoreboard kept and named: %s" % what)

    code, _, _, err = run_score(folder, [dict(click, chosen=99)], [("x", [pred])])
    check("a refused clicks file", code, err)
    out = os.path.join(folder, "out")
    base = [sys.executable, "-B", os.path.join(HERE, "score.py"), "--clicks", os.path.join(folder, "clicks.jsonl")]
    for what, args in (("a refused command line", ["--out", out]),
                       ("a refused command line written --out=", ["--out=" + out])):
        done = subprocess.run(base + args, capture_output=True, text=True, timeout=SCORE_S)      # no --pred
        check(what, done.returncode, done.stderr)
    if getattr(os, "geteuid", lambda: 1)() != 0:      # an administrator can write to a locked file
        os.chmod(board, 0o444)
        try:
            code, _, _, err = run_score(folder, [click], [("x", [pred])])
            check("a scoreboard that cannot be overwritten", code, err)
        finally:
            os.chmod(board, 0o644)

    # the scoreboard is new but the chart cannot be written: it must NOT be called old
    chart = os.path.join(folder, "out", "chart.csv")
    os.remove(chart)
    os.mkdir(chart)
    code, _, _, err = run_score(folder, [click], [("x", [pred])])
    expect(code == 2 and "cannot write results" in err and "earlier run" not in err,
           "a scoreboard written by this run is not called old")


def refused(folder, what, reason, clicks_text, preds, extra_args=()):
    """score.py must stop with exit 2, name THIS reason, show no traceback and write no results.

    preds: [(--pred argument with {file} standing for a predictions file, that file's text)]
    """
    os.makedirs(folder)
    with open(os.path.join(folder, "clicks.jsonl"), "w", encoding="utf-8") as fh:
        fh.write(clicks_text)
    out = os.path.join(folder, "out")
    cmd = [sys.executable, "-B", os.path.join(HERE, "score.py"), "--clicks", os.path.join(folder, "clicks.jsonl"), "--out", out]
    for i, (spec, body) in enumerate(preds):
        path = os.path.join(folder, "p%d.jsonl" % i)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        cmd += ["--pred", spec.replace("{file}", path)]
    done = subprocess.run(cmd + list(extra_args), capture_output=True, text=True, timeout=SCORE_S)
    expect(done.returncode == 2 and done.stderr.startswith("score.py:") and reason in done.stderr
           and "Traceback" not in done.stderr and "earlier run" not in done.stderr
           and not os.path.exists(out), "refuses %s" % what)


def refusals(tmp, forks):
    wide = next(f["id"] for f in forks if len(f["options"]) == 4)

    def lines(*rows):
        return "".join(json.dumps(r) + "\n" for r in rows)

    click = {"fork_id": wide, "chosen": 0, "ms_to_pick": 900}
    pred = {"fork_id": wide, "guess": 0, "confidence": 0.5, "top2": [0, 1]}
    ok_clicks, ok_pred = lines(click), [("x={file}", lines(pred))]
    huge = 10 ** 400
    bad_clicks = (
        ("a click with no chosen", 'needs "chosen"', lines({"fork_id": wide})),
        ("a click on an option that does not exist", "chosen must be a whole number", lines(dict(click, chosen=4))),
        ("a click below zero", "chosen must be a whole number", lines(dict(click, chosen=-1))),
        ("a negative time to pick", "ms_to_pick must be", lines(dict(click, ms_to_pick=-1))),
        ("a 400 digit time to pick", "ms_to_pick must be", lines(dict(click, ms_to_pick=huge))),
        ("a repeated click", "appears twice", lines(click, click)),
        ("a click on an unknown fork", "unknown fork", lines(dict(click, fork_id="f99"))),
        ("clicks where nothing was chosen", "nothing to score", lines(dict(click, chosen=None))),
        ("an empty clicks file", "nothing to score", ""),
        ("a click line that is not JSON", "is not JSON", "{oops\n"),
        ("absurdly nested JSON", "is not JSON", "[" * 100000 + "\n"),
    )
    bad_preds = (
        ("a repeated prediction", "appears twice", lines(pred, pred)),
        ("a prediction for an unknown fork", "unknown fork", lines(dict(pred, fork_id="f99"))),
        ("a guess that does not exist", "guess must be a whole number", lines(dict(pred, guess=4, top2=None))),
        ("confidence above 1", "confidence must be", lines(dict(pred, confidence=1.5))),
        ("confidence that is not a number", "confidence must be", lines(dict(pred, confidence=float("nan")))),
        ("a 400 digit confidence", "confidence must be", lines(dict(pred, confidence=huge))),
        # every option number below exists, so only the rule being named can be what refuses it
        ("a top two without the guess", "include the guess", lines(dict(pred, guess=0, top2=[1, 2]))),
        ("a top two that repeats one option", "two different options", lines(dict(pred, guess=0, top2=[0, 0]))),
        ("a top two with three entries", "list of two", lines(dict(pred, top2=[0, 1, 2]))),
        ("a top two naming a missing option", "each top2 entry", lines(dict(pred, top2=[0, 4]))),
    )
    n = 0
    for what, reason, text in bad_clicks:
        n += 1
        refused(os.path.join(tmp, "no%d" % n), what, reason, text, ok_pred)
    for what, reason, text in bad_preds:
        n += 1
        refused(os.path.join(tmp, "no%d" % n), what, reason, ok_clicks, [("x={file}", text)])
    body = lines(pred)
    for what, reason, specs in (
            ("--pred without NAME=", "NAME=FILE", [("{file}", body)]),
            ("--pred with no file", "NAME=FILE", [("x=", body)]),
            ("--pred with a name that has a space", "NAME=FILE", [("my model={file}", body)]),
            ("--pred using the chart's own column name", "is taken", [("blind_line={file}", body)]),
            ("two --pred with one name", "is taken", [("x={file}", body), ("x={file}", body)]),
            ("--pred pointing at a missing file", "cannot read", [("x={file}.missing", body)])):
        n += 1
        refused(os.path.join(tmp, "no%d" % n), what, reason, ok_clicks, specs)
    refused(os.path.join(tmp, "noforks"), "a missing forks file", "cannot read forks file", ok_clicks, ok_pred,
            ["--forks", os.path.join(tmp, "nothing.json")])

    old_scoreboard(tmp, click, pred)

    # --out pointing at an existing file: refused cleanly, and the file is left alone
    taken = os.path.join(tmp, "taken.txt")
    with open(taken, "w", encoding="utf-8") as fh:
        fh.write("keep me")
    code, _, _, err = run_score(os.path.join(tmp, "outfile"), [click], [("x", [pred])], ["--out", taken])
    with open(taken, encoding="utf-8") as fh:
        kept = fh.read() == "keep me"
    expect(code == 2 and "cannot write results" in err and "Traceback" not in err and kept, "refuses --out that is a file")


def main():
    forks, key = load()
    tmp = tempfile.mkdtemp(prefix="bench_selftest_")
    try:
        three_people(tmp, forks, key)
        many_people(forks, key)
        edge_cases(tmp, forks, key)
        known_answers(tmp)
        range_rule()
        same_twice(tmp)
        refusals(tmp, forks)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = checks.count(False)
    print("SELFTEST FAILED: %d of %d checks" % (failed, len(checks)) if failed else "SELFTEST PASSED: %d checks" % len(checks))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
