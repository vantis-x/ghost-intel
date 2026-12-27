"""The popup tour (lane 19):   ghost-fork tour [--state FOLDER]

Opens one real window of each kind in turn, with sample content, so the person can try every card once: taste (3 builds), loop-back
(before and after), satisfied, ship, rename, approve, compare, review a run, assign. Every card carries an Up Next list of 2 waiting
asks from 2 other projects. Each answer goes to a THROWAWAY state folder (a new temp folder, never the person's own state), and the
tour ends with one line per kind: the kind, what was clicked, saved yes/no, learned yes/no.

Learned = the click moved that card's own dial (or, for a taste pick, the taste dials) right away: the sheet holds a reading with
that click's id. The slower model part of a learn is not waited for, and a click only saved for it says "learned: no".
Review a run (lane 19e) is the real `ghost-fork review` card with three different steps. It moves no dial by design, so its line
always says "learned: n/a", as assign does (lane 19i): notes are learned by the model in the background, never a dial at the click.
"None of these" on the taste card (lane 19e) moves the taste dials away from what the three builds had in common, so it says yes.
Tests pass a fake window (runner): nothing is ever drawn on screen then.
"""
import os, struct, tempfile, zlib

from ghost import builds as builds_mod, cards as cards_mod, fork
from ghost.state import State

PROJECT = "popup-tour"
BUILD = "popup-tour"
KINDS = ("taste", "loopback", "satisfied", "ship", "rename", "approve", "compare", "review", "assign")
UP_NEXT = {"waiting": 2, "next": ["alex-finance", "shop"],
           "items": [{"title": "Which headline for the pricing page?", "agent": "builder", "project": "alex-finance", "size": "large",
                      "wait_s": 42},
                     {"title": "Ship the checkout fix?", "agent": "fixer", "project": "shop", "size": "small", "wait_s": 95}]}


def png(path, w, h, boxes, bg=(246, 245, 241)):
    """A plain picture with filled boxes [(x, y, w, h, (r, g, b)), ...]: sample screenshots with no image package."""
    rows = []
    for y in range(h):
        row = bytearray([0])
        line = [bg] * w
        for bx, by, bw, bh, c in boxes:
            if by <= y < by + bh:
                for x in range(max(0, bx), min(w, bx + bw)):
                    line[x] = c
        for c in line:
            row += bytes(c)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 6)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw)
                + chunk(b"IEND", b""))
    return path


TILES = (("Rent", "#3783f0"), ("Food", "#f0a030"), ("Travel", "#2fb37a"))     # lane 19e: three tiles that read as three things


def page(title, bg, fg, layout):
    """A sample finished page with two parts that look nothing alike: a dark header band with a nav (#top) and a grid of coloured
    tiles (#list), so the satisfied card's "Change: Header" and "Change: Cards" pictures are visibly different parts."""
    cards = "".join('<div class="tile" style="background:%s;color:#fff;border-radius:14px;padding:28px;min-height:160px"><h3 style="margin:0 0 '
                    '12px;font-size:30px">%s</h3><p style="margin:0;font-size:44px;font-weight:700">$%d</p></div>' % (c, n, 120 * (i + 1))
                    for i, (n, c) in enumerate(TILES))
    return ('<!doctype html><html><head><meta charset="utf-8"><title>%s</title></head><body style="margin:0;font:22px system-ui;'
            'background:%s;color:#111"><header id="top" style="background:#16171a;color:#f4f1ec;padding:40px 64px;display:flex;'
            'align-items:center;gap:40px"><h1 style="font-size:52px;margin:0;flex:1">%s</h1><nav style="display:flex;gap:28px;font-size:22px">'
            '<span>Overview</span><span>Bills</span><span>Savings</span></nav><span style="background:#f4f1ec;color:#111;padding:14px 22px;'
            'border-radius:10px;font-weight:600">Add a bill</span></header><main id="list" style="display:grid;grid-template-columns:%s;'
            'gap:24px;padding:48px 64px 64px;background:%s">%s</main><p style="padding:0 64px;color:#777">Three bills this month.</p></body></html>'
            % (title, bg, title, layout, fg, cards))


def samples(folder):
    """The sample content every card of the tour shows."""
    f = {}
    for name, bg, fg, layout in (("Calm columns", "#f6f5f1", "#ffffff", "1fr 1fr 1fr"), ("Dark stack", "#16171a", "#2a2c31", "1fr"),
                                 ("Warm pair", "#fbefe3", "#ffd9b3", "2fr 1fr")):
        p = os.path.join(folder, name.lower().replace(" ", "-") + ".html")
        with open(p, "w") as fh:
            fh.write(page(name, bg, fg, layout))
        f.setdefault("pages", []).append(p)
        f.setdefault("names", []).append(name)
    head = (0, 0, 1280, 90, (30, 30, 34))
    f["before"] = png(os.path.join(folder, "before.png"), 1280, 800, [head, (64, 140, 360, 220, (210, 210, 205)), (460, 140, 360, 220, (210, 210, 205))])
    f["after"] = png(os.path.join(folder, "after.png"), 1280, 800, [head, (64, 140, 756, 220, (55, 131, 240)), (460, 400, 360, 220, (210, 210, 205))])
    # lane 19e: a sign-up run in three steps, three different screens (never one blank box): the empty form, the form filled in
    # with its button lit, and the "name your workspace" screen
    run = os.path.join(folder, "run")
    os.makedirs(run, exist_ok=True)
    field, filled, blue, ink = (255, 255, 255), (232, 240, 254), (55, 131, 240), (40, 40, 44)
    png(os.path.join(run, "1-open-the-page.png"), 1280, 800, [head, (440, 180, 400, 56, ink), (440, 280, 400, 60, field),
                                                              (440, 370, 400, 60, field), (440, 470, 400, 64, (200, 200, 196))])
    png(os.path.join(run, "2-sign-up.png"), 1280, 800, [head, (440, 180, 400, 56, ink), (440, 280, 400, 60, filled), (456, 300, 220, 20, ink),
                                                        (440, 370, 400, 60, filled), (456, 390, 160, 20, ink), (440, 470, 400, 64, blue)])
    png(os.path.join(run, "3-name-it.png"), 1280, 800, [head, (120, 160, 1040, 90, (47, 179, 122)), (360, 330, 560, 70, field),
                                                        (380, 352, 300, 26, ink), (360, 440, 260, 64, blue), (660, 440, 260, 64, (200, 200, 196))])
    f["run"] = run
    return f


def _sample_runner(runner):
    """Every card of the tour shows the sample Up Next (2 waiting from 2 projects)."""
    def run(moment_path, timeout, **kw):
        import json
        with open(moment_path) as fh:
            m = json.load(fh)
        m["sample_queue"] = UP_NEXT
        with open(moment_path, "w") as fh:
            json.dump(m, fh)
        return runner(moment_path, timeout, **kw) if kw and getattr(runner, "queued", False) else runner(moment_path, timeout)
    run.queued = getattr(runner, "queued", False)
    return run


def _clicked(out):
    if out.get("action") == "away":
        return "Decide later / away"
    if out.get("action") == "done":
        return "Looks good, ship it" if "check_id" in out else "This is it"
    if out.get("action") == "refine":
        return "Change: %s" % out["section"] if out.get("section") else "Keep refining"
    pick = out.get("pick") if "pick" in out else out.get("chosen_path")
    if out.get("chosen") is None and "pick" not in out:
        return "None of these"
    return os.path.splitext(os.path.basename(str(pick)))[0].replace("-", " ") if pick and os.sep in str(pick) else str(pick)


def _status(state, fork_id, dial):
    """-> (saved, learned) for one answer, read from what is on disk.
    saved = its fork row, or the ask kept for later, or (the closing card put off) its entry on the build.
    learned = the sheet holds a dial reading with THIS answer's id: on the card's own dial, or for a taste pick on any taste dial.
    A click only saved for a later learn (pending/) is not learned yet, and says no (lane 19b)."""
    rows = [r for r in state.read_jsonl(fork.FORKS) if r.get("fork_id") == fork_id and r.get("event") == "fork"]
    put_off = any(isinstance(c, dict) and c.get("check_id") == fork_id for c in builds_mod.load(state, BUILD, PROJECT).get("put_off") or [])
    saved = bool(rows) or bool(state.read_json(fork._later_rel(fork_id), None)) or put_off
    dials = state.read_json("sheet.json", {}).get("dials") or {}
    moved = {name for name, obs in dials.items() if any(isinstance(o, dict) and o.get("id") == fork_id for o in obs or [])}
    return saved, (dial in moved) if dial else bool(moved)


def run(state_root=None, runner=None, spawner=None):
    """-> (state folder, [{kind, clicked, saved, learned, fork_id}]). runner = the window (default: the real one, on screen)."""
    root = state_root or tempfile.mkdtemp(prefix="ghost-tour-")
    state = State(root)
    real = runner is None
    win = _sample_runner(runner or fork.default_runner)
    spawner = spawner if spawner is not None else ((lambda st, fid: None) if real else None)   # the model part of a learn is never waited for
    tmp = tempfile.mkdtemp(prefix="ghost-tour-files-")
    f = samples(tmp)
    builds_mod.plan(state, PROJECT, BUILD, new=True, sections=["list"], kinds=[], given=[])
    out = []

    def note(kind, res, dial):
        fid = res.get("fork_id") or res.get("check_id")
        saved, learned = _status(state, fid, dial) if fid else (False, False)
        out.append({"kind": kind, "clicked": _clicked(res), "saved": saved, "learned": learned, "fork_id": fid,
                    "action": res.get("action")})

    def card_ask(kind, question, **kw):
        card = cards_mod.build(kind, question, PROJECT, **kw)
        return fork.ask(PROJECT, question, [], state, runner=win, spawner=spawner, build=BUILD, card=card)

    def review_step(fn):
        """Review a run (lane 19e): the real `ghost-fork review` card, stepping through 3 screenshots. It is no fork: saved = the run
        (or its approval, or the unsent notes) is kept; learned = n/a whatever was clicked (lane 19i): reviewing a run moves no dial by
        design (notes go to the model learn in the background, never waited for here)."""
        try:
            res = fn()
        except Exception as e:
            out.append({"kind": "review", "clicked": "error: %s" % e, "saved": False, "learned": None, "fork_id": None, "action": "error"})
            return
        a, rid = res.get("answer"), res.get("run_id")
        from ghost import review as review_mod
        kept = rid and any(os.path.exists(state.path(rel(PROJECT, rid))) for rel in (review_mod._rel, review_mod._approved_rel))
        drafts = state.path(fork.REVIEW_DRAFTS)
        draft = os.path.isdir(drafts) and any(n.endswith(".json") for n in os.listdir(drafts))
        clicked = {"approve": "Approve", "needs_work": "Send %d notes" % len(res.get("notes") or [])}.get(a, "Decide later / away")
        out.append({"kind": "review", "clicked": clicked, "saved": bool(kept or (a in ("later", "away") and draft)),
                    "learned": None, "fork_id": rid, "action": a})

    def step(kind, fn, dial):
        try:
            note(kind, fn(), dial)
        except Exception as e:                       # one kind that fails is said so, the tour goes on to the next
            out.append({"kind": kind, "clicked": "error: %s" % e, "saved": False, "learned": False, "fork_id": None, "action": "error"})

    step("taste", lambda: fork.ask(PROJECT, "Tour: pick the look you like", f["pages"], state, runner=win, spawner=spawner, build=BUILD,
                                   show={"names": f["names"]}), None)
    step("loopback", lambda: fork.loopback(PROJECT, "Tour: widened the first card to fill its row", state, f["after"], before=f["before"],
                                           item="tour: wider first card", build=BUILD, runner=win, spawner=spawner), "verdict_loopback")
    step("satisfied", lambda: fork.satisfied(PROJECT, f["pages"][0], state, BUILD, runner=win, sections=["Header=#top", "Cards=#list"]),
         "verdict_satisfied")
    step("ship", lambda: card_ask("ship", "Tour: ship the new pricing page?"), "verdict_ship")
    step("rename", lambda: card_ask("rename", "Tour: rename the menu item?", old="Guides", new="Learn"), "verdict_rename")
    step("approve", lambda: card_ask("approve", "Tour: approve the copy change?", old="Start your free trial",
                                     new="Try it free for 14 days, no card needed", what="The main button on the pricing page"),
         "verdict_approve")
    step("compare", lambda: card_ask("compare", "Tour: the header got a blue band", before=f["before"], after=f["after"],
                                     steps="Blue band on the first card|Second card moved down"), "verdict_compare")
    review_step(lambda: fork.review_run(PROJECT, state, f["run"], runner=win, spawner=lambda st, p, rid: None,
                                        question="Tour: review this sign-up run", agent="tour"))
    step("assign", lambda: card_ask("assign", "Tour: who fixes the failing test?", to="model,I'll fix it myself,Dana"), None)
    for r in out:                                        # assign is never learned on a dial (who, not which way): saved is what counts
        if r["kind"] == "assign":
            r["learned"] = None
    return root, out


def lines(rows):
    yn = lambda v: "n/a" if v is None else ("yes" if v else "no")
    return ["%-9s  clicked: %-28s  saved: %-3s  learned: %s" % (r["kind"], r["clicked"][:28], yn(r["saved"]), yn(r["learned"])) for r in rows]
