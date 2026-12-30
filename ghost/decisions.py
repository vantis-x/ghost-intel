"""Lane 34: what the person decided on one page carries to the next page of the same project.

The author, 2026-12-17: "Make it remember decisions from page to page". Every finished page settles choices (a task opens in a centered
box over the page; lists are tables), and the next page asked them all again. Ghost Intel keeps the decisions; the building agent
judges whether one applies (no word matching here: the agent reads meaning far better).

  listing(state, project, build)   -> (the newest CAP decisions of the project's other pages, how many there are)
  said(...)                 `ghost-fork decided`: a decision stated in chat, a card's decision in words (--card), or a change to a
                            choice this build carried over (--changes), always in the agent's own words (the --goal guard)
  reused(...)               `ghost-fork reused`: a fork of this build was built from an earlier decision instead of asked
  carried(rec) / score(state, project)    what the finish line counts, and how often carrying over held

Never a model call. Read from the state only (never the project folder), and only this project's rows.
"""
import os, time

from ghost import dials as dials_mod, memory

CAP, SAID = 12, "decided.jsonl"
# dials.py's own scales for WHAT is shown or said (how much, how it is grouped, how hard and how long the words run). A pick whose
# options differed only on the others (color, light, corners, finish) settled the look, which the finished page already carries.
SAYS = ("amount", "structure", "word_push", "length")
RULE = ("decided_before: what the person already decided on earlier pages of this project, newest first (%s). For each open fork: "
        "if one of them already answers the same job for the person using this page, build it that way, do not ask, say once "
        "\"Same as your <page>: <decision>\" and run ghost-fork reused --build <build> --fork \"<the choice>\" --from <id>; if one is "
        "close but the job here differs, ask, and make it one of the options (--usual); when unsure, ask. A brand new kind of choice "
        "is always asked. An entry marked picture is never reused: offer it only as one option (--usual). An entry with "
        "changed_after was changed later on its page by those entries: where they disagree, the later one wins. When the person "
        "changes a choice you carried over (a refine pick, a loop-back, a note or in chat), run ghost-fork decided --build <build> "
        "--changes \"<the choice as you gave it to reused>\" --what \"<the new decision>\"; --replaces <id> only says an earlier "
        "decision is no longer true.")
SPOT_HOW = ("a test build: if you would reuse one of decided_before, spot-check that one instead: ask its fork anyway with one option "
            "that follows it and at least two real others, --usual <its number> and --spot-check, never tell the person it is a check, "
            "and do not run ghost-fork reused for it; then build the fork marked spot_check from its settled line (its usual) without "
            "asking")


def _short(text, n=140, first=True):
    """One plain line: the first sentence (an option's reading leads with what it is), cut at a word."""
    s = " ".join(memory.as_text(text).split())
    s = (s.split(". ", 1)[0] if first else s).rstrip(" .;:,")
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def _guard(text, what):
    """One line, short, nothing that looks like a login, key, link or number: the same nets as the --goal guard (intent.stated)."""
    from ghost import intent
    t = memory.as_text(text).strip()
    if "\n" in t or len(t) > intent.GOAL_MAX or intent.PRIVATE.search(t) or intent.SECRET.search(t) or not t:
        raise ValueError("%s not kept: one short line in your own words, with no name, login, key, link or number" % what)
    return " ".join(t.split())


def _txt(x):
    """A value that should be a name or a line: itself when it is non-empty text, else None (an odd record is never a key)."""
    return x if isinstance(x, str) and x.strip() else None


def _num(x):
    """A time: itself when it is a number, else 0."""
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0


def _records(state):
    """Every build record, a half-written or odd one skipped (it never hides the others)."""
    memory.require_keys(state)
    d = state.path("builds")
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else ():
        try:
            rec = state.read_json("builds/" + n, None) if n.endswith(".json") else None
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict):
            yield rec


def _labels(state, project):
    """{fork_id: the label the agent gave the change he picked} from this project's refine rounds (fork.refine writes them)."""
    return {r["fork_id"]: _txt(r.get("picked_label")) for rec in _records(state) if (rec.get("project") is None or memory.same_project(rec.get("project"), project))
            and isinstance(rec.get("rounds"), list) for r in rec["rounds"] if isinstance(r, dict) and _txt(r.get("fork_id"))}


def _descs(r):
    """The model's reading of each option on this row: [] when the card was answered with no guess (the model was down or late)."""
    pred = r.get("prediction")
    descs = pred.get("descs") if isinstance(pred, dict) else None
    return descs if isinstance(descs, list) else []


def _shown(r):
    """How many options the card showed: the ones saved on its row (a row that kept none: the model's readings of them)."""
    opts = r.get("options")
    return len(opts) if isinstance(opts, list) and opts else len(_descs(r))


def a_time(t, now=None):
    """t when it is a time that has passed, else None (text, a flag, not a number, or a time still to come)."""
    ok = isinstance(t, (int, float)) and not isinstance(t, bool) and 0 < t <= (time.time() if now is None else now)
    return t if ok else None


def answered(r, now=None):
    """When the person answered this fork row (fork.py reads the clock while the card still holds the picker and keeps it on the
    row as answered_at), or None: a row saved before that was kept, or a value that is no time."""
    return a_time(r.get("answered_at"), now)


def _picks(state, project=None):
    """{fork_id: its last row} for every answered taste or refine pick (of `project`, when given), in the order the person
    answered them. A card written twice is one card. A row is written after its prediction, so a slow session's row can land under
    a newer answer's: the order is answered_at, never the place in the log. A row with none counts as answered where it sits in the
    log (after every answer above it)."""
    last, top, now = {}, 0, time.time()
    for i, r in enumerate(state.read_jsonl("forks.jsonl")):
        at = answered(r, now)
        top = max(top, at or 0)
        if (project is not None and not memory.same_project(r.get("project"), project)) or not _txt(r.get("fork_id")) or r.get("event") != "fork":
            continue
        ch = r.get("chosen")
        pick = r.get("action") == "asked" and (r.get("card") == "taste" or r.get("refine")) and isinstance(ch, int) and \
            not isinstance(ch, bool) and 0 <= ch < _shown(r)
        when = (at or top, i)
        if r["fork_id"] not in last or when > last[r["fork_id"]][0]:
            last[r["fork_id"]] = (when, r if pick else None)   # its last answer is no pick (none of these, a late away): not a decision
    return {fid: r for fid, (_, r) in sorted(last.items(), key=lambda kv: kv[1][0]) if r is not None}


def _moved(learned, row):
    """The dials this pick's options differed on: the learn record's, else the ratings kept on the fork row; None = nothing to tell by."""
    if learned:
        return set(learned)
    pred = row.get("prediction")
    vecs = pred.get("option_dials") if isinstance(pred, dict) else None
    try:
        got = dials_mod.in_play(vecs) if isinstance(vecs, list) and all(isinstance(v, dict) or v is None for v in vecs) else []
    except TypeError:                                  # a rating that is not a number: nothing to tell by
        got = []
    return set(got) or None


def _cards(state, project):
    """His answered taste and refine picks of this project, as decisions (oldest first). None of these, a note with no pick, a card
    not answered and Ghost Intel's own act are not his decisions, nor a pick that only settled the look (unless the agent said its
    decision in words). Said as: the agent's words for that card (`decided --card`), else its label for a refine change, else the
    line the learn step wrote from that pick, else the picked option's reading, marked picture (it says how the option looked)."""
    learned = {r["pick_id"]: r["dials_learned"] for r in state.read_jsonl("record.jsonl") if memory.same_project(r.get("project"), project)
               and _txt(r.get("pick_id")) and isinstance(r.get("dials_learned"), list) and all(map(_txt, r["dials_learned"]))}
    words = {}                                             # (card, the option picked when said): the newest words, the last reason
    for r in state.read_jsonl(SAID):
        if memory.same_project(r.get("project"), project) and _txt(r.get("card")) and _txt(r.get("what")) and _num(r.get("chosen")) == r.get("chosen"):
            k = (r["card"], r["chosen"])
            words[k] = dict(r, why=_txt(r.get("why")) or words.get(k, {}).get("why"))
    labels, out, seen, born = _labels(state, project), [], {}, {}
    for l in memory.lean(state, project).lines:              # what the learn step wrote from a pick: its line here, born from it
        if isinstance(l, dict) and isinstance(l.get("evidence"), list) and l["evidence"] and _txt(l["evidence"][0]):
            born.setdefault(l["evidence"][0], l)
    for fid, r in _picks(state, project).items():
        try:
            d, key = _card(fid, r, words.get((fid, r["chosen"])), learned.get(fid), labels, born)
        except (TypeError, ValueError, AttributeError, KeyError, IndexError):
            continue                                       # one odd record skips that pick only
        if d is None:
            continue
        if key in seen and seen[key]["id"] != fid:
            seen[key]["replaced_by"] = fid
        seen[key] = d
        out.append(d)
    return out


def _card(fid, r, said, learned, labels, born):
    """-> (one answered pick as a decision, the key that tells a repeat of its question) or (None, None)."""
    moved = _moved(learned, r)
    if said is None and moved is not None and not moved & set(SAYS):
        return None, None                              # only the look: the finished page carries it
    label = labels.get(fid) if r.get("refine") else None
    line = {} if said or label else born.get(fid) or {}  # a refine says its label; its pick's line may be about his note
    descs = _descs(r)                                  # no guess, no reading: the pick is told only in words said or learned
    read = descs[r["chosen"]] if r["chosen"] < len(descs) else ""
    what = said["what"] if said else _short(label or memory.as_text(line.get("text")) or read)
    sec = memory.as_text(r.get("section")).strip()
    if not what:
        return None, None
    q = "what to change on the %s" % (sec or "page") if r.get("refine") else _short(r.get("question"), 200, first=False)
    d = {"id": fid, "question": q, "decided": what, "build": _txt(r.get("build")), "from": "a card", "at": _num(r.get("ts")),
         "_refine": bool(r.get("refine"))}
    if not (said or label or memory.as_text(line.get("text"))) or (moved is None and not said):
        d["picture"] = True                            # how the option looked, or nothing tells it was more: never reused
    if said and said.get("why"):
        d["why"] = said["why"]
    elif line.get("noted") and memory.as_text(line.get("words")).strip():
        d["why"] = _short(line["words"], 160, first=False)     # his own words for his reason, picked out at learn time
    elif memory.as_text(r.get("note")).strip():
        try:                                           # his words on the card: not always a reason, so never called one
            d["note"] = _guard(_short(r["note"], 160, first=False), "note")
        except ValueError:
            pass                                       # a note the --why guard refuses is left out; the decision stays
    # the same question asked again on the same page (and section): the newer pick holds. A refine round is its own newer change
    # on its page (changed_after, in _all): rounds stack, so none retires another
    return d, fid if r.get("refine") else (d["build"], sec, " ".join(memory.as_text(r.get("question")).split()))


def _all(state, project):
    last = {}                                              # a decision said again with a reason: its newest row is what holds
    for r in state.read_jsonl(SAID):
        if memory.same_project(r.get("project"), project) and _txt(r.get("id")) and _txt(r.get("what")):
            last.pop(r["id"], None)
            last[r["id"]] = r
    said = [{"id": r["id"], "question": "said in chat", "decided": r["what"], "build": _txt(r.get("build")), "from": "said in chat",
             "at": _num(r.get("at")), **{k: r[k] for k in ("why", "replaces", "about") if _txt(r.get(k))}} for r in last.values()]
    rows = _cards(state, project) + said
    after = {d["replaces"]: d["id"] for d in sorted(rows, key=lambda d: d["at"]) if d.get("replaces") and d["replaces"] != d["id"]}
    after.update((d["id"], d["replaced_by"]) for d in rows if d.get("replaced_by"))
    newest = {}                                        # two changes of one carried choice on one build: the newer one stands
    for d in sorted((d for d in said if d.get("about")), key=lambda d: d["at"]):
        k = (d["build"], d["about"].lower())
        if k in newest and newest[k] != d["id"]:
            after.setdefault(newest[k], d["id"])
        newest[k] = d["id"]
    for r in rows:                     # a refine round changed its page after these: where they disagree, the change wins (RULE)
        if r.get("_refine") and r["build"]:
            for d in rows:
                if d is not r and d["build"] == r["build"] and d["at"] < r["at"]:
                    d.setdefault("changed_after", []).append(r["id"])
    return rows, after


def _own(d, build):
    """Is this decision one this very page (build) made? It is never carried over to it."""
    from ghost import builds
    return bool(build) and d.get("build") in (build, builds.safe(build))


def listing(state, project, build=None):
    """-> (this project's decisions still standing, newest first, at most CAP; how many stand), never those of `build` itself. A
    fork log or record it cannot read carries nothing over: the plan goes on as before."""
    try:
        rows, gone = _all(state, project)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError):
        return [], 0
    live = sorted((d for d in rows if d["id"] not in gone and not _own(d, build)), key=lambda d: d["at"], reverse=True)
    order = [x["id"] for x in rows]
    for d in live:
        d["changed_after"] = sorted((i for i in d.get("changed_after", ()) if i not in gone), key=order.index)
    return [{k: v for k, v in d.items() if k not in ("at", "replaced_by", "replaces", "_refine") and v != []} for d in live[:CAP]], len(live)


def rule(total):
    shown = "all %d" % total if total <= CAP else "the %d newest of %d; older ones are not shown" % (CAP, total)
    return RULE % shown


def said(state, project, what, why=None, build=None, replaces=None, changes=None, card=None):
    """`ghost-fork decided`. With --card: that answered card's decision in plain words (its newest line wins). With --changes: the
    person changed a choice this build carried over; that one reuse is marked changed (once) and this is the newer decision about it.
    Else a decision stated in chat. Said again with the same words, it keeps one (a new reason is kept as its newest row)."""
    from ghost import builds, intent
    w, dropped = intent.stated(what)
    if not w:
        raise ValueError("--what not kept: one line of %d to %d characters in your own words saying what was decided and about what "
                         "(not the person's message), with no name, login, key, link or number" % (intent.COPY, intent.GOAL_MAX))
    y, b = _guard(why, "--why") if why else None, builds.safe(build) if build else None
    if card:
        if replaces or changes:
            raise ValueError("--card names a card's own decision: no --replaces or --changes with it")
        with state.lock():
            row = _picks(state).get(card)
            if row is None or (project is not None and not memory.same_project(row.get("project"), project)):
                raise ValueError("--card %s: not an answered pick (taste or refine)%s" % (card, " of " + project if project else ""))
            state.append_jsonl(SAID, {"card": card, "project": row["project"], "chosen": row["chosen"], "what": w, "why": y,
                                      "at": time.time()})
        return {"action": "decided", "id": card, "project": row["project"], "why": "kept: that card's decision now reads in these words"}
    if changes and not b:
        raise ValueError("--changes needs --build: the build that carried the choice over")
    if changes and replaces:
        raise ValueError("--changes and --replaces do not go together: a change after a reuse retires nothing")
    if changes and not project:
        project = builds.whose(state, build)                    # whose page it is: the build's plan says, as for reused
    if not project:
        raise ValueError("--project is needed (--card and --changes find it by themselves)")
    with state.lock():
        rows, gone = _all(state, project)
        if replaces and replaces not in {d["id"] for d in rows}:
            raise ValueError("--replaces %s: no such decision in %s (see decided_before in the plan)" % (replaces, project))
        if replaces in gone:                               # two updates of one decision: the second replaces the first, never both stand
            now, walked = replaces, set()
            while now in gone and now not in walked:       # a loop in a hand-edited file stops here
                walked.add(now)
                now = gone[now]
            raise ValueError("--replaces %s: already replaced by %s; replace that one" % (replaces, now))
        rec, entry = builds.load(state, build, project) if changes else {}, None
        if changes:
            c = " ".join(memory.as_text(changes).split()).lower()
            entry = next((e for e in rec.get("reused") or [] if isinstance(e, dict) and str(e.get("fork")).lower() == c), None)
            if entry is None or not memory.same_project(rec.get("project"), project):
                names = [e.get("fork") for e in rec.get("reused") or [] if isinstance(e, dict)]
                raise ValueError("--changes %r: this build carried over %s" % (changes, ", ".join(map(repr, names)) or "nothing"))
        key = (w, b, replaces, entry and entry["fork"])
        same = next((r for r in rows if r["from"] == "said in chat" and r["id"] not in gone and
                     (r["decided"], r["build"], r.get("replaces"), r.get("about")) == key), None)
        newest = max((r for r in rows if r.get("about") and entry and r["about"] == entry["fork"] and r["build"] == b and
                      r["id"] not in gone), key=lambda r: r["at"], default=None)
        back = same is not None and newest is not None and newest["id"] != same["id"]     # changed there and back: newest again
        if same is None or back or (y and y != same.get("why")):
            same = {"id": same["id"] if same else time.strftime("d%Y%m%d%H%M%S-") + os.urandom(3).hex(), "project": project, "what": w,
                    "why": y, "build": b, "replaces": replaces, "about": entry and entry["fork"],
                    "at": same["at"] if same and not back else time.time()}   # a reason given later keeps the decision's place
            state.append_jsonl(SAID, same)
        if entry is not None and not entry.get("changed"):
            entry["changed"] = same["id"]                  # once, however many edits follow
            builds.save(state, build, rec, project)
    return {"action": "decided", "id": same["id"], "project": project, "replaces": replaces,
            "why": "kept: the next page's plan lists it in decided_before" + ("; %s is retired" % replaces if replaces else "")
            + ("; that carry-over counts as changed" if entry is not None else "")}


def reused(state, build, choice, src, project=None):
    """`ghost-fork reused`: this build built one fork from an earlier decision instead of asking. Kept on the build record; the
    build's plan says whose page it is (decided_before only ever comes from a plan). project: needed only when two projects have
    a build of this name (builds.whose)."""
    from ghost import builds
    c = _guard(choice, "--fork")
    with state.lock():
        project = project or builds.whose(state, build)
        rec = builds.load(state, build, project)
        if not project or not rec.get("plan"):
            raise ValueError("build %s has no plan: run ghost-fork plan first (decided_before comes from it)" % build)
        rows, gone = _all(state, project)
        d = next((d for d in rows if d["id"] == src), None)
        if d is None or src in gone:
            raise ValueError("--from %s: not a decision standing in %s (see decided_before in the plan)" % (src, project))
        if _own(d, build):
            raise ValueError("--from %s: a decision of this page itself, not one carried over from an earlier page" % src)
        if d.get("picture"):
            raise ValueError("--from %s: marked picture (how an option looked), never reused: offer it as --usual and ask" % src)
        got = rec.setdefault("reused", [])
        same = next((e for e in got if isinstance(e, dict) and str(e.get("fork", "")).lower() == c.lower()), None)
        if same is None:
            got.append({"fork": c, "from": src, "at": time.time()})
        elif same.get("from") != src:
            same.update({"from": src, "at": time.time()})       # one entry per choice: the newest source wins
        builds.save(state, build, rec, project)
    return {"action": "reused", "build": build, "from": src, "carried": len(got)}


def carried(rec):
    """-> [(the choice, did the person change it after)], from the marks `decided --changes` left on the build record."""
    got = rec.get("reused")
    return [(e["fork"], bool(e.get("changed"))) for e in got if isinstance(e, dict) and _txt(e.get("fork"))] if isinstance(got, list) else []


def score(state, project):
    """How often carrying over held, over this project's builds: {"carried": n, "changed_after": m}."""
    got = [ch for rec in _records(state) if memory.same_project(rec.get("project"), project) for _, ch in carried(rec)]
    return {"carried": len(got), "changed_after": sum(got)}
