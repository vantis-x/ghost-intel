"""Start from the user's history as light CONTEXT, not as votes.   ghost-fork seed --project NAME [--days 100] [--repo PATH ...] [--notes FOLDER] [--dry-run]

Reads, READ ONLY, about 100 days of what the user built and how the user changed it, and writes a few short plain CONTEXT lines on the
GENERAL layer (the person everywhere), each with its source and the project it came from ("Tends to go airy on spacing: 9 of 11 UI
changes in alpha went that way."). Sources:
  1. git history of the project's repo(s): commits in the window that touch UI files. Only `git log` and `git show` are run.
     For every changed file the removed lines (BEFORE) and the added lines (AFTER) are measured on the dials with plain code rules
     (corner radius, spacing, color saturation, background lightness, type size and weight, icons and pictures, words per text).
     A change undone or redone within REDO_DAYS (a "Revert" commit, or a later commit that moves the same dial in the same file
     straight back) counts the other way. A dial whose changes mostly went one way (LINE_MIN_ITEMS, LINE_MIN_SHARE) becomes one line.
     A diff that holds anything like a key, a token, a password, an email address, money or client data is skipped whole.
  2. the user's own words about looks. By default the repo's own notes (repo_notes: CLAUDE.md, AGENTS.md, README.md and .md files
     whose names say design, brand, copy, style, look, voice, tone or ui) and the user-level CLAUDE.md; also a notes folder when one is
     given (--notes FOLDER or GHOST_NOTES). Quotes are kept word for word. ONE model call per batch of quotes says which are about looks.
     The quotes go to the user's own `claude` command, nowhere else. Chat logs are NOT read.
What history does NOT do (decided 2026-12-11; lane 8's held-out test on real repos hit 52.5%, a coin flip): it never votes. No weight,
no dial item, no change to the brain's pick, its sure number, act or ask, or how many options are shown. The context lines are read as
TEXT: on the intent page ("From your history (context)") and as background in the model's prompt (ghost/predict.py). A project's own
intent and taste come ONLY from live Ghost Intel picks. Idempotent: lines are keyed by their text, so running seed twice adds nothing.
`--forget` removes what this repo added. Nothing here knows the user's intent: every line traces to a commit or a file it read.
"""
import colorsys, datetime, hashlib, json, os, re, shutil, subprocess, tempfile, time

from . import dials as dials_mod, llm, memory
from .state import true_path

REDO_DAYS = 5                 # undone or redone within this many days = the user did not keep it
SEED_LINES_MAX = 3            # quotes from the user's own words kept per project, at most
CTX_PER_PROJECT_GIT = 3       # direction lines from one repo's code history, at most
CTX_MAX = 60                  # context lines kept on the sheet in all (the oldest non-user line leaves first)
MAX_COMMITS = 1000
MAX_DIFF_CHARS = 200000
CALL_CAP = 200
QUOTES_PER_CALL = 20
NOTES_MAX_FILES = 20          # repo notes read per repo, at most
NOTE_WORDS = {"design", "designs", "brand", "branding", "copy", "copywriting", "style", "styles", "styleguide", "look", "looks", "voice",
              "tone", "ui", "ux"}


def note_name(name):
    """Does a note's file name say it is about looks? Whole words only (split on anything not a letter or digit), so a word that
    merely starts with one of NOTE_WORDS does not count."""
    stem = name[:-3] if name.lower().endswith(".md") else name
    return any(w in NOTE_WORDS for w in re.split(r"[^a-z0-9]+", stem.lower()))
_NOTE_SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", ".next", "out", ".venv", "venv", "__pycache__", "coverage", ".cache"}
# words that only ever talk about how something looks (never build steps): "type", "copy", "light", "dark", "bold", "cards", "layout"
# and the like are left out on purpose, because a rules file uses them for other things ("type check", "copy the build output")
_LOOK = re.compile(r"\b(colou?rs?|palettes?|spacing|padding|margins?|whitespace|white space|fonts?|font sizes?|font weights?|typeface|"
                   r"typography|border radius|radius|rounded|corners?|drop shadows?|shadows?|gradients?|contrast|emoji|dark mode|"
                   r"light mode|airy|cramped|headlines?)\b", re.I)
UI_EXT = (".html", ".htm", ".css", ".scss", ".tsx", ".jsx", ".svelte", ".vue", ".swift")
# more note file names to read from the notes folder, comma separated in GHOST_NOTES_EXTRA; none by default
NOTES_EXTRA = tuple(n.strip() for n in os.environ.get("GHOST_NOTES_EXTRA", "").split(",") if n.strip())
_SKIP_PATH = re.compile(r"(^|/)(\.env|tests?/|__tests__/|[^/]*\.(test|spec|stories)\.|[^/]*(secret|credential|seed|fixture|customer|client-data|smb|password|token)[^/]*)", re.I)
_SKIP_TEXT = re.compile(r"(api[_-]?key|secret|passw|bearer\s|sk_(live|test)|eyJ[A-Za-z0-9_-]{20}|-----BEGIN|service_role|SUPABASE_|"
                        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}|\bsmb\b|stripe_|commission|payout|"
                        r"[$€£]\s?\d|\d\s?(usd|eur|gbp)\b|\b(invoices?|retainers?|revenue|mrr|arr|salary|salaries|payroll|price[ds]? at)\b)", re.I)
# money: a currency sign before a number, an amount in USD/EUR/GBP, or words about invoices, retainers, revenue, MRR/ARR or pay.
# Not every way to write money is caught (a bare "4,000" is not): a quote or a diff with any of these is dropped whole.

SEED_SYS = (
    "You read short quotes in which one person talks about how things should look or read. For each quote say: about_look (true if it is "
    "about how a design, page, text or code looks or reads; false otherwise), applies ('this' if it is about the named project, 'general' "
    "if it is about the user everywhere, 'other' if about another product or tool: the note file name says which product a note is about), dial (one scale name from the list, or null) and end (where on that "
    "scale the user wants it, a whole number 0 to 4, or null), and topic and stance (from the topic list, a few words). Never make a quote "
    "stronger than it is: if it is unclear, use null. Scales:\n%s\nTopics: %s.\n"
    "Reply with only JSON: [{\"i\": number, \"about_look\": bool, \"applies\": \"this|general|other\", \"dial\": name or null, \"end\": 0-4 or null, "
    "\"topic\": \"...\", \"stance\": \"...\"}]." % (dials_mod.rubric(), ", ".join(memory.TOPICS)))


# ---------------------------------------------------------------- plain code rules: a block of code -> a 0..4 position per dial

def _px_scale(px, cuts):
    for i, c in enumerate(cuts):
        if px <= c:
            return i
    return 4


_TW_ROUND = {"none": 0, "sm": 1, "": 1, "md": 2, "lg": 2, "xl": 3, "2xl": 3, "3xl": 4, "full": 4}
_TW_SIZE = {"xs": 0, "sm": 0.5, "base": 1, "lg": 1.5, "xl": 2, "2xl": 2.5, "3xl": 3, "4xl": 3.5, "5xl": 4, "6xl": 4, "7xl": 4, "8xl": 4, "9xl": 4}
_TW_WEIGHT = {"thin": 0, "extralight": 0, "light": 0.5, "normal": 1, "medium": 1.5, "semibold": 2.5, "bold": 3, "extrabold": 3.5, "black": 4}
_NEUTRAL = {"gray", "grey", "slate", "zinc", "neutral", "stone", "white", "black"}


def _hex_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return None
    try:
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return None


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def m_roundness(t):
    v = [_px_scale(float(x), (0, 4, 10, 20)) for x in re.findall(r"border-radius:\s*(\d+(?:\.\d+)?)px", t)]
    v += [4 for _ in re.findall(r"border-radius:\s*(?:50%|9999px)", t)]
    v += [_TW_ROUND[m] for m in re.findall(r"\brounded(?:-[trbl]{1,2})?(?:-(none|sm|md|lg|xl|2xl|3xl|full))?\b", t)]
    return _avg(v)


def m_roominess(t):
    v = [_px_scale(float(x), (4, 8, 16, 32)) for x in re.findall(r"(?:padding|margin|gap)(?:-\w+)?:\s*(\d+(?:\.\d+)?)px", t)]
    v += [_px_scale(float(x) * 4, (4, 8, 16, 32)) for x in re.findall(r"\b(?:p|px|py|pt|pb|pl|pr|m|mx|my|mt|mb|gap|gap-x|gap-y|space-x|space-y)-(\d+(?:\.5)?)\b", t)]
    return _avg(v)


def m_color(t):
    v = []
    for h in re.findall(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", t):
        rgb = _hex_rgb(h)
        if rgb:
            _, l, s = colorsys.rgb_to_hls(*rgb)
            v.append(round(4 * s * (1 - abs(2 * l - 1))))           # chroma: grey, near white and near black are quiet
    for name, shade in re.findall(r"\b(?:bg|text|border|from|to|via|ring|fill|stroke)-([a-z]+)-(\d{2,3})\b", t):
        if name in _NEUTRAL:
            v.append(0)
        else:
            sh = int(shade)
            v.append(4 if 400 <= sh <= 600 else 3 if sh in (300, 700) else 2 if sh in (200, 800) else 1)
    return _avg(v)


def m_lightness(t):
    v = []
    for h in re.findall(r"background(?:-color)?:\s*#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b", t):
        rgb = _hex_rgb(h)
        if rgb:
            v.append(round(4 * (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2])))
    v += [4 for _ in re.findall(r"\bbg-white\b", t)] + [0 for _ in re.findall(r"\bbg-black\b", t)]
    v += [max(0, min(4, round(4 - int(s) / 237.5))) for s in re.findall(r"\bbg-(?:gray|slate|zinc|neutral|stone)-(\d{2,3})\b", t)]
    return _avg(v)


def m_emphasis(t):
    v = [max(0, min(4, (int(w) - 300) / 150.0)) for w in re.findall(r"font-weight:\s*([1-9]00)", t)]
    v += [_px_scale(float(x), (12, 16, 24, 40)) for x in re.findall(r"font-size:\s*(\d+(?:\.\d+)?)px", t)]
    v += [_TW_SIZE[x] for x in re.findall(r"\btext-(xs|sm|base|lg|xl|[2-9]xl)\b", t)]
    v += [_TW_WEIGHT[x] for x in re.findall(r"\bfont-(thin|extralight|light|normal|medium|semibold|bold|extrabold|black)\b", t)]
    return _avg(v)


def m_decoration(t):
    n = len(re.findall(r"<svg\b|<img\b|<Image\b|\b\w*Icon\b|lucide|<Avatar\b|<Badge\b|\bbadge\b|\bavatar\b", t))
    n += len(re.findall("[\U0001F300-\U0001FAFF]", t))
    return None if not t.strip() else float(_px_scale(n, (0, 1, 3, 6)))


def m_length(t):
    texts = [s for s in re.findall(r">\s*([^<>{}\n]{3,})\s*<", t) if len(s.split()) >= 2]
    texts += [s for s in re.findall(r"[\"']([A-Z][^\"'\n]{8,})[\"']", t) if len(s.split()) >= 2]
    if not texts:
        return None
    words = _avg([len(s.split()) for s in texts])
    return float(_px_scale(words, (3, 8, 20, 45)))


MEASURES = {"roundness": m_roundness, "roominess": m_roominess, "color": m_color, "lightness": m_lightness,
            "emphasis": m_emphasis, "decoration": m_decoration, "length": m_length}
DIAL_TOPIC = {"roundness": ("corners", "square", "round"), "roominess": ("spacing", "tight", "airy"), "color": ("color", "muted", "bright"),
              "lightness": ("background", "dark", "light"), "emphasis": ("type_weight", "quiet", "bold"),
              "decoration": ("imagery", "plain", "decorated"), "length": ("copy_length", "short", "long")}
GROWTH_DIALS = ("decoration", "emphasis")   # building MORE adds icons and headings, so code history cannot tell intent from growth here:
                                             # these stay weak dial evidence and never become a starting line
LINE_MIN_ITEMS = 5            # a starting line from code history needs at least this many changes on its dial ...
LINE_MIN_SHARE = 0.75         # ... and this share of them moving the same way (kept changes, plus undone ones counted the other way)
VERB = {"roundness": "corners", "roominess": "spacing", "color": "color loudness", "lightness": "background lightness",
        "emphasis": "type size and weight", "decoration": "icons and pictures", "length": "words per text"}


# ---------------------------------------------------------------- git, read only

GIT_OFF = ("core.fsmonitor=false", "core.hooksPath=/dev/null", "core.pager=cat", "log.showSignature=false")


def git_argv(repo, *args):
    """The one place a git command line is built. Only `log` and `show` are ever run (read only), and with every program the repo's
    own config could name switched off: pager, external diff, textconv, fsmonitor, hooks, signature check."""
    assert args and args[0] in ("log", "show"), args
    off = [x for key in GIT_OFF for x in ("-c", key)]
    return ["git", "-C", repo, "--no-pager"] + off + [args[0], "--no-ext-diff", "--no-textconv"] + list(args[1:])


def git_env(env=None):
    """The environment for git_argv: no fetch of missing objects (a repo's remote can name a program) and no prompt."""
    return dict(os.environ if env is None else env, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="none", GIT_TERMINAL_PROMPT="0")


def _git(repo, *args):
    p = subprocess.run(git_argv(repo, *args), capture_output=True, text=True, errors="replace", timeout=120, env=git_env())
    if p.returncode != 0:
        raise RuntimeError("git %s failed in %s: %s" % (args[0], repo, (p.stderr or "")[:200]))
    return p.stdout


def repo_key(repo):
    """One id for a git repo, the same for every worktree of it: a short hash of its shared git folder (a worktree's `.git` file
    points to <main>/.git/worktrees/<name>, whose `commondir` leads back to <main>/.git). Plain file reads, no git command."""
    repo = true_path(repo)
    g = os.path.join(repo, ".git")
    common = g
    try:
        if os.path.isfile(g):
            with open(g) as f:
                first = f.read().strip()
            if first.startswith("gitdir:"):
                gitdir = os.path.normpath(os.path.join(repo, first[len("gitdir:"):].strip()))
                common = gitdir
                cd = os.path.join(gitdir, "commondir")
                if os.path.isfile(cd):
                    with open(cd) as f:
                        common = os.path.normpath(os.path.join(gitdir, f.read().strip()))
    except OSError:
        pass
    return hashlib.sha1(os.path.realpath(common).encode()).hexdigest()[:12]


def _split_files(diff):
    """{path: (removed text, added text)} from a unified diff."""
    out, cur = {}, None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(.+?) b/(.+)$", line)
            cur = m.group(2) if m else None
            if cur:
                out[cur] = ([], [])
        elif cur and line.startswith("-") and not line.startswith("---"):
            out[cur][0].append(line[1:])
        elif cur and line.startswith("+") and not line.startswith("+++"):
            out[cur][1].append(line[1:])
    return {k: ("\n".join(a), "\n".join(b)) for k, (a, b) in out.items()}


def git_items(repo, days, now=None, since=None, until=None):
    """-> (items, counts). item = {dial, before, after, kept, src, file, date, ts, id}. Read only. since / until (unix times) set the
    window instead of `days`."""
    now = now or time.time()
    window = ["--since=@%d" % since] if since is not None else ["--since=%d days ago" % days]
    window += ["--until=@%d" % until] if until is not None else []
    log = _git(repo, "log", *window, "--no-merges", "--format=%H\x1f%ct\x1f%s", "--", *["*" + e for e in UI_EXT])
    commits = [l.split("\x1f") for l in log.splitlines() if l.count("\x1f") == 2][:MAX_COMMITS]
    counts = {"commits": len(commits), "skipped_private": 0, "reverts": 0, "redone": 0}
    reverted_subjects = set()
    for sha, ts, subj in commits:
        m = re.match(r'Revert "(.+)"', subj)
        if m:
            reverted_subjects.add(m.group(1))
            counts["reverts"] += 1
    items = []
    for k, (sha, ts, subj) in enumerate(reversed(commits)):                 # oldest first: k breaks ties between commits in the same second
        if subj.startswith("Revert "):
            continue
        diff = _git(repo, "show", "--format=", "--unified=0", "--no-color", sha, "--", *["*" + e for e in UI_EXT])
        if len(diff) > MAX_DIFF_CHARS:
            continue
        if _SKIP_TEXT.search(diff):
            counts["skipped_private"] += 1
            continue
        date = datetime.date.fromtimestamp(int(ts)).isoformat()
        for path, (before, after) in _split_files(diff).items():
            if _SKIP_PATH.search(path) or not before.strip() or not after.strip():
                continue
            for dial, fn in MEASURES.items():
                b, a = fn(before), fn(after)
                if b is None or a is None or round(b) == round(a):
                    continue
                items.append({"dial": dial, "before": int(round(b)), "after": int(round(a)), "kept": subj not in reverted_subjects,
                              "src": sha[:10], "file": path, "date": date, "ts": int(ts), "k": k,
                              "id": "seed:%s:%s" % (sha[:10], hashlib.sha1(path.encode()).hexdigest()[:8])})   # no dial in it: one change that moved 3 dials is ONE pick
    # redone within REDO_DAYS: a later change in the same file moves the same dial straight back -> the earlier one was not kept
    by = {}
    for it in sorted(items, key=lambda x: (x["ts"], x["k"])):
        by.setdefault((it["file"], it["dial"]), []).append(it)
    for seq in by.values():
        for i, it in enumerate(seq):
            for later in seq[i + 1:]:
                if later["ts"] - it["ts"] > REDO_DAYS * 86400:
                    break
                if later["before"] == it["after"] and later["after"] == it["before"] and it["kept"]:
                    it["kept"] = False
                    counts["redone"] += 1
                    break
    return items, counts


# ---------------------------------------------------------------- the user's own words

def notes_folder(notes_dir=None):
    """The notes folder asked for: the argument, else GHOST_NOTES, else None. There is no default folder."""
    got = notes_dir or os.environ.get("GHOST_NOTES")
    return os.path.expanduser(got) if got else None


def take_notes_flag(argv):
    """Turn `--notes FOLDER` (or `--notes=FOLDER`) into GHOST_NOTES and return the other arguments. bin/ghost-fork calls this
    for `seed`, because the seed parser in ghost/fork.py does not know the flag."""
    rest, it = [], iter(argv)
    for a in it:
        if a == "--notes" or a.startswith("--notes="):
            value = next(it, "") if a == "--notes" else a[len("--notes="):]
            if not value or value.startswith("-"):
                raise ValueError("--notes needs a folder")
            os.environ["GHOST_NOTES"] = true_path(os.path.expanduser(value))
        else:
            rest.append(a)
    return rest


def note_files(notes_dir=None):
    notes_dir = notes_folder(notes_dir)
    if not notes_dir or not os.path.isdir(notes_dir):
        return []
    out = []
    for f in sorted(os.listdir(notes_dir)):
        low = f.lower()
        if not low.endswith(".md"):
            continue
        if note_name(f) or f in NOTES_EXTRA:
            out.append(os.path.join(notes_dir, f))
    return out


def repo_notes(repo, max_files=NOTES_MAX_FILES):
    """The repo's own notes, read by default: CLAUDE.md, AGENTS.md and README.md at the top (and .claude/CLAUDE.md), then .md files up
    to 3 folders down whose names say design, brand, copy, style, look, voice, tone or ui. Never a file or folder the private-data rule
    skips (secrets, credentials, client data, tests), never node_modules, build output or .git."""
    repo = true_path(repo)
    out = [os.path.join(repo, n) for n in ("CLAUDE.md", "AGENTS.md", "README.md", os.path.join(".claude", "CLAUDE.md"))
           if os.path.isfile(os.path.join(repo, n))]
    for root, dirs, files in os.walk(repo):
        rel = os.path.relpath(root, repo)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = sorted(d for d in dirs if d not in _NOTE_SKIP_DIRS and not d.startswith(".") and depth < 3
                         and not _SKIP_PATH.search((d if rel == "." else os.path.join(rel, d)) + "/"))
        for f in sorted(files):
            path = os.path.join(root, f)
            if f.lower().endswith(".md") and note_name(f) and path not in out \
                    and not _SKIP_PATH.search(os.path.relpath(path, repo)):
                out.append(path)
    return out[:max_files]


def _list_items(text):
    """List items in a rules file that talk about looks (_LOOK words), word for word: only the list marker and bold marks are taken off."""
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(.*)$", line)
        if not m:
            continue
        t = m.group(1).replace("**", "").strip()
        if 4 <= len(t.split()) <= 45 and _LOOK.search(t) and not re.search(r"[`|<>\[\]]", t):
            out.append(t)
    return out


def quotes(paths, limit=60, list_items_from=()):
    """Word-for-word quotes (4+ words inside quote marks) with their file and date, and from the files in list_items_from also the
    list items about looks (_list_items). Nothing is reworded. A file whose name or text the private-data rule matches is skipped whole
    for its list items; a quote with anything private in it is never kept."""
    out, seen = [], set()
    for p in paths:
        if "smb" in os.path.basename(p).lower() or _SKIP_PATH.search(os.path.basename(p)):
            continue
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        date = datetime.date.fromtimestamp(os.path.getmtime(p)).isoformat()
        text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)        # the note's own header is not the user's words
        found = [(q[0] or q[1]).strip() for q in re.findall(r'"([^"\n]{12,300})"|“([^”\n]{12,300})”', text)]
        if p in list_items_from:
            found += _list_items(text)
        for q in found:
            if len(q.split()) < 4 or q in seen or _SKIP_TEXT.search(q) or re.search(r"[`*#|]", q):   # markdown inside = text BETWEEN two quotes
                continue
            seen.add(q)
            out.append({"quote": q, "src": p, "date": date})
    return out[:limit]


def _parse_list(text):
    """The reply as a JSON list (llm.parse_json would return the first object INSIDE the list)."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.S)
    i, j = t.find("["), t.rfind("]")
    got = json.loads(t[i:j + 1]) if i != -1 and j > i else None
    if not isinstance(got, list):
        raise ValueError("reply is not a JSON list")
    return got


def other_project(path, project):
    """True when the note's file name names a DIFFERENT project (project-<name>-...): its words are about that product, never this one.
    A plain rule, so it does not depend on the model reading the file name right."""
    m = re.match(r"project-([a-z0-9]+)-", os.path.basename(path).lower())
    return bool(m) and m.group(1) != memory.plain_letters(project)


def read_quotes(qs, project, state):
    """The model calls (one per QUOTES_PER_CALL quotes). -> [(quote, verdict)] for quotes it says are about looks and fit this project."""
    qs = [q for q in qs if not other_project(q["src"], project)]
    out = []
    for k in range(0, len(qs), QUOTES_PER_CALL):
        batch = qs[k:k + QUOTES_PER_CALL]
        prompt = "PROJECT: %s\n\n%s" % (project, "\n".join("%d. (note file: %s) \"%s\"" % (i, os.path.basename(q["src"]), q["quote"])
                                                         for i, q in enumerate(batch)))
        try:
            got = _parse_list(llm.ask(SEED_SYS, prompt, state, "seed:%s:%d" % (project, k), r"\[", validate=_parse_list))
        except llm.CallCapReached:
            break                                    # the cap is the cap: the rest of the quotes are left unread, and the summary says how many calls ran
        except Exception:
            continue
        for v in got if isinstance(got, list) else []:
            if not isinstance(v, dict) or not isinstance(v.get("i"), int) or not 0 <= v["i"] < len(batch):
                continue
            if v.get("about_look") is True and v.get("applies") in ("this", "general"):
                out.append((batch[v["i"]], v))
    return out


# ---------------------------------------------------------------- into the general layer, as context lines

def _ctx(kind, text, src, project, date, ts):
    """One context line. id = a hash of the text, so the same line is never stored twice."""
    return {"id": "ctx:%s" % hashlib.sha1(("%s\x1f%s" % (memory.safe_name(project), text)).encode()).hexdigest()[:12], "text": text, "kind": kind, "src": src,
            "project": project, "date": date, "ts": int(ts)}


def build(project, repos, days, state, notes_dir=None, now=None, repo_md=True):
    """Every context line the seed would add, without writing: (lines, counts). No dial item, no weight."""
    items, counts = [], {"commits": 0, "skipped_private": 0, "reverts": 0, "redone": 0}
    for repo in repos:
        its, c = git_items(repo, days, now)
        items += its
        for k in counts:
            counts[k] += c[k]
    lines = history_lines(items, project)
    own = [p for r in repos for p in repo_notes(r)] if repo_md else []
    qs = quotes(note_files(notes_dir) + own, list_items_from=set(own))
    counts["quotes"] = len(qs)
    counts["note_files"] = len(set(q["src"] for q in qs))
    n = 0
    for q, v in read_quotes(qs, project, state) if qs else []:
        text = 'From your notes: "%s"' % q["quote"]
        if n >= SEED_LINES_MAX or memory.norm_topic(v.get("topic")) == "other" or len(text) > memory.LINE_MAX_CHARS:
            continue                                 # word for word or not at all: a quote too long for one line is left out, never cut
        lines.append(_ctx("notes", text, q["src"], project, q["date"], time.mktime(time.strptime(q["date"], "%Y-%m-%d"))))
        n += 1
    counts["model_calls"] = llm.calls_made
    return lines, counts


def history_lines(items, project):
    """The context lines read from code history: one plain counted line per dial whose changes mostly went one way (a change that was
    undone counts the other way). Each says only what the commits show (how many, which way) and where it came from. The dials where
    building MORE adds icons and headings (GROWTH_DIALS) are left out: code history cannot tell intent from growth there."""
    out, by = [], {}
    for it in items:
        if it["dial"] not in DIAL_TOPIC or it["dial"] in GROWTH_DIALS:
            continue
        up = (it["after"] > it["before"]) == it["kept"]          # which way the user really went
        by.setdefault(it["dial"], []).append((up, it))
    for dial, rows in sorted(by.items(), key=lambda kv: -len(kv[1])):
        if len(rows) < LINE_MIN_ITEMS:
            continue
        ups = sum(1 for u, _ in rows if u)
        share = max(ups, len(rows) - ups) / len(rows)
        if share < LINE_MIN_SHARE:
            continue
        _, low, high = DIAL_TOPIC[dial]
        way = high if ups > len(rows) - ups else low
        newest = max((it for _, it in rows), key=lambda x: x["ts"])
        out.append(_ctx("git", "Tends to go %s on %s: %d of %d UI changes in %s went that way." % (
            way, VERB[dial], max(ups, len(rows) - ups), len(rows), project), "git %s" % newest["src"], project, newest["date"], newest["ts"]))
    return out[:CTX_PER_PROJECT_GIT]


def forgotten(state, project):
    rec = read_record(state, project)
    return isinstance(rec, dict) and rec.get("status") == "forgotten"


def apply(project, lines, state, respect_forget=False):
    """Write context lines onto the sheet (the general layer). Nothing goes on the project's lean or on any dial. Running it twice adds
    nothing (a line is keyed by its text). respect_forget (the automatic seed): if the user forgot this project while the seed was
    reading, write nothing. The record is read under the same state lock forget() holds, so the two can never interleave. -> lines added."""
    with state.lock():
        if respect_forget and forgotten(state, project):
            return 0
        sh = memory.sheet(state)
        have = {c.get("id") for c in sh.ctx}
        added = 0
        for l in lines:
            if l["id"] in have:
                continue
            sh.ctx.append(dict(l))
            have.add(l["id"])
            added += 1
        if len(sh.ctx) > CTX_MAX:                       # the oldest leave first; the user's own rules file never does
            keep_user = [c for c in sh.ctx if c.get("kind") == "user"]
            rest = sorted((c for c in sh.ctx if c.get("kind") != "user"), key=lambda c: -int(c.get("ts") or 0))
            sh.ctx = keep_user + rest[:max(0, CTX_MAX - len(keep_user))]
        if added:
            sh.save()
        return added


def summary(project, lines, counts, dry_run):
    """What it now knows as context, in plain words, each with its source."""
    out = []
    if dry_run:
        out.append("PRACTICE, NOT A RESULT")
        out.append("Dry run: nothing was written.")
    out.append("History seed for project %s: %d commits read, %d skipped (private data), %d reverts, %d redone within %d days, %d quotes, "
               "%d model calls used (cap %d), quotes from %d note files." % (
                   project, counts["commits"], counts["skipped_private"], counts["reverts"], counts["redone"], REDO_DAYS,
                   counts.get("quotes", 0), counts.get("model_calls", 0), counts.get("call_cap", CALL_CAP), counts.get("note_files", 0)))
    for l in lines:
        out.append("- Context (%s, %s): %s" % (os.path.basename(l["src"]) if "/" in l["src"] else l["src"], l["date"], l["text"]))
    if not lines:
        out.append("- Nothing in this history says anything plain about looks: no context lines.")
    out.append("This is context only, on the general layer: it is shown on the intent page under \"From your history (context)\" and read by "
               "the model as background. It never changes a pick, how sure the brain is, whether it acts or asks, or how many options are "
               "shown: this project's own intent comes only from live Ghost Intel picks. Undo: ghost-fork seed --project %s --forget." % project)
    return "\n".join(out)


def run(project, repos, days, state, dry_run=False, notes_dir=None, max_calls=CALL_CAP, repo_md=True, respect_forget=False):
    for r in repos:
        if not os.path.isdir(os.path.join(r, ".git")) and not os.path.isfile(os.path.join(r, ".git")):
            raise ValueError("not a git repo: %s" % r)
    notes_dir = notes_folder(notes_dir)
    if notes_dir and not os.path.isdir(notes_dir):
        raise ValueError("notes folder not found: %s" % notes_dir)
    saved_cap, saved_made = llm.call_cap, llm.calls_made
    llm.call_cap, llm.calls_made = min(CALL_CAP, max_calls), 0
    tmp = None
    try:
        work = state
        if dry_run:                                   # the model's answers would be cached in the state: use a throwaway one instead
            from .state import State
            tmp = tempfile.mkdtemp(prefix="ghost-seed-dry-")
            work = State(os.path.join(tmp, "ghost_state"))
        lines, counts = build(project, repos, days, work, notes_dir, repo_md=repo_md)
        counts["call_cap"] = llm.call_cap
        if not dry_run:
            counts["added"] = apply(project, lines, state, respect_forget=respect_forget)
        return summary(project, lines, counts, dry_run), counts
    finally:
        llm.call_cap, llm.calls_made = saved_cap, saved_made
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- the user-level notes

USER = "(user notes)"         # the project name on a context line that came from the user-level CLAUDE.md


def user_notes_paths():
    """The user-level rules file: CLAUDE.md in CLAUDE_CONFIG_DIR, else in ~/.claude. Read as the general layer."""
    base = os.environ.get("CLAUDE_CONFIG_DIR", "").strip() or os.path.join(os.path.expanduser("~"), ".claude")
    p = os.path.join(os.path.expanduser(base), "CLAUDE.md")
    return [p] if os.path.isfile(p) else []


def seed_user_notes(state, paths=None, now=None):
    """The user's own words about looks in their user-level CLAUDE.md, as context lines on the general layer (word for word; the model
    calls count against the caller's cap). -> number of lines added. Idempotent (keyed by the text)."""
    paths = user_notes_paths() if paths is None else paths
    qs = quotes(paths, list_items_from=set(paths))
    if not qs:
        return 0
    got = read_quotes(qs, "(every project: the user's own rules file)", state)
    lines = []
    for q, v in got:
        text = 'From your notes: "%s"' % q["quote"]
        if len(text) <= memory.LINE_MAX_CHARS and len(lines) < SEED_LINES_MAX * 2:
            lines.append(_ctx("user", text, q["src"], USER, q["date"], time.mktime(time.strptime(q["date"], "%Y-%m-%d"))))
    return apply(USER, lines, state)


# ---------------------------------------------------------------- state written before lane 10

MIGRATED = "_migrated-lane10"     # <state>/seeds/_migrated-lane10.json: the one-time move below has run


def migrate_once(state):
    """Lane 8 put history on the dials (a `seed` bucket on every lean and on the sheet) and wrote "From history" / "From your notes"
    lines onto each project's lean. Lane 10 keeps history out of both. Once, by itself, with no model call:
      - every lean line marked from_history moves to the sheet as a context line (same words, same source, the project it came from);
        it leaves the lean (archived with the reason), so a project's lean holds only what live picks made;
      - the old dial items are dropped (they were votes, and the quote items never kept their words);
      - when the old general layer held user-level notes, the answer says so (redo_user_notes) and the caller reads that file again.
    -> None when it had already run, else {lines, dropped_items, projects, redo_user_notes}."""
    memory.require_keys(state)
    marker = os.path.join(SEEDS, MIGRATED + ".json")
    if state.read_json(marker, None) is not None:
        return None
    res = {"lines": 0, "dropped_items": 0, "projects": 0, "redo_user_notes": False}
    if memory._migrating:                                   # we are inside the move already (its own loads must not start it again)
        return None
    memory._migrating = True
    try:
        return _migrate(state, marker, res)
    finally:
        memory._migrating = False


def _migrate(state, marker, res):
    with state.lock():
        if state.read_json(marker, None) is not None:
            return None
        sh = memory.sheet(state)
        have = {c.get("id") for c in sh.ctx}
        names = memory.known_names(state)                   # a hashed key is not a name: its lines are tagged with the project's name
        folder = state.path("lean")
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if not f.endswith(".json"):
                continue
            ln = memory.lean_at(state, f[:-5])
            old = [l for l in ln.lines if l.get("from_history")]
            if not old and not ln._legacy:
                continue
            for l in old:
                text = memory.as_text(l.get("text"))
                src = str(l.get("source") or "")
                c = _ctx("notes" if text.startswith("From your notes") else "git", text, src, names.get(f[:-5], [f[:-5]])[0] if "~" in f else f[:-5], str(l.get("date") or ""),
                         _date_ts(l.get("date")))
                if c["id"] not in have:
                    sh.ctx.append(c)
                    have.add(c["id"])
                    res["lines"] += 1
                ln._archive(l, "moved to the general history context (lane 10): history is context, not this project's intent")
                ln.lines.remove(l)
            res["dropped_items"] += sum(len(v) for v in (ln._legacy.get("seed") or {}).values())
            ln._legacy = {}
            ln.save()
            ln.flush()
            res["projects"] += 1
        old_gen = sh._legacy.get("seed") or {}
        res["dropped_items"] += sum(len(v) for v in old_gen.values())
        res["redo_user_notes"] = any(o.get("gp") == USER for rows in old_gen.values() for o in rows)
        sh._legacy = {}
        sh.save()
        state.write_json(marker, dict(res, at=int(time.time())))
    return res


def user_notes_pending(state):
    """True when the move above found the old general layer had user-level notes and they have not been read again yet."""
    m = state.read_json(os.path.join(SEEDS, MIGRATED + ".json"), None)
    return isinstance(m, dict) and bool(m.get("redo_user_notes")) and not m.get("user_notes_done")


def user_notes_done(state):
    m = state.read_json(os.path.join(SEEDS, MIGRATED + ".json"), None)
    if isinstance(m, dict):
        state.write_json(os.path.join(SEEDS, MIGRATED + ".json"), dict(m, user_notes_done=True))


def _date_ts(date):
    try:
        return time.mktime(time.strptime(str(date), "%Y-%m-%d"))
    except (ValueError, OverflowError):
        return 0


# ---------------------------------------------------------------- the record, and undo

SEEDS = "seeds"               # <state>/seeds/<project>.json: the record that a project was seeded (or skipped, or forgotten)


def record_path(state, project):
    return state.path(memory.project_rel(state, SEEDS, project))


def read_record(state, project):
    return state.read_json(os.path.relpath(record_path(state, project), state.root), None)


def write_record(state, project, rec):
    state.write_json(os.path.relpath(record_path(state, project), state.root), dict(rec, project=project, at=int(time.time())))


def records(state):
    memory.require_keys(state)
    folder = state.path(SEEDS)
    out = []
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if f.endswith(".json"):
            r = state.read_json(os.path.join(SEEDS, f), None)
            if isinstance(r, dict) and (not f.startswith("_") or f[:-5] == memory.safe_name(r.get("project"))):
                out.append(r)
    return out


def seeded_sibling(state, rk, project=None):
    """-> (project, status) for this same repo (another worktree or folder of it) already seeded, else already FORGOTTEN, else
    (None, None). A seeded one wins: a repo the user seeded again by hand after a forget is seeded."""
    got = {}
    for r in records(state):
        if r.get("repo_key") == rk and not memory.same_project(r.get("project"), project) and r.get("status") in ("seeded", "forgotten"):
            got.setdefault(r["status"], r.get("project"))
    for st in ("seeded", "forgotten"):
        if st in got:
            return got[st], st
    return None, None


def forget(project, state):
    """Remove everything the seed added for this project's REPO: its context lines on the general layer, of this project and of every
    other worktree or folder recorded for the same repo (and any lane 8 leftovers on their leans). Every one of those records then says
    "forgotten", and so does any worktree of that repo opened later (ghost/autoseed.py), so the automatic seed never puts it back, and a
    forgotten project reads no history context at all; running `ghost-fork seed` by hand still can. Live picks are never touched. -> text."""
    rec = read_record(state, project) or {}
    rk = rec.get("repo_key")
    names = [project] + sorted({r["project"] for r in records(state) if rk and r.get("repo_key") == rk and not memory.same_project(r.get("project"), project)})
    n_ctx = n_lean = 0
    with state.lock():
        sh = memory.sheet(state)
        before = len(sh.ctx)
        sh.ctx = [c for c in sh.ctx if not memory.among(c.get("project"), names) or c.get("kind") == "user"]
        n_ctx = before - len(sh.ctx)
        sh.save()
        for name in names:
            ln = memory.lean(state, name)
            gone = [l for l in ln.lines if l.get("from_history")]
            for l in gone:
                ln._archive(l, "forgotten: the user removed what the history seed learned")
                ln.lines.remove(l)
            n_lean += len(gone) + sum(len(v) for v in (ln._legacy.get("seed") or {}).values())
            ln._legacy = {}
            ln.save()
            ln.flush()
            write_record(state, name, dict({"status": "forgotten", "forgotten_from": project}, **({"repo_key": rk} if rk else {})))
    also = names[1:]
    return ("Forgot the history seed for project %s%s: %d history context lines removed from the general layer%s. "
            "Live picks are untouched. The automatic seed will not run for this repo again, in any worktree; `ghost-fork seed --project %s` "
            "runs it by hand." % (project, (" and the same repo's %s" % ", ".join(also)) if also else "", n_ctx,
                                  (" (and %d leftovers from the older seed on the project lean)" % n_lean) if n_lean else "", project))
