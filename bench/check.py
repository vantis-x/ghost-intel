#!/usr/bin/env python3
"""Self-check of the committed forks. Prints ALL CHECKS PASS or the failures (exit 1)."""
import collections
import json
import os
import re
import sys
from html.parser import HTMLParser

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
import build
import draw

FORKS = build.OUT
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# anything that would make a page need another file or the network
OUTSIDE = re.compile(r"https?:|//[a-z]|\bsrc\s*=|\bhref\s*=|<link\b|<script\b|<iframe\b|@import|url\(", re.I)


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.tags, self.names, self.comments = [], [], collections.Counter(), [], []

    def handle_starttag(self, tag, attrs):
        self.tags[tag] += 1
        self.names += [v for k, v in attrs if k in ("class", "id", "name", "title") and v]
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.errors.append("stray </%s>" % tag)
        else:
            self.stack.pop()

    def handle_comment(self, data):
        self.comments.append(data)


def standalone_problems(text):
    """Why this text is not a complete page that opens on its own. Empty list = fine."""
    p = Page()
    p.feed(text)
    p.close()
    out = list(p.errors)
    if not text.lower().startswith("<!doctype html>"):
        out.append("no doctype")
    if p.stack:
        out.append("unclosed %s" % p.stack)
    for tag in ("html", "head", "body", "title"):
        if p.tags[tag] != 1:
            out.append("%d <%s> tags" % (p.tags[tag], tag))
    if OUTSIDE.search(text):
        out.append("points outside the file: %r" % OUTSIDE.search(text).group(0))
    leak = [v for v in p.names for values in draw.LOOKS.values() if v in values]
    if leak or p.comments:
        out.append("look name or comment inside the page: %s" % (leak or p.comments))
    return out


def run():
    bad = []
    with open(os.path.join(FORKS, "forks.json"), encoding="utf-8") as fh:
        forks = json.load(fh)["forks"]
    with open(os.path.join(FORKS, "key.json"), encoding="utf-8") as fh:
        key = json.load(fh)

    # counts
    kinds = collections.Counter(f["kind"] for f in forks)
    counts = collections.Counter(len(f["options"]) for f in forks)
    print("forks: %d" % len(forks))
    print("kinds: " + ", ".join("%s %d" % kv for kv in sorted(kinds.items())))
    print("option counts: " + ", ".join("%d options x %d forks" % kv for kv in sorted(counts.items())))
    if len(forks) != 48:
        bad.append("fork count is %d" % len(forks))
    if len({f["id"] for f in forks}) != len(forks):
        bad.append("fork ids repeat")
    if kinds != {k: 6 for k in draw.KINDS}:
        bad.append("kinds are not 8 x 6")
    if counts != {2: 16, 3: 16, 4: 16}:
        bad.append("option counts are not 16 each of 2, 3, 4")

    # disk == a fresh build (so the draw is repeatable and nothing was hand edited), and nothing extra
    expected = build.outputs()
    on_disk = {os.path.relpath(os.path.join(root, n), FORKS).replace(os.sep, "/")
               for root, _, names in os.walk(FORKS) for n in names if n != ".DS_Store"}
    if on_disk != set(expected):
        bad.append("files differ from a fresh build: missing %s, extra %s" % (
            sorted(set(expected) - on_disk), sorted(on_disk - set(expected))))
    for name in sorted(on_disk & set(expected)):
        with open(os.path.join(FORKS, name), encoding="utf-8") as fh:
            if fh.read() != expected[name]:
                bad.append("%s differs from a fresh build" % name)

    # every option opens alone; options of a fork differ on one look only
    seen_by_key, seen_by_page, pages = {}, {}, 0
    for f in forks:
        fid, k = f["id"], key[f["id"]]
        texts = []
        for name in f["options"]:
            path = os.path.join(FORKS, name)
            if not os.path.isfile(path):
                bad.append("%s missing" % name)
                continue
            with open(path, encoding="utf-8") as fh:
                texts.append(fh.read())
            pages += 1
            problems = standalone_problems(texts[-1])
            if problems:
                bad.append("%s: %s" % (name, "; ".join(problems)))
        if len(set(texts)) != len(f["options"]):
            bad.append("%s has identical or missing option pages" % fid)
        if len(set(k["values"])) != len(f["options"]) or not set(k["values"]) <= set(draw.LOOKS[k["look"]]):
            bad.append("%s values do not match its options" % fid)
        params = [build.params(k["look"], v) for v in k["values"]]
        differing = {name for P in params for name in P if P[name] != params[0][name]}
        if differing != {k["look"]}:
            bad.append("%s options differ on %s, not just %s" % (fid, sorted(differing), k["look"]))
        build.STUB = True
        rest = {build.page(f["kind"], P, f["screen"]) for P in params}
        build.STUB = False
        if len(rest) != 1:
            bad.append("%s: something outside the piece changes between options" % fid)
        # no two forks ask the same question with the same option looks, by key and by actual page text
        for seen, sig in ((seen_by_key, (f["question"], k["look"], frozenset(k["values"]))),
                          (seen_by_page, (f["question"], frozenset(texts)))):
            if sig in seen and seen[sig] != fid:
                bad.append("%s and %s are the same question with the same looks" % (seen[sig], fid))
            seen[sig] = fid
    print("option pages checked: %d" % pages)

    # the wording look must change tone, not mostly length
    worst = 0.0
    for kind in list(build.SHARED) + list(build.BY_SCREEN):
        for screen in draw.SCREENS:
            sizes = [sum(map(len, build.words(kind, {"words": tone}, screen))) for tone in draw.LOOKS["words"]]
            worst = max(worst, max(sizes) / min(sizes))
    if set(build.SHARED) | set(build.BY_SCREEN) != set(draw.KINDS) or set(build.TONES) != set(draw.LOOKS["words"]):
        bad.append("some kind or tone has no wording")
    print("longest / shortest wording of one piece: %.2f (limit 2.00)" % worst)
    if worst > 2.0:
        bad.append("wording lengths differ too much")

    # no long dashes in anything a person reads
    for root, _, names in os.walk(HERE):
        for n in names:
            if n.endswith((".html", ".md", ".json", ".py", ".txt")):
                with open(os.path.join(root, n), encoding="utf-8") as fh:
                    if chr(8212) in fh.read():
                        bad.append("long dash in %s" % n)
    return bad


if __name__ == "__main__":
    failures = run()
    print("FAIL:\n  " + "\n  ".join(failures) if failures else "ALL CHECKS PASS")
    sys.exit(1 if failures else 0)
