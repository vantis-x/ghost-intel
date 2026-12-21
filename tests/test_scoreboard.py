"""Lane 13: the scoreboard that counts the change loop (ghost/scoreboard.py, bin/ghost-score, the prompt hook's time row).

The honest measure of Ghost Intel is how many corrections a person still types after a build. Everything here runs in a temp
folder: the "Claude Code session files" are a sandbox copy written by the test, never the real ~/.claude.
Run: python3 -m tests.test_scoreboard
"""
import ast, hashlib, json, os, resource, shutil, subprocess, time, unittest
from tests.support import patient
from unittest import mock
from datetime import datetime, timezone

from ghost import scoreboard
from tests.support import HermeticCase, REPO

# Real-style messages a person types after a build, each labelled by hand: is it a correction (a change to what was built)?
# The four from the brief come first. Questions, new features, approvals and chores are NOT corrections.
LABELLED = [
    ("looks good, ship it", False),
    ("make the header smaller", True),
    ("also add export", False),
    ("why is this blue?", False),
    # corrections
    ("the button is too small", True),
    ("can you make the cards a bit wider?", True),
    ("Hmm, I don't like the font. Use a serif", True),
    ("too much whitespace between sections", True),
    ("the colors feel off", True),
    ("move the logo to the left", True),
    ("go back to the old version of the nav", True),
    ("undo that", True),
    ("looks good but make the title bolder", True),
    ("why is this blue? it should be green", True),
    ("add more padding around the chart", True),
    ("add a bit more space under the title", True),
    ("the chart doesn't look right on mobile", True),
    ("that's not quite it, try something calmer", True),
    ("remove the footer", True),
    ("swap the two columns", True),
    ("center the headline", True),
    ("the save button doesn't work", True),
    ("less rounded corners please", True),
    ("could you tone down the shadows", True),
    ("it's too dark", True),
    ("Use the brand blue instead of purple", True),
    ("change the copy on the hero to something shorter", True),
    ("the spacing is off on the pricing cards", True),
    ("what if the sidebar was narrower?", True),
    ("ok now make the table denser", True),
    # not corrections
    ("perfect", False),
    ("thanks!", False),
    ("This is it", False),
    ("lgtm, commit it", False),
    ("add a dark mode toggle", False),
    ("now build the settings page", False),
    ("next, add a login page", False),
    ("can you add a CSV export button?", False),
    ("create a new onboarding screen", False),
    ("what font is this?", False),
    ("how does the chart get its data?", False),
    ("where is the config stored?", False),
    ("run the tests", False),
    ("push it", False),
    ("great work, what's next?", False),
    ("yes", False),
    ("explain how the refine rounds work", False),
    ("is this using the brand colors?", False),
    ("ok", False),
    ("make a new page for billing", False),
]
# Two more sets, written fresh after the first rules: B scored 26 of 40 and C 23 of 40 before the rules were widened. Both were then
# used to shape the rules (B: complaint words, C: "a plain remark about a part of the page is a correction"), so they are training now.
LABELLED += [
    ('the hero image is kinda blurry', True),
    ('nah the green clashes with the logo', True),
    ('can we try a different font for the nav', True),
    ('that gradient is a bit much', True),
    ('I preferred the first version', True),
    ('fonts too thin on mobile', True),
    ('headline is wrapping weird', True),
    ('the modal should close when I click outside', True),
    ('dial back the animation', True),
    ('give the cards some breathing room', True),
    ('the numbers on the chart overlap', True),
    ('put the CTA above the fold', True),
    ('not a fan of the purple', True),
    ('the logo looks squished', True),
    ('can the table be sortable by date', False),
    ('add a search bar to the header', False),
    ('we also need a pricing page', False),
    ('how long will the build take?', False),
    ('what does refine round mean', False),
    ('cool, commit and push', False),
    ("nice that's exactly it", False),
    ("let's work on the API next", False),
    ('write tests for this', False),
    ('can you explain the folder structure', False),
    ("good, what's left on the list?", False),
    ('the header should be sticky', True),
    ('make the footer links smaller and grey', True),
    ('swap the icons for outlined ones', True),
    ('the copy sounds too salesy', True),
    ('tagline is boring, punch it up', True),
    ('hmm the dark mode toggle is invisible', True),
    ('open the PR', False),
    ('deploy to staging', False),
    ('does this work on safari?', False),
    ('integrate stripe checkout', False),
    ('i like it', False),
    ('keep going', False),
    ('the spacing between sections feels inconsistent', True),
    ('buttons should be pill shaped', True),
    ('why did you pick inter?', False),
    ('the nav feels heavy', True),
    ('love the colors but the font is wrong', True),
    ('the graph legend is hidden behind the bars', True),
    ('could the hero be full width', True),
    ('the button text is hard to see', True),
    ('I want the sidebar collapsible', False),
    ('the empty state just says null lol', True),
    ('where do I set the api key?', False),
    ('hm, kind of looks like every other saas site', True),
    ('ok next the admin panel', False),
    ('why is the page so slow to load?', False),
    ('the price card for pro should stand out more', True),
    ("that's way better", False),
    ('revert the last change', True),
    ('the cards jump around when I hover', True),
    ('now hook it up to supabase', False),
    ("mobile menu doesn't open", True),
    ('rename the tab to Billing', True),
    ("what's the difference between the two options?", False),
    ('bring the old header back', True),
    ('all good', False),
    ('you missed the footer, it still has the old logo', True),
    ('can you add google login', False),
    ("those icons don't match the rest", True),
    ('make it feel more premium', True),
    ('the title is too close to the image', True),
    ('start the dev server', False),
    ('left align everything', True),
    ("great, let's move on", False),
    ('the dates show in the wrong format', True),
    ('hmm not sure about the teal', True),
    ('is it responsive?', False),
    ('text overflows the box on small screens', True),
    ('give me three more options for the hero', False),
    ('the shadows look dated', True),
    ("i'd go with something lighter for the background", True),
    ('show me the diff', False),
    ('the loader never stops spinning', True),
    ('lets add analytics', False),
    ('the second option was better', True),
]



# Set D: written by me once the first rules were frozen and scored once (38 of 40). The rules changed after it (the reviewer's
# false-alarm cases), so it is no longer a clean held-out set; it stays as a pinned regression set. The number to quote is BLIND.
HELD_OUT = [
    ('the testimonials section looks cheap', True),
    ('checkout button is greyed out even when the form is filled', True),
    ('can you walk me through the auth flow?', False),
    ('the font on the stats is giant', True),
    ('we need a settings screen too', False),
    ('yep that works', False),
    ('the chart colors are hard to tell apart', True),
    ('the onboarding steps feel long', True),
    ('hook up the email form to resend', False),
    ('this is close, just tighten the hero', True),
    ('the header overlaps the content when I scroll', True),
    ('are we using tailwind?', False),
    ('the logo is way too big on mobile', True),
    ('good. now the blog', False),
    ('the toast pops up twice', True),
    ('switch to a two column layout', True),
    ('run the linter', False),
    ('the table needs zebra rows', True),
    ('make a new component for the pricing toggle', False),
    ('those buttons look disabled', True),
    ('why are there two navs?', False),
    ('the copy reads like a robot wrote it', True),
    ('perfect, thank you', False),
    ('the images load slowly and pop in', True),
    ('kill the animation on the cards', True),
    ('add a footer with social links', False),
    ('search results are in random order', True),
    ("what's the hex code for the accent?", False),
    ('I still see the old purple in the sidebar', True),
    ('commit this please', False),
    ('the page title in the tab says vite app', True),
    ('nice, I like the spacing now', False),
    ('the second card is taller than the others', True),
    ('can we add dark mode later', False),
    ('the error message is too vague', True),
    ('the badge on pricing is misaligned', True),
    ('explain why you used a grid here', False),
    ('the sticky bar covers the button on iphone', True),
    ('ok ship it', False),
    ('headline needs more punch', True),
]

# THE number to quote. Written by a separate agent that never saw the rules (asked for realistic follow-ups after a build, half of
# them corrections, with tricky chores that start with a change verb or "no"), after the reviewer's cases were fixed, and scored ONCE:
# the rules were not changed after it was seen. Its misses and false alarms are pinned below, both kinds.
BLIND = [
("the logo looks squished", True),("the save button does nothing", True),("make the header bigger", True),("can you change the background to dark blue", True),
("looks good but the font is too small", True),("hmm not sure about the green, feels off", True),("the spacing between the cards is way too tight", True),
("its not centered", True),("this looks worse than the first version", True),("could you move the signup button above the fold?", True),
("the nav menu breaks on mobile", True),("fix the typo in the hero, it says 'welcom'", True),("the form submits but nothing shows up after, no confirmation", True),
("i dont love the hero image, too generic", True),("text is hard to read on that background", True),("remove the testimonials section", True),
("make the buttons rounded", True),("why is the footer floating in the middle of the page", True),("the dark mode toggle doesnt work", True),
("change the title to 'Parker Plumbing'", True),("too much white space at the top", True),("the colors are kinda boring", True),
("swap the order of pricing and features", True),("the images are stretched", True),("love it, but can the cta say 'Get started' instead", True),
("the animation is too slow", True),("its showing undefined where the user's name should be", True),("the cards overlap on tablet", True),
("use a serif font for the headings", True),("no, the button should be red not blue", True),("nope, wrong shade, go darker", True),
("the login page just reloads when i click submit", True),("i wanted it to look more minimal", True),("headline is too long", True),
("the sidebar is covering the content", True),("hmm the mobile version looks cramped", True),("the todo items dont save when i refresh", True),
("add padding around the form", True),("the contact link goes to a 404", True),("that gradient is ugly", True),("the delete button deletes the wrong item", True),
("can we make the logo larger and move it left", True),("text overflows the card on small screens", True),("this is not what i asked for, i said a grid not a list", True),
("the colors dont match my brand, should be teal", True),("keep the layout but make the font bolder", True),("the search bar is way too wide", True),
("dropdown doesnt close when i click outside", True),("icons are misaligned with the text", True),("the hover effect is too jumpy", True),
("it's a bit plain tbh", True),("the counter goes negative", True),("title cut off on iphone", True),("i think the hero text should be left aligned", True),
("turn the sidebar into a top bar", True),("switch the primary color to orange", True),("move the pricing table to its own section below", True),
("the chart is showing wrong numbers", True),("wording on the button is confusing", True),("the page loads with a flash of white before the dark theme kicks in", True),
("thanks, looks great!", False),("perfect, ship it", False),("how does the routing work here?", False),("can you add a blog page", False),
("now build an admin dashboard", False),("commit this", False),("push to github", False),("run the tests", False),("make sure the tests pass", False),
("use supabase for auth", False),("put it on github", False),("no, that's all", False),("nah that's fine", False),("nope all good", False),
("deploy it to vercel", False),("what framework did you use?", False),("add a pricing page too", False),("run npm run build and tell me if it passes", False),
("try running it on port 4000", False),("start the dev server", False),("keep going with the next feature", False),("keep the commit messages short", False),
("switch to the main branch", False),("switch to a new branch called redesign", False),("turn on strict mode in tsconfig", False),("fix the lint errors", False),
("remove the unused dependencies from package.json", False),("move the repo to my org on github", False),("change the git remote to the new repo", False),
("make a commit with message 'initial build'", False),("use pnpm instead of npm from now on", False),("add a feature where users can upload avatars", False),
("add tests for the signup flow", False),("no problem, thanks", False),("no worries, i'll check it tomorrow", False),
("nah dont change anything yet, just explain the file structure", False),("nope, that's everything for today", False),("explain what the useEffect does", False),
("start over with a fresh branch", False),("run the linter", False),("try it with node 20 and see if it installs", False),("put the env vars in a .env.example", False),
("move on to the api part", False),("turn off the dev server", False),("keep it as is", False),("change directory to the backend folder", False),
("use the stripe test keys for now when we set up payments", False),("add a new page for contact us", False),("is this responsive?", False),("wow nice", False),
("how long did that take", False),("can you also build a mobile app version", False),("remove the node_modules folder and reinstall", False),
("fix the failing ci build", False),("make a README", False),("make a pull request", False),("use TypeScript for the next module", False),
("nice. now do the checkout page", False),("where is the css file?", False),("add a database with postgres", False),
]
BLIND_MISSED = ["its not centered", "why is the footer floating in the middle of the page",
                "love it, but can the cta say 'Get started' instead", "the todo items dont save when i refresh", "the counter goes negative"]
BLIND_FALSE = ["try running it on port 4000", "use pnpm instead of npm from now on", "try it with node 20 and see if it installs"]


def iso(t):
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def user_row(session, cwd, t, text):
    return {"type": "user", "sessionId": session, "cwd": cwd, "timestamp": iso(t), "message": {"role": "user", "content": text}}


def tool_result_row(session, cwd, t):
    return {"type": "user", "sessionId": session, "cwd": cwd, "timestamp": iso(t),
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "make the header smaller"}]}}


def edit_row(session, cwd, t, tool="Write"):
    return {"type": "assistant", "sessionId": session, "cwd": cwd, "timestamp": iso(t),
            "message": {"role": "assistant", "content": [{"type": "tool_use", "name": tool, "input": {"file_path": cwd + "/a.html"}}]}}


def snapshot(root):
    out = []
    for d, _, files in os.walk(root):
        for f in sorted(files):
            p = os.path.join(d, f)
            with open(p, "rb") as fh:
                out.append((os.path.relpath(p, root), hashlib.sha1(fh.read()).hexdigest(), os.stat(p).st_mtime_ns))
    return sorted(out)


class Classify(unittest.TestCase):
    def test_the_four_from_the_brief(self):
        self.assertFalse(scoreboard.is_correction("looks good, ship it"))
        self.assertTrue(scoreboard.is_correction("make the header smaller"))
        self.assertFalse(scoreboard.is_correction("also add export"))
        self.assertFalse(scoreboard.is_correction("why is this blue?"))
        self.assertEqual(scoreboard.classify("also add export"), "feature")
        self.assertEqual(scoreboard.classify("why is this blue?"), "question")
        self.assertEqual(scoreboard.classify("looks good, ship it"), "approval")

    def measure(self, name, labelled):
        missed = sorted(m for m, want in labelled if want and not scoreboard.is_correction(m))
        false = sorted(m for m, want in labelled if not want and scoreboard.is_correction(m))
        pos = sum(1 for _, w in labelled if w)
        print("\n%s: caught %d of %d corrections, %d false alarms of %d" % (name, pos - len(missed), pos, len(false), len(labelled) - pos))
        return missed, false

    # Every set's result is PINNED, misses and false alarms both: any change to the rules, better or worse, fails here, so the
    # published numbers (scoreboard.MEASURED, the README) are re-measured and updated by hand, never left to drift.
    def test_shaping_sets_pinned(self):
        self.assertEqual(self.measure("shaping sets A+B+C", LABELLED),
                         (["could the hero be full width", "hm, kind of looks like every other saas site"], []))
        self.assertEqual(self.measure("set D", HELD_OUT), (["the onboarding steps feel long", "the toast pops up twice"], []))

    def test_blind_set_pinned(self):
        missed, false = self.measure("blind set", BLIND)
        self.assertEqual(missed, sorted(BLIND_MISSED))
        self.assertEqual(false, sorted(BLIND_FALSE))
        pos = sum(1 for _, w in BLIND if w)
        self.assertEqual(scoreboard.MEASURED, {"set": "blind, %d messages" % len(BLIND), "caught": [pos - len(missed), pos],
                                               "false_alarms": [len(false), len(BLIND) - pos]})

    def test_chores_that_start_with_a_change_verb(self):
        """The reviewer's cases (2026-12-11): a change verb or a "no" at the start is not, on its own, a correction."""
        for m in ("make sure the tests pass", "use supabase for auth", "put it on github", "no, that's all", "nah that's fine",
                  "nope all good", "it should be fine", "no worries", "keep it as is", "fix the lint errors", "switch to the main branch",
                  "remove the node_modules folder and reinstall", "make a pull request", "move on to the api part", "add that too please"):
            with self.subTest(m=m):
                self.assertFalse(scoreboard.is_correction(m))
        for m in ("no, the button should be red not blue", "nope, wrong shade, go darker", "remove the footer", "use a serif font for the headings"):
            with self.subTest(m=m):
                self.assertTrue(scoreboard.is_correction(m))

    def test_odd_input(self):
        for x in ("", "   ", None, 7, "?", "<command-name>/clear</command-name>"):
            self.assertFalse(scoreboard.is_correction(x))


class Scoring(HermeticCase):
    """A sandbox state folder and a sandbox copy of Claude Code's session files, built by hand."""

    T0 = 1_765_000_000.0          # a fixed clock: 2025-12-06, far from now, so "now" never matters

    def setUp(self):
        super().setUp()
        self.state = os.path.join(self.tmp, "ghost_state")
        self.sessions = os.path.join(self.tmp, "claude", "projects")
        os.makedirs(os.path.join(self.state, "builds"))
        os.makedirs(self.sessions)
        self.cwd = "/work/alpha"

    def write_jsonl(self, path, rows):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    def build(self, name, project, made, rounds=(), checks=(), finished=None):
        rec = {"build": name, "project": project, "plan": {"made": made, "asks": [], "decided": []},
               "rounds": [{"round": i + 1, "action": a, "at": t} for i, (a, t) in enumerate(rounds)],
               "checks": [{"action": a, "at": t} for a, t in checks]}
        if finished:
            rec["finished"] = {"at": finished, "line": "Ghost Intel: build done."}
        with open(os.path.join(self.state, "builds", "%s.json" % name), "w") as f:
            json.dump(rec, f)

    def forks(self, rows):
        self.write_jsonl(os.path.join(self.state, "forks.jsonl"), rows)

    def fork(self, project, build, t, action="asked", refine=None):
        r = {"event": "fork", "fork_id": "f%d" % int(t), "project": project, "build": build, "ts": t, "action": action}
        if refine:
            r["refine"] = refine
        return r

    def setup_two_builds(self):
        T = self.T0
        S = "sess-ghost"
        # the hook's rows: this session ran with Ghost Intel on, project alpha (the hook stores only time, session and project)
        self.write_jsonl(os.path.join(self.state, "prompt-times.jsonl"),
                         [{"ts": T, "session": S, "project": "alpha"}, {"ts": T + 3000, "session": S, "project": "alpha"}])
        # build 1: first prompt at T, plan at T+60, 3 forks asked (1 acted by the brain), 2 refine rounds, satisfied at T+20 min
        self.build("landing", "alpha", T + 60, rounds=[("refine", T + 900), ("done", T + 1200)], finished=T + 1230)
        self.forks([self.fork("alpha", "landing", T + 100), self.fork("alpha", "landing", T + 200),
                    self.fork("alpha", "landing", T + 300, action="none"), self.fork("alpha", "landing", T + 350, action="act"),
                    self.fork("alpha", "landing", T + 900, refine=1), self.fork("alpha", "landing", T + 1150, refine=2)])
        # build 2: starts at T+3000, one fork, never satisfied
        self.build("settings", "alpha", T + 3060)
        self.forks([self.fork("alpha", "settings", T + 3100)])
        tr = os.path.join(self.sessions, "-work-alpha", S + ".jsonl")
        self.write_jsonl(tr, [
            user_row(S, self.cwd, T, "build me a landing page"),
            edit_row(S, self.cwd, T + 400),                                     # the agent writes the page
            user_row(S, self.cwd, T + 500, "make the header smaller"),          # BEFORE the build ended: not after the build
            user_row(S, self.cwd, T + 1300, "looks good, ship it"),
            user_row(S, self.cwd, T + 1400, "make the header smaller"),          # correction 1
            tool_result_row(S, self.cwd, T + 1450),                             # a tool result is not a person typing
            user_row(S, self.cwd, T + 1500, "why is this blue?"),
            user_row(S, self.cwd, T + 1600, "also add export"),
            user_row(S, self.cwd, T + 1700, "the button is too small"),          # correction 2
            {"type": "user", "sessionId": S, "cwd": self.cwd, "timestamp": iso(T + 1750), "isMeta": True,
             "message": {"role": "user", "content": "make the header smaller"}},  # a meta row is not a person typing
            user_row(S, self.cwd, T + 3000, "now build the settings page"),
            user_row(S, self.cwd, T + 3500, "make it darker"),                   # inside build 2, which never ended: not counted
        ])
        # another project, so the all-projects view has two
        self.build("dash", "beta", T + 60, checks=[("done", T + 600)], finished=T + 620)
        self.forks([self.fork("beta", "dash", T + 120)])
        return T

    def test_per_build_counts(self):
        T = self.setup_two_builds()
        board = scoreboard.score(self.state, self.sessions, project="alpha")
        self.assertEqual([p["project"] for p in board["projects"]], ["alpha"])
        b1, b2 = board["projects"][0]["builds"]
        self.assertEqual(b1["build"], "landing")
        self.assertEqual(b1["forks_asked"], 3)        # asked + none; the one the brain decided is not "asked"
        self.assertEqual(b1["forks_acted"], 1)
        self.assertEqual(b1["refine_rounds"], 2)
        self.assertEqual(b1["corrections_after"], 2)
        self.assertEqual(b1["minutes_to_satisfied"], 20.0)   # first prompt T (from the hook's time row) to the "done" at T+1200
        self.assertTrue(b1["satisfied"])
        self.assertEqual(b2["build"], "settings")
        self.assertIsNone(b2["minutes_to_satisfied"])
        self.assertFalse(b2["satisfied"])
        self.assertIsNone(b2["corrections_after"])    # not ended yet: nothing is "after" it
        self.assertEqual(b2["forks_asked"], 1)

    def test_minutes_fall_back_to_the_transcript_then_the_build(self):
        T = self.T0
        self.build("solo", "gamma", T + 60, checks=[("done", T + 660)], finished=T + 700)
        self.write_jsonl(os.path.join(self.sessions, "-work-gamma", "s2.jsonl"), [user_row("s2", "/work/gamma", T, "build it")])
        b = scoreboard.score(self.state, self.sessions, project="gamma")["projects"][0]["builds"][0]
        self.assertEqual(b["minutes_to_satisfied"], 11.0)
        self.assertEqual(b["corrections_after"], 0)
        b = scoreboard.score(self.state, os.path.join(self.tmp, "none"), project="gamma")["projects"][0]["builds"][0]
        self.assertEqual(b["minutes_to_satisfied"], 10.0)    # no prompt found: counted from the plan, and marked so
        self.assertEqual(b["first_prompt_from"], "build")
        self.assertIsNone(b["corrections_after"])            # no session files: unknown, never a made-up 0

    def test_the_last_answer_decides_satisfied(self):
        T = self.T0
        self.build("flip", "delta", T, checks=[("done", T + 100)], rounds=[("none", T + 200)])
        b = scoreboard.score(self.state, self.sessions, project="delta")["projects"][0]["builds"][0]
        self.assertFalse(b["satisfied"])             # "Yes, I'm done" then a later round that ended in none is not a pass
        self.assertIsNone(b["minutes_to_satisfied"])

    def test_cli_one_project_and_all(self):
        self.setup_two_builds()
        env = dict(os.environ, GHOST_STATE=self.state)
        one = subprocess.run([os.path.join(REPO, "bin", "ghost-score"), "--project", "alpha", "--sessions", self.sessions],
                             capture_output=True, text=True, env=env, timeout=patient(30))
        self.assertEqual(one.returncode, 0, one.stderr)
        self.assertIn("alpha", one.stdout)
        self.assertNotIn("beta", one.stdout)
        line = next(l for l in one.stdout.splitlines() if "landing" in l)
        for bit in ("3 forks asked", "2 refine rounds", "2 corrections after", "20 min to satisfied"):
            self.assertIn(bit, line)
        allp = subprocess.run([os.path.join(REPO, "bin", "ghost-score"), "--sessions", self.sessions], capture_output=True, text=True,
                              env=env, timeout=patient(30))
        self.assertEqual(allp.returncode, 0, allp.stderr)
        self.assertIn("alpha", allp.stdout)
        self.assertIn("beta", allp.stdout)
        js = subprocess.run([os.path.join(REPO, "bin", "ghost-score"), "--json", "--sessions", self.sessions], capture_output=True,
                            text=True, env=env, timeout=patient(30))
        self.assertEqual(sorted(p["project"] for p in json.loads(js.stdout)["projects"]), ["alpha", "beta"])

    def test_cli_with_no_state_says_so(self):
        env = dict(os.environ, GHOST_STATE=os.path.join(self.tmp, "empty_ghost_state"))
        r = subprocess.run([os.path.join(REPO, "bin", "ghost-score"), "--sessions", self.sessions], capture_output=True, text=True,
                           env=env, timeout=patient(30))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No builds", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "empty_ghost_state")))   # reading never creates the state folder

    def old_session(self):
        T = self.T0 - 86400 * 30          # a month before: Ghost Intel was not installed
        S = "sess-old"
        self.write_jsonl(os.path.join(self.sessions, "-work-alpha", S + ".jsonl"), [
            user_row(S, self.cwd, T, "build me a landing page"),
            edit_row(S, self.cwd, T + 120),                                     # the build: the first file written
            user_row(S, self.cwd, T + 600, "make the header smaller"),          # 1
            edit_row(S, self.cwd, T + 650, "Edit"),
            user_row(S, self.cwd, T + 900, "why is this blue?"),
            user_row(S, self.cwd, T + 1200, "hmm, the colors feel off"),        # 2
            user_row(S, self.cwd, T + 1800, "less rounded corners please"),     # 3
            user_row(S, self.cwd, T + 2400, "looks good, ship it"),
        ])
        # a question-only session with no file written is not a build and is not counted
        self.write_jsonl(os.path.join(self.sessions, "-work-alpha", "talk.jsonl"),
                         [user_row("talk", self.cwd, T, "how does git rebase work?"), user_row("talk", self.cwd, T + 60, "make it shorter")])
        return S

    def test_before_baseline_from_sessions_without_ghost_intel(self):
        S = self.old_session()
        before = scoreboard.baseline(self.sessions, "alpha", ghost_sessions=set())
        self.assertEqual(before["sessions"], 1)
        self.assertEqual(before["corrections"], [3])
        self.assertEqual(before["minutes_to_last_correction"], [30.0])
        self.assertEqual(scoreboard.baseline(self.sessions, "alpha", ghost_sessions={S})["sessions"], 0)
        # the full scoreboard: the old session is "before"; sess-ghost (seen by the hook, and it wrote a file) is not
        self.setup_two_builds()
        self.assertEqual(scoreboard.score(self.state, self.sessions, project="alpha")["projects"][0]["before"]["corrections"], [3])
        # with no hook rows at all, sess-ghost has messages inside a build's span: Ghost Intel ran there before the hook kept
        # time rows, so it is still not "before"
        os.remove(os.path.join(self.state, "prompt-times.jsonl"))
        self.assertEqual(scoreboard.score(self.state, self.sessions, project="alpha")["projects"][0]["before"]["corrections"], [3])

    # ---- lane 13b: the outside review's eight findings, each a failing test first
    def board(self, project="alpha", **kw):
        return scoreboard.score(self.state, self.sessions, project=project, **kw)["projects"][0]

    def test_ghost_session_without_a_hook_row_is_not_before(self):
        """Review 2: no hook row and no mid-build chat message (choices were made in the picker window)."""
        T, S = self.T0, "sess-quiet"
        self.build("landing", "alpha", T + 60, checks=[("done", T + 600)], finished=T + 610)
        self.forks([self.fork("alpha", "landing", T + 100)])
        self.write_jsonl(os.path.join(self.sessions, "-work-alpha", S + ".jsonl"), [
            user_row(S, self.cwd, T, "build me a landing page"), edit_row(S, self.cwd, T + 300),
            user_row(S, self.cwd, T + 800, "make the header smaller")])
        p = self.board()
        self.assertEqual(p["builds"][0]["corrections_after"], 1)
        self.assertEqual(p["before"]["sessions"], 0)

    def test_parallel_builds_keep_their_own_corrections(self):
        """Review 3: two terminals in one project; each build gets only its own session's corrections."""
        T = self.T0
        self.build("landing", "alpha", T + 60, checks=[("done", T + 1200)], finished=T + 1210)
        self.build("settings", "alpha", T + 600, checks=[("done", T + 1000)], finished=T + 1010)
        self.write_jsonl(os.path.join(self.sessions, "-work-alpha", "s1.jsonl"), [
            user_row("s1", self.cwd, T, "build landing"), edit_row("s1", self.cwd, T + 300),
            user_row("s1", self.cwd, T + 1300, "make the header smaller"), user_row("s1", self.cwd, T + 1400, "the button is too small")])
        self.write_jsonl(os.path.join(self.sessions, "-work-alpha", "s2.jsonl"), [
            user_row("s2", self.cwd, T + 590, "build settings"), edit_row("s2", self.cwd, T + 700),
            user_row("s2", self.cwd, T + 1050, "looks good, ship it")])
        b = {x["build"]: x for x in self.board()["builds"]}
        self.assertEqual(b["landing"]["corrections_after"], 2)
        self.assertEqual(b["settings"]["corrections_after"], 0)

    def test_system_reminder_blocks_and_synthetic_rows(self):
        """Review 4: a real correction behind a leading system-reminder block counts; synthetic rows never become prompts."""
        T, S = self.T0, "s1"
        self.build("landing", "alpha", T + 60, checks=[("done", T + 600)], finished=T + 610)
        multi = {"type": "user", "sessionId": S, "cwd": self.cwd, "timestamp": iso(T + 800), "message": {"role": "user", "content": [
            {"type": "text", "text": "<system-reminder>be careful</system-reminder>"}, {"type": "text", "text": "make the header smaller"}]}}
        self.write_jsonl(os.path.join(self.sessions, "-work-alpha", S + ".jsonl"), [
            user_row(S, self.cwd, T - 1200, "<command-name>/clear</command-name>"),
            user_row(S, self.cwd, T, "build landing"),
            user_row(S, self.cwd, T + 50, "<task-notification>done</task-notification>"), edit_row(S, self.cwd, T + 100), multi])
        p = self.board()
        self.assertEqual(p["builds"][0]["corrections_after"], 1)
        self.assertEqual(p["builds"][0]["first_prompt"], T)
        self.assertIsNone(scoreboard._user_text(user_row(S, self.cwd, T, "<local-command-stdout>x</local-command-stdout>")))

    def test_first_prompt_is_not_taken_from_weeks_ago(self):
        """Review 5: a 30-day-old prompt in the project must not stretch a 10-minute build."""
        T = self.T0
        self.build("landing", "alpha", T, checks=[("done", T + 600)], finished=T + 610)
        self.write_jsonl(os.path.join(self.sessions, "-work-alpha", "old.jsonl"), [user_row("old", self.cwd, T - 2592000, "build me a page")])
        b = self.board()["builds"][0]
        self.assertEqual((b["first_prompt_from"], b["minutes_to_satisfied"]), ("build", 10.0))

    def test_refine_later_build_without_project_and_stale_finish(self):
        """Review 6: a build record with no project takes it from forks.jsonl; a continued build ignores its old finished time."""
        T = self.T0
        with open(os.path.join(self.state, "builds", "refine-later.json"), "w") as f:
            json.dump({"build": "refine-later", "rounds": [{"round": 1, "action": "asked", "at": T + 100}], "checks": []}, f)
        self.forks([self.fork("alpha", "refine-later", T + 100)])
        self.assertEqual([b["build"] for b in self.board()["builds"]], ["refine-later"])
        self.build("cont", "beta", T, checks=[("done", T + 600)], rounds=[("asked", T + 1000)], finished=T + 620)
        self.write_jsonl(os.path.join(self.sessions, "-work-beta", "sb.jsonl"), [
            user_row("sb", "/work/beta", T - 10, "build"), user_row("sb", "/work/beta", T + 900, "make the header smaller")])
        b = self.board("beta")["builds"][0]
        self.assertFalse(b["satisfied"])
        self.assertIsNone(b["ended"])
        self.assertIsNone(b["corrections_after"])
        self.build("cont", "beta", T, checks=[("done", T + 600)], rounds=[("asked", T + 1000), ("done", T + 1200)], finished=T + 620)
        b = self.board("beta")["builds"][0]
        self.assertEqual((b["ended"], b["corrections_after"]), (T + 1200, 0))

    def test_tilde_is_expanded(self):
        """Review 7: ~ in --sessions and CLAUDE_CONFIG_DIR."""
        home = os.path.join(self.tmp, "home")
        T = self.T0
        self.write_jsonl(os.path.join(home, "my_sessions", "-work-alpha", "s.jsonl"), [user_row("s", self.cwd, T, "build")])
        self.build("landing", "alpha", T + 60, checks=[("done", T + 600)], finished=T + 610)
        env = dict(os.environ, GHOST_STATE=self.state, HOME=home)
        out = subprocess.run([os.path.join(REPO, "bin", "ghost-score"), "--json", "--sessions", "~/my_sessions", "--no-before"],
                             capture_output=True, text=True, env=env, timeout=patient(30))
        self.assertEqual(json.loads(out.stdout)["projects"][0]["session_files"], 1, out.stderr)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "~/cfgdir", "HOME": home}):
            self.assertEqual(scoreboard.sessions_root(), os.path.join(home, "cfgdir", "projects"))

    def test_architecture_doc_is_current(self):
        with open(os.path.join(REPO, "docs", "architecture.md")) as f:
            doc = f.read()
        self.assertNotIn("three commands", doc)
        self.assertIn("ghost-score", doc)
        self.assertIn("prompt-times.jsonl", doc)


    def test_reads_only_and_stores_no_text(self):
        self.setup_two_builds()
        self.old_session()
        before_s, before_g = snapshot(self.sessions), snapshot(self.state)
        board = scoreboard.score(self.state, self.sessions)
        env = dict(os.environ, GHOST_STATE=self.state)
        out = subprocess.run([os.path.join(REPO, "bin", "ghost-score"), "--json", "--sessions", self.sessions], capture_output=True,
                             text=True, env=env, timeout=patient(30)).stdout
        self.assertEqual(snapshot(self.sessions), before_s, "the session files are read, never changed")
        self.assertEqual(snapshot(self.state), before_g, "scoring writes nothing to the state folder")
        dump = json.dumps(board) + out
        for text, _ in LABELLED + [("build me a landing page", 0), ("the colors feel off", 0), ("make it darker", 0)]:
            self.assertNotIn(text, dump, "message text must never appear in the scoreboard")
        self.assertIn("before", out)

    def test_default_session_folder(self):
        self.assertEqual(scoreboard.sessions_root(), os.path.join(os.environ["HOME"], ".claude", "projects"))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "cfg")}):
            self.assertEqual(scoreboard.sessions_root(), os.path.join(self.tmp, "cfg", "projects"))

    def test_broken_lines_are_skipped(self):
        T = self.setup_two_builds()
        tr = os.path.join(self.sessions, "-work-alpha", "sess-ghost.jsonl")
        with open(tr, "a") as f:
            f.write("{not json\n[1,2]\n" + json.dumps({"type": "user", "timestamp": "never", "message": {"content": "x"}}) + "\n")
        with open(os.path.join(self.state, "builds", "junk.json"), "w") as f:
            f.write("{oops")
        b1 = scoreboard.score(self.state, self.sessions, project="alpha")["projects"][0]["builds"][0]
        self.assertEqual(b1["corrections_after"], 2)


class Offline(unittest.TestCase):
    def test_no_network_and_no_process(self):
        with open(os.path.join(REPO, "ghost", "scoreboard.py")) as f:
            tree = ast.parse(f.read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                names.add((node.module or "").split(".")[0])
        self.assertFalse(names & {"socket", "urllib", "http", "requests", "subprocess", "ssl", "ftplib", "smtplib"}, names)
        self.assertNotIn("llm", names)


class PromptHook(HermeticCase):
    HOOK = os.path.join(REPO, "hooks", "prompt-nudge.sh")

    def run_hook(self, payload, env=None):
        e = dict(os.environ, **(env or {}))
        return subprocess.run(["bash", self.HOOK], input=json.dumps(payload), capture_output=True, text=True, env=e, timeout=patient(10))

    def rows(self, st):
        with open(os.path.join(st, "prompt-times.jsonl")) as f:
            return [json.loads(l) for l in f]

    def test_writes_time_session_project_only(self):
        st = os.path.join(self.tmp, "ghost_state")
        os.makedirs(st)
        secret = "make the header smaller \"cwd\": \"/evil\" session_id"
        r = self.run_hook({"session_id": "abc-1", "cwd": "/work/my app", "prompt": secret}, {"GHOST_STATE": st})
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        rows = self.rows(st)
        self.assertEqual(len(rows), 1)
        self.assertEqual(set(rows[0]), {"ts", "session", "project"})
        self.assertEqual((rows[0]["session"], rows[0]["project"]), ("abc-1", "my app"))
        self.assertLess(abs(rows[0]["ts"] - time.time()), 5)
        with open(os.path.join(st, "prompt-times.jsonl")) as f:
            self.assertNotIn("header", f.read())
        r = self.run_hook({"session_id": "abc-2", "cwd": "/work/x", "prompt": "y"}, {"GHOST_STATE": st, "GHOST_PROJECT": 'we"ird\\name'})
        rows = self.rows(st)
        self.assertEqual(rows[-1]["project"], 'we"ird\\name')

    def test_no_state_folder_no_write(self):
        st = os.path.join(self.tmp, "ghost_state")
        self.run_hook({"session_id": "abc", "cwd": "/w/p", "prompt": "x"}, {"GHOST_STATE": st})
        self.assertFalse(os.path.exists(st))       # the hook never creates the state folder

    def test_fast(self):
        """Best of 5 with a 500 KB message. CPU time (what the hook itself costs) is judged ALWAYS; wall time is also judged when the
        machine is not busy (a busy machine stretches wall time, not the hook's own work)."""
        st = os.path.join(self.tmp, "ghost_state")
        os.makedirs(st)
        data = json.dumps({"session_id": "k", "cwd": "/work/app", "prompt": "add a \"page\" " * 40000})
        walls, cpus = [], []
        for _ in range(5):
            r0, t = resource.getrusage(resource.RUSAGE_CHILDREN), time.perf_counter()
            subprocess.run(["bash", self.HOOK], input=data, capture_output=True, text=True, env=dict(os.environ, GHOST_STATE=st), check=True)
            walls.append(time.perf_counter() - t)
            r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
            cpus.append((r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime))
        wall, cpu = min(walls) * 1000, min(cpus) * 1000
        load = os.getloadavg()[0]
        print("\nprompt hook, 500 KB message, best of 5: %.0f ms wall, %.0f ms CPU (load %.1f on %d cores)" % (wall, cpu, load, os.cpu_count() or 1))
        self.assertLess(cpu, 250)
        if load <= (os.cpu_count() or 1):
            self.assertLess(wall, 250)

    def test_the_file_rotates_at_1_mb(self):
        st = os.path.join(self.tmp, "ghost_state")
        os.makedirs(st)
        cur, old = os.path.join(st, "prompt-times.jsonl"), os.path.join(st, "prompt-times.1.jsonl")
        row = json.dumps({"ts": 1000, "session": "s0", "project": "alpha"}) + "\n"
        with open(cur, "w") as f:
            f.write(row * (1024 * 1024 // len(row) + 10))           # just past 1 MB
        big = os.path.getsize(cur)
        self.run_hook({"session_id": "s1", "cwd": "/w/alpha", "prompt": "x"}, {"GHOST_STATE": st})
        self.assertEqual(os.path.getsize(old), big)                # the full file moved aside, whole
        self.assertEqual([r["session"] for r in self.rows(st)], ["s1"])
        with open(cur, "w") as f:
            f.write(row.replace("s0", "s2") * (1024 * 1024 // len(row) + 10))
        self.run_hook({"session_id": "s3", "cwd": "/w/alpha", "prompt": "x"}, {"GHOST_STATE": st})
        with open(old) as f:
            self.assertNotIn('"s0"', f.read())                     # the older one is replaced: two files, 2 MB at most
        self.assertEqual([r["session"] for r in self.rows(st)], ["s3"])
        # the scoreboard reads both files
        os.makedirs(os.path.join(st, "builds"))
        with open(os.path.join(st, "builds", "b.json"), "w") as f:
            json.dump({"build": "b", "project": "alpha", "plan": {"made": 1500}, "checks": [{"action": "done", "at": 2100}]}, f)
        b = scoreboard.score(st, os.path.join(self.tmp, "none"), "alpha")["projects"][0]["builds"][0]
        self.assertEqual((b["first_prompt"], b["minutes_to_satisfied"]), (1000, 18.3))

    def test_concurrent_hooks_do_not_lose_the_rotated_file(self):
        """Review 1: eight hooks fire at once on a file just past 1 MB; the rotated copy must survive whole."""
        st = os.path.join(self.tmp, "ghost_state")
        os.makedirs(st)
        cur, old = os.path.join(st, "prompt-times.jsonl"), os.path.join(st, "prompt-times.1.jsonl")
        row = json.dumps({"ts": 1000, "session": "s0", "project": "alpha"}) + "\n"
        with open(cur, "w") as f:
            f.write(row * (1024 * 1024 // len(row) + 10))
        big = os.path.getsize(cur)
        env = dict(os.environ, GHOST_STATE=st)
        procs = [subprocess.Popen(["bash", self.HOOK], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env=env, text=True) for _ in range(8)]
        for i, p in enumerate(procs):
            p.stdin.write(json.dumps({"session_id": "c%d" % i, "cwd": "/w/alpha", "prompt": "x"}))
            p.stdin.close()
        for p in procs:
            p.wait(timeout=patient(20))
        self.assertEqual(os.path.getsize(old), big)
        self.assertEqual(sorted(r["session"] for r in self.rows(st)), sorted("c%d" % i for i in range(8)))
        self.assertFalse(os.path.exists(os.path.join(st, ".prompt-times.lock")), "the lock is released")

    def test_sleep_forget_and_erase(self):
        st = os.path.join(self.tmp, "ghost_state")
        os.makedirs(st)
        self.run_hook({"session_id": "s1", "cwd": "/w/alpha", "prompt": "x"}, {"GHOST_STATE": st})
        with open(os.path.join(st, "prompt-times.jsonl"), "rb") as f:
            before = f.read()
        env = dict(os.environ, GHOST_STATE=st)
        for cmd in (["ghost-sleep", "run", "--state", st], ["ghost-fork", "seed", "--project", "alpha", "--forget", "--state", st]):
            with self.subTest(cmd=cmd[:2]):
                r = subprocess.run([os.path.join(REPO, "bin", cmd[0])] + cmd[1:], capture_output=True, text=True, env=env, timeout=patient(60))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                with open(os.path.join(st, "prompt-times.jsonl"), "rb") as f:
                    self.assertEqual(f.read(), before, "the time rows are not learned memory: sleep and forget leave them alone")
        shutil.rmtree(st)                                          # "Erase everything" (docs/privacy.md) is removing the folder
        self.run_hook({"session_id": "s2", "cwd": "/w/alpha", "prompt": "x"}, {"GHOST_STATE": st})
        self.assertFalse(os.path.exists(st), "after an erase the hook does not bring the folder back")

    def test_a_session_id_inside_the_message_is_not_used(self):
        st = os.path.join(self.tmp, "ghost_state")
        os.makedirs(st)
        self.run_hook({"prompt": 'x "session_id": "evil", "cwd": "/evil/place"', "session_id": "good", "cwd": "/w/real"}, {"GHOST_STATE": st})
        self.assertEqual([(r["session"], r["project"]) for r in self.rows(st)], [("good", "real")])


if __name__ == "__main__":
    unittest.main()
