"""Review a run: the engine behind the "review a run" card. No window code here; the window calls these functions.

A run is a list of steps, each one screenshot. The person looks through the steps, drops numbered pins on a screenshot with a
note each, and answers once: approve, or needs work with every note. This file does the data side:

  steps      steps_from_folder(folder)                 a folder of screenshots, in natural order (2 before 10), at most MAX_STEPS
             steps_from_recording(video, out_dir)      a screen recording, one frame per step (ffmpeg); a missing or broken
                                                       recording is a ReviewError with a plain sentence, never a crash
             build_steps(path, out_dir)                either of the two, by what the path is
  answer     approve(run_id) / needs_work(run_id, [note(step, x, y, text), ...])      -> a dict
             answer_line(answer)                       -> the ONE json line the window prints
             read_answer(line, n_steps)                -> the answer again, checked against the steps (the agent side)
  learning   learn_review(state, project, steps, answer)   the notes go to the SAME learn step every click goes to, as the user's own
                                                       words on why, under the click source "review". No new math, no new memory.
                                                       An approval has no words and nothing to compare, so it learns nothing.
  loop-back  save_run(...) keeps a run (under its project); loop_back(state, run_id, fixed_steps) -> the card payload for "how does it look now?",
                                                       with every earlier note listed. submit(...) = read + save + learn in one call.

Pin position is x, y as a fraction of the screenshot (0 = left / top, 1 = right / bottom), so it holds at any size.
"""
import hashlib, json, math, os, re, shutil, subprocess, tempfile, time

from . import learn as learn_mod, memory
from .state import true_path

SOURCE = "review"                  # the click source the learn step sees (it reads as "THE CLICK (review)")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
DEFAULT_STEPS = 6                  # frames taken from a recording when the caller does not say
MAX_STEPS = 24
MIN_GAP = 0.1                      # seconds: two frames closer than this are the same moment
MAX_ROUNDS = 20
MAX_ID = 120                       # characters in a run id
RUN_DIR = "review"
_RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,%d}$" % (MAX_ID - 1))
FFMPEG_WAIT = 60                   # seconds one ffmpeg or ffprobe call may take


class ReviewError(Exception):
    """Something the person can fix (a missing folder, a broken recording, a bad note). The message is a plain sentence."""


# ---------------------------------------------------------------- steps

def _natural(name):
    return [int(p) if p.isdecimal() else p.lower() for p in re.split(r"(\d+)", name)]


def _order(filename):
    """Natural order of the name without its ending ("1.png" before "1-welcome.png"); ties are settled the same way every time."""
    stem, ext = os.path.splitext(filename)
    return _natural(stem), ext.lower(), filename


def _path(p):
    """A path the person typed, as the tools need it: "~" expanded, and absolute (so a leading "-" is never read as an option)."""
    return true_path(os.path.expanduser(p))


def _check_count(n):
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX_STEPS:
        raise ReviewError("The number of steps must be a whole number from 1 to %d." % MAX_STEPS)


def _is_picture(path):
    try:
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return False
    return (head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff")
            or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"))


def _title(filename, n):
    base = os.path.splitext(filename)[0]
    base = re.sub(r"^\s*\d+(?:[-_. ]+|$)", "", base)          # "2-pick-a-plan" -> "pick-a-plan"; "2fa-setup" stays
    base = " ".join(re.sub(r"[-_]+", " ", base).split())
    base = "".join(c for c in base if c.isprintable())
    return base or "step %d" % n


def steps_from_folder(folder, steps=None):
    """-> [{"n": 1, "title": "welcome", "image": "/abs/path.png"}, ...] for the pictures in a folder, in natural order.
    Hidden files are not pictures. steps = show at most this many, spread from the first to the last; without it a folder with more
    than MAX_STEPS pictures is refused."""
    if steps is not None:
        _check_count(steps)
    if not isinstance(folder, str) or not folder or not os.path.isdir(_path(folder)):
        raise ReviewError("There is no folder of screenshots at %r." % (folder,))
    folder = _path(folder)
    try:
        names = sorted((f for f in os.listdir(folder)
                        if not f.startswith(".") and f.lower().endswith(IMAGE_EXT) and os.path.isfile(os.path.join(folder, f))), key=_order)
    except OSError as e:
        raise ReviewError("The folder %s cannot be read: %s" % (folder, e.strerror))
    if not names:
        raise ReviewError("The folder %s has no screenshots (png, jpg or webp) in it." % folder)
    if steps is not None and len(names) > steps:
        last = len(names) - 1
        names = [names[round(i * last / (steps - 1))] if steps > 1 else names[0] for i in range(steps)]
    if len(names) > MAX_STEPS:
        raise ReviewError("The folder %s has %d screenshots and a run can show at most %d. Keep one per step, or ask for fewer steps."
                          % (folder, len(names), MAX_STEPS))
    out = []
    for i, f in enumerate(names, 1):
        p = os.path.join(folder, f)
        if not _is_picture(p):
            raise ReviewError("The file %s is named like a picture but is not one." % f)
        out.append({"n": i, "title": _title(f, i), "image": p})
    return out


def _tool(name, given):
    if given:
        given = _path(given)
        if os.path.isfile(given) and os.access(given, os.X_OK):
            return given
        raise ReviewError("%s was not found at %s, and a recording cannot be turned into steps without it." % (name, given))
    found = shutil.which(name)
    if not found:
        raise ReviewError("ffmpeg is not installed (no %s on this machine), and a recording cannot be turned into steps without it. "
                          "Give a folder of screenshots instead." % name)
    return found


def _run(cmd, what):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=FFMPEG_WAIT)
    except subprocess.TimeoutExpired:
        raise ReviewError("%s took longer than %d seconds and was stopped." % (what, FFMPEG_WAIT))
    except OSError as e:
        raise ReviewError("%s could not start: %s" % (what, e))


def _frames(ffprobe, video):
    """-> (when each frame of the picture track shows, in seconds from the start of the file, oldest first; how long the picture lasts).
    Read from the frames themselves, not the file's length: the sound can run longer, and a browser recording has no length at all."""
    r = _run([ffprobe, "-v", "error", "-select_streams", "V:0", "-show_entries",
              "packet=pts_time,duration_time,flags:stream=duration:format=start_time", "-of", "json", video], "Reading the recording")
    broken = ReviewError("The recording %s is broken or is not a video, so it cannot be turned into steps." % video)

    def num(v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None

    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise broken
    start = num((j.get("format") or {}).get("start_time")) or 0.0
    frames = sorted((num(p.get("pts_time")) - start, num(p.get("duration_time")) or 0.0)
                    for p in j.get("packets") or [] if num(p.get("pts_time")) is not None and "D" not in p.get("flags", ""))
    frames = [f for f in frames if f[0] > -0.001]
    if r.returncode != 0 or not frames:
        raise broken
    times = [max(0.0, t) for t, _ in frames]
    gaps = sorted(b - a for a, b in zip(times, times[1:]))
    end = times[-1] + (frames[-1][1] or (gaps[len(gaps) // 2] if gaps else MIN_GAP))
    said = num(((j.get("streams") or [{}])[0]).get("duration"))
    if said is not None and said - (end - times[0]) > max(1.0, said * 0.1):     # the file says more picture than is there
        raise ReviewError("The recording %s is cut off or damaged: only part of it can be read." % video)
    return times, end - times[0]


def steps_from_recording(video, out_dir, steps=None, ffmpeg=None):
    """One frame per step, spread over the whole recording (the first at 0, the last before the end). Frames are saved in out_dir.
    steps = how many frames (default DEFAULT_STEPS, at most MAX_STEPS; a recording with fewer different frames gives fewer)."""
    n = DEFAULT_STEPS if steps is None else steps
    _check_count(n)
    if not isinstance(video, str) or not video or not os.path.exists(_path(video)):
        raise ReviewError("There is no recording at %r." % (video,))
    video = _path(video)
    if not os.path.isfile(video):
        raise ReviewError("%s is a folder, not a recording." % video)
    if os.path.getsize(video) == 0:
        raise ReviewError("The recording %s is empty." % video)
    if not isinstance(out_dir, str) or not out_dir:
        raise ReviewError("There is no folder to put the frames in (got %r)." % (out_dir,))
    out_dir = _path(out_dir)
    exe = _tool("ffmpeg", ffmpeg)
    probe = _tool("ffprobe", os.path.join(os.path.dirname(exe), "ffprobe") if ffmpeg else None)
    times, length = _frames(probe, video)
    n = max(1, min(n, len(times), int(length / MIN_GAP)))
    picked, k = [], 0
    for i in range(n):                              # the frame on screen at each evenly spaced moment, each frame only once
        want = times[0] + length * i / n + 1e-6
        while k + 1 < len(times) and times[k + 1] <= want:
            k += 1
        if not picked or picked[-1] != times[k]:
            picked.append(times[k])
    out = []
    try:
        os.makedirs(out_dir, exist_ok=True)
        for i, t in enumerate(picked, 1):
            at = round(t, 3)
            dest = os.path.join(out_dir, "step-%02d.png" % i)
            if os.path.exists(dest):
                os.remove(dest)
            seek = max(0, math.floor(t * 1000) - 1) / 1000          # just before the frame, so the seek cannot step past it
            r = _run([exe, "-v", "error", "-y", "-ss", "%.3f" % seek, "-i", video, "-map", "0:V:0", "-frames:v", "1", "-update", "1", dest],
                     "Taking a frame from the recording")          # -update 1: a "%" in the folder name is just a "%"
            if r.returncode != 0 or not os.path.isfile(dest) or os.path.getsize(dest) == 0:
                raise ReviewError("Could not take a frame at %.1f seconds from %s (the recording may be cut off or damaged)." % (at, video))
            out.append({"n": i, "title": "%.1fs" % at, "image": dest, "at": at})
    except OSError as e:
        raise ReviewError("The frames cannot be saved in %s: %s" % (out_dir, e.strerror))
    return out


def build_steps(source, out_dir=None, steps=None, ffmpeg=None):
    """A folder of screenshots or a recording, by what the path is."""
    if not isinstance(source, str) or not source or not os.path.exists(_path(source)):
        raise ReviewError("There is no folder of screenshots or recording at %r." % (source,))
    if os.path.isdir(_path(source)):
        return steps_from_folder(source, steps=steps)
    if out_dir is not None:
        return steps_from_recording(source, out_dir, steps=steps, ffmpeg=ffmpeg)
    made = tempfile.mkdtemp(prefix="ghost-review-")
    try:
        return steps_from_recording(source, made, steps=steps, ffmpeg=ffmpeg)
    except BaseException:                       # no steps came of it, so nothing of it is left behind
        shutil.rmtree(made, ignore_errors=True)
        raise


# ---------------------------------------------------------------- the answer

def _num(v):
    if isinstance(v, float):
        return math.isfinite(v)
    return isinstance(v, int) and not isinstance(v, bool)          # never made a float here: a huge one does not fit


def _show(v):
    """A bad value, short enough to put in a sentence."""
    try:
        return repr(v)[:40]
    except ValueError:                                             # Python refuses to print a number with thousands of digits
        return "a number too long to print"


def _run_id(run_id):
    if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id) or ".." in run_id:
        raise ReviewError("The run id %r is not allowed (letters, digits, dot, dash and underscore; up to 120 characters)." % (run_id,))
    return run_id


def note(step, x, y, text):
    """One pinned note. step counts from 1; x and y are 0 to 1 of the screenshot."""
    if not isinstance(step, int) or isinstance(step, bool) or step < 1:
        raise ReviewError("A note's step must be a whole number from 1 up (got %s)." % _show(step))
    for name, v in (("x", x), ("y", y)):
        if not _num(v) or not 0 <= v <= 1:
            raise ReviewError("A note's pin %s must be a number from 0 to 1 (got %s)." % (name, _show(v)))
    t = learn_mod.clean_note(text)
    if not t:
        raise ReviewError("A note needs some words.")
    return {"step": step, "x": float(x), "y": float(y), "text": t}


def approve(run_id):
    return {"answer": "approve", "run_id": _run_id(run_id)}


def needs_work(run_id, notes):
    if not isinstance(notes, (list, tuple)) or not notes:
        raise ReviewError("Needs work must come with at least one note.")
    return {"answer": "needs_work", "run_id": _run_id(run_id),
            "notes": [note(n.get("step"), n.get("x"), n.get("y"), n.get("text")) if isinstance(n, dict) else note(None, None, None, None) for n in notes]}


def answer_line(answer):
    """The answer as ONE json line (line breaks inside a note are escaped, so it can never be two lines)."""
    return json.dumps(answer, separators=(",", ":"))


def read_answer(line, n_steps):
    """Parse and check an answer line against a run of n_steps steps. -> the answer dict, or ReviewError."""
    try:
        a = json.loads(line)
    except (TypeError, ValueError, RecursionError):
        raise ReviewError("The review answer is not one line of json.")
    if not isinstance(a, dict):
        raise ReviewError("The review answer must be a json object.")
    kind = a.get("answer")
    if kind == "approve":
        return approve(a.get("run_id"))
    if kind != "needs_work":
        raise ReviewError("The review answer must be approve or needs_work (got %r)." % (kind,))
    if not isinstance(a.get("notes"), list):
        raise ReviewError("Needs work must carry a list of notes.")
    out = needs_work(a.get("run_id"), a["notes"])
    for n in out["notes"]:
        if n["step"] > n_steps:
            raise ReviewError("A note is on step %d but the run has only %d steps." % (n["step"], n_steps))
    return out


# ---------------------------------------------------------------- the notes feed the brain

def _plain(s):
    return " ".join("".join(c if c.isprintable() else " " for c in str(s)).split())


def _note_text(answer, steps):
    """The notes as the user's own words, one string for the learn step. Each says which step it is on and where the pin is, so a
    line the brain writes can be about the right screen. Whole notes go in, in order, until the limit; the rest are counted."""
    title = {s["n"]: _plain(s.get("title") or "") for s in steps}
    notes = answer["notes"]
    left_out = " | (%d more notes left out)"
    parts, used = [], 0
    for i, n in enumerate(notes):
        what = title.get(n["step"])
        part = "Step %d%s, pin %d%% across and %d%% down: %s" % (n["step"], " (%s)" % what if what else "", round(n["x"] * 100), round(n["y"] * 100), n["text"])
        more = len(notes) - i - 1
        room = learn_mod.NOTE_MAX - used - (len(left_out % more) if more else 0)     # keep room to say what did not fit
        if parts:
            room -= 3
            if len(part) > room:
                parts.append("(%d more notes left out)" % (len(notes) - i))
                break
        parts.append(part[:room].rstrip())
        used += len(parts[-1]) + (3 if len(parts) > 1 else 0)
    return " | ".join(parts)


def learn_review(state, project, steps, answer):
    """Feed one answered review to the SAME learn step every click goes to. The run is ONE option (the run as shown):
    needs work = it was not it, with the notes as the user's words on why. An approval has no note and nothing it beat, so the
    learn step would only be told "(none)": no model call is made and no memory changes.
    Safe to call twice for one run id in one project: the second does nothing. A failed model call raises and changes nothing."""
    rid = _run_id(answer.get("run_id"))
    if answer.get("answer") == "approve":
        return {"applied": [], "right": False, "nothing_to_learn": "approved with no notes"}
    if answer.get("answer") != "needs_work":
        raise ReviewError("The review answer must be approve or needs_work.")
    shown = "A run of %d screenshots, step by step: %s." % (len(steps), "; ".join("step %d %s" % (s["n"], _plain(s.get("title") or "")) for s in steps))
    pick_id = "review:%s:%s" % (memory.safe_name(project), rid)
    moment = {"pick_id": pick_id, "project": project, "question": "review a run", "options": [shown]}
    click = {"chosen": None, "source": SOURCE, "action": "ask", "shown_order": [0], "note": _note_text(answer, steps)}
    return learn_mod.learn(moment, None, click, project, state, descs=[shown], shown=[0])


# ---------------------------------------------------------------- the loop-back

def _rel(project, run_id):
    return "%s/%s/%s.json" % (RUN_DIR, memory.safe_name(project), _run_id(run_id))


def _approved_at(key, run_id):
    return "%s/%s/approved/%s.json" % (RUN_DIR, key, _run_id(run_id))


def _approved_rel(project, run_id):
    return _approved_at(memory.safe_name(project), run_id)


def _projects(state):
    """The key of every project with a kept run (a folder's name is a key, never a name: _approved_at takes it as it is)."""
    memory.require_keys(state)
    root = state.path(RUN_DIR)
    return os.listdir(root) if os.path.isdir(root) else []


def _taken(rid):
    return ReviewError("A run called %r is already kept with its own answer; a changed one needs a new run id." % (rid,))


def save_run(state, project, steps, answer, came_from=None):
    """Keep a run and its answer, so a "needs work" can come back. came_from = the run id this run is the fixed version of.
    A kept run is never written over: the very same one can be saved again (a retry), anything else under its id is refused."""
    rid = _run_id(answer.get("run_id"))
    memory.require_keys(state)
    with state.lock():
        if answer.get("answer") != "approve" and os.path.exists(state.path(_approved_rel(project, rid))):
            raise _taken(rid)
        rnd, base = 1, rid
        if came_from is not None:
            if came_from == rid:
                raise ReviewError("The fixed run needs its own run id, not %r again." % (rid,))
            prev = load_run(state, came_from, project)
            if prev["answer"].get("answer") != "needs_work":
                raise ReviewError("The run %r was approved, so nothing can come back from it." % (came_from,))
            rnd, base = prev.get("round", 1) + 1, prev.get("base", came_from)
        old = state.read_json(_rel(project, rid), None)
        if old is not None and [old.get(k) for k in ("came_from", "answer", "steps")] != [came_from, answer, steps]:
            raise _taken(rid)
        rec = {"run_id": rid, "project": project, "steps": steps, "answer": answer, "came_from": came_from, "round": rnd, "base": base,
               "saved_at": time.time()}
        state.write_json(_rel(project, rid), rec)
    return rec


def load_run(state, run_id, project=None):
    """The kept run. Without a project the id is looked for in every project, and two of the same name are an error, never a guess."""
    name = _run_id(run_id) + ".json"
    memory.require_keys(state)
    if project is not None:
        found = [_rel(project, run_id)]
    else:
        found = ["%s/%s/%s" % (RUN_DIR, p, name) for p in _projects(state) if os.path.isfile(state.path(RUN_DIR, p, name))]
        if len(found) > 1:
            raise ReviewError("More than one project has a review run called %r; say which project." % (run_id,))
    rec = state.read_json(found[0], None) if found else None
    if isinstance(rec, dict) and project is not None and isinstance(rec.get("project"), str) and not memory.same_project(rec["project"], project):
        rec = None                                   # another project's run under this key: never this project's to read
    if not isinstance(rec, dict):
        if any(os.path.isfile(state.path(_approved_at(k, run_id))) for k in (_projects(state) if project is None else [memory.safe_name(project)])):
            raise ReviewError("The run %r was approved, so there is nothing to send back." % (run_id,))
        raise ReviewError("No review run called %r was kept." % (run_id,))
    return rec


def _next_id(base, rnd):
    """"<base>-r<round>". A base too long for that is shortened, with a short fingerprint so two long ids stay two ids."""
    tail = "-r%d" % rnd
    if len(base) + len(tail) > MAX_ID:
        mark = "-" + hashlib.sha1(base.encode()).hexdigest()[:8]
        base = base[:MAX_ID - len(mark) - len("-r%d" % MAX_ROUNDS)] + mark
    return _run_id(base + tail)


def _trail(state, rec):
    """Every earlier note, oldest round first."""
    chain, seen = [], set()
    while rec is not None and rec["run_id"] not in seen:
        seen.add(rec["run_id"])
        chain.append(rec)
        rec = load_run(state, rec["came_from"], rec["project"]) if rec.get("came_from") else None
    notes = []
    for r in reversed(chain):
        for n in r["answer"].get("notes") or []:
            notes.append(dict(n, round=r.get("round", 1)))
    return notes


def loop_back(state, run_id, fixed_steps, project=None):
    """The payload of the loop-back card ("how does it look now?"): the fixed run's steps, with the notes the person left earlier.
    Only a run that was answered "needs work" can come back."""
    rec = load_run(state, run_id, project)
    if rec["answer"].get("answer") != "needs_work":
        raise ReviewError("The run %r was approved, so there is nothing to send back." % run_id)
    rnd = rec.get("round", 1) + 1
    if rnd > MAX_ROUNDS:
        raise ReviewError("This run has been sent back %d times already." % MAX_ROUNDS)
    if not isinstance(fixed_steps, list) or not fixed_steps:
        raise ReviewError("The fixed run has no steps to show.")
    new_id = _next_id(rec.get("base", run_id), rnd)
    if any(os.path.exists(state.path(f(rec["project"], new_id))) for f in (_rel, _approved_rel)):
        raise ReviewError("The run %r was already sent back and answered as %r; send that one back instead." % (run_id, new_id))
    return {"card": "review", "mode": "loop_back", "question": "How does it look now?", "project": rec["project"], "run_id": new_id,
            "came_from": run_id, "round": rnd, "steps": fixed_steps, "earlier_notes": _trail(state, rec)}


def submit(state, project, steps, line, came_from=None):
    """What the window's answer goes through: check the line, keep a "needs work" run so it can come back (of an approval only
    the fact, so its id takes no notes later), learn from it.
    -> {"answer": the checked answer, "learned": what learn returned}"""
    a = read_answer(line, len(steps))
    if a["answer"] == "needs_work":
        save_run(state, project, steps, a, came_from=came_from)
    else:
        memory.require_keys(state)
        with state.lock():
            kept = state.read_json(_rel(project, a["run_id"]), None)
            if kept is not None and kept.get("answer") != a:      # an approval must not be dropped on top of kept notes
                raise _taken(a["run_id"])
            state.write_json(_approved_rel(project, a["run_id"]),
                             {"run_id": a["run_id"], "project": project, "came_from": came_from, "saved_at": time.time()})
    return {"answer": a, "learned": learn_review(state, project, steps, a)}
