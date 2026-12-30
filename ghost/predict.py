"""Call it before the click.  predict(moment, project, state) -> {pick, reason, sure, ...}

pick   0-based index of the option the user is expected to choose (in the order the user was shown them; the model itself only ever sees random letters)
reason ONE plain sentence that names a line on the sheet ("you go for tight spacing on dashboards")
sure   0 to 100: how many times out of 100 it expects to be right in a spot like this (chance with 4 options is 25)
line   the id of the line the reason rests on, so the click can confirm or contradict it ("none" if no line covers this)
used   what the call rests on: "recent" (the user's last dozen picks, ghost/recent.py), "line" (a specific line), "dial" (the general dials, ghost/dials.py) or "guess" (nothing covers it)
dial   the dial that pulled hardest, when used == "dial"

Recent picks (ghost/recent.py): when this project has past picks, the model also reads the last 12 as plain sentences, same-kind picks first,
then the earned lines, then the dials, and the call may rest on them (used "recent"; it needs one same-kind recent pick, and its sure
is capped by how many). With no past picks nothing here changes.
Order: the DIALS give a view first (where the user sits on the dials that differ between the options; the options' dial positions come
from the see step's one picture call, which rates the fork's options side by side, cached per set of options). A specific line
overrides it when one exists for this project and topic: a line counts only if its topic's dials are in play at this fork (or, when the
dials have no view at all, any line). Only then is the model asked. So a line about empty states is never cited on a button fork.
Lane 21g: every line the memory writes reaches the guess at once. A proven line (earned) comes first; a line no pick has proven yet
comes below it marked untested (it has nothing behind it, so a call resting on it can never act alone: evidence 0, see ghost/gate.py);
a line that broke at least twice and more than it held stays out (memory.can_replace). Each line shows its Where and its Why, and a
line whose `where` names another kind of work (landing pages vs app screens, memory.context_of) stays out.
Lane 21h (switches, see SWITCHES): B on (GHOST_LINE_ASKS): where the dials would decide alone and a line that applies here carries his
why, the model is asked with it (one call), and a line with a why that the model rests on decides the guess; it still never acts alone
when nothing has proven it. A (GHOST_KIND_MATCH) and C (GHOST_MEMORY_PROMPT) are off: measured, no gain on his picks.
Sure means something: a dial call's sure is the chance the dial belief gives it, SHRUNK toward plain chance by how much evidence is
behind it (ghost/dials.shrink): no fixed count of clicks, every click moves it. Links (ghost/links.py) that match this fork's context
tilt the dial view first. A line call keeps the model's sure; its evidence is the weighted clicks the line has held or broken.
`evidence` on every prediction is that amount (0 for a guess); the gate (ghost/gate.py) turns sure + evidence + the record into the
chance it acts on.
"""
import math, os, re

from . import blind, dials as dials_mod, links as links_mod, llm, memory, recent as recent_mod, see
from . import diary as diary_mod, k1 as k1_mod, referee as referee_mod

PREDICT_SYS = (
    "You predict which design option one specific person will choose, from a short cheat sheet about the user. "
    "You are shown plain descriptions of what each option looks like on screen. "
    "Rules: (1) Base the call on the numbered lines of the cheat sheet. Lines under 'THIS PROJECT' beat lines under 'FOR THE USER IN GENERAL'. "
    "A line marked shaky has been wrong lately: trust it less. (2) Never use where an option sits (first, left, number) as a reason: "
    "position is a habit, not intent. (3) Write the reason as ONE plain sentence that says what the user likes about this kind of option and "
    "names the line it rests on, like: 'You go for tight spacing on dashboards (S2).' (4) If no line covers this choice, say so, use line \"none\" "
    "and keep sure at 40 or less. (5) sure is how many times out of 100 you would be right in a spot like this. Chance is 25. "
    "Do not say 90 unless the lines clearly separate the options. "
    "The options are lettered at random: the letters mean nothing and say nothing about where an option was shown. "
    "Reply with only JSON: {\"pick\": \"K\", \"second\": \"R\" or null, \"line\": \"S1\" or \"P1\" or \"none\", \"reason\": \"...\", \"sure\": 0-100}.")

# Only added when there are recent picks to read (with none, the prompt is exactly what it was).
RECENT_RULES = (
    " The cheat sheet may start with YOUR LAST PICKS: what the user actually chose lately, in plain sentences (what was asked, what the user picked, "
    "which option nearly won, which the user never looked at, fast or torn). Read them FIRST, picks about the same kind of thing as this choice "
    "before anything else. If they point to an option, answer with line \"recent\" and say in the reason that it rests on the user's recent picks. "
    "A pick marked unknown has no mouse reading: do not guess one. Then the numbered lines, then the general dials. "
    "Never match an option by where it sat in an earlier choice.")
# Only added when the general layer holds "from your history" context lines (ghost/seed.py). They are background, the lowest rung:
# never a numbered line, never a reason on their own, never counted as a pick. They can reach the model only as this text.
HISTORY_RULES = (
    " The cheat sheet may end with BACKGROUND FROM THEIR HISTORY: a few plain notes about how this person has built things before. "
    "It is context only: it is not a numbered line, so never cite it as the line, never answer from it alone, and never let it outweigh a numbered line or their last picks.")
# Lane 21g: only added when a shown line says where it holds or why he wants it, or is not proven yet (else the prompt is as it was).
INTENT_RULES = (
    " A line may say Where it holds and Why the user wants it: use both to judge whether the line covers this choice.")
UNTESTED_RULES = (
    " A line marked untested (or not proven yet) is recent: no later pick has checked it. Use it when it clearly covers this choice "
    "and its Where fits; when it disagrees with a proven line, the proven line wins.")
# Lane 32: only added in a refine round opened by his note (the review's "Keep refining" note or the last round's), else as it was.
NOTE_RULES = (
    " The cheat sheet starts with WHAT THE USER JUST ASKED TO CHANGE: the user's own words about this very page, typed just before this "
    "choice. It outranks everything below it (the numbered lines, their last picks, the dials): pick the option whose change does what it "
    "asks, most directly. Use line \"none\" and say in the reason that it follows what the user just asked.")
NOTE_HEAD = "WHAT THE USER JUST ASKED TO CHANGE (their own words about this page, typed seconds ago; it outranks everything below):\n\"%s\""
RECENT_SURE_BASE, RECENT_SURE_PER_SAME, RECENT_SURE_MAX = 40, 8, 85     # sure grows with the same-kind recent picks behind it, never past the max

# Lane 21h (GHOST_MEMORY_PROMPT=1): the guesser prompt when at least one line is shown. Each line reads as Rule, Why, Where; the model
# says which option this person's memory points to. Pinned in tests/test_dials.py (MEMORY_SYS_HASH).
MEMORY_SYS = (
    "You read one person's design memory and say which option it points to. Each numbered line is a rule this person taught by their "
    "own picks and notes: Rule is what they want, Why is the reason they gave or showed, Where is the kind of work it holds for (no Where = "
    "everywhere). You are shown plain descriptions of what each option looks like on screen. "
    "Steps: (1) Find what the options differ on. (2) For each line whose rule or why touches that difference, ask which option the rule "
    "and its why point to. A line about the same kind of thing counts even when it names another part of the page, if its why carries "
    "over (a reason like 'it must feel calm' applies to any part). (3) Lines under 'THIS PROJECT' beat lines under 'FOR THE USER IN GENERAL'; "
    "a proven line beats one marked untested or not proven yet; a line marked shaky has been wrong lately. (4) Answer with the line that "
    "decides and ONE plain sentence that says what the person likes about this option and names that line, like: 'You go for tight "
    "spacing on dashboards (S2).' (5) Use line \"none\" only when no line touches what the options differ on, and then keep sure at 40 "
    "or less. (6) Never use where an option sits (first, left, number) as a reason. (7) sure is how many times out of 100 you would be "
    "right in a spot like this. Chance is 25. Do not say 90 unless the lines clearly separate the options. "
    "The options are lettered at random: the letters mean nothing and say nothing about where an option was shown. "
    "Reply with only JSON: {\"pick\": \"K\", \"second\": \"R\" or null, \"line\": \"S1\" or \"P1\" or \"none\", \"reason\": \"...\", \"sure\": 0-100}.")
MEMORY_ASK = "Which option does this person's memory point to, and why?"

# Lane 21h, an ablation: each change behind its own switch, read at call time. All off = the guess exactly as lane 21g left it.
SWITCHES = {"kind_match": "GHOST_KIND_MATCH",          # A: a line applies by its kind of work and what the options differ on (candidate_lines)
            "line_asks": "GHOST_LINE_ASKS",            # B: where the dials would decide alone, an applicable line with a why is asked about
            "memory_prompt": "GHOST_MEMORY_PROMPT"}    # C: the guesser reads each shown line as rule + why + where (MEMORY_SYS)
# Set by the 21h ablation on his 28 taste picks (handoffs/overnight-2026-12-14/21h-proof): B alone gained 2 and lost none; A and C
# alone or together with B moved as many picks wrong as right, and A asks the model on nearly every fork. 28 picks prove none of it.
DEFAULTS = {"kind_match": False, "line_asks": True, "memory_prompt": False}


def setting(name):
    v = os.environ.get(SWITCHES[name], "").strip()
    return DEFAULTS[name] if v == "" else v != "0"


def settings():
    """Which lane 21h switches are on right now (the proof records them with every run)."""
    return {k: setting(k) for k in SWITCHES}

_FORBIDDEN_REASON = re.compile("[\u2014\u2013]")
TWO_VOTERS = False     # OFF on main (12-03): in 4 replays the referee did not beat the dials or the diary. The diary voter + referee (ghost/diary.py, ghost/referee.py). False = exactly the brain as it was, in one line


def lines_block(state, project, only=None, background=True, kind=None, rule_why_where=False):
    """The lines as the model reads them. `only` = a set of line ids to keep (None = all). background = add the 'from your history'
    context lines at the end (the predict call reads them; the learn call does not). kind = this work's kind (current_kind): in each
    part proven lines come first, then the closest kind of work first (lane 21g). rule_why_where (lane 21h, MEMORY_SYS) = each line
    as 'Rule: ... Why: ... Where: ...', its record after."""
    sh, ln = memory.sheet(state), memory.lean(state, project)
    kept, lean_lines, overridden = memory.effective_lines(sh, ln)
    if only is not None:
        kept = [l for l in kept if l["id"] in only]
        lean_lines = [l for l in lean_lines if l["id"] in only]
    near = lambda l: bool(memory.line_context(l) & set(kind or ()))
    order = lambda ls: sorted(ls, key=lambda l: (not earned(l), not near(l)))      # stable: within a rung, the memory's own order
    kept, lean_lines = order(kept), order(lean_lines)

    def fmt(l):
        tag = " (shaky)" if memory.is_shaky(l) else ""
        if earned(l):
            rec = "held %d, broke %d" % (l["held"], l["broke"])
        elif not _checked(l):
            rec = "untested, no pick has checked it yet"
        else:
            rec = "not proven yet: held %d, broke %d" % (l["held"], l["broke"])
        why = memory.as_text(l.get("why"))
        if rule_why_where:
            return "[%s] Rule: %s%s Where: %s. (%s)%s" % (l["id"], l["text"], " Why: %s." % why.rstrip(".") if why else "",
                                                          l.get("where") or "everywhere", rec, tag)
        intent = (" Where: %s." % l["where"] if l.get("where") else "") + (" Why: %s" % why if why else "")
        return "[%s] %s (%s)%s%s" % (l["id"], l["text"], rec, tag, intent)

    parts = ["THIS PROJECT (%s):" % project]
    parts += [fmt(l) for l in lean_lines] or ["(nothing learned for this project yet)"]
    parts += ["", "FOR THE USER IN GENERAL:"]
    parts += [fmt(l) for l in kept] or ["(nothing learned yet)"]
    ctx = memory.context_lines(sh, ln) if background else []
    if ctx:
        parts += ["", "BACKGROUND FROM THEIR HISTORY (context only, not lines):"] + ["- " + memory.as_text(c["text"]) for c in ctx]
    shown = kept + lean_lines
    return "\n".join(parts), {"sheet": [l["id"] for l in kept], "lean": [l["id"] for l in lean_lines],
                              "overridden": [o[0]["id"] for o in overridden],
                              "untested": [l["id"] for l in shown if not earned(l)],
                              "intent": any(l.get("where") or memory.as_text(l.get("why")) for l in shown)}


def dials_block(dv):
    """Where the user sits on the dials in play at this fork, in plain words and WITHOUT naming an option (the model reads it last, after
    the user's recent picks and the earned lines). Empty when the dials have no view."""
    if not dv.get("opinion"):
        return ""
    rows = []
    for d in dv.get("dials") or []:
        words = next((x for x in dials_mod.DIALS if x[0] == d["dial"]), None)
        if words:
            rows.append("on %s the user sits near %s of 4 (0 = %s, 4 = %s; %s)" % (
                words[1], dials_mod._fmt(d["mean"]), words[2], words[4], dials_mod.tally(d)))
    return ("THE GENERAL DIALS (the weakest evidence, read last):\n- " + "\n- ".join(rows)) if rows else ""


def options_block(descs, perm):
    """The options in a fresh random order under neutral letters (see ghost/blind.py)."""
    return "\n\n".join("OPTION %s: %s" % (blind.LABELS[j], descs[orig]) for j, orig in enumerate(perm))


def clean_reason(text):
    t = _FORBIDDEN_REASON.sub(",", " ".join((text or "").split()))
    # one sentence only
    m = re.match(r"(.+?[.!?])(\s|$)", t)
    return (m.group(1) if m else t).strip()


def recent_reason(reason):
    """The reason must say it rests on the user's recent picks. A reason that already says so is left alone."""
    r = (reason or "").strip()
    if not r:
        return "Your recent picks of this kind point this way."
    if "recent" in r.lower():
        return r
    m = re.match(r"(.*?)([.!?]?)$", r)
    return "%s (recent picks)%s" % (m.group(1), m.group(2) or ".")


def _check(out, perm, valid_ids):
    """The whole shape of the reply, checked before it is cached: a bad reply is retried and counts as a failed attempt."""
    j = llm.parse_json(out)
    if not isinstance(j, dict):
        raise ValueError("reply is not a JSON object")
    if blind.shown_index_of(perm, j.get("pick")) is None:
        raise ValueError("reply has no usable pick")
    sure = j.get("sure")
    if isinstance(sure, bool) or not isinstance(sure, (int, float, str)):
        raise ValueError("sure is not a number")
    try:
        ok = math.isfinite(float(sure))
    except (TypeError, ValueError):
        ok = False
    if not ok:
        raise ValueError("sure is not a number")
    for k in ("line", "reason"):
        if j.get(k) is not None and not isinstance(j.get(k), str):
            raise ValueError("%s must be text" % k)
    if j.get("second") is not None and not isinstance(j.get("second"), str):
        raise ValueError("second must be a letter")


def earned(line):
    """A line may override the dials only when its own record earns it: it held more than it broke. A line with broke >= held
    (a brand new line included) never overrides; the dials, or plain asking, decide instead."""
    return line.get("n_held", 0) > line.get("n_broke", 0)          # clicks, like memory.can_replace (an older save has no counts: 0 > 0 is False)


def _checked(line):
    """Has any pick checked this line yet (held or broke, in clicks or in weight)?"""
    return bool(line.get("n_held", 0) or line.get("n_broke", 0) or line.get("held", 0) or line.get("broke", 0))


def untested(line):
    """Lane 21g: a line no pick has proven yet that is not ruled out. It reaches the guess, marked untested, below the proven lines.
    Ruled out = broke at least twice and more than it held (memory.can_replace, the rule that retires it)."""
    return not earned(line) and not memory.can_replace(line)


def current_kind(state, project, question):
    """The kind of work this fork is about (landing pages, app screens): the project's (memory.project_kind) and the question's."""
    return memory.project_kind(state, project) | memory.context_of(question)


def kind_fits(line, kind):
    """Lane 21g (design step 6, closest context): False when the line's `where` names another kind of page than this one. A `where`
    naming no kind, or work of no known kind, fits. Lane 22a: the same rule as the intent page and the plan (memory.page_context)."""
    return memory.contexts_meet(memory.page_context(line), kind)


def where_fits(line, question):
    """Does the line's `where` fit this fork's kind of thing? No `where` = it holds everywhere. A `where` fits when it names the same
    kind of thing as the question (ghost/links.py word list) or shares a real word with it. Unknown question = only lines that hold everywhere."""
    w = (line.get("where") or "").strip().lower()
    if not w:
        return True
    q = (question or "").lower()
    if not q:
        return False
    tw, tq = links_mod.thing_of(w), links_mod.thing_of(q)
    if tw and tq:
        return tw == tq
    words = lambda t: {x.rstrip("s") for x in re.findall(r"[a-z]{4,}", t)}
    return bool(words(w) & words(q))


_DIFF_SKIP = {"with", "that", "this", "than", "from", "into", "each", "page", "option", "options", "same", "like", "look", "looks",
              "have", "there", "their", "they", "them", "over", "under", "only", "very", "more", "less", "also", "just", "some"}


def _stems(text):
    """Plain word stems (5 letters, as memory.rewords), common filler left out."""
    return {w[:memory.STEM_CHARS] for w in re.findall(r"[a-z]{4,}", memory.as_text(text).lower()) if w not in _DIFF_SKIP}


def differ_words(descs):
    """Lane 21h: the word stems that some option descriptions use and others do not: what the options differ on, in words. Empty
    when there are no descriptions, or they all read alike."""
    sets = [_stems(d) for d in descs or [] if isinstance(d, str)]
    if len(sets) < 2:
        return set()
    return set.union(*sets) - set.intersection(*sets)


def touches(line, play, diff):
    """Lane 21h: does the line's topic touch what the options differ on? Its topic's dials are in play, or its own words (rule and where)
    meet the words the descriptions differ on. Nothing known about the difference (no dial in play, no differing words) = it may."""
    if not play and not diff:
        return True
    return bool(set(dials_mod.TOPIC_DIALS.get(line.get("topic"), ())) & set(play)) or bool(_stems(
        "%s %s" % (memory.as_text(line.get("text")), line.get("where") or "")) & diff)


def applies(line, question, kind, play=(), diff=frozenset()):
    """May this line reach the guess at this fork at all? Proven or untested, and: (21g) its `where` fits the question (where_fits) and
    this kind of work (kind_fits); or (21h, GHOST_KIND_MATCH) its kind of work matches this one or it holds everywhere
    (lane 22a: memory.page_context, the rule the intent page and the plan use) and it touches what the options differ on."""
    if not (earned(line) or untested(line)):
        return False
    if setting("kind_match"):
        return memory.contexts_meet(memory.page_context(line), kind or set()) and touches(line, play, diff)
    return where_fits(line, question) and kind_fits(line, kind or set())


def candidate_lines(sh, ln, play, dial_view, question=None, kind=None, descs=None):
    """Ids of the specific lines the guess may rest on at this fork: they apply here (applies) and their topic talks about a dial in play
    here. When the dials have no view at all, the topic test is skipped (a fork the dials cannot see, like a layout swap, still gets its
    line), the others are not. With GHOST_KIND_MATCH the dial topic test is part of `applies` (its dials in play, or its words meet what
    the option descriptions differ on), so a line the dials cannot see but the descriptions can still counts."""
    kept, lean_lines, _ = memory.effective_lines(sh, ln)
    diff = differ_words(descs) if setting("kind_match") else set()
    ok = [l for l in lean_lines + kept if applies(l, question, kind, play, diff)]
    if not dial_view["opinion"] or setting("kind_match"):
        return {l["id"] for l in ok}
    play = set(play)
    return {l["id"] for l in ok if set(dials_mod.TOPIC_DIALS.get(l["topic"], ())) & play}


def asked_lines(sh, ln, question=None, kind=None, play=(), descs=None):
    """Lane 21h (GHOST_LINE_ASKS): where the dials would decide alone, the applicable lines that carry a why. The model is asked with
    them instead (one call); with none, the dials decide as before."""
    kept, lean_lines, _ = memory.effective_lines(sh, ln)
    diff = differ_words(descs) if setting("kind_match") else set()
    return {l["id"] for l in lean_lines + kept if memory.as_text(l.get("why")) and applies(l, question, kind, play, diff)}


def _ask_lines(moment, project, state, descs, perm, only, recent_text="", dial_text="", kind=None, note=None):
    """The one predict model call. -> (reply, ids of the lines it was shown). With recent picks the order is: recent picks (same kind
    first), the lines (proven, then untested), dials, then the options. With none, exactly what it always was."""
    block, used = lines_block(state, project, only=only, kind=kind)
    mem = setting("memory_prompt") and bool(used["sheet"] or used["lean"])     # lane 21h C: only when a line is shown
    if mem:
        block, used = lines_block(state, project, only=only, kind=kind, rule_why_where=True)
    if recent_text:
        block = "\n\n".join(x for x in (recent_text, block, dial_text) if x)
    if note:                                     # lane 32: his note comes first, above all of it
        block = "\n\n".join(x for x in (NOTE_HEAD % note, block, "" if recent_text else dial_text) if x)
    prompt = "%s\n\nWHAT EACH OPTION LOOKS LIKE:\n%s\n\n%s" % (block, options_block(descs, perm),
                                                             MEMORY_ASK if mem else "Which option will the user pick?")
    valid_ids = set(used["sheet"]) | set(used["lean"])
    background = "BACKGROUND FROM THEIR HISTORY" in block
    if mem:
        system = MEMORY_SYS + (RECENT_RULES if recent_text else "") + (HISTORY_RULES if background else "")
    else:
        system = (PREDICT_SYS + (RECENT_RULES if recent_text else "") + (HISTORY_RULES if background else "")
                  + (INTENT_RULES if used["intent"] else "") + (UNTESTED_RULES if used["untested"] else ""))
    if note:
        system += NOTE_RULES
    out = llm.ask(system, prompt, state, "predict:%s" % moment.get("pick_id", ""), r"\{.*\}",
                  validate=lambda o: _check(o, perm, valid_ids))
    return llm.parse_json(out), valid_ids


def predict(moment, project, state, descs=None):
    """Two minds, one answer: the brain's own call (dials, lines, recent picks: _brain below) and the diary voter (ghost/diary.py), then
    the referee (ghost/referee.py) picks between the voters by their record on this kind of thing. Adds voters, agree, referee_used and
    diary; when the voters disagree, second is the other side's pick so a two-option window holds both. Nothing is renamed."""
    core = _brain(moment, project, state, descs)
    if not TWO_VOTERS:
        return _with_k1(core, moment, state)
    voters = referee_mod.core_voters(core)
    dv = diary_mod.vote(moment, project, state, core["descs"], core["order"])
    if dv is not None:
        voters["diary"] = dv.get("pick")                    # None = the diary abstained (a bad reply): it is not counted either way
    out = referee_mod.decide(core, voters, dv, state, project, moment.get("question"))
    out["diary"] = None if dv is None else {k: dv.get(k) for k in ("pick", "second", "why", "chars", "abstained")}
    return _with_k1(out, moment, state)


def _with_k1(out, moment, state):
    """GHOST_K1=1: carry K1's guess next to the brain's (k1_top, k1_p, k1_n; ghost/k1.py). It changes nothing else. Off: `out` as it is."""
    return dict(out, **k1_mod.live(moment, state)) if k1_mod.on() else out


def _brain(moment, project, state, descs=None):
    n = len(moment["options"])
    dials = None
    if descs is None:
        descs, dials = see.describe_with_dials(moment["options"], state)
    perm = blind.order_for(moment.get("pick_id"), moment["options"])
    sh, ln = memory.sheet(state), memory.lean(state, project)
    if dials is None:                                         # handed descriptions: the picture call already rated the fork, or it was
        dials = see.option_dials(moment["options"], descs, state)   # described before the dials existed (one text call, cached)
    vectors = dials if dials and len(dials) == n and all(dials) else [None] * n
    play = dials_mod.in_play(vectors) if all(vectors) else []
    ctx = links_mod.context(project, moment.get("question"), vectors if all(vectors) else [])
    tilt = links_mod.tilt(sh.links, ctx, play)
    dv = dials_mod.view(vectors, sh.dials, ln.dials, project, tilt=tilt, kind=ctx.get("thing"))
    kind = current_kind(state, project, moment.get("question"))
    cands = candidate_lines(sh, ln, play, dv, moment.get("question"), kind, descs=descs)
    base = {"pick_id": moment.get("pick_id"), "project": project, "descs": descs, "order": perm, "option_dials": dials, "context": ctx,
            "dial_view": {k: dv[k] for k in ("pick", "probs", "sure", "raw_sure", "evidence", "live_evidence", "dial", "dials", "link")}}
    dial_call = lambda: dict(base, pick=dv["pick"], second=_second(dv["probs"], dv["pick"]), reason=dials_mod.reason(dv), sure=dv["sure"],
                             line="none", used="dial", dial=dv["dial"], evidence=dv["evidence"], probs=dv["probs"],
                             live_evidence=dv["live_evidence"])
    rtext, rinfo = recent_mod.block(state, project, moment.get("question"), exclude=moment.get("pick_id"))
    note = moment.get("lead_note")                           # lane 32: a refine round opened by his note: the guess does what it asks,
    if note:
        j, _ = _ask_lines(moment, project, state, descs, perm, cands, rtext, dials_block(dv), kind, note=note)   # over dials and recent picks
        pick = blind.shown_index_of(perm, j["pick"])
        second = blind.shown_index_of(perm, j.get("second"))
        return dict(base, pick=pick, second=second if second != pick else None, reason=clean_reason(j.get("reason")), line="none",
                    sure=max(0, min(100, int(round(float(j["sure"]))))), used="note", dial=None, evidence=0.0, note=note)
    if dv["opinion"] and not cands and not rinfo["same"]:    # nothing specific covers this and no recent pick of this kind: the dials decide
        # lane 21h B (GHOST_LINE_ASKS): unless a line that applies here carries a why. Then the model is asked with those lines instead
        # (the one call of this pick); when it rests on none of them, the dials decide as before
        cands = asked_lines(sh, ln, moment.get("question"), kind, play, descs) if setting("line_asks") else set()
        if not cands:
            return dial_call()
    j, valid_ids = _ask_lines(moment, project, state, descs, perm, cands, rtext, dials_block(dv) if rtext else "", kind)   # only lines in play
    pick = blind.shown_index_of(perm, j["pick"])
    second = blind.shown_index_of(perm, j.get("second"))
    second = second if second != pick else None
    line = j.get("line") if j.get("line") in valid_ids else "none"
    sure = max(0, min(100, int(round(float(j["sure"])))))
    reason = clean_reason(j.get("reason"))
    if rtext and j.get("line") == "recent" and line == "none" and rinfo["same"] >= 1:    # rests on the user's recent picks (needs one of the same kind)
        sure = min(sure, RECENT_SURE_BASE + RECENT_SURE_PER_SAME * rinfo["same"], RECENT_SURE_MAX)
        reason = recent_reason(reason)
        out = dict(base, pick=pick, second=second, reason=reason, sure=sure, line="none", used="recent", dial=None,
                   evidence=float(rinfo["same"]), recent_n=rinfo["n"], recent_same=rinfo["same"])
        if dv["opinion"] and dv["pick"] != pick:             # recent picks and the dials disagree: ask, and the side with more behind it guesses
            conflict = {"line": "recent", "line_pick": pick, "dial_pick": dv["pick"], "line_evidence": float(rinfo["same"]), "dial_evidence": dv["evidence"]}
            if dv["evidence"] > rinfo["same"]:
                d = dial_call()
                return dict(d, conflict=conflict, reason=d["reason"] + " The user's recent picks say otherwise, with less behind them.")
            return dict(out, conflict=conflict, reason=reason + " The general dials say otherwise, with less behind them.")
        return out
    if line != "none" and memory.about_position(reason):    # a reason about position is not a reason
        line = "none"
    if line != "none":                                       # a specific line overrides the dials (its sure is the model's, as before)
        held = next((l for l in sh.lines + ln.lines if l["id"] == line), None)
        ev = float(held.get("n_held", 0) + held.get("n_broke", 0)) if held else 0.0      # counted in picks, not weight
        out = dict(base, pick=pick, second=second, reason=reason, sure=sure, line=line, used="line", dial=None, evidence=ev,
                   line_strength=round(memory.strength(held), 3) if held else None)
        if dv["opinion"] and dv["pick"] == pick and dv["evidence"] > ev:
            # they AGREE and the dials hold more evidence: agreement must never make it less sure. The call stays the dial call (all of
            # the dials' evidence), with the agreeing line attached; carrying only the line's smaller count would cost it its sure.
            return dict(dial_call(), agrees_with_line=line)
        if dv["opinion"] and dv["pick"] != pick:
            # the line and the dials in play disagree: that is a reason to ask (ghost/gate.py), and the guess goes to the side with
            # more evidence behind it (the line: what it held net of what it broke; the dials: their skill-weighted clicks)
            net = _own_net(state, project, line) if held else 0.0     # the line's OWN calls, in picks: same scale as the dials' evidence
            conflict = {"line": line, "line_pick": pick, "dial_pick": dv["pick"], "line_evidence": round(net, 2), "dial_evidence": dv["evidence"]}
            # lane 21h B (GHOST_LINE_ASKS): a line that carries his why decides the guess when the model rests on it. Its evidence stays
            # its own count, so a line no pick has proven can never act alone (ghost/gate.py), and that disagreement is never a conflict
            why_decides = setting("line_asks") and held is not None and bool(memory.as_text(held.get("why")))
            if why_decides and not earned(held):
                return dict(out, dials_disagree=conflict, reason=reason + " The general dials say otherwise.")
            if dv["evidence"] > net and not why_decides:
                d = dial_call()
                if held is not None and not earned(held):
                    # lane 21g: an untested line has nothing behind it. The dials keep the guess and the disagreement is only noted:
                    # never a conflict, so a line no pick has proven cannot change when it acts or asks (ghost/gate.py)
                    return dict(d, untested_disagrees=conflict)
                return dict(d, conflict=conflict, reason=d["reason"] + " A line (%s) says otherwise, with less behind it." % line)
            return dict(out, conflict=conflict, reason=reason + " The general dials say otherwise, with less behind them.")
        return out
    if dv["opinion"]:                                        # no line covers it: the dials decide
        return dial_call()
    sure = min(sure, 40)
    if not reason or memory.about_position(reason):
        reason = "No line on the cheat sheet covers this choice yet."
    return dict(base, pick=pick, second=second, reason=reason, sure=sure, line="none", used="guess", dial=None, evidence=0.0)


def _own_net(state, project, line_id):
    """How many picks the line's OWN predictions held minus broke, counted in picks (one row = one pick, no weights). Click weights
    credited whenever the learner says a click 'supports' a line are a different scale from the dials' tested picks, so they never
    stand in here. A line that never made a call of its own nets 0 and cannot outweigh any dial evidence."""
    net = 0
    for r in (state.read_jsonl("record.jsonl") if hasattr(state, "read_jsonl") else []):
        if r.get("line") == line_id and memory.same_project(r.get("project"), project) and isinstance(r.get("right"), bool):
            own = (r.get("voters") or {}).get("line")       # the referee may have followed another voter: the line is judged on its own pick
            net += (1 if (own == r.get("chosen") if isinstance(own, int) else r["right"]) else -1)
    return float(max(0, net))


def _second(probs, pick):
    rest = [i for i in range(len(probs)) if i != pick]
    return max(rest, key=lambda i: probs[i]) if rest else None
