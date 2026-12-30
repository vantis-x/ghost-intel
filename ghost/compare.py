"""The yardstick: is the brain a better predictor than a plain notes file (the CLAUDE.md way)?   ghost-fork compare --from STATE

Practice tooling only. Never runs by itself, never writes into the state it reads (it reads forks.jsonl, record.jsonl, see.json and
dials.json as plain files and works in a throwaway copy).
For each past fork the user answered, in order, using ONLY the picks that came before it:
  brain  = a fresh brain that has learned the earlier picks predicts this one (ghost.predict + ghost.gate)
  notes  = a plain model given an append-only notes file built from the same earlier picks: one written sentence per pick, the way a
           person would add a line to CLAUDE.md ("On 'the empty list' the user picked: <what the picked option looked like>.")
and prints right or wrong for both, side by side, with totals. First line: PRACTICE, NOT A RESULT.
"""
import json, os, re, shutil, tempfile

from . import blind, diary as diary_mod, gate as gate_mod, learn as learn_mod, llm, memory, predict as predict_mod, referee as referee_mod
from .state import State, true_path

NOTES_SYS = (
    "You predict which option one person will pick. You get the user's notes file: one sentence per earlier pick, oldest first, the way the user keeps "
    "notes about the user's intent. Then the options, described in plain words and lettered at random (the letters say nothing about position). "
    "Use only the notes. Reply with only JSON: {\"pick\": \"K\"}.")


def _rows(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def _first_sentence(t):
    m = re.match(r"(.+?[.!?])(\s|$)", " ".join((t or "").split()))
    return (m.group(1) if m else (t or "")).strip()


SLOW_MIN = 2.5            # arm 5b: faded disagreements needed behind every voter (3 in a row, faded by referee.FADE, is 2.57)
CALLS_PER_FORK = 8        # what one replayed fork can cost in model calls with the diary voter on (two diary calls), retries included
FIX_SECONDS = 90          # what one wrong thing the user has to catch and fix costs the user, in seconds. A stand-in, printed on every table.


def _thirds(flags):
    """Asked-rate for the first, middle and last third of the forks. The three sizes always add up to the number of forks."""
    n = len(flags)
    a, b = n // 3, (2 * n) // 3
    return [flags[:a], flags[a:b], flags[b:]]


def outcome_table(rows, fix_seconds):
    """rows: one dict per fork, in order: act (did the brain act on its own), ok (its pick was the user's pick), notes_ok, ms (the user's real
    milliseconds when it asked, or None). Pure: reads nothing from disk, calls no model."""
    n = len(rows)
    ask = [r for r in rows if not r["act"]]
    kept = [r for r in rows if r["act"] and r["ok"]]
    undone = [r for r in rows if r["act"] and not r["ok"]]
    g_right = len(ask) + len(kept)               # a fork it asked on ends right (the user picked); an act ends right only if the user kept it
    g_fix = len(undone)
    g_secs = sum((r["ms"] or 0) / 1000.0 for r in ask) + g_fix * fix_seconds
    n_fix = sum(1 for r in rows if not r["notes_ok"])   # the notes file never asks, so every wrong guess is a wrong thing the user fixes
    lines = ["",
             "WHAT THE USER ENDS UP WITH (same %d forks, both sides; a fix costs the user %s seconds, change it with --fix-seconds)" % (n, _num(fix_seconds)),
             "side | ended right | wrong things the user had to fix | times it asked | the user's seconds",
             "Ghost Intel | %d of %d | %d | %d | %s" % (g_right, n, g_fix, len(ask), _num(g_secs)),
             "notes file | %d of %d | %d | 0 | %s" % (n - n_fix, n, n_fix, _num(n_fix * fix_seconds)),
             "The notes file never asks, so every wrong guess is a wrong thing the user has to catch. Read ended right and times it asked together: "
             "asking is how Ghost Intel ends right, so it only counts as a win if the asking drops over time."]
    parts = _thirds([not r["act"] for r in rows])
    lines.append("times it asked, by part of the run | first third %s | middle third %s | last third %s" % tuple(
        "%d of %d" % (sum(p), len(p)) for p in parts))
    return lines, {"g_right": g_right, "g_fix": g_fix, "g_asked": len(ask), "g_secs": g_secs, "n_fix": n_fix,
                   "n_right": n - n_fix, "thirds": [(sum(p), len(p)) for p in parts]}


def _num(x):
    x = round(float(x), 1)
    return str(int(x)) if x == int(x) else str(x)


def _hand_on(st, fork_row):
    """Put the answered fork where ghost/recent.py reads it (forks.jsonl in the scratch state). learn() already wrote the pick's own
    record row there, so with this row the replay's recent block is the one the live brain would have had. Called after a fork is
    learned, so a fork only ever sees picks before it, never itself or a later one."""
    st.append_jsonl("forks.jsonl", fork_row)


def _mark(v):
    return "-" if v is None else ("right" if v else "wrong")


def _knock(pred, m, proj, st, shadow, chosen, b_ok, n_ok):
    """One fork's knock-out row: each arm right (True), wrong (False) or silent (None). Arm 2 (the diary fed only winners, a notes
    file filed by kind) is one extra model call that reads the same diary with everything but the winners taken out. Arm 5 is the
    referee over only arms 3 and 4, with its own table that learns only after this fork is scored."""
    v = pred.get("voters") or {}
    ok = lambda p: None if not isinstance(p, int) else p == chosen
    w = diary_mod.vote(m, proj, st, pred["descs"], pred["order"], winners_only=True) if predict_mod.TWO_VOTERS else None
    two = {k: v[k] for k in ("dials", "diary") if isinstance(v.get(k), int)}
    kind = referee_mod.kind_of(pred, m.get("question"))
    tb = shadow.setdefault(proj, {})
    if len(set(two.values())) > 1:
        ref2, _, _ = referee_mod.choose(two, kind, tb, two["dials"])
        ref3, _, _ = referee_mod.choose(two, kind, tb, two["dials"], min_n=SLOW_MIN)
    else:
        ref2 = ref3 = next(iter(two.values()), None)              # both silent: arm 5 is silent too, counted wrong like arms 3 and 4
    referee_mod.score(tb, kind, two, chosen)               # only now, after the fork was guessed
    anyv = [p for p in v.values() if isinstance(p, int)]
    return {"dials": ok(v.get("dials")), "diary": ok(v.get("diary")), "winners": ok((w or {}).get("pick")), "ref2": ok(ref2), "ref3": ok(ref3), "silent2": not two,
            "core": pred.get("brain_pick", pred["pick"]) == chosen, "final": b_ok, "notes": n_ok, "agree": pred.get("agree"),
            "either2": any(p == chosen for p in two.values()), "any": any(p == chosen for p in anyv)}


def knock_table(rows, last=18):
    """The knock-out table: right out of all forks and out of the last `last`, per arm, plus agree and disagree."""
    n, tail = len(rows), rows[-last:]
    cnt = lambda rs, k: sum(1 for r in rs if r[k])
    out = ["", "KNOCK-OUT TABLE (right of %d | right of the last %d; a silent arm counts as wrong)" % (n, len(tail)),
           "1 notes file | %d | %d" % (cnt(rows, "notes"), cnt(tail, "notes")),
           "2 diary, winners only (a notes file filed by kind) | %d | %d" % (cnt(rows, "winners"), cnt(tail, "winners")),
           "3 diary, full entries | %d | %d" % (cnt(rows, "diary"), cnt(tail, "diary")),
           "4 dials alone | %d | %d" % (cnt(rows, "dials"), cnt(tail, "dials")),
           "5 referee over 3 and 4 | %d | %d" % (cnt(rows, "ref2"), cnt(tail, "ref2")),
           "5b same, but it leaves the dials only after about 3 disagreements on record | %d | %d" % (cnt(rows, "ref3"), cnt(tail, "ref3")),
           "brain before the referee (what main does) | %d | %d" % (cnt(rows, "core"), cnt(tail, "core")),
           "referee's final pick over every voter (the product) | %d | %d" % (cnt(rows, "final"), cnt(tail, "final")),
           "either dials or diary right | %d | %d" % (cnt(rows, "either2"), cnt(tail, "either2")),
           "any voter right | %d | %d" % (cnt(rows, "any"), cnt(tail, "any"))]
    for flag, name in ((True, "voters agree"), (False, "voters disagree")):
        rs = [r for r in rows if r["agree"] is flag]
        out.append("%s | final pick right %d of %d" % (name, cnt(rs, "final"), len(rs)))
    out.append("forks where dials and diary were both silent (arms 3, 4 and 5 all count wrong there) | %d" % sum(1 for r in rows if r["silent2"]))
    out.append("one voter or none | final pick right %d of %d" % (cnt([r for r in rows if r["agree"] is None], "final"),
                                                                  sum(1 for r in rows if r["agree"] is None)))
    return out


def compare(src, project=None, max_calls=60, fix_seconds=None):
    """fix_seconds None = print only the guess table (what the library always did). A number = add the outcome table after it."""
    src = true_path(os.path.expanduser(src))
    forks = [r for r in _rows(os.path.join(src, "forks.jsonl")) if r.get("event") == "fork" and r.get("action") == "asked"
             and r.get("chosen") is not None and (project is None or memory.same_project(r.get("project"), project))]
    rec = {r.get("pick_id"): r for r in _rows(os.path.join(src, "record.jsonl"))}
    tmp = tempfile.mkdtemp(prefix="ghost-compare-")
    saved = (llm.call_cap, llm.calls_made)
    llm.call_cap, llm.calls_made = max_calls, 0
    need = CALLS_PER_FORK * len(forks)
    lines = ["PRACTICE, NOT A RESULT",
             "Each fork predicted from only the picks before it. brain = a fresh Ghost Intel brain fed those picks; notes = a plain model "
             "with a one-sentence-per-pick notes file.",
             "fork | options | the user's pick | old brain (live) | new brain | new used | notes | new chance | dials | diary | diary winners only "
             "| referee dials+diary | brain before referee | voters agree"]
    if max_calls is not None and max_calls < need:
        lines.insert(1, "NOTE: %d forks need about %d model calls (see, predict, learn, notes, two diary calls each, plus retries); "
                        "the cap is %d, so the run may stop early. Pass --max-calls %d." % (len(forks), need, max_calls, need))
    tot = {"brain": 0, "notes": 0, "n": 0, "old": 0, "old_n": 0, "rows": [], "outcome": [], "knock": [], "diary_chars": None}
    shadow = {}            # the referee over ONLY the dials and the full diary (knock-out arm 5), its own table, learned after each click
    try:
        st = State(os.path.join(tmp, "ghost_state"))
        for name in ("see.json", "dials.json"):
            if os.path.exists(os.path.join(src, name)):
                shutil.copy(os.path.join(src, name), st.path(name))
        notes = []
        for i, f in enumerate(forks):
            proj = f["project"]
            m = {"pick_id": f["fork_id"], "project": proj, "options": f["options"], "question": f.get("question", "")}
            pred = predict_mod.predict(m, proj, st)
            g = gate_mod.gate(m, proj, st, prediction=pred)
            descs = pred["descs"]
            perm = blind.order_for(f["fork_id"], f["options"])
            prompt = "NOTES FILE:\n%s\n\nOPTIONS:\n%s\n\nWhich option will the user pick?" % (
                "\n".join(notes) or "(empty: no picks yet)", predict_mod.options_block(descs, perm))
            try:
                j = llm.parse_json(llm.ask(NOTES_SYS, prompt, st, "notes:%s" % f["fork_id"], r"\{"))
                npick = blind.shown_index_of(perm, j.get("pick"))
            except llm.CallCapReached:
                raise
            except Exception:
                npick = None
            chosen = f["chosen"]
            b_ok, n_ok = g["prediction"]["pick"] == chosen, npick == chosen
            tot["brain"] += b_ok
            tot["notes"] += n_ok
            tot["n"] += 1
            old = (f.get("prediction") or {}).get("pick")
            if old is not None:
                tot["old"] += old == chosen
                tot["old_n"] += 1
            used = g["prediction"].get("used") + (":" + g["prediction"]["line"] if g["prediction"].get("used") == "line" else "")
            k = _knock(g["prediction"], m, proj, st, shadow, chosen, b_ok, n_ok)
            tot["knock"].append(k)
            tot["diary_chars"] = (g["prediction"].get("diary") or {}).get("chars")
            tot["outcome"].append({"act": g["action"] == "act", "ok": b_ok, "notes_ok": n_ok, "ms": f.get("ms_to_pick")})
            tot["rows"].append({"b": b_ok, "n": n_ok, "o": None if old is None else old == chosen})
            lines.append("%d | %d | %s | %s | %s %s | %s | %s %s | %s" % (
                i + 1, len(f["options"]), chosen + 1, "-" if old is None else "%d %s" % (old + 1, "right" if old == chosen else "wrong"),
                g["prediction"]["pick"] + 1, "right" if b_ok else "wrong", used,
                "-" if npick is None else npick + 1, "right" if n_ok else "wrong", g["chance"]) + " | " + " | ".join(
                _mark(k[x]) for x in ("dials", "diary", "winners", "ref2", "core")) + " | " + {True: "yes", False: "no", None: "-"}[k["agree"]])
            r = rec.get(f["fork_id"]) or {}
            click = {"chosen": chosen, "ms_to_pick": f.get("ms_to_pick"), "signals": r.get("signals"), "source": "click", "action": "ask",
                     "shown_order": f.get("shown_order"), "hover_order": r.get("hover_order")}
            learn_mod.learn(m, g["prediction"], click, proj, st, shown=f.get("shown_order"))
            _hand_on(st, f)                  # only now: the next fork sees this pick, this fork never saw itself or a later one
            notes.append('On "%s" the user picked: %s' % (f.get("question") or "a choice", _first_sentence(descs[chosen])))
        lines += knock_table(tot["knock"])
        lines.append("diary voter read %s characters at the last fork" % tot["diary_chars"])
        last = tot["rows"][-10:]
        lines.append("TOTAL | old brain right %d of %d | new brain right %d of %d | notes file right %d of %d | model calls used %d" % (
            tot["old"], tot["old_n"], tot["brain"], tot["n"], tot["notes"], tot["n"], llm.calls_made))
        lines.append("LAST 10 | old brain right %d | new brain right %d | notes file right %d" % (
            sum(1 for r in last if r["o"]), sum(1 for r in last if r["b"]), sum(1 for r in last if r["n"])))
        if fix_seconds is not None:
            more, tot["outcome_totals"] = outcome_table(tot["outcome"], fix_seconds)
            lines += more
        return "\n".join(lines), tot
    finally:
        llm.call_cap, llm.calls_made = saved
        shutil.rmtree(tmp, ignore_errors=True)
