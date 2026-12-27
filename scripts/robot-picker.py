#!/usr/bin/env python3
"""TEST-ONLY auto-picker: stands in for the picker window so a robot can rehearse a build with nobody at the screen.

OFF BY DEFAULT. It does nothing unless you point ghost-fork at it:   GHOST_SHOW_CMD="python3 /path/to/scripts/robot-picker.py show"
(ghost-fork adds `--moment FILE --timeout N`; this program only has to read the moment and print one JSON line, like the window.)
It never opens a window and never touches your Ghost Intel memory: it only answers, and appends one line per fork to a log.

  GHOST_ROBOT_PICK   which card to choose, 0 = the first card as the window would show it. A comma list picks per fork
                     in order ("1,0,2"); the last one repeats. Default 0. Out of range is clamped to the last card.
                     "done" presses "This is it" / "Yes, I'm done" when the picker has that button (else it answers None of
                     these); "none" answers None of these; "later" presses Decide later; "crash" exits 1 with no answer
                     (a picker that crashed).
                     "other" / "guess" (a deferred picker only): the card that is NOT / IS the agent's away guess, read from
                     GHOST_STATE/later/<fork id>.json (read only). Rehearses a late pick that changes the guess or keeps it.
  GHOST_ROBOT_LOG    file that gets one JSON line per fork: when, seconds since GHOST_ROBOT_T0 (the build's start, epoch
                     seconds), seconds since the previous fork, project, question, every option's title and size, the pick.
  GHOST_ROBOT_DELAY  seconds to wait before answering, to rehearse a human who takes a moment (default 0). A comma list
                     is per picker in order, like GHOST_ROBOT_PICK. The robot never moves the mouse, so a delay past the away
                     limit (GHOST_AWAY) rehearses a person who walked away.
  GHOST_ROBOT_OPENS  file that gets one line each time a picker OPENS. When set, the Nth pick and delay go to the Nth picker
                     opened (a picker closed because the person was away still counts), not the Nth one answered.
  GHOST_ROBOT_TYPE   a note to type: while it waits (GHOST_ROBOT_DELAY) the robot "types" it, touching the --touch file every
                     quarter second the way the real window does on every key press and while its note field is open, then
                     answers with that note. Rehearses a person who takes long over a note without moving the mouse.
  GHOST_ROBOT_HOLD   a file. While it exists the robot stays at the picker: it touches the --touch file like a moving mouse and
                     does not answer. Its think time (GHOST_ROBOT_DELAY) starts when the file is gone. Lets a test keep one
                     picker open until other asks are waiting behind it, however slowly the machine starts them.
The log row also carries the picker's queue line (how many more were waiting, the next projects) and when it opened and closed.
"""
import json, os, re, sys, time

os.environ.update(GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1")


def title_of(html):
    for pat in (r"<title[^>]*>(.*?)</title>", r"<h1[^>]*>(.*?)</h1>", r"<h2[^>]*>(.*?)</h2>"):
        m = re.search(pat, html, re.I | re.S)
        if m:
            return re.sub(r"<[^>]+>", "", m.group(1)).strip()[:80]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()[:60]


def touched(path):
    """A sign of life on the picker (a key press, the mouse): the away clock starts again."""
    with open(path, "a"):
        pass
    os.utime(path, None)


def guess_card(moment, same):
    """The screen card of the agent's away guess (same) or the first other card. Reads the deferred ask, never writes."""
    try:
        with open(os.path.join(os.environ["GHOST_STATE"], "later", "%s.json" % moment.get("pick_id")), encoding="utf-8") as f:
            job = json.load(f)
        order, guess = job["order"], job["guess"]
    except (KeyError, OSError, ValueError):
        return 0
    return next(pos for pos, i in enumerate(order) if (i == guess) == same)


def main(argv):
    args = argv[1:]
    if "--moment" not in args:
        print("usage: robot-picker.py show --moment FILE [--timeout N] [--note]", file=sys.stderr)
        return 2
    with open(args[args.index("--moment") + 1], encoding="utf-8") as f:
        moment = json.load(f)
    options = [o.get("html", "") if isinstance(o, dict) else str(o) for o in moment.get("options") or []]   # the window gets [{"html": ...}]
    now = time.time()
    opens_file = os.environ.get("GHOST_ROBOT_OPENS")
    opened = None
    if opens_file:
        with open(opens_file, "a+", encoding="utf-8") as f:
            f.seek(0)
            opened = len([l for l in f.read().splitlines() if l.strip()])
            f.write("%s %s\n" % (now, moment.get("pick_id")))
    log = os.environ.get("GHOST_ROBOT_LOG")
    previous, forks = None, 0
    if log and os.path.exists(log):
        with open(log, encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip()]
        forks = len(rows)
        previous = rows[-1]["at"] if rows else None
    k = opened if opened is not None else forks
    picks = re.findall(r"-?\d+|done|none|later|crash|other|guess", os.environ.get("GHOST_ROBOT_PICK", "0").lower()) or ["0"]
    want = picks[min(k, len(picks) - 1)]
    delays = re.findall(r"[0-9.]+", os.environ.get("GHOST_ROBOT_DELAY") or "0") or ["0"]
    try:
        wait = max(0.0, float(delays[min(k, len(delays) - 1)]))
    except ValueError:
        wait = 0.0
    typed = (os.environ.get("GHOST_ROBOT_TYPE") or "").strip()
    touch = args[args.index("--touch") + 1] if "--touch" in args and args.index("--touch") + 1 < len(args) else None
    hold = os.environ.get("GHOST_ROBOT_HOLD")
    while hold and os.path.exists(hold):
        if touch:
            touched(touch)                            # the person is at the picker, not ready to answer yet
        time.sleep(0.05)
    end = time.time() + wait
    while time.time() < end:
        if typed and touch:
            touched(touch)                            # a key press: the person is here
        time.sleep(min(0.25, max(0.0, end - time.time())))
    if want in ("other", "guess"):
        want = str(guess_card(moment, want == "guess"))
    if want == "crash":
        print("robot picker: crashed on purpose", file=sys.stderr)
        return 1
    later = want == "later"
    if want in ("done", "none", "later"):
        pick = None
        done = want == "done" and bool(moment.get("done_label"))
    else:
        pick, done = max(0, min(int(want), len(options) - 1)), False
    if log:
        try:
            t0 = float(os.environ.get("GHOST_ROBOT_T0") or "")
        except ValueError:
            t0 = None
        if t0 is not None and not 1e9 < t0 <= now:      # unset, 0 or in the future is not a start time: say "unknown", never a made-up number
            t0 = None
        row = {"fork": forks + 1, "at": now, "project": moment.get("project"), "question": moment.get("question"),
               "since_start_s": round(now - t0, 1) if t0 is not None else None,
               "since_prev_fork_s": round(now - previous, 1) if previous else None,
               "options": [{"title": title_of(o), "chars": len(o)} for o in options], "picked": pick, "done": done,
               "done_label": moment.get("done_label"), "history": moment.get("history") or [],
               "framed": sum(1 for o in options if "ghost-diff" in o or "data-ghost-gap" in o),
               "fork_id": moment.get("pick_id"), "queue": moment.get("queue"), "later": later,
               "opened_at": now, "closed_at": time.time()}
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    out = {"chosen": pick, "none": pick is None and not done and not later, "ms_to_pick": 2500, "signals": {}}
    if later:
        out["later"] = True
    if typed and pick is not None:
        out["note"] = typed
    if done:
        out["done"] = True
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
