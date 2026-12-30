"""The card types on the picker (lane 14): ship it, rename, approve, before and after, assign, review a run, and a taste fork shown in
the large window.   ghost-fork ask --card KIND ...   (see docs/agent-protocol.md)

A card IS a fork: its two to four choices are options, so the see / predict / gate / learn path is the one a taste pick takes, unchanged.
What is new here is only what a card needs that a page does not:
  - each word choice is a small fixed option page (choice_html), the same bytes every time, so the brain recognises it next time;
  - (assign is the exception: see below) each card kind has its own dial (dials.CARD: verdict_ship, verdict_approve ...). A choice sits at a known place on it: the left (hold)
    choice at 0, the right (action) choice at 4, assignees spread over 0..4 in the order of the --to list. The positions are written to
    the see cache here (prime), so no picture call is made for a card, and the existing dial belief, skill and gate decide when the brain
    knows enough to act on that kind alone. A person who always ships teaches verdict_ship and nothing else: approve still asks.
  - the brain's question starts "card:<kind> " (links.thing_of reads it as that kind of thing; recent.py keeps card picks out of the
    taste prompts), and the window gets a card block: its size, the choices, the keys, and the page it draws (window/card.html).
Assign is about WHO, and the --to list changes: a place in it means nothing. So assign choices sit on no dial, the brain never hands a job
out alone, and its guess is the name this project picked most (assign_guess).
Screen order is fixed for a card (hold on the LEFT, action on the RIGHT, the owner's rule 2026-12-11); keys follow it (1 = left), Enter is the
action. A taste card keeps the taste fork's own drawn order; on it (and every PAGE_KIND) Enter is the brain's guess, drawn selected, when
one is known before the window opens, and nothing otherwise (window_card).
"""
import base64, html as html_mod, json, mimetypes, os, re, struct

from . import memory
from .state import REPO, true_path

# kind: (window size, the small label over the title, the choices left to right). The action is the last choice; None = from the line.
KINDS = {
    "ship": ("small", "Ship it?", ("Not yet", "Ship it")),
    "rename": ("small", "Rename?", ("Keep it", "Rename it")),
    "approve": ("small", "Approve?", ("Hold off", "Approve")),
    "compare": ("medium", "Before and after", ("Undo it", "Looks good")),
    "review": ("medium", "Review a run", ("Needs work", "Send notes")),
    "assign": ("medium", "Hand it to", None),
    "taste": ("large", "Pick a look", None),
    # lane 18: the rest of the normal path goes to the same windows
    "loopback": ("medium", "Did it do what you wanted?", ("Not yet", "Looks good")),   # after a note or a change: the result
    "satisfied": ("large", "Satisfied with this?", None),                                # the closing card of a build
    "refine": ("large", "Refine round", None),                                           # one refine round
    "show": ("large", "Pick one", None),                                                 # lane 19p: `ghost-fork show`, 2 to 12 of anything
}
PAGE_KINDS = ("taste", "satisfied", "refine", "show")  # their choices are options (pages, pictures, text), drawn in the large window
WORD_KINDS = tuple(k for k in KINDS if k not in PAGE_KINDS)
ASK_KINDS = tuple(k for k in KINDS if k not in ("satisfied", "refine", "show"))     # what `ask --card` takes; the others have their own commands
# The card for a risky step (delete, migrate, send, pay): only the person's own click answers it. The brain never answers it
# alone, and an away or Decide later answer carries no guess (a guessed "Approve" reads as a yes nobody gave).
OWN_ANSWER_KINDS = ("approve",)
SIZES = {"small": 476, "medium": 1240, "large": 2780}     # window width in points; a smaller screen gets a narrower window
MODEL = "model"                                          # the assign choice that hands the job to an agent, not a person
TEMPLATE = os.path.join(REPO, "window", "card.html")
MAX_IMAGE = 8 * 1024 * 1024                              # a picture bigger than this is not put on a card
MAX_NOTES = 4                                            # numbered notes on a review card
MAX_STEPS = 8


class CardError(ValueError):
    """A plain-words reason a card cannot be shown. Nothing is shown or saved."""


def show_cols(n):
    """Cards across on a show card (lane 19p): every option in one row up to 4, then rows of 3 or 4 (whichever leaves no lone card),
    so 12 options stay readable at 1440 wide."""
    return n if n <= 4 else 3 if n in (5, 6, 9) else 4


def dial_name(kind):
    return "verdict_" + kind


def brain_question(kind, question):
    return "card:%s %s" % (kind, question.strip())


def choice_html(kind, label):
    """A word choice as a fixed little page: the same label on the same kind of card is the same option every time."""
    return ('<!doctype html><html><head><meta charset="utf-8"><meta name="ghost-kind" content="card"><meta name="ghost-card" content="%s">'
            '<title>%s</title></head><body style="margin:0;background:#fff;color:#111"><div style="padding:48px;'
            'font:600 44px/1.2 -apple-system,system-ui,sans-serif">%s</div></body></html>'
            % (kind, html_mod.escape(label), html_mod.escape(label)))


def positions(n):
    """Where n choices sit on their card's dial, left to right: 0 .. 4."""
    return [0] if n < 2 else [int(round(4.0 * i / (n - 1))) for i in range(n)]


def _split(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def _names(choices):
    """Page card names: a list is taken as it is, one name per option (a refine label or a section name may hold a comma); only the
    agent's own --choices text is split on commas."""
    if isinstance(choices, (list, tuple)):
        return [str(x or "").strip() for x in choices]
    return _split(choices)


def fit_names(choices, n):
    """Page card names fitted to the n options (lane 19l): never cut a name in two. A list is kept as it is. A text split on "|", ";" or
    a new line when it holds one; else on commas, and when that gives more names than options, a piece that starts in lower case
    ("yearly and next charge") is the rest of the name before it ("Table with monthly, yearly and next charge")."""
    if not isinstance(choices, str):
        return _names(choices)
    for sep in ("|", ";", "\n"):
        if sep in choices:
            return [x.strip() for x in choices.split(sep) if x.strip()]
    names = _split(choices)
    i = 1
    while len(names) > n and i < len(names):
        if names[i][:1].islower():
            names[i - 1:i + 1] = [names[i - 1] + ", " + names[i]]
        else:
            i += 1
    return names


def _image(path):
    """A picture as a data URL, so the card page needs no file access."""
    if not path:
        return None
    p = true_path(os.path.expanduser(path))
    kind = mimetypes.guess_type(p)[0] or ""
    try:
        size = os.path.getsize(p)
        if not os.path.isfile(p) or not kind.startswith("image/"):       # no known picture ending = not a picture
            raise CardError("%s is not a picture" % path)
        if size > MAX_IMAGE:
            raise CardError("the picture %s is over %d MB" % (path, MAX_IMAGE // (1024 * 1024)))
        with open(p, "rb") as f:
            return "data:%s;base64,%s" % (kind, base64.b64encode(f.read()).decode())
    except OSError as e:
        raise CardError("cannot read the picture %s: %s" % (path, e.strerror or e))


def _png_size(data_url):
    """[width, height] of a PNG data URL (read from its header), or None for any other picture."""
    if not data_url or not data_url.startswith("data:image/png;base64,"):
        return None
    head = base64.b64decode(data_url.split(",", 1)[1][:44] + "==", validate=False)[:24]
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return [w, h] if w and h else None


_TIME = re.compile(r"\s*@\s*(\d{1,2}:\d{2})\s*$")
_PIN = re.compile(r"\s*@\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_STEP = re.compile(r"\s*#\s*(\d+)\s*$")


def _steps(s):
    """ "Sign up@0:14|Name it" -> (["Sign up", "Name it"], ["0:14", None]): a step may end with how long it took."""
    names, times = [], []
    for part in [x.strip() for x in (s or "").split("|") if x.strip()][:MAX_STEPS]:
        m = _TIME.search(part)
        names.append(part[:m.start()].strip() if m else part)
        times.append(m.group(1) if m else None)
    return names, times


def _notes(s, n_steps):
    """ "Title: body @x,y #k|..." -> [{title, body, at: [x%, y%] or None, step: k or None}]. The pin is a spot on the picture in percent
    (kept on it), the step is the step the note is about (1 = the first; a step that does not exist is dropped)."""
    out = []
    for part in [x.strip() for x in (s or "").split("|") if x.strip()][:MAX_NOTES]:
        at = step = None
        for _ in range(2):                           # the pin and the step, in either order, at the end
            m = _STEP.search(part)
            if m:
                k = int(m.group(1))
                step = k if 1 <= k <= n_steps else None
                part = part[:m.start()]
            m = _PIN.search(part)
            if m:
                at = [int(round(min(100, max(0, float(v))))) for v in m.groups()]
                part = part[:m.start()]
        title, _, body = part.partition(":")
        out.append({"title": title.strip(), "body": body.strip(), "at": at, "step": step})
    return out


def _text(path):
    if not path:
        return None
    try:
        with open(true_path(os.path.expanduser(path)), encoding="utf-8", errors="replace") as f:
            return f.read()[:6000]
    except OSError as e:
        raise CardError("cannot read %s: %s" % (path, e.strerror or e))


def build(kind, question, project, choices=None, to=None, old=None, new=None, before=None, after=None, shot=None, steps=None,
          details=None, agent=None, notes=None, what=None):
    """The card for one ask, before anything is shown: {kind, size, label, title, choices: [labels], htmls, values, details}.
    An approve card (lane 19e) always shows what is being approved: a copy change as its old and new text (--old / --new), anything
    else as one line on what changes (--what), with a picture when one is passed (--shot, or --before / --after).
    Raises CardError for a card that cannot be shown."""
    if kind not in KINDS:
        raise CardError("unknown card %r: use one of %s" % (kind, ", ".join(KINDS)))
    size, label, default = KINDS[kind]
    if kind in PAGE_KINDS:                           # --choices here = a short name for each build, in the order of --options
        return {"kind": kind, "size": size, "label": label, "title": question.strip(), "agent": agent or "", "project": project,
                "names": _names(choices)[:12 if kind == "show" else 4], **({"names_text": choices} if isinstance(choices, str) else {})}
    if kind == "assign":
        names = _split(to)
        if not 2 <= len(names) <= 4:
            raise CardError("an assign card needs --to with 2 to 4 names, e.g. --to \"Abdul,Fabian,team lead,model\"")
        labels = names
    elif choices:
        labels = _split(choices)
        if not 2 <= len(labels) <= 4:
            raise CardError("--choices takes 2 to 4 choices, left to right, the action last")
    else:
        labels = list(default)
        if kind == "rename" and old:
            labels[0] = "Keep %s" % old.strip()
    if len(set(l.lower() for l in labels)) < len(labels):
        raise CardError("two of the choices are the same: make choices that differ")
    det = {}
    if kind == "rename" and old and new:
        det["rename"] = [old.strip(), new.strip()]
    if kind == "approve" and (old or "").strip() and (new or "").strip():
        det["change"] = [old.strip()[:600], new.strip()[:600]]
    if kind == "approve" and (what or "").strip():
        det["what"] = " ".join(what.split())[:300]
    for k, v in (("before", _image(before)), ("after", _image(after)), ("shot", _image(shot)), ("log", _text(details))):
        if v:
            det[k] = v
    if steps:
        det["steps"], times = _steps(steps)
        if any(times):
            det["step_times"] = times
    if det.get("shot") and _png_size(det["shot"]):
        det["shot_size"] = _png_size(det["shot"])
    if notes and kind == "review":
        det["notes"] = _notes(notes, len(det.get("steps") or []))
    return {"kind": kind, "size": size, "label": label, "title": question.strip(), "agent": agent or "", "project": project,
            "choices": labels, "htmls": [choice_html(kind, l) for l in labels],
            "values": [None] * len(labels) if kind == "assign" else positions(len(labels)), "details": det}


_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)


def guess_names(htmls, paths):
    """Short names for page options the agent did not name (lane 18): the pages' titles when they all differ, else the file names when
    they all differ and say more than a letter ("dark-dashboard.html" -> "Dark dashboard"), else none (the card shows only its number)."""
    def clean(t):
        t = re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", "", t or ""))).strip()
        return t[:160]                               # lane 19l: the whole title (a long one wraps under its card)
    titles = [clean((_TITLE.search(h) or [None, ""])[1]) for h in htmls]
    if all(titles) and len(set(titles)) == len(titles):
        return titles
    stems = [re.sub(r"[-_.]+", " ", os.path.splitext(os.path.basename(p))[0]).strip() for p in paths]
    if all(len(x) > 2 for x in stems) and len(set(x.lower() for x in stems)) == len(stems):
        return [x[:1].upper() + x[1:40] for x in stems]
    return [""] * len(htmls)


def prime(state, card):
    """Write where each choice sits on the card's dial into the see cache: no picture call is ever made for a card, and might_act / predict
    / learn read the positions the way they read a rated page's. Descriptions are plain words for the model prompts."""
    from . import dials as dials_mod, see as see_mod
    name = dial_name(card["kind"])
    n = len(card["htmls"])
    with see_mod._LOCK:
        cache = state.read_json("see.json", {})
        for i, (h, l) in enumerate(zip(card["htmls"], card["choices"])):
            side = "the left (hold) choice" if i == 0 else ("the right (action) choice" if i == n - 1 else "choice %d" % (i + 1))
            place = "" if card["kind"] == "assign" else ", " + side
            cache[see_mod.option_key(h)] = {"text": "On a %s card: \"%s\"%s." % (card["kind"], l, place), "source": "card"}
        state.write_json("see.json", cache)
    rated = {see_mod.option_key(h): dict({d: None for d in dials_mod.NAMES}, **{name: v}) for h, v in zip(card["htmls"], card["values"])}
    see_mod._store_set(state, card["htmls"], rated)


def assign_guess(rows, project, labels):
    """Which of these names the person picked most on this project's assign cards (a tie: the latest), or None. By name, never by place."""
    names = [l.strip().lower() for l in labels]
    got = {}                                              # name -> (times picked, when last)
    for i, r in enumerate(rows):
        c, was = r.get("chosen"), r.get("paths") or []
        if r.get("event") != "fork" or r.get("card") != "assign" or not memory.same_project(r.get("project"), project):
            continue
        if isinstance(c, int) and not isinstance(c, bool) and 0 <= c < len(was):
            who = str(was[c]).strip().lower()
            if who in names:
                got[who] = (got.get(who, (0, 0))[0] + 1, i)
    return names.index(max(got, key=got.get)) if got else None


def window_card(card, order, guess=None, sure=None, pages=None, away=90, meter=None, shots=None, extra=None):
    """The card block of the window's moment: what to draw and which key answers what. order = the options in screen order (fixed for a
    word card). guess / sure = the brain's guess (an option number) when it is known before the window opens."""
    kind = card["kind"]
    if kind in OWN_ANSWER_KINDS:
        guess = sure = None
    if kind in PAGE_KINDS:
        names = card.get("names") or []
        labels = [names[i] if i < len(names) else "" for i in order]     # never "Option N": a name that could disagree with the number
    else:
        labels = [card["choices"][i] for i in order]
    n = len(labels)
    if kind in PAGE_KINDS:
        # the owner's yes 2026-12-14: the card still asks, but a guess known before the window opens is drawn selected and Enter
        # confirms it; a number or a click still picks any option at once. No guess = Enter answers nothing, as before. A card whose
        # Enter is already its done button ("This is it", "Looks good, ship it") keeps it, and nothing is drawn selected.
        known = isinstance(guess, int) and not isinstance(guess, bool) and guess in order
        action = order.index(guess) if known and not (extra or {}).get("done_label") else None
    elif kind == "assign":
        action = order.index(guess) if guess in order else 0          # Enter gives it to the guess (MY PICK), else the first name
    else:
        action = n - 1
    keys = {str(i + 1): i for i in range(n)}
    if action is not None:
        keys["return"] = action
    choices = []
    for i, l in enumerate(labels):
        c = {"label": l}
        if kind == "assign":
            c["model"] = l.strip().lower() == MODEL
            w = l.split()
            c["initials"] = "" if c["model"] else ("".join(x[0] for x in w[:2]) if len(w) > 1 else l[:2]).upper()
        choices.append(c)
    out = {"kind": kind, "size": card["size"], "width": SIZES[card["size"]], "label": card["label"], "title": card["title"],
           "agent": card.get("agent") or "", "project": card.get("project") or "", "choices": choices, "action": action, "keys": keys,
           "guess": order.index(guess) if isinstance(guess, int) and guess in order else None,
           "sure": sure if isinstance(sure, int) else None, "away": int(away), "details": card.get("details") or {}}
    if kind in OWN_ANSWER_KINDS:
        out["waits"] = True                           # the countdown line says it waits for the person, never "Then I go with ..."
    if pages is not None:
        out["pages"] = pages
        from . import see as see_mod                  # lane 22c: reads what the card check read (ghost/cardcheck.py); draws nothing here
        live = [bool(see_mod.moving(p)) for p in pages]
        if any(live):
            out["live"] = live                        # which pages move (two frames 1 s apart, ghost/see.py): the card plays those live
    if shots is not None and any(shots):
        out["shots"] = shots                          # each page drawn after its scripts ran (ghost/cardcheck.py pictures)
    subs = (extra or {}).get("subs") or []
    for i, o in enumerate(order):
        if o < len(subs) and subs[o]:
            choices[i]["sub"] = subs[o]                   # "Your usual"
    for k in ("done_label", "none_label", "history"):
        if (extra or {}).get(k):
            out[k] = extra[k]
    if kind == "show":                                # lane 19p: what each card draws, in screen order
        items = (extra or {}).get("items") or []
        out["items"] = [items[o] if o < len(items) else {"kind": "page"} for o in order]
        out["cols"] = show_cols(n)
    # lane 19p / 20b: the look-alikes as a small CHECK line on the card (screen numbers), on every card kind; never a refusal
    alike = (extra or {}).get("alike") or []
    warns = ["%d and %d look nearly the same" % tuple(sorted((order.index(i) + 1, order.index(j) + 1)))
             for i, j in alike if i in order and j in order]
    warns += ["%d looks nearly the same as the current page" % (order.index(i) + 1) for i, j in alike if j == "current" and i in order]
    warns += list(card.get("warn") or [])
    if warns or kind == "show":
        out["warnings"] = warns
    opens = (extra or {}).get("opens")                # lane 20b: each page option's own file or URL, for its Open control (key O)
    if opens:
        for i, o in enumerate(order):
            if o < len(opens) and opens[o]:
                choices[i]["open"] = opens[o]
    if meter is not None:
        out["meter"] = meter
    if kind == "show" and pages is not None:          # lane 19v: only a page option draws from pages; a picture is in its item
        out["pages"] = [p if it.get("kind", "page") == "page" else "" for p, it in zip(pages, out["items"] + [{}] * len(pages))]
    out["html"] = page(out)
    if kind == "show":                                # lane 19v: each picture and page goes in once, inside the page the window draws
        out.pop("pages", None)
        out["items"] = [{k: v for k, v in it.items() if k != "src"} for it in out["items"]]
    return out


METER_DAYS = 14
DAY_S = 86400.0


def meter(rows, now=None):
    """The ask-less meter under a card: asks per day over the last 14 days (oldest first; an ask = a window the person answered or
    said "none of these" to), and how often the brain acted alone in the last 7 days and how many of those were undone. Read from the
    fork rows that already exist (forks.jsonl): nothing new is stored."""
    import time as _t
    now = _t.time() if now is None else now
    days = [0] * METER_DAYS
    undone = {r.get("fork_id") for r in rows if r.get("event") == "undo"}
    acted = undid = 0
    for r in rows:
        if r.get("event") != "fork" or not isinstance(r.get("ts"), (int, float)):
            continue
        age = now - r["ts"]
        if age < 0:
            age = 0
        if r.get("action") in ("asked", "none"):
            back = int(age // DAY_S)
            if back < METER_DAYS:
                days[METER_DAYS - 1 - back] += 1
        elif r.get("action") == "act" and age < 7 * DAY_S:
            acted += 1
            undid += r.get("fork_id") in undone
    return {"days": days, "acted": acted, "undone": undid}


def page(spec):
    """The page the window draws: window/card.html with the card in it."""
    with open(TEMPLATE, encoding="utf-8") as f:
        t = f.read()
    # every "<" is written \u003c: an agent's words can then never open or close anything in the page ("</script>", "<!--<script>")
    data = json.dumps({k: v for k, v in spec.items() if k != "html"}).replace("<", "\\u003c")
    return t.replace("/*CARD*/null", data, 1)


def answer(out, card):
    """Name the card and its pick on the agent's answer. Word cards hand back a label (assign: a person or a hand-off), taste a page."""
    out = dict(out, card=card["kind"])
    c = out.get("chosen")
    if card["kind"] in PAGE_KINDS:
        out["pick"] = out.get("chosen_path")
        return out
    out["chosen_path"] = None
    out["pick"] = card["choices"][c] if isinstance(c, int) and 0 <= c < len(card["choices"]) else None
    if card["kind"] == "assign":
        model = out["pick"] is not None and out["pick"].strip().lower() == MODEL
        out["person"] = None if model or out["pick"] is None else out["pick"]
        out["handoff"] = MODEL if model else None
    return out
