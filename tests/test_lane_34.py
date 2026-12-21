"""Lane 34: what the person decided on one page carries to the next page of the same project. No model call.

The rule, in one sentence: every choice the person settled on a page (a pick on a design card, or a decision the agent recorded from
chat with `ghost-fork decided`) is one short decision line (id, the question, what was decided, his why, the page), newest first and
retired once a newer one replaces it; only that project's next plan hands them over as `decided_before`, the agent reuses one only
for the same job and says so with `ghost-fork reused`, and the finish line counts what carried over and whether he changed it after.

Cases the brief does not name (written before the build): a refine pick reads as the agent's own label for the change; a pick whose
options differed only in look is left out, one with no dial record is kept; "none of these", a note with no pick, a card not
answered, a loop-back, a closing review and a `show` card are not decisions; Ghost Intel's own act is not his decision; another
project's picks never appear; the same question asked again on the same page keeps only the newer pick; the same question on two
pages keeps both, newest first; a refine on a section updates the earlier pick on that section; a decision later reversed in chat
retires the card; a chain of replacements keeps only the last; `decided` refuses a secret, a link, two lines, a copy too short to be
a sentence, a private why, an unknown or another project's --replaces, and keeps one row when run twice; two processes writing at
once keep every row; 40 decisions show the 12 newest and say so; `reused` refuses an unknown, a replaced or another project's id,
and a private --fork; the finish line names what carried over and counts a change after it; the project has no page on disk and
the project-files flag is on or off; a blind build's spot check prefers a carried-over decision to the look, then takes turns;
a torn fork log never breaks the plan; a plan with no decisions is exactly as before.
"""
import contextlib, io, json, os, subprocess, sys, threading
from unittest import mock

from ghost import builds, decisions, fork, memory
from ghost.state import State
from tests import support

P, Q = "harbor-dashboard", "fieldnote-app"


def card(state, fid, question, descs, chosen, project=P, build="staff-1216", action="asked", note=None, refine=None, section=None,
         ts=1.0, learned=("amount", "structure"), kind="taste", option_dials=None):
    """One answered card in the fork log, the way the live product writes it, plus its learn row (the dials its options differed on)."""
    row = {"event": "fork", "fork_id": fid, "project": project, "question": question, "options": ["<html>"] * len(descs),
           "prediction": {"descs": list(descs)}, "chosen": chosen, "action": action, "card": "refine" if refine else kind,
           "build": build, "ts": ts}
    if option_dials is not None:
        row["prediction"]["option_dials"] = option_dials
    for k, v in (("refine", refine), ("note", note), ("section", section)):
        if v is not None:
            row[k] = v
    state.append_jsonl("forks.jsonl", row)
    if learned is not None:
        state.append_jsonl("record.jsonl", {"pick_id": fid, "project": project, "chosen": chosen, "dials_learned": list(learned)})


EDITOR = ("Where should the editor open when you add a shift?",
          ["A dark side drawer fills the right edge.", "A dark centered modal card sits over a dimmed schedule. Short copy.",
           "A full page form."])
CLIENTS = ("How should the full client list be laid out?",
           ["Shows the client list as a wide table with labelled columns: client, status, last visit.", "A board of cards."])


def run(state, *argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fork.main(list(argv) + ["--state", state.root])
    return code, json.loads(out.getvalue())


class TheList(support.Base):
    def ids(self, project=P):
        return [d["id"] for d in decisions.listing(self.state, project)[0]]

    def test_a_card_pick_is_a_decision_with_its_question_pick_why_and_page(self):
        card(self.state, "f1-aaaaaa", *EDITOR, 1, note="keeps me on the schedule", ts=5)
        [d], total = decisions.listing(self.state, P)
        self.assertEqual(total, 1)
        self.assertEqual(d["id"], "f1-aaaaaa")
        self.assertEqual(d["question"], EDITOR[0])
        self.assertEqual(d["decided"], "A dark centered modal card sits over a dimmed schedule")
        self.assertEqual((d["note"], d["build"], d["from"]), ("keeps me on the schedule", "staff-1216", "a card"))
        self.assertNotIn("why", d)                      # a note is his words on the card, not always his reason: never called one

    def test_the_line_learned_from_a_pick_says_it_better_than_the_picture_reading(self):
        card(self.state, "f1-aaaaaa", *EDITOR, 1, ts=5)
        card(self.state, "f1-bbbbbb", *CLIENTS, 0, ts=6)
        ln = memory.lean(self.state, P)
        born = memory.new_line("P1", "Add and edit flows open in a centered box over the page. Short copy.", "layout", "x", 1,
                               where="editors", area="layout", noted=True)
        born.update(evidence=["f1-aaaaaa", "f9-later"])
        ln.lines.append(memory.set_intent(born, why="his reason", words="I want to keep the schedule in sight"))
        later = memory.new_line("P2", "Tables everywhere, from a later pick.", "layout", "x", 2, where="lists", area="layout")
        later.update(evidence=["f9-later", "f1-bbbbbb"])               # the clients pick is not where this line was born
        ln.lines.append(later)
        ln.save()
        mem = memory.sheet(self.state)                                 # a line shared across projects never says a project's decision
        shared = memory.new_line("S1", "Lists are boards of cards.", "layout", "x", 1, where="lists", area="layout", general=True)
        shared.update(evidence=["f1-bbbbbb"])
        mem.lines.append(shared)
        mem.save()
        got = {d["id"]: d for d in decisions.listing(self.state, P)[0]}
        self.assertEqual(got["f1-aaaaaa"]["decided"], "Add and edit flows open in a centered box over the page")
        self.assertEqual(got["f1-aaaaaa"]["why"], "I want to keep the schedule in sight")
        self.assertEqual(got["f1-bbbbbb"]["decided"], "Shows the client list as a wide table with labelled columns: client, status, last visit")
        self.assertTrue(got["f1-bbbbbb"]["picture"])                    # only how the picked option looked: the rule says when to use it
        self.assertNotIn("picture", got["f1-aaaaaa"])
        self.assertIn("picture", decisions.rule(2))

    def test_a_refine_pick_reads_as_the_agents_label_for_the_change(self):
        card(self.state, "f2-bbbbbb", "Round 1: pick a change to make, or This is it", ["Long reading A.", "Long reading B."], 1,
             refine=1, build="clients-1216")
        builds.record_round(self.state, "clients-1216", {"round": 1, "action": "asked", "chosen": 1, "fork_id": "f2-bbbbbb",
                                                         "picked_label": "Chart opens on the top 5 rows: less to scan first"})
        ln = memory.lean(self.state, P)                                 # the learn step wrote a line from this pick about his note
        other = memory.new_line("P1", "Pricing has three tiers.", "layout", "x", 1, where="pricing", area="layout", noted=True)
        other.update(evidence=["f2-bbbbbb"])
        ln.lines.append(memory.set_intent(other, why="x", words="Growth is the main one"))
        ln.save()
        [d], _ = decisions.listing(self.state, P)
        self.assertEqual(d["decided"], "Chart opens on the top 5 rows: less to scan first")
        self.assertEqual(d["question"], "what to change on the page")
        self.assertNotIn("why", d)

    def test_what_is_not_a_decision(self):
        card(self.state, "f3-none", *EDITOR, None, action="none")                  # none of these
        card(self.state, "f3-note", *EDITOR, None, action="note", note="make it calmer")   # a note, no pick
        card(self.state, "f3-away", *EDITOR, None, action="away")                  # nobody answered
        card(self.state, "f3-act", *EDITOR, 1, action="act")                       # Ghost Intel decided, not him
        card(self.state, "f3-loop", "card:loopback the drawer", ["Looks good", "Not yet"], 0, kind="loopback")
        card(self.state, "f3-sat", "Satisfied?", ["Yes", "Not yet"], 0, kind="satisfied")
        card(self.state, "f3-show", "Which background?", ["Dots", "Grid"], 1, kind="show")
        card(self.state, "f3-look", "Overall look", ["Night mode.", "Worksite yellow."], 1, learned=("color", "lightness", "warmth"))
        card(self.state, "f3-out", *EDITOR, 7)                                     # a pick past the options it had
        card(self.state, "f3-unrated", *CLIENTS, 0, learned=None)                  # no dial record: kept, it may be a real choice
        card(self.state, "f3-empty", *CLIENTS[:1], ["", ""], 0, build="other-page")      # no words to say what was picked
        self.assertEqual(self.ids(), ["f3-unrated"])

    def test_decisions_never_cross_projects(self):
        card(self.state, "f4-mine", *EDITOR, 1)
        card(self.state, "f4-other", *CLIENTS, 0, project=Q)
        said = decisions.said(self.state, Q, "Every task opens in a centered box over the page")["id"]
        self.assertEqual(self.ids(), ["f4-mine"])
        self.assertEqual(self.ids(Q), [said, "f4-other"])

    def test_the_same_question_on_the_same_page_keeps_the_newer_pick_on_two_pages_both(self):
        card(self.state, "f5-old", *EDITOR, 0, ts=1)
        card(self.state, "f5-new", *EDITOR, 1, ts=2)                      # the page reopened, asked again, a different pick
        card(self.state, "f5-other", *EDITOR, 2, build="clients-1216", ts=3)    # the same question on another page
        self.assertEqual(self.ids(), ["f5-other", "f5-new"])

    def test_a_refine_marks_every_earlier_decision_of_its_page_as_changed_after_it(self):
        card(self.state, "f6-pick", *EDITOR, 0, build="staff-1216", ts=1)                        # a side drawer
        card(self.state, "f6-list", *CLIENTS, 0, build="staff-1216", ts=2)
        card(self.state, "f6-other", *CLIENTS, 0, build="clients-1216", ts=3)                    # another page
        said = decisions.said(self.state, P, "The roster is a grid of staff rows against day columns", build="staff-1216")["id"]
        card(self.state, "f6-ref", "Round 1: pick a change", ["Editor as a centered box.", "Bigger rows."], 0, refine=1,
             build="staff-1216", ts=4e9)
        card(self.state, "f6-ref2", "Round 2: pick a change", ["A search box.", "No box."], 0, refine=2, build="staff-1216", ts=5e9)
        got = {d["id"]: d for d in decisions.listing(self.state, P)[0]}
        self.assertEqual(list(got)[:2], ["f6-ref2", "f6-ref"])                       # rounds stack: none retires another
        for old in ("f6-pick", "f6-list", said):
            self.assertEqual(got[old]["changed_after"], ["f6-ref", "f6-ref2"], old)      # the later change wins where they disagree
        self.assertEqual(got["f6-ref"]["changed_after"], ["f6-ref2"])
        self.assertNotIn("changed_after", got["f6-other"])
        self.assertNotIn("changed_after", got["f6-ref2"])
        self.assertIn("changed_after", builds.plan(self.state, P, "next-1", sections=["roster"])["decided_before_rule"])

    def test_two_questions_about_one_section_both_stand_the_same_question_again_keeps_the_newer(self):
        card(self.state, "f6-a", "How is the client list laid out?", ["A table.", "Cards."], 0, section="client list", ts=1)
        card(self.state, "f6-b", "How is the client list sorted?", ["By last visit.", "By name."], 0, section="client list", ts=2)
        card(self.state, "f6-c", "How is the client list sorted?", ["By last visit.", "By name."], 1, section="client list", ts=3)
        self.assertEqual(self.ids(), ["f6-c", "f6-a"])

    def test_a_torn_fork_log_never_breaks_the_plan(self):
        card(self.state, "f7-a", *EDITOR, 1)
        with open(self.state.path("forks.jsonl"), "a") as f:
            f.write('{"event": "fork", "fork_id": "f7-half\n')        # a bad line mid-file (gluing onto a torn LAST line is
        card(self.state, "f7-c", *CLIENTS, 0, ts=2)                     # state.append_jsonl's, lane 35): the rows around it are read
        out = builds.plan(self.state, P, "next-1", sections=["roster"])
        self.assertEqual([d["id"] for d in out["decided_before"]], ["f7-c", "f7-a"])

    def test_a_fork_row_written_twice_is_one_decision_and_replacing_it_ends(self):
        card(self.state, "f7-dup", *EDITOR, 1, ts=1)
        card(self.state, "f7-dup", *EDITOR, 1, ts=1)                    # the same card twice in the log
        self.assertEqual(self.ids(), ["f7-dup"])
        done = []
        t = threading.Thread(target=lambda: done.append(decisions.said(self.state, P, "Shift edits open in a side drawer instead",
                                                                        replaces="f7-dup")), daemon=True)
        t.start()
        t.join(support.patient(20))
        self.assertFalse(t.is_alive(), "decided --replaces never returned")
        self.assertEqual(self.ids(), [done[0]["id"]])

    def test_a_replacement_loop_in_a_hand_edited_file_never_spins(self):
        for a, b in (("d-one", "d-two"), ("d-two", "d-one")):                # each replaces the other
            self.state.append_jsonl(decisions.SAID, {"id": a, "project": P, "what": "Decision %s in plain words here" % a,
                                                     "replaces": b, "at": 1.0})
        errs = []
        def go():
            try:
                decisions.said(self.state, P, "A third decision about the same thing", replaces="d-one")
            except ValueError as e:
                errs.append(str(e))
        t = threading.Thread(target=go, daemon=True)
        t.start()
        t.join(support.patient(20))
        self.assertFalse(t.is_alive(), "the replacement walk never stopped")
        self.assertEqual(len(errs), 1)

    def test_a_torn_line_in_the_decisions_file_hides_nothing_and_the_next_decision_is_kept(self):
        decisions.said(self.state, P, "Lists of clients are tables with one row each")
        with open(self.state.path(decisions.SAID), "a") as f:
            f.write('{"id": "d-half", "project": "harb')
        new = decisions.said(self.state, P, "Editors open in a centered box over the page")["id"]
        decisions.said(self.state, P, "Charts open on the five rows that need attention most")
        self.assertEqual(len(self.ids()), 3)
        self.assertEqual(self.ids()[1], new)
        with open(self.state.path(decisions.SAID)) as f:
            lines = f.read().split("\n")
        self.assertEqual((len(lines), lines[-1], sum(1 for l in lines[:-1] if not l.strip())), (4, "", 0))   # one row a line, no blanks
        aside = [n for n in os.listdir(os.path.dirname(self.state.path(decisions.SAID))) if n.startswith(decisions.SAID + ".damaged-")]
        self.assertEqual(len(aside), 1)                                 # lane 35's reader set the torn line aside, every byte kept
        with open(os.path.join(os.path.dirname(self.state.path(decisions.SAID)), aside[0])) as f:
            self.assertIn('"d-half"', f.read())

    def test_an_unreadable_build_record_hides_nothing_else(self):
        card(self.state, "f7-b", *EDITOR, 1)
        os.makedirs(self.state.path("builds"), exist_ok=True)
        with open(self.state.path("builds", "half.json"), "w") as f:
            f.write('{"project": "harbor-dash')
        self.assertEqual(self.ids(), ["f7-b"])


class SaidInChat(support.Base):
    def said(self, *extra, project=P):
        return run(self.state, "decided", "--project", project, *extra)

    def test_a_stated_decision_joins_the_list_first_and_retires_the_one_it_replaces(self):
        card(self.state, "f8-card", *EDITOR, 1, ts=1)
        code, out = self.said("--what", "Shift edits open in a side drawer so the week stays in view", "--why", "he wants the week visible",
                              "--build", "Staff 1216", "--replaces", "f8-card")
        self.assertEqual(code, 0, out)
        [d], _ = decisions.listing(self.state, P)
        self.assertEqual((d["id"], d["from"], d["build"], d["why"]), (out["id"], "said in chat", "staff-1216", "he wants the week visible"))
        self.assertEqual(d["decided"], "Shift edits open in a side drawer so the week stays in view")
        code, again = self.said("--what", "Shift edits open as a full page after all, on second thought", "--replaces", out["id"])
        self.assertEqual([x["id"] for x in decisions.listing(self.state, P)[0]], [again["id"]])     # a chain keeps only the last

    def test_the_guard_refuses_what_must_not_be_kept_and_nothing_is_saved(self):
        for what in ("Logins use the password hunter2 for every staff account", "Links are tracked at https://example.com/go always",
                     "Two lines\nare not one decision here", "Use tables", "Call the owner on 555 123 4567 for every change"):
            code, out = self.said("--what", what)
            self.assertEqual((code, out["action"]), (1, "error"), what)
        code, out = self.said("--what", "Lists are tables")
        self.assertIn("what was decided", out["error"])                 # a decision's words, not the --goal's "who uses it"
        self.assertNotIn("who uses it", out["error"])
        code, out = self.said("--what", "Lists of people are tables with one row each", "--why", "mail me at a@b.co")
        self.assertEqual(code, 1, out)
        for bad in ("f-nope", "f9-q"):
            code, out = self.said("--what", "Lists of people are tables with one row each", "--replaces", bad)
            self.assertEqual(code, 1, out)
        card(self.state, "f9-q", *CLIENTS, 0, project=Q)                           # another project's id is unknown here
        code, out = self.said("--what", "Lists of people are tables with one row each", "--replaces", "f9-q")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.state.read_jsonl(decisions.SAID), [])

    def test_a_retired_decision_cannot_be_replaced_again_and_said_again_it_comes_back(self):
        old = decisions.said(self.state, P, "Shift edits open in a side drawer beside the week")["id"]
        new = decisions.said(self.state, P, "Shift edits open in a centered box over the week", replaces=old)["id"]
        code, out = self.said("--what", "Shift edits open as a full page form instead", "--replaces", old)
        self.assertEqual(code, 1, out)
        self.assertIn(new, out["error"])                                 # replace the one standing now
        self.assertEqual([d["id"] for d in decisions.listing(self.state, P)[0]], [new])
        back = decisions.said(self.state, P, "Shift edits open in a side drawer beside the week")["id"]
        self.assertNotEqual(back, old)
        self.assertEqual([d["id"] for d in decisions.listing(self.state, P)[0]], [back, new])

    def test_run_twice_it_keeps_one(self):
        a = self.said("--what", "Links are made and tracked in one place", "--build", "links-1")[1]
        b = self.said("--what", "Links are made and tracked in one place", "--build", "links-1")[1]
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(self.state.read_jsonl(decisions.SAID)), 1)

    def test_two_terminals_writing_at_once_keep_every_row(self):
        code = ("import sys; sys.path.insert(0, %r)\nfrom ghost import decisions\nfrom ghost.state import State\ns = State(%r)\n"
                "for i in range(15):\n    decisions.said(s, %r, 'Decision number %%d from terminal %%s, in plain words' %% (i, sys.argv[1]))\n"
                % (support.REPO, self.state.root, P))
        procs = [subprocess.Popen([sys.executable, "-c", code, t]) for t in "AB"]
        for p in procs:
            self.assertEqual(p.wait(timeout=support.patient(60)), 0)
        rows = self.state.read_jsonl(decisions.SAID)
        self.assertEqual(len(rows), 30)
        self.assertEqual(len({r["id"] for r in rows}), 30)
        self.assertEqual(decisions.listing(self.state, P)[1], 30)

    def test_forty_decisions_show_the_twelve_newest_and_say_so(self):
        for i in range(40):
            decisions.said(self.state, P, "Decision number %d, kept in plain words for the page" % i)
        shown, total = decisions.listing(self.state, P)
        self.assertEqual((len(shown), total), (12, 40))
        self.assertTrue(shown[0]["decided"].startswith("Decision number 39"))
        out = builds.plan(self.state, P, "next-1", sections=["roster"])
        self.assertEqual(len(out["decided_before"]), 12)
        self.assertIn("12 newest of 40", out["decided_before_rule"])


class ThePlan(support.Base):
    def test_the_plan_hands_the_list_over_with_its_rule_and_without_one_it_is_as_before(self):
        before = builds.plan(self.state, P, "next-0", sections=["roster"])
        self.assertNotIn("decided_before", before)
        card(self.state, "f10-a", *EDITOR, 1, ts=1)
        out = builds.plan(self.state, P, "next-1", sections=["roster"])
        self.assertEqual([d["id"] for d in out["decided_before"]], ["f10-a"])
        rule = out["decided_before_rule"]
        for words in ("same job", "Same as your", "ghost-fork reused", "--usual", "unsure, ask", "always asked"):
            self.assertIn(words, rule)
        self.assertEqual({k: v for k, v in out.items() if not k.startswith("decided_before")},
                         {k: v for k, v in before.items()} | {"build": "next-1"})
        self.assertNotIn("decided_before", builds.load(self.state, "next-1")["plan"])     # read fresh at every plan, never frozen

    def test_no_page_on_disk_and_the_project_files_flag_on_or_off_give_the_same_list(self):
        card(self.state, "f11-a", *EDITOR, 1, build="staff-1216")
        card(self.state, "f11-done", "Satisfied?", ["Yes", "Not yet"], 0, kind="satisfied", build="staff-1216")
        self.state.write_json("intent/%s.json" % P, {"folder": os.path.join(self.tmp, "gone"), "look": {"theme": "dark"}})
        seen = []
        for flag in ("", "1"):
            with support.mock.patch.dict(os.environ, {"GHOST_INTENT_FILES": flag}):
                seen.append(builds.plan(self.state, P, "next-" + (flag or "0"), sections=["roster"])["decided_before"])
        self.assertEqual(seen[0], seen[1])
        self.assertEqual([d["id"] for d in seen[0]], ["f11-a"])


class Reused(support.Base):
    def setUp(self):
        super().setUp()
        card(self.state, "f12-a", *EDITOR, 1, ts=1)
        card(self.state, "f12-b", *CLIENTS, 0, ts=2)
        card(self.state, "f12-q", *CLIENTS, 0, project=Q, ts=3)
        card(self.state, "f12-pic", "Which background?", ["Dots.", "Grid."], 1, ts=4)    # only its reading: marked picture
        for fid, what in (("f12-a", "Shift edits open in a centered box over the week"),
                          ("f12-b", "Client lists are tables with one row per client")):
            decisions.said(self.state, None, what, card=fid)                 # said in words right after the pick
        builds.plan(self.state, P, "tasks-1217", sections=["board"])

    def reuse(self, src, choice="the shift editor", build="tasks-1217", *extra):
        return run(self.state, "reused", "--build", build, "--fork", choice, "--from", src, *extra)

    def change(self, choice, what, build="tasks-1217"):
        return run(self.state, "decided", "--project", P, "--build", build, "--changes", choice, "--what", what)

    def finish(self):
        return builds.finish(self.state, P, "tasks-1217", self.state.read_jsonl("forks.jsonl"))

    def test_the_finish_line_counts_and_names_what_carried_over(self):
        self.assertEqual(self.reuse("f12-a")[0], 0)
        self.assertEqual(self.reuse("f12-b", "the client list")[0], 0)
        self.assertEqual(self.reuse("f12-b", "the client list")[0], 0)      # said twice: counted once
        out = self.finish()
        self.assertIn("2 carried over from your earlier pages (the shift editor, the client list)", out["line"])
        self.assertEqual((out["carried"], out["carried_changed"]), (2, 0))

    def test_a_change_marks_that_one_reuse_and_the_newer_decision_says_what_it_is_about(self):
        self.reuse("f12-a")
        code, out = self.change("The Shift Editor", "Shift edits open in a side drawer on this page instead")
        self.assertEqual(code, 0, out)
        got = self.finish()
        self.assertIn("1 carried over from your earlier pages (the shift editor; 1 changed after)", got["line"])
        self.assertEqual((got["carried"], got["carried_changed"]), (1, 1))
        self.assertEqual(decisions.score(self.state, P), {"carried": 1, "changed_after": 1})
        later = {d["id"]: d for d in decisions.listing(self.state, P)[0]}        # nothing retired: the old one may serve another choice
        self.assertIn("f12-a", later)
        self.assertEqual(later[out["id"]]["about"], "the shift editor")

    def test_one_decision_for_two_choices_counts_each_change_once(self):
        self.reuse("f12-a", "the shift editor")
        self.reuse("f12-a", "the booking editor")
        first = self.change("the shift editor", "Shift edits open in a side drawer on this page instead")[1]["id"]
        self.change("the shift editor", "Shift edits open in a full page form on this page in the end")   # edited again: still once
        self.assertEqual(builds.load(self.state, "tasks-1217")["reused"][0]["changed"], first)
        self.assertEqual((self.finish()["carried"], self.finish()["carried_changed"]), (2, 1))
        self.change("the booking editor", "Bookings open as a full page form on this page instead")
        out = self.finish()
        self.assertEqual((out["carried"], out["carried_changed"]), (2, 2))
        self.assertIn("(the shift editor, the booking editor; 2 changed after)", out["line"])

    def test_replaces_says_no_longer_true_and_is_not_a_change_count(self):
        self.reuse("f12-a")
        decisions.said(self.state, P, "Shift edits open in a side drawer on this page instead", build="tasks-1217", replaces="f12-a")
        self.assertEqual(self.finish()["carried_changed"], 0)

    def test_an_unknown_choice_is_refused_with_the_names_that_exist(self):
        self.reuse("f12-a")
        code, out = self.change("the booking editor", "Bookings open as a full page form on this page instead")
        self.assertEqual(code, 1, out)
        self.assertIn("'the shift editor'", out["error"])
        code, out = run(self.state, "decided", "--project", P, "--changes", "the shift editor", "--what", "Shift edits open in a drawer here")
        self.assertEqual(code, 1, out)                                    # no --build: which page carried it?
        self.assertNotIn("changed", builds.load(self.state, "tasks-1217")["reused"][0])

    def test_a_picture_entry_is_never_reused(self):
        listed = {d["id"]: d for d in decisions.listing(self.state, P)[0]}
        self.assertTrue(listed["f12-pic"]["picture"])
        self.assertNotIn("picture", listed["f12-a"])                       # said in words: no longer a picture
        code, out = self.reuse("f12-pic", "the background")
        self.assertEqual(code, 1, out)
        self.assertIn("--usual", out["error"])

    def test_a_page_never_carries_over_its_own_decision(self):
        own = decisions.said(self.state, P, "Task cards show the site name first on this page", build="tasks-1217")["id"]
        replan = builds.plan(self.state, P, "tasks-1217", sections=["board"])
        self.assertNotIn(own, [d["id"] for d in replan["decided_before"]])
        self.assertIn(own, [d["id"] for d in builds.plan(self.state, P, "tasks-1218", sections=["board"])["decided_before"]])
        code, out = self.reuse(own, "the task cards")
        self.assertEqual(code, 1, out)
        self.assertNotIn("reused", builds.load(self.state, "tasks-1217"))
        card(self.state, "f12-own", *CLIENTS, 1, build="tasks-1217", ts=9)    # a card answered on this page: its own too
        decisions.said(self.state, P, "Client lists here sort by last visit first", card="f12-own")
        code, out = self.reuse("f12-own", "the client list")
        self.assertIn("this page itself", out["error"])

    def test_refused_and_nothing_recorded(self):
        decisions.said(self.state, P, "The client list is a board of cards from now on", replaces="f12-b")
        for src, extra in (("f-nope", ()), ("f12-q", ()), ("f12-b", ())):            # unknown, another project's, replaced
            code, out = self.reuse(src, "the client list", "tasks-1217", *extra)
            self.assertEqual((code, out["action"]), (1, "error"), src)
        code, out = self.reuse("f12-a", "editor at a@b.co")
        self.assertEqual(code, 1, out)
        code, out = self.reuse("f12-a", "the shift editor", "never-planned")          # no plan: whose page is it?
        self.assertEqual(code, 1, out)
        code, out = self.reuse("f12-q", "the client list", "tasks-1217", "--project", Q)    # the plan says whose page: no flag for it
        self.assertEqual(code, 1, out)
        self.assertNotIn("reused", builds.load(self.state, "tasks-1217"))
        self.assertNotIn("reused", builds.load(self.state, "never-planned"))


class CardInWords(support.Base):
    def test_a_card_said_in_words_reads_that_way_the_newest_words_win(self):
        card(self.state, "f14-a", *EDITOR, 1, ts=1)
        code, out = run(self.state, "decided", "--card", "f14-a", "--what", "Editors open in a centered box over the page",
                        "--why", "keeps the week in sight")
        self.assertEqual(code, 0, out)
        [d] = decisions.listing(self.state, P)[0]
        self.assertEqual((d["id"], d["decided"], d["why"]), ("f14-a", "Editors open in a centered box over the page", "keeps the week in sight"))
        self.assertNotIn("picture", d)
        decisions.said(self.state, None, "Every add and edit opens in a centered box over the page", card="f14-a")
        self.assertEqual(decisions.listing(self.state, P)[0][0]["decided"], "Every add and edit opens in a centered box over the page")

    def test_words_bring_in_a_card_the_dials_called_look_only(self):
        card(self.state, "f14-look", "Where does the brief sit?", ["A band on top.", "A side note."], 0, learned=("color",))
        self.assertEqual(decisions.listing(self.state, P)[0], [])
        decisions.said(self.state, P, "Each page opens with its brief as a band across the top", card="f14-look")
        self.assertEqual([d["id"] for d in decisions.listing(self.state, P)[0]], ["f14-look"])

    def test_refused_and_nothing_kept(self):
        card(self.state, "f14-a", *EDITOR, 1)
        card(self.state, "f14-none", *EDITOR, None, action="none")
        card(self.state, "f14-q", *CLIENTS, 0, project=Q)
        for argv in (["--card", "f-nope"], ["--card", "f14-none"], ["--card", "f14-q", "--project", P],
                     ["--card", "f14-a", "--replaces", "f14-a"], ["--card", "f14-a", "--changes", "x", "--build", "b"]):
            code, out = run(self.state, "decided", "--what", "Editors open in a centered box over the page", *argv)
            self.assertEqual(code, 1, argv)
        code, out = run(self.state, "decided", "--card", "f14-a", "--what", "Use the password hunter2 for the editor box")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.state.read_jsonl(decisions.SAID), [])


class LookOrNot(support.Base):
    def test_with_no_learn_record_the_option_ratings_on_the_row_tell_the_look(self):
        rate = lambda **k: [dict({"amount": 2, "structure": 2, "color": 1}, **k), {"amount": 2, "structure": 2, "color": 3}]
        card(self.state, "f15-look", "Which accent?", ["Blue.", "Green."], 0, learned=None, option_dials=rate())
        card(self.state, "f15-shape", *CLIENTS, 0, learned=None, option_dials=rate(amount=4), ts=2)
        card(self.state, "f15-none", "How is the footer laid out?", ["Two columns.", "One."], 0, learned=None, ts=3)
        got = {d["id"]: d for d in decisions.listing(self.state, P)[0]}
        self.assertEqual(set(got), {"f15-shape", "f15-none"})
        self.assertTrue(got["f15-none"]["picture"])                       # nothing to tell by: never reused
        self.assertTrue(got["f15-shape"]["picture"])                      # a picture reading all the same

    def test_a_refine_label_with_nothing_to_tell_the_look_by_is_marked_picture(self):
        card(self.state, "f15-r", "Round 1: pick a change to make, or This is it", ["A.", "B."], 1, refine=1, build="c-1", learned=None)
        builds.record_round(self.state, "c-1", {"round": 1, "action": "asked", "chosen": 1, "fork_id": "f15-r",
                                                "picked_label": "The chart opens on the top five rows"})
        [d] = decisions.listing(self.state, P)[0]
        self.assertEqual((d["decided"], d.get("picture")), ("The chart opens on the top five rows", True))
        decisions.said(self.state, P, "Charts open on the top five rows so there is less to scan", card="f15-r")
        self.assertNotIn("picture", decisions.listing(self.state, P)[0][0])

    def test_a_card_whose_last_row_is_no_pick_is_not_a_decision(self):
        card(self.state, "f15-x", *CLIENTS, 0)
        card(self.state, "f15-x", *CLIENTS, None, action="none", ts=2)      # answered, then none of these on the same card
        self.assertEqual(decisions.listing(self.state, P)[0], [])

    def test_a_reason_given_later_is_kept_on_the_same_decision(self):
        first = decisions.said(self.state, P, "Links are made and tracked in one place")["id"]
        decisions.said(self.state, P, "Reports open on the latest week by default")
        again = decisions.said(self.state, P, "Links are made and tracked in one place", why="he lost links across tools")["id"]
        self.assertEqual(first, again)
        [newer, d] = decisions.listing(self.state, P)[0]                    # its place in the list is kept
        self.assertEqual((d["id"], d["why"]), (first, "he lost links across tools"))
        decisions.said(self.state, P, "Links are made and tracked in one place", why="one place to check every campaign")
        self.assertEqual(decisions.listing(self.state, P)[0][1]["why"], "one place to check every campaign")


class OutsideReview(support.Base):
    """The outside review of d14b313: eight exact bugs, and two small risks."""

    def setUp(self):
        super().setUp()
        card(self.state, "f16-a", *EDITOR, 1, ts=1)
        decisions.said(self.state, P, "Shift edits open in a centered box over the week", card="f16-a")
        builds.plan(self.state, P, "tasks-1217", sections=["board"])

    def test_every_command_line_the_rule_and_the_skill_show_runs_as_written(self):
        import re, shlex
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        skill = open(os.path.join(root, "skills", "ghost-intel", "SKILL.md")).read()
        texts = [decisions.RULE, decisions.SPOT_HOW, " ".join(skill.split())]
        shown = [m.group(0) for t in texts for m in re.finditer(r"ghost-fork (?:decided|reused)(?: --[^;`]*)", t)]
        self.assertGreaterEqual(len(shown), 5, shown)
        fill = {"build": "tasks-1217", "id": "f16-a", "fork_id": "f16-a", "project": P}
        def one(tok):
            if not (tok.startswith("<") and tok.endswith(">")):
                return tok
            name = tok[1:-1]
            if name in fill:
                return fill[name]
            return "the shift editor" if "choice" in name else "Shift edits open in a side drawer on this page instead"
        for line in sorted(shown, key=lambda l: "reused" not in l):          # carry over first, then change it
            argv = [one(t) for t in shlex.split(line.replace("[", " ").replace("]", " "))][1:]
            code, out = run(self.state, *argv)
            self.assertEqual(code, 0, (line, out))

    def test_changed_there_and_back_the_first_choice_is_newest_again(self):
        run(self.state, "reused", "--build", "tasks-1217", "--fork", "the shift editor", "--from", "f16-a")
        a, b = "Shift edits open in a side drawer on this page instead", "Shift edits open in a full page form on this page"
        for what in (a, b, a):
            self.assertEqual(run(self.state, "decided", "--build", "tasks-1217", "--changes", "the shift editor", "--what", what)[0], 0)
        about = [d for d in decisions.listing(self.state, P)[0] if d.get("about") == "the shift editor"]
        self.assertEqual(about[0]["decided"], a)
        self.assertEqual(len([d for d in about if d["decided"] == a]), 1)

    def test_another_projects_row_with_the_same_fork_id_hides_nothing(self):
        card(self.state, "f16-a", *EDITOR, None, project=Q, action="none", ts=2)
        self.assertEqual([d["id"] for d in decisions.listing(self.state, P)[0]], ["f16-a"])

    def test_words_said_for_an_old_answer_do_not_follow_a_new_one(self):
        card(self.state, "f16-a", *EDITOR, 0, ts=5)                            # answered again: the other option
        [d] = decisions.listing(self.state, P)[0]
        self.assertNotEqual(d["decided"], "Shift edits open in a centered box over the week")
        card(self.state, "f16-a", *EDITOR, 1, ts=6)                            # and back: those words fit again
        self.assertEqual(decisions.listing(self.state, P)[0][0]["decided"], "Shift edits open in a centered box over the week")

    def test_one_choice_carried_twice_is_one_entry_the_newest_source_wins(self):
        card(self.state, "f16-b", *CLIENTS, 0, ts=2)
        decisions.said(self.state, P, "Client lists are tables with one row per client", card="f16-b")
        run(self.state, "reused", "--build", "tasks-1217", "--fork", "the shift editor", "--from", "f16-a")
        code, out = run(self.state, "reused", "--build", "tasks-1217", "--fork", "The Shift Editor", "--from", "f16-b")
        self.assertEqual((code, out["carried"]), (0, 1))
        [e] = builds.load(self.state, "tasks-1217")["reused"]
        self.assertEqual(e["from"], "f16-b")

    def test_changes_with_replaces_is_refused(self):
        run(self.state, "reused", "--build", "tasks-1217", "--fork", "the shift editor", "--from", "f16-a")
        code, out = run(self.state, "decided", "--build", "tasks-1217", "--changes", "the shift editor", "--replaces", "f16-a",
                        "--what", "Shift edits open in a side drawer on this page instead")
        self.assertEqual(code, 1, out)
        self.assertNotIn("changed", builds.load(self.state, "tasks-1217")["reused"][0])

    def test_two_long_questions_alike_for_200_characters_both_stand(self):
        head = "When you add or change something on this page, " * 5
        card(self.state, "f16-q1", head + "where should the shift editor open?", ["A.", "B."], 0, build="b-2", ts=3)
        card(self.state, "f16-q2", head + "where should the booking editor open?", ["A.", "B."], 1, build="b-2", ts=4)
        ids = [d["id"] for d in decisions.listing(self.state, P)[0]]
        self.assertIn("f16-q1", ids)
        self.assertIn("f16-q2", ids)

    def test_one_odd_row_or_a_cut_character_never_hides_the_rest(self):
        for fid, pred in (("f-odd", ["not", "an", "object"]), ("f-odd2", {"descs": "one string"}), ("f-odd3", None)):
            for proj in (P, Q):
                self.state.append_jsonl("forks.jsonl", {"event": "fork", "fork_id": fid, "project": proj, "action": "asked",
                                                        "card": "taste", "chosen": 0, "prediction": pred})
        with open(self.state.path("forks.jsonl"), "ab") as f:
            f.write(b'{"event": "fork", "fork_id": "f-cut", "note": "caf\xc3"}\n')      # a character cut in half
        card(self.state, "f16-c", *CLIENTS, 0, ts=7)
        self.assertEqual([d["id"] for d in decisions.listing(self.state, P)[0]], ["f16-c", "f16-a"])

    def test_card_words_again_without_why_keep_the_reason_and_are_never_cut(self):
        decisions.said(self.state, None, "Shift edits open in a centered box over the week", why="keeps the week in sight", card="f16-a")
        long = "Every add and edit on a scheduling page opens in a centered box over the page, " * 2 + "never a drawer"
        decisions.said(self.state, None, long, card="f16-a")
        [d] = decisions.listing(self.state, P)[0]
        self.assertEqual((d["decided"], d["why"]), (long, "keeps the week in sight"))


class LastRound(support.Base):
    """The last round, after lane 35's log reader and writer came in."""

    def setUp(self):
        super().setUp()
        card(self.state, "f17-a", *EDITOR, 1, ts=1)
        decisions.said(self.state, P, "Shift edits open in a centered box over the week", card="f17-a")
        builds.plan(self.state, P, "tasks-1217", sections=["board"])

    def test_a_character_cut_at_the_end_of_the_decisions_file_never_stops_the_next_decision(self):
        with open(self.state.path(decisions.SAID), "ab") as f:
            f.write(b'{"id": "d-cut", "project": "harbor-dashboard", "what": "caf\xc3')
        code, out = run(self.state, "decided", "--project", P, "--what", "Lists of clients are tables with one row each")
        self.assertEqual(code, 0, out)
        self.assertEqual([d["decided"] for d in decisions.listing(self.state, P)[0]][0], "Lists of clients are tables with one row each")

    def test_one_odd_record_skips_that_row_only(self):
        card(self.state, "f17-b", *CLIENTS, 0, ts=2, learned=None)
        self.state.append_jsonl("record.jsonl", {"pick_id": "f17-b", "project": P, "dials_learned": 5})
        card(self.state, "f17-c", "How is the client list sorted?", ["By last visit.", "By name."], 1, ts=3, learned=None,
             option_dials=[{"amount": "two"}, {"amount": 3}])
        for row in ({"id": ["d-list"], "project": P, "what": "An id that is a list is no id at all"},
                    {"id": "d-when", "project": P, "what": "A time that is a word is no time at all", "at": "yesterday"},
                    {"card": ["f17-a"], "project": P, "chosen": 1, "what": "A card that is a list is no card at all"},
                    {"card": "f17-a", "project": P, "chosen": [1], "what": "A choice that is a list is no choice at all"}):
            self.state.append_jsonl(decisions.SAID, row)
        builds.record_round(self.state, "tasks-1217", {"round": 1, "fork_id": ["f17-a"], "picked_label": "A list for an id"})
        card(self.state, "f17-d", "Where does the brief sit?", ["A band on top.", "A side note."], 0, ts=4, learned=None)
        self.state.append_jsonl("record.jsonl", {"pick_id": "f17-d", "project": P, "dials_learned": [["amount"], "color"]})
        card(self.state, "f17-e", "How do the tabs read?", ["Words.", "Icons."], 0, ts="yesterday")
        card(self.state, ["f17-list"], "How do the filters sit?", ["Above.", "Beside."], 0, ts=5)
        ids = [d["id"] for d in decisions.listing(self.state, P)[0]]
        for fid in ("f17-a", "f17-b", "f17-c", "f17-d", "f17-e", "d-when"):
            self.assertIn(fid, ids)
        real = decisions._moved
        with mock.patch.object(decisions, "_moved", lambda learned, r: 1 / 0 if r["fork_id"] == "f17-b" else real(learned, r)):
            with self.assertRaises(ZeroDivisionError):
                decisions.listing(self.state, P)             # not swallowed: only odd-record errors are
        with mock.patch.object(decisions, "_moved", lambda learned, r: {}["x"] if r["fork_id"] == "f17-b" else real(learned, r)):
            ids = [d["id"] for d in decisions.listing(self.state, P)[0]]
        self.assertNotIn("f17-b", ids)                       # one pick that does not read skips that pick only
        self.assertIn("f17-a", ids)
        rec = builds.load(self.state, "tasks-1217")
        rec["reused"] = [{"fork": 5, "from": "f17-a"}]
        builds.save(self.state, "tasks-1217", rec)
        self.assertEqual(decisions.score(self.state, P), {"carried": 0, "changed_after": 0})
        self.assertEqual(run(self.state, "reused", "--build", "tasks-1217", "--fork", "the shift editor", "--from", "f17-a")[0], 0)
        self.assertEqual(run(self.state, "decided", "--build", "tasks-1217", "--changes", "the shift editor",
                             "--what", "Shift edits open in a side drawer on this page instead")[0], 0)
        self.assertEqual(decisions.score(self.state, P), {"carried": 1, "changed_after": 1})

    def test_two_changes_about_one_choice_keep_only_the_newest(self):
        run(self.state, "reused", "--build", "tasks-1217", "--fork", "the shift editor", "--from", "f17-a")
        first = decisions.said(self.state, P, "Shift edits open in a side drawer on this page instead", build="tasks-1217",
                               changes="the shift editor")["id"]
        second = decisions.said(self.state, P, "Shift edits open in a full page form on this page in the end", build="tasks-1217",
                                changes="The Shift Editor")["id"]
        ids = [d["id"] for d in decisions.listing(self.state, P)[0]]
        self.assertIn(second, ids)
        self.assertNotIn(first, ids)
        self.assertIn("f17-a", ids)                                       # the decision it carried over still stands

    def test_a_card_note_is_shown_only_when_it_passes_the_why_guard(self):
        card(self.state, "f17-n", *CLIENTS, 0, ts=2, note="mail the list to a@b.co first")
        card(self.state, "f17-m", "How is the client list sorted?", ["By last visit.", "By name."], 1, ts=3, note="newest first please")
        got = {d["id"]: d for d in decisions.listing(self.state, P)[0]}
        self.assertNotIn("note", got["f17-n"])
        self.assertTrue(got["f17-n"]["decided"].startswith("Shows the client list as a wide table"))     # the decision stays
        self.assertEqual(got["f17-m"]["note"], "newest first please")


LANDING = "relay-landing"      # the same three firm rules of his as tests/test_lane_33.py: color, type and the hero settle


def three_rules(state):
    sh = memory.sheet(state)
    for lid, text, where, area, topic in (("S81", "Colors stay to neutrals plus one accent.", "colors across the site", "look", "color"),
                                          ("S82", "Typography is one quiet grotesk.", "typography", "look", "type"),
                                          ("S83", "Hero sections are one big claim and one product shot.", "hero sections on landing pages",
                                           "layout", "hero")):
        line = memory.new_line(lid, text, topic, "x", sh.pick_no, where=where, area=area, general=True, noted=True)
        line.update(held=1.0, n_held=1)
        sh.lines.append(memory.set_intent(line, why="his reason for " + lid, words="his words"))
    sh.save()


class BlindSpotCheck(support.Base):
    def test_lane_33s_spot_fork_stays_and_the_agent_checks_a_decision_it_would_reuse_instead(self):
        three_rules(self.state)
        card(self.state, "f13-a", *EDITOR, 1, project=LANDING)
        out = builds.plan(self.state, LANDING, "b1", sections=["hero"], spot_check=True)
        self.assertEqual(sum(1 for f in out["forks"] if f.get("spot_check")), 1)          # lane 33 as it was
        for words in ("decided_before", "--spot-check", "--usual", "settled line"):
            self.assertIn(words, out["spot_check_before"])
        bare = builds.plan(self.state, "another-landing", "b9", sections=["hero"], spot_check=True)   # nothing decided before
        self.assertNotIn("spot_check_before", bare)
        self.assertEqual(sum(1 for f in bare["forks"] if f.get("spot_check")), 1)
        for off in (builds.plan(self.state, LANDING, "b3", sections=["hero"]),
                    builds.plan(self.state, LANDING, "c1", new=False, kinds=["brand-color"], spot_check=True)):
            self.assertNotIn("spot_check_before", off)


if __name__ == "__main__":
    import unittest
    unittest.main()
