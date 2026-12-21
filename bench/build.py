#!/usr/bin/env python3
"""Writes forks/ (option pages, forks.json, key.json, plan.txt) from draw.make_plan().

No judgment inside: every option of a fork is the same page with only the drawn look
changed; every other look sits at one shared default.
"""
import html
import json
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import draw

OUT = os.path.join(HERE, "forks")
APP = "Acme Tasks"
STUB = False  # check.py turns this on to blank the drawn piece and compare everything else

NOUN = {"Today": "task", "Projects": "project", "Team": "teammate", "Reports": "report", "Files": "file"}
# what the "saved" message is about: a person is not saved, their profile is
SAVED = dict(NOUN, Team="profile")
DEFAULT = {"color": "tint", "corners": "default", "spacing": "default", "edge": "hairline", "depth": "flat",
           "weight": "medium", "icon": "none", "badge": "none", "words": "plain"}

INK, MUTED, ACCENT, LINE = "#1d2a29", "#5f6f6d", "#0f6e62", "#c6d2d0"
FILL = {"grey": ("#eaecec", INK, LINE), "tint": ("#e2f1ee", INK, LINE),
        "outline": ("#ffffff", ACCENT, ACCENT), "solid": (ACCENT, "#ffffff", ACCENT)}
RADIUS = {"default": "8px", "sharp": "0", "round": "12px", "very round": "32px", "leaf": "24px 0"}
SPACE = {"default": 1.0, "tight": .45, "snug": .75, "airy": 1.45, "very airy": 2.0}
EDGE = {"none": "0 solid %s", "hairline": "1px solid %s", "thick": "3px solid %s", "dashed": "2px dashed %s"}
EDGE_INK = "#2f403e"  # thick and dashed edges must show on a light fill
DEPTH = {"flat": "none", "soft shadow": "0 2px 8px rgba(20,40,38,.14)",
         "deep shadow": "0 14px 30px rgba(20,40,38,.28)", "offset shadow": "5px 5px 0 #2f403e"}
WEIGHT = {"regular": 400, "medium": 500, "bold": 700, "heavy": 900}
TEXT_PX = 15  # the same on every option, see draw.py

QUESTION = {
    "button": "the main button on the {N} screen",
    "empty state": "what the {N} screen shows when it has nothing yet",
    "form field": "the name field on the {N} screen",
    "message or toast": "the message after a {saved} is saved on the {N} screen",
    "nav item": "the {N} entry in the side menu",
    "page title or header": "the heading at the top of the {N} screen",
    "stat card": "the number cards on the {N} screen",
    "table row": "the rows of the list on the {N} screen",
}

# The "words" look changes TONE ONLY: all four tones of one piece state the same facts.
# Pieces whose wording depends on what the screen holds are written out per screen, because one
# template cannot fit tasks, people and files alike. Order everywhere: formal, plain, friendly, excited.
TONES = ("formal", "plain", "friendly", "excited")

# one line of templates for every screen. {n} = thing, {Nn} = Thing, {saved} = what gets saved,
# {they}/{them} = "it" for things, "they/them" for a person.
SHARED = {
    "button": (("Add new {n}",), ("Add a {n}",), ("Add your {n}",), ("Add that {n}!",)),
    "empty state": (
        ("No {n}s are present", "Add a {n} and {they} will be listed here.", "Add {n}"),
        ("No {n}s yet", "Add a {n} and {they} will show up here.", "Add a {n}"),
        ("No {n}s just yet", "Add a {n} and you will see {them} right here.", "Add your {n}"),
        ("No {n}s yet!", "Add a {n} and watch {them} pop up here!", "Add one now!")),
    "form field": (
        ("Name of the {n}", "Please enter a name", "This field is required."),
        ("{Nn} name", "Type a name", "You need to fill this in."),
        ("Your {n}'s name", "Pop a name in here", "We do need this one."),
        ("The {n}'s name!", "Type that name in!", "Don't skip this one!")),
    "message or toast": (
        ("The {saved} has been saved.",), ("Your {saved} is saved",),
        ("All set, your {saved} is saved",), ("Yes! Your {saved} is saved!",)),
}

# written per screen
BY_SCREEN = {
    "nav item": {
        "Today": (("Daily agenda",), ("Today's list",), ("My day",), ("Today!",)),
        "Projects": (("Project index",), ("Projects",), ("My projects",), ("Projects!",)),
        "Team": (("Team index",), ("Team list",), ("My team",), ("Team!",)),
        "Reports": (("Report index",), ("Reports",), ("My reports",), ("Reports!",)),
        "Files": (("File index",), ("Files",), ("My files",), ("Files!",))},
    "page title or header": {
        "Today": (("Daily agenda", "All tasks for today are listed here."), ("Today", "All your tasks for today are here."),
                  ("Your day", "Here are all your tasks for today."), ("Today!", "Every task for today, right here!")),
        "Projects": (("Project index", "All projects are listed here."), ("Projects", "All your projects are here."),
                     ("Your projects", "Here are all of your projects."), ("Projects!", "Every project, right here!")),
        "Team": (("Team directory", "All team members are listed here."), ("Team", "Everyone on your team is here."),
                 ("Your team", "Here is everyone on your team."), ("The team!", "The whole team, right here!")),
        "Reports": (("Report index", "All reports are listed here."), ("Reports", "All your reports are here."),
                    ("Your reports", "Here are all of your reports."), ("Reports!", "Every report, right here!")),
        "Files": (("File index", "All files are listed here."), ("Files", "All your files are here."),
                  ("Your files", "Here are all of your files."), ("Files!", "Every file, right here!"))},
    "stat card": {
        "Today": (("Tasks outstanding", "Tasks overdue", "Tasks completed"), ("Open tasks", "Late tasks", "Done tasks"),
                  ("Tasks to do", "Tasks running late", "Tasks you finished"), ("Tasks to tackle!", "Tasks gone late!", "Tasks done!")),
        "Projects": (("Projects outstanding", "Projects overdue", "Projects completed"), ("Open projects", "Late projects", "Done projects"),
                     ("Projects to do", "Projects running late", "Projects you finished"),
                     ("Projects to tackle!", "Projects gone late!", "Projects done!")),
        "Team": (("Members present", "Members absent", "Members invited"), ("People in", "People away", "People invited"),
                 ("Who is in", "Who is away", "Who is invited"), ("They're in!", "They're away!", "They're invited!")),
        "Reports": (("Reports in draft", "Reports overdue", "Reports sent"), ("Draft reports", "Late reports", "Sent reports"),
                    ("Still drafting", "Running late", "Already sent"), ("Drafts going!", "Gone late!", "Sent off!")),
        "Files": (("Files stored", "Files shared", "Files recently added"), ("All files", "Shared files", "New files"),
                  ("All your files", "Files you share", "Your new files"), ("Every file!", "Shared around!", "Fresh files!"))},
    "table row": {
        "Today": (("Status: in progress",), ("In progress",), ("Coming along",), ("Under way!",)),
        "Projects": (("Status: in progress",), ("In progress",), ("Coming along",), ("Under way!",)),
        "Team": (("Status: available",), ("Available",), ("Free to help",), ("Ready to help!",)),
        "Reports": (("Status: in draft",), ("In draft",), ("Still a draft",), ("Drafting now!",)),
        "Files": (("Status: shared",), ("Shared file",), ("Shared around",), ("Shared out!",))},
}

ROWS = {
    "Today": [("Draft the agenda", "9:00"), ("Reply to the printer", "11:30"), ("Order supplies", "14:00"), ("Tidy the backlog", "16:15")],
    "Projects": [("Garden shed plan", "12 tasks"), ("Spring newsletter", "7 tasks"), ("Office move", "23 tasks"), ("Recipe booklet", "5 tasks")],
    "Team": [("Robin Vale", "Design"), ("Sam Okafor", "Writing"), ("Ira Lindqvist", "Support"), ("Noor Haddad", "Planning")],
    "Reports": [("Weekly summary", "2 pages"), ("Time spent", "4 pages"), ("Late items", "1 page"), ("Month in review", "6 pages")],
    "Files": [("floor-plan.pdf", "2.1 MB"), ("notes.txt", "14 KB"), ("budget.csv", "88 KB"), ("cover.png", "640 KB")],
}

ICONS = {
    "button": "M8 3v10M3 8h10",
    "empty state": "M2.5 5h11v8h-11zM2.5 8h11",
    "form field": "M3 13l1-3 7-7 2 2-7 7z",
    "message or toast": "M3 8.5l3.2 3L13 4.5",
    "nav item": "M3 3h4v4H3zM9 3h4v4H9zM3 9h4v4H3zM9 9h4v4H9z",
    "page title or header": "M3 4h10M3 8h10M3 12h6",
    "stat card": "M3 11l3.5-4 3 3L13 5",
    "table row": "M3 3h10v10H3zM5.5 8l2 2 3.5-4",
}

CSS = (
    "*{box-sizing:border-box}"
    "body{margin:0;background:#f7f9f9;color:" + INK + ";font:15px/1.4 -apple-system,'Segoe UI','Helvetica Neue',sans-serif;"
    "min-height:100vh;display:flex}"
    "nav{width:230px;flex:none;background:#fff;border-right:1px solid #dde5e4;padding:22px 16px;color:" + MUTED + "}"
    "nav b{display:block;color:" + INK + ";font-size:17px;margin-bottom:18px}"
    "nav p{margin:0;padding:8px 10px}nav .here{color:" + INK + ";background:#eef2f2;border-radius:8px}"
    "main{flex:1;min-width:0;padding:28px 36px;display:flex;flex-direction:column;gap:22px}"
    "h1{margin:0;font-size:24px}.top{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}"
    ".bars{display:flex;flex-direction:column;gap:14px;max-width:720px}.bars i{display:block;height:14px;border-radius:7px;background:#e7eded}"
    ".msg{position:fixed;top:24px;right:24px;max-width:420px}"
    "@media (max-width:600px){nav{width:116px;padding:16px 10px}main{padding:16px}"
    ".msg{top:auto;bottom:20px;right:12px;left:128px}}"
)


def piece(markup):
    """Marks the part of the page the fork is about."""
    return "<!--piece-->" if STUB else markup


def esc(s):
    return html.escape(s, quote=True)


def words(kind, P, screen):
    tone = TONES.index(P["words"])
    if kind in BY_SCREEN:
        return BY_SCREEN[kind][screen][tone]
    n = NOUN[screen]
    return tuple(s.format(n=n, Nn=n.capitalize(), saved=SAVED[screen],
                          they="they" if screen == "Team" else "it", them="them" if screen == "Team" else "it")
                 for s in SHARED[kind][tone])


def icon(kind):
    return ('<svg width="1.1em" height="1.1em" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" '
            'stroke-linecap="round" stroke-linejoin="round" style="flex:none"><path d="%s"></path></svg>' % ICONS[kind])


def badge(P):
    chip = ("flex:none;display:inline-block;background:#fff;color:%s;border:1px solid %s;border-radius:999px;"
            "font-size:.75em;font-weight:600;padding:0 .6em" % (INK, EDGE_INK))
    if P["badge"] == "dot":
        return ('<span style="flex:none;display:inline-block;width:.7em;height:.7em;border-radius:50%;'
                'background:#d2552d;box-shadow:0 0 0 2px #fff"></span>')
    if P["badge"] == "count":
        return '<span style="%s">3</span>' % chip
    if P["badge"] == "word":
        return '<span style="%s">New</span>' % chip
    return ""


def label(kind, P, text):
    """The piece's main line of text, with its icon and badge where the look puts them."""
    parts = ["<span>%s</span>" % esc(text)]
    if P["icon"] == "before":
        parts.insert(0, icon(kind))
    elif P["icon"] == "after":
        parts.append(icon(kind))
    elif P["icon"] == "in a circle":
        parts.insert(0, '<span style="flex:none;display:inline-flex;align-items:center;justify-content:center;width:1.9em;height:1.9em;'
                        'border-radius:50%%;background:#fff;color:%s;border:1px solid %s">%s</span>' % (ACCENT, LINE, icon(kind)))
    return '<span style="display:inline-flex;align-items:center;gap:.5em">%s%s</span>' % ("".join(parts), badge(P))


def skin(P, pad=(11, 18)):
    bg, fg, line = FILL[P["color"]]
    if P["edge"] in ("thick", "dashed"):
        line = EDGE_INK
    m = SPACE[P["spacing"]]
    return ("background:%s;color:%s;border:%s;border-radius:%s;padding:%dpx %dpx;box-shadow:%s;font-size:%dpx;font-weight:%d" % (
        bg, fg, EDGE[P["edge"]] % line, RADIUS[P["corners"]], round(pad[0] * m), round(pad[1] * m),
        DEPTH[P["depth"]], TEXT_PX, WEIGHT[P["weight"]]))


SOFT = "font-weight:400;font-size:.9em;opacity:.85"


def bars():
    return '<div class="bars">' + "".join('<i style="width:%d%%"></i>' % w for w in (82, 64, 91, 47, 73)) + "</div>"


def menu(kind, P, screen):
    items = []
    for name in draw.SCREENS:
        if name != screen:
            items.append("<p>%s</p>" % name)
        elif kind == "nav item":
            items.append(piece('<div style="margin:4px 0;%s">%s</div>' % (skin(P, (7, 10)), label(kind, P, words(kind, P, screen)[0]))))
        else:
            items.append('<p class="here">%s</p>' % name)
    return "<nav><b>%s</b>%s</nav>" % (APP, "".join(items))


def body(kind, P, screen):
    top = '<div class="top"><h1>%s</h1></div>' % screen
    if kind == "nav item":
        return top + bars()
    T = words(kind, P, screen)
    if kind == "button":
        button = piece('<button type="button" style="font-family:inherit;%s">%s</button>' % (skin(P, (11, 22)), label(kind, P, T[0])))
        return '<div class="top"><h1>%s</h1>%s</div>%s' % (screen, button, bars())
    if kind == "empty state":
        panel = piece(
            '<div style="max-width:480px;text-align:center;%s"><div style="font-size:1.25em">%s</div>'
            '<div style="%s;margin:10px 0 16px">%s</div><span style="display:inline-block;background:#fff;color:%s;'
            'border:1px solid %s;border-radius:8px;padding:8px 16px;font-size:14px;font-weight:600">%s</span></div>' % (
                skin(P, (34, 36)), label(kind, P, T[0]), SOFT, esc(T[1]), INK, LINE, esc(T[2])))
        return top + '<div style="display:flex;justify-content:center;padding-top:80px">%s</div>' % panel
    if kind == "form field":
        field = piece(
            '<div style="font-size:%dpx;font-weight:%d;margin-bottom:8px">%s</div>'
            '<div style="%s"><span style="font-weight:400;opacity:.75">%s</span></div>'
            '<div style="color:%s;font-size:13px;margin-top:8px">%s</div>' % (
                TEXT_PX, WEIGHT[P["weight"]], label(kind, P, T[0]), skin(P, (11, 14)), esc(T[1]), MUTED, esc(T[2])))
        return top + '<div style="background:#fff;border:1px solid #dde5e4;border-radius:10px;padding:28px;max-width:480px">%s</div>' % field
    if kind == "message or toast":
        toast = piece('<div class="msg" style="%s">%s</div>' % (
            skin(P, (13, 18)), label(kind, P, T[0])))
        return top + bars() + toast
    if kind == "page title or header":
        head = piece('<header style="%s"><div style="font-size:1.7em">%s</div><div style="%s;margin-top:4px">%s</div></header>' % (
            skin(P, (16, 22)), label(kind, P, T[0]), SOFT, esc(T[1])))
        return head + bars()
    if kind == "stat card":
        cards = "".join(
            piece('<div style="flex:1;min-width:190px;%s"><div>%s</div><div style="font-size:2.2em;margin-top:8px">%d</div></div>' % (
                skin(P, (18, 20)), label(kind, P, T[i]), number)) for i, number in enumerate((14, 3, 8)))
        return top + '<div style="display:flex;flex-wrap:wrap;gap:20px">%s</div>%s' % (cards, bars())
    if kind == "table row":
        rows = "".join(
            piece('<div style="display:flex;justify-content:space-between;align-items:center;gap:14px;%s"><div><div>%s</div>'
                  '<div style="%s;margin-top:2px">%s</div></div><div style="%s;white-space:nowrap">%s</div></div>' % (
                      skin(P, (12, 18)), label(kind, P, name), SOFT, esc(T[0]), SOFT, esc(side))) for name, side in ROWS[screen])
        return top + '<div style="display:flex;flex-direction:column;gap:12px">%s</div>' % rows
    raise ValueError("unknown kind %r" % kind)


def page(kind, P, screen):
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title><style>%s</style></head>'
            '<body>%s<main>%s</main></body></html>\n' % (APP, CSS, menu(kind, P, screen), body(kind, P, screen)))


def params(look, value):
    P = dict(DEFAULT)
    P[look] = value
    return P


def outputs():
    """Every generated file as {path relative to forks/: text}. check.py compares disk against this."""
    plan = draw.make_plan()
    files, forks, key = {}, [], {}
    for f in plan:
        names = ["%s/o%d.html" % (f["id"], j + 1) for j in range(len(f["values"]))]
        for name, value in zip(names, f["values"]):
            files[name] = page(f["kind"], params(f["look"], value), f["screen"])
        forks.append({"id": f["id"], "kind": f["kind"], "screen": f["screen"],
                      "question": QUESTION[f["kind"]].format(N=f["screen"], saved=SAVED[f["screen"]]), "options": names})
        key[f["id"]] = {"look": f["look"], "values": f["values"]}
    files["forks.json"] = json.dumps({"app": APP, "seed": draw.SEED, "forks": forks}, indent=1) + "\n"
    files["key.json"] = json.dumps(key, indent=1) + "\n"
    files["plan.txt"] = draw.render(plan) + "\n"
    return files


def build():
    files = outputs()
    for name, text in files.items():
        path = os.path.join(OUT, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    print("wrote %d files under bench/forks" % len(files))


if __name__ == "__main__":
    build()
