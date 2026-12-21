"""A reference library, so a first draft starts from bold, different directions instead of one thin page.   (bin/ghost-refs)

list   --project P [--kind K] [--tags T ...] [--n 3] [--bolder-than ID] [--state S]
       -> {"refs": [{"id", "kind", "source", "tags", "card", "picture"}], "total": N, "playbook", "premium"}
picked --project P --shown ID [ID ...] --chosen ID|none [--near-miss ID] [--state S]
       -> {"ok": true, "weights": {id: weight for the ids named}}

A library is a folder of cards <id>.md (front matter id, kind, source, tags, then five lines: Layout, Type, Color, Motion,
Why it is good), each optionally with a picture <id>.png|.jpg|.jpeg|.webp beside it. Libraries are read in this order and
merged (the first one wins a shared id): env GHOST_REFS (one folder, or several joined with ':'), ~/.vantis/refs (the
person's own), and the repo's refs/ folder. No model call. A bad card is skipped with one warning line on stderr.
The person's taste is a small bounded weights file <state>/refs.json, moved only by `picked`.
"""
import argparse, json, os, re, sys

from ghost.state import State

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILTIN = os.path.join(REPO, "refs")
OWN = os.path.join("~", ".vantis", "refs")
KINDS = ("landing", "dashboard", "app", "onboarding", "component", "texture", "brand")
FIELDS = ("Layout", "Type", "Color", "Motion", "Why it is good")
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
WEIGHTS = "refs.json"

# how a pick moves the weights; every weight stays inside [-CAP, CAP]
CHOSEN, PASSED, NEAR, NONE = 1.0, -0.25, 0.4, -0.5
TAG_STEP = 0.2                 # the chosen card's tags drift up a little too, so a NEW card with liked tags ranks higher
CAP = 3.0
MAX_IDS, MAX_TAGS = 400, 200   # the file never grows past this: the weights closest to zero are dropped first
RECENT = 30                    # the last picks, kept only so a person can read what moved the ranking
TWIN = 0.5                     # two cards sharing more than this share of the smaller one's tags are near twins: kept apart


# ---- reading cards
def _value(raw):
    raw = re.sub(r"\s+#.*$", "", raw).strip()     # "landing   # landing, dashboard" -> "landing"
    return raw


def _tags(raw):
    raw = _value(raw).strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    return [t.strip().strip("'\"").lower() for t in raw.split(",") if t.strip().strip("'\"")]


def parse_card(path):
    """One card file -> a dict, or raises ValueError with the reason."""
    with open(path, "rb") as f:
        data = f.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("not UTF-8 text")
    if "\x00" in text:
        raise ValueError("not a text card")
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---" or "---" not in [l.strip() for l in lines[1:]]:
        raise ValueError("no front matter (a '---' block at the top)")
    end = 1 + [l.strip() for l in lines[1:]].index("---")
    meta = {}
    for l in lines[1:end]:
        if ":" in l and not l.lstrip().startswith("#"):
            k, v = l.split(":", 1)
            meta[k.strip().lower()] = v
    cid = _value(meta.get("id", ""))
    kind = _value(meta.get("kind", "")).lower()
    if not cid:
        raise ValueError("no id")
    if kind not in KINDS:
        raise ValueError("kind %r is not one of %s" % (kind, ", ".join(KINDS)) if kind else "no kind")
    body, current = {}, None
    for l in lines[end + 1:]:
        field = next((f for f in FIELDS if l.startswith(f + ":")), None)
        if field and field not in body:
            body[field], current = l.strip(), field
        elif field or not l.strip():
            current = None
        elif current:                                # "Why it is good: one or two lines": a wrapped line joins its field
            body[current] += " " + l.strip()
    missing = [f for f in FIELDS if f not in body]
    if missing:
        raise ValueError("missing the line(s): %s" % ", ".join(missing))
    stem = os.path.splitext(path)[0]
    picture = next((stem + ext for ext in PICTURES if os.path.isfile(stem + ext)), None)
    return {"id": cid, "kind": kind, "source": _value(meta.get("source", "")) or "unknown", "tags": _tags(meta.get("tags", "")),
            "domain": _tags(meta.get("domain", "")), "card": "\n".join(body[f] for f in FIELDS), "picture": picture}


def load_library(folder):
    """All good cards of one folder (sorted by file name) and a warning line per bad one. A missing folder is empty."""
    folder = os.path.realpath(os.path.expanduser(folder))
    cards, warnings = [], []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return cards, warnings
    for name in names:
        if not name.endswith(".md") or name.startswith(".") or name.lower() == "readme.md":
            continue
        try:
            cards.append(parse_card(os.path.join(folder, name)))
        except (OSError, ValueError) as e:
            warnings.append("ghost-refs: skipped %s: %s" % (os.path.join(folder, name), e))
    return cards, warnings


def libraries():
    env = os.environ.get("GHOST_REFS", "").strip()
    found = [p for p in env.split(os.pathsep) if p.strip()] if env else []
    return found + [os.path.expanduser(OWN), BUILTIN]


def load_all():
    """Every library merged; the first library that has an id wins it."""
    seen, cards, warnings = set(), [], []
    for folder in libraries():
        got, warn = load_library(folder)
        warnings += warn
        for c in got:
            if c["id"] not in seen:
                seen.add(c["id"])
                cards.append(c)
    return cards, warnings


# ---- the person's weights
def read_weights(state):
    try:
        data = state.read_json(WEIGHTS, {})
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = {"weights": {}, "tags": {}, "recent": data.get("recent") if isinstance(data.get("recent"), list) else []}
    for key in ("weights", "tags"):
        for k, v in (data.get(key) or {}).items() if isinstance(data.get(key), dict) else ():
            if isinstance(v, (int, float)):
                out[key][str(k)] = max(-CAP, min(CAP, float(v)))
    return out


def _bump(table, key, step):
    table[key] = round(max(-CAP, min(CAP, table.get(key, 0.0) + step)), 4)


def _trim(table, keep):
    if len(table) > keep:
        for k in sorted(table, key=lambda k: (abs(table[k]), k))[:len(table) - keep]:
            del table[k]


def picked(state, project, shown, chosen, near_miss=None, cards=None):
    """Learn from one choice. chosen is an id or None (none of these)."""
    tags_of = {c["id"]: c["tags"] for c in (cards or [])}
    with state.lock():
        data = read_weights(state)
        w, tw = data["weights"], data["tags"]
        for cid in shown:
            if chosen is None:
                _bump(w, cid, NONE)
            elif cid != chosen and cid != near_miss:
                _bump(w, cid, PASSED)
        if chosen is not None:
            _bump(w, chosen, CHOSEN)
            for t in tags_of.get(chosen, ()):
                _bump(tw, t, TAG_STEP)
        if near_miss and near_miss != chosen:
            _bump(w, near_miss, NEAR)
        _trim(w, MAX_IDS)
        _trim(tw, MAX_TAGS)
        data["recent"] = (data["recent"] + [{"project": project, "shown": list(shown), "chosen": chosen, "near_miss": near_miss}])[-RECENT:]
        state.write_json(WEIGHTS, data)
    named = list(shown) + [x for x in (chosen, near_miss) if x and x not in shown]
    return {"ok": True, "weights": {cid: w.get(cid, 0.0) for cid in named}}


# ---- choosing
def _jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / float(len(a | b)) if a | b else 0.0


def _twins(a, b):
    """Near twins: they share more than half of the smaller card's tags."""
    a, b = set(a), set(b)
    return bool(a and b) and len(a & b) > TWIN * min(len(a), len(b))


def _taste(card, data):
    tags = [data["tags"].get(t, 0.0) for t in card["tags"]]
    return data["weights"].get(card["id"], 0.0) + (sum(tags) / len(tags) if tags else 0.0)


def _spread(ranked, n):
    """Take the ranked cards in order, skipping a near twin of one already taken; fill from the skipped only if short."""
    out, skipped = [], []
    for c in ranked:
        if len(out) >= n:
            break
        if any(_twins(c["tags"], o["tags"]) for o in out):
            skipped.append(c)
        else:
            out.append(c)
    return out + skipped[:max(0, n - len(out))]


def choose(cards, data, kind=None, tags=(), n=3, bolder_than=None, domains=()):
    """-> (the n cards, how many fit, the kind used, a note or None). Fit leads: the kind, then a shared domain (what the thing is
    FOR), then shared tags; the person's taste breaks ties; spread keeps them apart."""
    want = set(t.lower() for t in tags)
    want_d = set(d.lower() for d in domains)
    note = None
    if bolder_than is not None:
        base = next((c for c in cards if c["id"] == bolder_than), None)
        if base is None:
            raise KeyError("no card with id %r" % bolder_than)
        kind = base["kind"]
        pool = [c for c in cards if c["kind"] == base["kind"] and c["id"] != base["id"]]
        key = lambda c: (len(set(c["tags"]) & set(base["tags"])), _jaccard(c["tags"], base["tags"]),
                         -len(set(c["domain"]) & want_d), -_taste(c, data), c["id"])
    else:
        pool = [c for c in cards if kind is None or c["kind"] == kind]
        key = lambda c: (-len(set(c["domain"]) & want_d), -len(set(c["tags"]) & want), -_taste(c, data), c["id"])
    if want_d and pool and not any(set(c["domain"]) & want_d for c in pool):
        note = "no %s reference for %s yet; ranked by kind and tags instead" % (kind or "", ", ".join(sorted(want_d)))
        note = note.replace("no  reference", "no reference")
    ranked = sorted(pool, key=key)
    return _spread(ranked, max(0, n)), len(pool), kind, note


def public(card):
    return {k: card[k] for k in ("id", "kind", "source", "tags", "domain", "card", "picture")}


# ---- playbooks: what the best ones of a kind have in common, and the distinct schools of thought
PLAYBOOK_LINES = 60


def playbook(kind, domains=()):
    """-> (text or None, warning or None). playbooks/<kind>-<domain>.md in any library first (libraries in order, domains in the
    order given), then playbooks/<kind>.md. Cut to PLAYBOOK_LINES lines."""
    if not kind:
        return None, None
    names = ["%s-%s.md" % (kind, d.lower()) for d in domains] + ["%s.md" % kind]
    for name in names:
        for folder in libraries():
            path = os.path.join(os.path.expanduser(folder), "playbooks", name)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    lines = f.read().splitlines()
            except (OSError, UnicodeDecodeError) as e:
                return None, "ghost-refs: skipped playbook %s: %s" % (path, e)
            warn = None
            if len(lines) > PLAYBOOK_LINES:
                warn = "ghost-refs: playbook %s has %d lines; only the first %d are used" % (path, len(lines), PLAYBOOK_LINES)
                lines = lines[:PLAYBOOK_LINES]
            return "\n".join(lines) + "\n", warn
    return None, None


PREMIUM_LINES = 120


def premium():
    """-> the text of playbooks/premium.md from the first library that has it (what separates premium pages from generic AI
    output, and the tells of AI slop to remove), cut to PREMIUM_LINES lines, or None."""
    for folder in libraries():
        path = os.path.join(os.path.expanduser(folder), "playbooks", "premium.md")
        try:
            with open(path, encoding="utf-8") as f:
                return "\n".join(f.read().splitlines()[:PREMIUM_LINES]) + "\n"
        except (OSError, UnicodeDecodeError):
            continue
    return None


def coverage(cards):
    """Which kinds and domains the libraries cover, and how many cards each has."""
    kinds, domains = {}, {}
    for c in cards:
        k = kinds.setdefault(c["kind"], {"cards": 0, "domains": {}})
        k["cards"] += 1
        for d in c["domain"]:
            k["domains"][d] = k["domains"].get(d, 0) + 1
            domains[d] = domains.get(d, 0) + 1
    books = set()
    for folder in libraries():
        try:
            books.update(f[:-3] for f in os.listdir(os.path.join(os.path.expanduser(folder), "playbooks")) if f.endswith(".md"))
        except OSError:
            pass
    return {"kinds": kinds, "domains": domains, "cards": len(cards), "playbooks": sorted(books)}


def main(argv=None):
    from ghost.fork import DEFAULT_STATE, state_folder
    ap = argparse.ArgumentParser(prog="ghost-refs", description="Reference cards, so a first draft starts from bold directions.")
    sub = ap.add_subparsers(dest="command")
    ls = sub.add_parser("list", help="the n references that fit, differ from each other, and rank highest for this person")
    ls.add_argument("--project", required=True)
    ls.add_argument("--kind", choices=KINDS)
    ls.add_argument("--tags", nargs="+", default=[])
    ls.add_argument("--domain", nargs="+", default=[], help="what the thing is FOR: finance, ads, analytics, health, devtools, "
                    "ecommerce, crm, education, productivity, media, ai, other, or any lowercase word")
    ls.add_argument("--n", type=int, default=3)
    ls.add_argument("--bolder-than", dest="bolder_than", metavar="ID", help="same kind, sharing the fewest tags with this card")
    ls.add_argument("--state", help="state folder (default: GHOST_STATE, else %s)" % DEFAULT_STATE)
    pk = sub.add_parser("picked", help="learn from the reference the person chose")
    pk.add_argument("--project", required=True)
    pk.add_argument("--shown", nargs="+", required=True, metavar="ID")
    pk.add_argument("--chosen", required=True, metavar="ID|none")
    pk.add_argument("--near-miss", dest="near_miss", metavar="ID")
    pk.add_argument("--state", help="state folder (default: GHOST_STATE, else %s)" % DEFAULT_STATE)
    dm = sub.add_parser("domains", help="which kinds and domains the libraries cover, and how many cards each has")
    dm.add_argument("--state", help="not used; accepted so every command takes it")
    a = ap.parse_args(argv)
    if not a.command:
        ap.error("a command is required: list, picked or domains")
    try:
        cards, warnings = load_all()
        for w in warnings:
            sys.stderr.write(w + "\n")
        if a.command == "domains":
            sys.stdout.write(json.dumps(coverage(cards)) + "\n")
            return 0
        if not a.project.strip():
            raise ValueError("--project is required")
        state = State(state_folder(a.state))
        if a.command == "list":
            got, total, kind, note = choose(cards, read_weights(state), a.kind, a.tags, a.n, a.bolder_than, a.domain)
            book, warn = playbook(kind, a.domain)
            if warn:
                sys.stderr.write(warn + "\n")
            out = {"refs": [public(c) for c in got], "total": total, "playbook": book, "premium": premium()}
            if note:
                out["note"] = note
        else:
            chosen = None if a.chosen.strip().lower() == "none" else a.chosen.strip()
            out = picked(state, a.project, a.shown, chosen, a.near_miss, cards)
        sys.stdout.write(json.dumps(out) + "\n")         # json.dumps escapes non-ASCII, so any locale prints it
    except Exception as e:                       # nothing on stdout: an agent must not read an error as a reference
        sys.stderr.write("ghost-refs: %s: %s\n" % (type(e).__name__, e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
