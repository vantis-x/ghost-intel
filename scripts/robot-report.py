#!/usr/bin/env python3
"""Plain-words report for one robot rehearsal run.   robot-report.py LOGDIR PROJECTDIR PLUGINDIR   (called by robot-rehearsal.sh)
Reads forks.jsonl (written by robot-picker.py) and transcript.jsonl (claude's stream-json). Never changes anything."""
import json, os, re, subprocess, sys

os.environ.update(GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1")

UI = re.compile(r"\.(html?|css|scss|tsx|jsx|vue|svelte)$", re.I)


def rows(path):
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def main(log, proj, plugin):
    steps = {}
    forks, events = rows(os.path.join(log, "forks.jsonl")), rows(os.path.join(log, "transcript.jsonl"))
    calls, step, first_ui, first_ask, denied, errors, result = [], 0, None, None, [], [], {}
    failed = {}                      # tool_use id -> why it failed (a write a hook stopped never happened)
    for e in events:
        c = (e.get("message") or {}).get("content")
        for part in c if isinstance(c, list) else []:
            if part.get("type") == "tool_result" and part.get("is_error"):
                failed[part.get("tool_use_id")] = json.dumps(part.get("content"))
    for e in events:
        if e.get("type") == "result":
            result = e
        msg = e.get("message") or {}
        for part in msg.get("content") if isinstance(msg.get("content"), list) else []:
            if part.get("type") == "tool_use":
                step += 1
                inp = part.get("input") or {}
                text = inp.get("command") or inp.get("file_path") or ""
                if "ghost-fork" in text and re.search(r"\s(ask|refine)\s", text):
                    first_ask = first_ask or step
                    calls.append(text[:160])
                for word in ("plan", "satisfied", "refine", "finish"):
                    if "ghost-fork" in text and re.search(r"\s%s\s" % word, text):
                        steps.setdefault(word, 0)
                        steps[word] += 1
                if part.get("id") in failed and "hook error" in failed[part["id"]]:
                    denied.append(failed[part["id"]][:260])
                elif part.get("name") in ("Write", "Edit") and UI.search(inp.get("file_path", "")) and not first_ui \
                        and os.path.realpath(inp.get("file_path", "")).startswith(os.path.realpath(proj) + os.sep):   # option files in /tmp are the forks themselves
                    first_ui = (step, inp.get("file_path"))
            if part.get("type") == "tool_result":
                body = json.dumps(part.get("content"))
                if part.get("is_error") and "hook error" not in body:
                    errors.append(body[:160])
    print("ROBOT REHEARSAL REPORT")
    print("build steps run: %s" % (", ".join("%s x%d" % kv for kv in sorted(steps.items())) or "none of plan / satisfied / refine / finish"))
    print("final review ran: %s" % ("YES" if any(r.get("done_label") for r in forks) else "NO"))
    print("forks the picker answered: %d  (agent ran `ghost-fork ask` %d times)" % (len(forks), len(calls)))
    print("trigger fired: %s" % ("YES" if forks else "NO: no fork reached the picker"))
    for r in forks:
        gap = "first fork" if r.get("since_prev_fork_s") is None else "+%ss since previous" % r["since_prev_fork_s"]
        what = ("pressed %s" % r.get("done_label")) if r.get("done") else "None of these" if r.get("picked") is None else "picked card %d" % r["picked"]
        print("  fork %d  at %s  (%s)  %s of %d%s" % (r["fork"], "unknown" if r.get("since_start_s") is None else "%ss" % r["since_start_s"], gap, what,
                                                   len(r["options"]), "  [framed on what differs: %d cards]" % r["framed"] if r.get("framed") else ""))
        print("    question: %s" % r.get("question"))
        for i, o in enumerate(r["options"]):
            print("    %s %d. %s (%d chars)" % ("->" if i == r["picked"] else "  ", i, o["title"], o["chars"]))
    if first_ui and (not first_ask or first_ask > first_ui[0]):
        print("WARNING: first UI file written (step %d, %s) BEFORE any fork" % first_ui)
    print("hook stops (a tool call a hook refused): %d" % len(denied))
    for d in denied[:3]:
        print("  " + d)
    print("tool errors: %d" % len(errors))
    for d in errors[:5]:
        print("  " + d)
    if result:
        print("claude says: %s in %.0fs, %s turns, cost $%s" % (result.get("subtype"), (result.get("duration_ms") or 0) / 1000,
              result.get("num_turns"), result.get("total_cost_usd")))
        print("final words: %s" % (result.get("result") or "")[:400].replace("\n", " "))
    else:
        print("no result line in the transcript: the run did not finish")
    print("files in the project: %s" % ", ".join(sorted(os.listdir(proj))) if os.path.isdir(proj) else "no project folder")
    ghost_page = os.path.join(plugin, "bin", "ghost-page")
    if os.path.exists(ghost_page) and forks:
        try:
            p = subprocess.run([ghost_page, "print", "--project", forks[0]["project"] or ""], capture_output=True, text=True, timeout=60)
            print("intent page:\n" + (p.stdout or p.stderr).strip()[:1500])
        except (OSError, subprocess.SubprocessError) as e:
            print("intent page: could not be read (%s: %s)" % (type(e).__name__, e))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
