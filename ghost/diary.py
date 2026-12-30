"""The diary: every pick of a project in plain words, and the second voter that reads it.   diary.vote(moment, project, state, descs, perm)

A notes file (the CLAUDE.md way) keeps one sentence per pick: the winner, first sentence only, all kinds mixed, oldest first, and it only
grows. The diary keeps more of each pick and hands the model less of the rest:
  - the question in full and the kind of thing it was about (ghost/links.py kinds)
  - what the user PICKED (the whole description) and what the user PASSED OVER (the near miss in full, the rest in one sentence each)
  - the near miss and fast or torn, from the user's mouse (ghost/signals.py through ghost/recent.reading_of)
Built at read time from what is already on disk (record.jsonl for the picks, forks.jsonl for the questions and options, see.json for the
descriptions). Nothing new is asked of the window and nothing new is stored: record.jsonl is the append-only record, this is its reading.

Bounded ("sharper, not longer"): at most KIND_CAP picks of the current kind are read in full, newest first, and only while they fit;
older ones of that kind collapse into a short written digest (one line each, oldest leave first). Then at most OTHER_MAX picks of the
nearest other kinds (most question words shared, then newest), in one line each. The whole text never passes DIARY_CHARS, however
many picks there are.

The voter: ONE model call that reads only that text and the options under random letters (predict.options_block, ghost/blind.py). It
answers a pick, a second choice and one sentence why that cites a diary entry. The fork being guessed is never in its own diary: the
row for `exclude` is skipped, and a pick only reaches record.jsonl after it is learned.
"""
import re, time

from . import blind, dials as dials_mod, links, llm, memory, recent, see

KIND_CAP = 40          # picks of the current kind kept in full, newest first
OTHER_MAX = 6          # picks of other kinds, nearest first
DIARY_CHARS = 16000    # the hard ceiling on everything the voter reads before the options
DIGEST_CHARS = 1500    # the digest of older same-kind picks
ONE_LINE = 160         # an option in one sentence is cut to this
PRUNE_AFTER = 3        # an entry that this many NEWER same-kind picks contradict moves to the archive (kept on disk, not shown)
SPLITS_MAX = 4         # at most this many split lines (dials the same-kind picks pull opposite ways on)

DIARY_SYS = (
    "You predict which option one person will pick. You get the user's diary: the user's earlier picks in this project, the ones about the SAME kind "
    "of thing as this choice first (newest first), each with what the user was asked, what the user picked, what the user passed over, the option that "
    "nearly won if the user's mouse showed one, and whether the user was fast or torn. Then a few picks about other kinds of things. Then the options, "
    "described in plain words and lettered at random (the letters say nothing about where an option sat). Use only the diary. Weigh "
    "picks of the same kind most, newer over older, and what the user passed over as much as what the user picked. Never use position as a reason. "
    "Reply with only JSON: {\"pick\": \"K\", \"second\": \"R\" or null, \"why\": \"one plain sentence that cites a diary entry, like D3\"}.")


def _flat(t):
    return " ".join((t or "").split())


def _one(t, n=ONE_LINE):
    t = _flat(t)
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    if m and len(m.group(1)) >= 20:
        t = m.group(1)
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def _full(cache, html):
    e = cache.get(see.option_key(html)) if isinstance(cache, dict) else None
    t = e.get("text") if isinstance(e, dict) else None
    return _flat(t) if t else "(no description saved)"


def entries(state, project, exclude=None):
    """Every real pick of this project, oldest first, as dicts. A real pick = a record row with a chosen option whose fork row exists.
    The row for `exclude` (the fork being guessed) is never read."""
    forks = {r.get("fork_id"): r for r in state.read_jsonl("forks.jsonl") if r.get("event") == "fork" and isinstance(r.get("options"), list)}
    cache = state.read_json("see.json", {})
    out, seen = [], set()
    for r in state.read_jsonl("record.jsonl"):
        pid = r.get("pick_id")
        f = forks.get(pid)
        if not memory.same_project(r.get("project"), project) or f is None or pid == exclude or pid in seen:
            continue
        opts = f["options"]
        n = len(opts)
        c = r.get("chosen")
        if not recent._ok_index(c, n):
            continue
        seen.add(pid)
        d = [_full(cache, h) for h in opts]
        rd = recent.reading_of(r, n)
        nm = rd.get("near_miss") if rd else None
        nm = nm if recent._ok_index(nm, n) and nm != c else None
        shown = r.get("shown_order")
        on = [i for i in shown if recent._ok_index(i, n)] if isinstance(shown, list) and shown else list(range(n))
        on = on if c in on else list(range(n))
        vecs = see.option_dials_cached(opts, state) if hasattr(state, "read_json") else None
        out.append({"pick_id": pid, "ts": f.get("ts"), "lean": _lean(vecs, c, on), "n": len(out), "question": _flat(f.get("question")) or "a choice", "kind": links.thing_of(f.get("question")),
                    "picked": d[c], "near_miss": d[nm] if nm is not None else None,
                    "passed": [d[i] for i in on if i != c and i != nm], "how": recent._how(rd) or "unknown"})
    return out


def _lean(vecs, c, on):
    """Which way the pick went on each dial, by rule: +1 = the picked option sat at least one step ABOVE every option the user passed over,
    -1 = at least one step below them all. Dials where it was not that clear are left out. {} when the options were never rated."""
    if not vecs or not all(vecs) or c is None:
        return {}
    out = {}
    for k, v in (vecs[c] or {}).items():
        lose = [vecs[i].get(k) for i in on if i != c and vecs[i] and vecs[i].get(k) is not None]
        if v is None or not lose:
            continue
        if v >= max(lose) + 1:
            out[k] = 1
        elif v <= min(lose) - 1:
            out[k] = -1
    return out


def _when(e, total):
    ago = total - e["n"]
    ts = e.get("ts")
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        day = time.strftime("%Y-%m-%d", time.localtime(ts))
    else:
        day = str(ts)[:10] if isinstance(ts, str) else ""
    return "%s%d pick%s ago" % (day + ", " if day else "", ago, "" if ago == 1 else "s")


def _contradicted(e, newer):
    """True when PRUNE_AFTER or more NEWER picks of the same kind went the opposite way on a dial this entry went one way on, and they
    are at least twice the newer picks that went the same way (a real change of mind, not a split that is still going)."""
    for k, d in e["lean"].items():
        against = sum(1 for x in newer if x["lean"].get(k) == -d)
        for_ = sum(1 for x in newer if x["lean"].get(k) == d)
        if against >= PRUNE_AFTER and against >= 2 * for_:
            return True
    return False


def _ids(nos, most=8):
    """Entry numbers, newest first, at most `most` of them named."""
    shown = ", ".join("D%d" % i for i in nos[:most])
    return shown + (" and %d more" % (len(nos) - most) if len(nos) > most else "")


def splits(numbered):
    """One line per dial the same-kind picks pull OPPOSITE ways on: the count each way and which way the newest went.
    numbered = [(D number, entry)] newest first. Never leaves two contradicting entries for the model to choose between in silence."""
    lines = []
    for k in sorted({k for _, e in numbered for k in e["lean"]}):
        up = [no for no, e in numbered if e["lean"].get(k) == 1]
        down = [no for no, e in numbered if e["lean"].get(k) == -1]
        if not up or not down:
            continue
        words = next((x for x in dials_mod.DIALS if x[0] == k), None)
        lo, hi = (words[2], words[4]) if words and len(words) > 4 else ("lower", "higher")
        label = words[1] if words else k
        newest = min(up + down)
        lines.append("- Split on %s: %d pick%s went toward %s (%s), %d toward %s (%s); the newest of them (D%d) went toward %s." % (
            label, len(up), "" if len(up) == 1 else "s", hi, _ids(up), len(down), lo, _ids(down), newest, hi if newest in up else lo))
    return sorted(lines, key=len)[:SPLITS_MAX]


def _full_entry(no, e, total=None):
    s = ['D%d. Asked: "%s" (kind: %s; %s; %s).' % (no, e["question"], e["kind"] or "unsorted", e["how"],
                                                   _when(e, total) if total is not None else "date unknown"),
         "   Picked: %s" % e["picked"]]
    if e["near_miss"]:
        s.append("   Nearly picked instead: %s" % e["near_miss"])
    if e["passed"]:
        s.append("   Passed over: %s" % " | ".join(e["passed"]))
    return "\n".join(s)


def _sentences(t):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", _flat(t)) if x.strip()]


def distinct(texts, n=ONE_LINE):
    """Each option in one line, chosen by rule: its sentence with the most words the OTHER options do not have (the shared frame, like
    the sidebar every option has, says nothing about the choice). Cut to n characters."""
    bags = [set(re.findall(r"[a-z]{3,}", (t or "").lower())) for t in texts]
    out = []
    for i, t in enumerate(texts):
        others = set.intersection(*[b for k, b in enumerate(bags) if k != i]) if len(bags) > 1 else set()
        sents = _sentences(t) or [_flat(t)]
        best = max(sents, key=lambda x: (len(set(re.findall(r"[a-z]{3,}", x.lower())) - others), -sents.index(x)))
        out.append(best if len(best) <= n else best[:n - 3].rstrip() + "...")
    return out


def _short_entry(no, e, total=None):
    lost = ([e["near_miss"]] if e["near_miss"] else []) + e["passed"]
    d = distinct([e["picked"]] + lost, 140)
    e = dict(e, picked=d[0])
    lost = d[1:]
    return 'D%d. Asked: "%s" (kind: %s; %s; %s). Picked: %s Passed over: %s' % (
        no, _one(e["question"], 200), e["kind"] or "unsorted", e["how"], _when(e, total) if total is not None else "date unknown",
        e["picked"], " | ".join(lost) or "nothing")


def _words(t):
    return {x.rstrip("s") for x in re.findall(r"[a-z]{4,}", (t or "").lower())}


class OverCap(ValueError):
    """The diary could not be brought under its cap. The voter then abstains, marked as such."""


def text(state, project, question=None, exclude=None, chars=DIARY_CHARS, winners_only=False):
    """What the diary voter reads. -> (text or "", info). Everything here is chosen by rule (same kind first, then the nearest other
    kinds by shared words); no step lets the model decide what to read.
    The cap is hard: when the same-kind picks will not fit in full, the OLDEST are condensed into the digest right there, and when the
    digest is full its oldest lines are condensed into one stated count. Nothing is cut without the text saying so."""
    es = entries(state, project, exclude)
    if winners_only:                                    # the knock-out arm: a notes file filed by kind (what the user picked, nothing else)
        es = [dict(e, near_miss=None, passed=[], how="unknown", ts=None, lean={}) for e in es]
    info = {"same": 0, "digest": 0, "other": 0, "archived": [], "splits": 0, "condensed": 0}
    if not es:
        return "", info
    total = len(es)
    kind = links.thing_of(question)
    is_same = (lambda e: e["kind"] == kind) if kind else (lambda e: recent.same_kind(question, e["question"]))
    all_same = [e for e in es if is_same(e)][::-1]                     # newest first
    live, archived = [], []
    for i, e in enumerate(all_same):                                   # the prune: it only ever removes, it never rewrites an entry
        (archived if _contradicted(e, all_same[:i]) else live).append(e)
    info["archived"] = [e["pick_id"] for e in archived]
    same, older = live[:KIND_CAP], live[KIND_CAP:]
    qw = _words(question)
    rest = [(len(qw & _words(e["question"])), i, e) for i, e in enumerate(es) if not is_same(e)]
    others = [e for _, _, e in sorted(rest, key=lambda t: (-t[0], -t[1]))[:OTHER_MAX]]
    blocks = ["THE USER'S DIARY (picks in this project before this one; %d in all). 'N picks ago' counts the user's picks since that one." % total,
              "SAME KIND OF THING AS THIS CHOICE (%s), newest first:" % (kind or "by shared words")]
    if not same:
        blocks.append("(none yet)")
    head = list(blocks)

    def assemble(k, others):
        """The whole text with the first k same-kind picks in full and the rest condensed. Every part is counted at its real length."""
        bl = list(head)
        kept = [(n + 1, e) for n, e in enumerate(same[:k])]
        bl += [_full_entry(no, e, total) for no, e in kept]
        sp = splits(kept)
        if sp:
            bl.append("WHERE THESE PICKS PULL OPPOSITE WAYS (counted, newest named; weigh the newer side more):")
            bl += sp
        spill = same[k:] + older                                      # condensed right here: the oldest same-kind picks, newest first
        gone = 0
        if spill:
            lines = ["- %s: the user picked: %s" % (_when(e, total), _one(e["picked"], 120)) for e in spill]
            while lines and len("\n".join(lines)) > DIGEST_CHARS - 120:
                lines.pop()
                gone += 1
            bl.append("OLDER PICKS OF THIS KIND, condensed (newest first):")
            bl += lines
            if gone:
                bl.append("- and %d older picks of this kind, condensed to this count." % gone)
        if archived:
            bl.append("(%d older pick%s of this kind left out: %d or more newer picks of this kind went the other way.)" % (
                len(archived), "" if len(archived) == 1 else "s", PRUNE_AFTER))
        if others:
            bl.append("NEAREST OTHER KINDS OF THINGS (at most %d):" % OTHER_MAX)
            bl += [_short_entry(len(kept) + n + 1, e, total) for n, e in enumerate(others)]
        return "\n".join(bl), {"same": len(kept), "digest": len(spill), "other": len(others), "splits": len(sp), "condensed": gone}

    k = len(same)
    out, got = assemble(k, others)
    while len(out) > chars and k > 0:                 # the hard cap: the OLDEST full entry of this kind moves into the digest
        k -= 1
        out, got = assemble(k, others)
    while len(out) > chars and others:                # still over (very long questions elsewhere): the farthest other kind leaves
        others = others[:-1]
        out, got = assemble(k, others)
    if len(out) > chars:
        raise OverCap("diary block over its cap (%d > %d)" % (len(out), chars))
    info.update(got)
    return out, info


def check(out, perm):
    j = llm.parse_json(out)
    if not isinstance(j, dict):
        raise ValueError("reply is not a JSON object")
    if blind.shown_index_of(perm, j.get("pick")) is None:
        raise ValueError("reply has no usable pick")
    if j.get("second") is not None and not isinstance(j.get("second"), str):
        raise ValueError("second must be a letter")
    if j.get("why") is not None and not isinstance(j.get("why"), str):
        raise ValueError("why must be text")


def vote(moment, project, state, descs, perm=None, winners_only=False):
    """The diary voter. -> {"pick", "second", "why", "chars"} or None (no earlier picks, or the call failed: it then simply abstains)."""
    from . import predict as predict_mod
    if not hasattr(state, "read_jsonl"):                  # no real state to read (a stand-in): the diary has nothing, it abstains
        return None
    perm = perm or blind.order_for(moment.get("pick_id"), moment["options"])
    try:
        t, info = text(state, project, moment.get("question"), exclude=moment.get("pick_id"), winners_only=winners_only)
    except OverCap:                                      # never read past the cap: it abstains, and says so
        return {"pick": None, "second": None, "why": None, "chars": None, "info": None, "abstained": True}
    except Exception:                                    # the diary could not be read: it has nothing, the brain goes on
        return None
    if not t:
        return None
    prompt = "%s\n\nTHIS CHOICE: %s\n\nOPTIONS:\n%s\n\nWhich option will the user pick?" % (
        t, _flat(moment.get("question")) or "(not given)", predict_mod.options_block(descs, perm))
    try:
        j = llm.parse_json(llm.ask(DIARY_SYS, prompt, state, "%s:%s" % ("diaryw" if winners_only else "diary", moment.get("pick_id", "")),
                                   r"\{.*\}", validate=lambda o: check(o, perm)))
    except llm.CallCapReached:
        raise
    except Exception:                                    # a bad or cut-off reply after every retry: the diary abstains for this fork
        return {"pick": None, "second": None, "why": None, "chars": len(t), "info": info, "abstained": True}
    pick = blind.shown_index_of(perm, j.get("pick"))
    second = blind.shown_index_of(perm, j.get("second"))
    return {"pick": pick, "second": second if second != pick else None, "why": predict_mod.clean_reason(j.get("why")),
            "chars": len(t), "info": info}
