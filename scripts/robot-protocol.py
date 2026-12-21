#!/usr/bin/env python3
"""Scripted rehearsal of a whole Ghost Intel build, with NO agent and NO model: the steps the skill tells an agent to run, on the
alex-finance prompt (scripts/robot-rehearsal.sh), through the real bin/ghost-fork, answered by scripts/robot-picker.py.

It proves the commands work end to end (plan -> every fork -> satisfied -> refine rounds -> finish) and what the picker is handed.
It does NOT prove what a real agent decides to ask: that needs scripts/robot-rehearsal.sh, which needs a login.

  python3 scripts/robot-protocol.py [WORKDIR]      everything goes in WORKDIR (default: a new temp folder); your memory is never touched
Prints one report: forks asked and what each decided, the satisfied check, each refine round, the finish line, and the time taken.
"""
import json, os, subprocess, sys, tempfile, time

os.environ.update(GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
BIN = os.path.join(REPO, "bin", "ghost-fork")

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Alex Rivera money</title><style>
*{box-sizing:border-box}body{margin:0;font:15px/1.45 %(font)s;background:%(bg)s;color:%(ink)s}
header{display:flex;justify-content:space-between;align-items:center;padding:28px 48px;border-bottom:1px solid #e3e0da}
main{padding:32px 48px;display:grid;grid-template-columns:%(cols)s;gap:24px}
.card{border:1px solid #e3e0da;border-radius:%(radius)s;padding:22px}h1{font-size:30px;margin:0 0 6px}h2{font-size:15px;margin:0 0 14px}
.big{font-size:40px;font-weight:700}.bars div{height:12px;border-radius:6px;background:%(accent)s;margin:10px 0}
table{width:100%%;border-collapse:collapse}td{padding:9px 0;border-bottom:1px solid #eee}td:last-child{text-align:right}
</style></head><body><header><b>Alex Rivera</b><span>March 2026</span></header><main>
<section class="card" id="spend"><h1>%(headline)s</h1><p>Spending this month, by category.</p>%(chart)s</section>
<section class="card" id="tax"><h2>Set aside for taxes</h2><div class="big">$2,340</div><p>25%% of client income this month.</p></section>
<section class="card" id="trend"><h2>Income vs spending</h2><div class="bars"><div style="width:90%%"></div><div style="width:64%%"></div></div></section>
<section class="card" id="subs"><h2>Subscriptions</h2>%(subs)s</section>%(extra)s
</main></body></html>"""
BARS = '<div class="bars"><div style="width:82%"></div><div style="width:55%"></div><div style="width:34%"></div></div>'
DOTS = '<p>Rent ●●●●●●●●  Food ●●●●●  Fun ●●●</p>'
NUMS = '<p><b>Rent</b> $1,800 · <b>Food</b> $640 · <b>Fun</b> $310</p>'
TABLE = '<table><tr><td>Figma</td><td>$15</td></tr><tr><td>Adobe</td><td>$55</td></tr><tr><td>Notion</td><td>$10</td></tr></table>'
LIST = '<p>Figma $15, Adobe $55, Notion $10</p>'
CHIPS = '<p><span style="border:1px solid #ccc;border-radius:99px;padding:4px 10px">Figma $15</span> <span style="border:1px solid #ccc;border-radius:99px;padding:4px 10px">Adobe $55</span></p>'
BASE = dict(font="-apple-system,system-ui,sans-serif", bg="#f6f5f2", ink="#1b1b1b", cols="2fr 1fr", radius="12px", accent="#2f6fde",
            headline="Where your money went", chart=BARS, subs=TABLE, extra="")

# what each kind of fork can be; the options are the current page plus the first two of these that differ from it
VARY = {
    "brand-color": [dict(bg="#101214", ink="#f2f2f2", accent="#5aa0ff"), dict(accent="#d9480f", font="Georgia,serif")],
    "headlines": [dict(headline="Your March, in one look"), dict(headline="Spending, sorted")],
    "charts": [dict(chart=DOTS), dict(chart=NUMS)],
    "layout": [dict(cols="1fr"), dict(cols="1fr 1fr 1fr"), dict(cols="2fr 1fr")],
    "subs": [dict(subs=LIST), dict(subs=CHIPS)],
}


def options(current, kind):
    now = dict(BASE, **current)
    alts = [o for o in VARY[kind] if any(now.get(k) != v for k, v in o.items())][:2]
    return [{}] + alts
REFINE = [("Add: a tax due-date banner", dict(extra='<section class="card" style="grid-column:1/-1"><b>Taxes due April 15: $2,340 set aside</b></section>')),
          ("Wording: a plainer headline", dict(headline="March spending")),
          ("Layout: one column", dict(cols="1fr"))]


def page(**over):
    return PAGE % dict(BASE, **over)


def run(env, *args):
    p = subprocess.run([BIN] + list(args), capture_output=True, text=True, env=env, timeout=900)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {"action": "error", "error": (p.stderr or p.stdout)[:300]}


def main(argv):
    work = argv[1] if len(argv) > 1 else tempfile.mkdtemp(prefix="ghost-protocol-")
    os.makedirs(work, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GHOST_")}
    log = os.path.join(work, "forks.jsonl")
    if os.path.exists(log):
        os.remove(log)
    import shutil
    shutil.rmtree(os.path.join(work, "state"), ignore_errors=True)     # a fresh memory every run, so the counts are this run's
    t0 = time.time()
    env.update(GHOST_STATE=os.path.join(work, "state"), GHOST_SHOW_CMD="%s %s show" % (sys.executable, os.path.join(HERE, "robot-picker.py")),
               GHOST_ROBOT_LOG=log, GHOST_ROBOT_T0=str(t0), GHOST_LLM_CMD="false", GHOST_AUTOSEED="0",
               GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1")
    proj, build = "alex-money-tracker", "alex-rehearsal"
    cur = os.path.join(work, "index.html")
    current = dict()
    lines = ["SCRIPTED PROTOCOL REHEARSAL (no agent, no model; robot picker)", "workdir: %s" % work]
    plan = run(env, "plan", "--project", proj, "--build", build, "--sections", "spending this month", "income vs spending over time",
               "subscriptions", "tax set-aside")
    lines.append("plan: %s" % plan.get("why"))
    # every fork picks card 1, the final review picks the Taxes section (card 2), refine round 1 picks card 0, round 2 says This is it
    env["GHOST_ROBOT_PICK"] = ",".join(["1"] * len(plan.get("forks") or []) + ["2", "0", "done"])
    asked = 0
    for n, f in enumerate(plan.get("forks") or [], 1):
        kind = f.get("section") and ("subs" if "subscription" in f["section"] else "layout") or \
            next((k for k in f["kinds"] if k in VARY), "brand-color")
        folder = os.path.join(work, "fork%d" % n)
        os.makedirs(folder, exist_ok=True)
        paths = []
        opts = options(current, kind)
        for i, over in enumerate(opts):
            p = os.path.join(folder, "%s.html" % "abc"[i])
            with open(p, "w") as fh:
                fh.write(page(**dict(current, **over)))
            paths.append(p)
        out = run(env, "ask", "--project", proj, "--build", build, "--question", f["question"], "--options", *paths)
        if out.get("action") in ("asked", "act"):
            asked += 1
            current.update(opts[out["chosen"]])
        lines.append("fork %d: %s -> %s%s" % (n, f["question"], out.get("action"),
                                               "" if out.get("chosen") is None else " option %d" % out["chosen"]))
    with open(cur, "w") as fh:
        fh.write(page(**current))
    sat = run(env, "satisfied", "--project", proj, "--build", build, "--current", cur, "--section", "Spending=#spend",
              "--section", "Taxes=#tax", "--section", "Subscriptions=#subs")
    lines.append("satisfied (final review with 3 sections): %s%s" % (sat.get("action"), " -> change " + sat["section"] if sat.get("section") else ""))
    for r in (1, 2):
        folder = os.path.join(work, "refine%d" % r)
        os.makedirs(folder, exist_ok=True)
        paths, labels = [], []
        now = dict(BASE, **current)
        todo = [(l, o) for l, o in REFINE if any(now.get(k) != v for k, v in o.items())]
        for i, (label, over) in enumerate(todo):
            p = os.path.join(folder, "v%d.html" % i)
            with open(p, "w") as fh:
                fh.write(page(**dict(current, **over)))
            paths.append(p)
            labels.append(label)
        out = run(env, "refine", "--project", proj, "--build", build, "--current", cur, "--options", *paths, "--labels", *labels)
        lines.append("refine round %d: %s%s" % (r, out.get("action"), " -> " + out["label"] if out.get("label") else out.get("error", "")))
        if out.get("action") == "asked":
            current.update(todo[out["chosen"]][1])
            with open(cur, "w") as fh:
                fh.write(page(**current))
        if out.get("action") == "done":
            break
    fin = run(env, "finish", "--project", proj, "--build", build)
    rows = [json.loads(l) for l in open(log)] if os.path.exists(log) else []
    lines.append("pickers shown: %d (%d framed on what differs, %d with a This is it / Yes I'm done button, history strips: %s)" % (
        len(rows), sum(1 for r in rows if r.get("framed")), sum(1 for r in rows if r.get("done_label")),
        [r["history"] for r in rows if r.get("history")]))
    lines.append("forks asked: %d   time: %.1f s" % (asked, time.time() - t0))
    lines.append("final review ran: %s" % ("YES" if any(r.get("done_label") for r in rows) else "NO"))
    lines.append(fin.get("line") or "finish failed: %s" % fin)
    print("\n".join(lines))
    return 0 if fin.get("line") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
