"""Lane 14d: the four blockers found in the card windows. The window tests build the real Swift program once and load the card page in a
WKWebView that is never put on screen. No window is shown and no key is taken."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from tests.support import patient
from unittest import mock

from tests.support import REPO
from tests.test_cards import CardBase
from ghost import cards, fork

EVIL = "<img src=x onerror=\"window.__pwned=(window.__pwned||[]).concat('%s')\">"


def card_moment(kind, size, evil, **over):
    """A card block with the payload in every text an agent can supply."""
    n = {"assign": 4, "taste": 2}.get(kind, 2)
    det = {"steps": [evil("step"), evil("step2")], "step_times": [evil("steptime"), None], "log": evil("log") + "\nFAIL " + evil("logfail"),
           "rename": [evil("old"), evil("new")], "shot": "x\" onerror=\"window.__pwned=['shot']", "shot_size": [100, 200],
           "before": "x\" onerror=\"window.__pwned=['before']", "after": "x\" onerror=\"window.__pwned=['after']",
           "notes": [{"title": evil("notetitle"), "body": evil("notebody"), "at": [10, 10], "step": 1},
                     {"title": evil("note2"), "body": "", "at": None, "step": None}]}
    spec = {"kind": kind, "size": size, "width": cards.SIZES[size], "label": evil("label"), "title": evil("title"), "agent": evil("agent"),
            "project": evil("project"), "action": None if kind == "taste" else n - 1, "guess": 1, "sure": 50, "away": 90,
            "keys": {"1": 0, "2": 1}, "details": det,
            "choices": [{"label": evil("choice%d" % i), "initials": evil("initials%d" % i), "model": False} for i in range(n)]}
    spec.update(over)
    if kind == "taste":
        spec["pages"] = ["<html><body>one</body></html>", "<html><body>two</body></html>"]
    spec["html"] = cards.page(spec)
    return {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": spec,
            "queue": {"waiting": 2, "next": [], "items": [{"title": evil("uptitle"), "agent": evil("upagent"), "project": evil("upproject"),
                                                           "size": evil("upsize"), "wait_s": 5}]}}


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs macOS and swiftc to build the window")
class WindowCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        if os.environ.get("GHOST_TEST_WINDOW_BIN"):
            cls.bin = os.environ["GHOST_TEST_WINDOW_BIN"]
            return
        cls.bin = os.path.join(cls.dir, "ghost")
        subprocess.run(["bash", os.path.join(REPO, "window", "build.sh"), cls.bin], check=True, capture_output=True, timeout=patient(600))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def run_bin(self, *args):
        r = subprocess.run([self.bin] + list(args), capture_output=True, text=True, timeout=patient(90))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip().splitlines()[-1]

    def card_eval(self, moment, first, then):
        """Load the card offscreen, run `first` in it, wait, then -> what `then` returns (a JSON string)."""
        paths = []
        for name, text in (("m.json", json.dumps(moment)), ("first.js", first), ("then.js", then)):
            paths.append(os.path.join(self.dir, name))
            with open(paths[-1], "w") as f:
                f.write(text)
        return json.loads(self.run_bin("card-eval", "--moment", paths[0], "--first", paths[1], "--then", paths[2]))


PROBE = """JSON.stringify({pwned: window.__pwned || null, injected: document.querySelectorAll('[onerror]').length,
ready: document.body && document.body.dataset.ready, text: document.body ? document.body.textContent : ""})"""


class TestEscaping(WindowCase):
    """Blocker 3: every agent-supplied string is drawn as words, never as markup."""

    def test_feedback_note_contract_in_the_real_page(self):
        """Every row of the contract, and random mixes of them, through the shipped page in WebKit: the same answer as Python."""
        from ghost import feedback
        from tests.test_feedback import NOTES, mixed_up_notes
        first = SPY + """
        GHOST.press('3');
        const field = document.querySelector('[data-feedback-note]');
        window.boxes = %s.map(value => {
            field.value = value;
            field.dispatchEvent(new Event('input'));
            return document.querySelector('[data-note-preview]').textContent;
        });
        GHOST.press('escape'); 0""" % json.dumps([raw for raw, _ in NOTES] + mixed_up_notes(1000))
        boxes, note = self.card_eval(feedback.moment(), first, "JSON.stringify([boxes,__posts.find(p=>p.type==='answer').note])")
        self.assertEqual(len(boxes), len(NOTES) + 1000, "Scrub every note in the page")
        for (raw, expected), box in zip(NOTES, boxes):
            with self.subTest(note=raw):
                self.assertEqual(box, expected, "The page scrubs this note differently: fix the rule in ghost/feedback.py RULES so it "
                                 "means the same in JavaScript, or feedbackPreview in window/card.html")
                if os.environ.get("GHOST_SHOW_TABLE"):
                    print("| `%s` | `%s` | `%s` | `%s` |" % tuple(
                        t if len(t) < 130 else t[:20] + "... (%d characters)" % len(t) for t in (raw, expected, feedback.clean(raw), box)))
        for raw, box in zip(mixed_up_notes(1000), boxes[len(NOTES):]):
            self.assertEqual(box, feedback.preview(raw), "Python and the page disagree on %r: fix browser_pattern in ghost/feedback.py" % raw)
        self.assertEqual(note, boxes[-1], "Pass the displayed note to the picker bridge")

    def test_feedback_preview(self):
        from ghost import feedback
        m = feedback.moment()
        first = SPY + """
        GHOST.press('return');
        window.warning = document.querySelector('[data-result=sent]').classList.contains('shake');
        GHOST.press('2');
        const field = document.querySelector('[data-feedback-note]');
        field.value = '用户@example.org';
        field.dispatchEvent(new Event('input'));
        window.unicodeBox = document.querySelector('[data-note-preview]').textContent;
        field.value = 'api_key=abc123456789123456';
        field.dispatchEvent(new Event('input'));
        window.preview = document.querySelector('[data-note-preview]').textContent;
        GHOST.press('escape'); 0"""
        warning, preview, unicode_box, answers = self.card_eval(m, first,
            "JSON.stringify([warning,preview,unicodeBox,__posts.filter(p=>p.type==='answer')])")
        self.assertEqual(unicode_box, preview, "Scrub Unicode email addresses like the intent writer")
        self.assertTrue(warning, "Keep an unanswered card open")
        self.assertEqual(preview, "(removed)",
                         "Scrub the live note with the intent patterns")
        self.assertEqual([(r['feedback'], r['chosen'], r['note'], r['preview']) for r in answers],
                         [('closed', 1, '(removed)', preview)], "Pass only the scrubbed preview on deliberate send")

    def test_feedback_star_and_typing(self):
        from ghost import feedback
        for mode, result, label in (("page","opened","Opened GitHub. Thank you."),
                                    ("direct","starred","Starred. Thank you."),
                                    ("direct","opened","Opened GitHub. Thank you.")):
            with mock.patch.object(feedback, "star_mode", return_value=mode):
                m = feedback.moment()
            first = SPY + """
            const f=document.querySelector('[data-feedback-note]'), b=document.querySelector('[data-star]');
            f.focus();
            for (const key of ['1','5',' ','Enter']) f.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true}));
            b.click();
            window.before=[b.textContent,selected,__posts.filter(p=>p.star||p.type==='answer').length];
            feedbackStarClick({isTrusted:true});
            feedbackStarClick({isTrusted:true});
            GHOST.starResult('%s',1); GHOST.press('escape'); 0""" % result
            before, after, calls, starred = self.card_eval(m, first, """JSON.stringify([before,
              document.querySelector('[data-star]').textContent,__posts.filter(p=>p.star).map(p=>p.star),
              __posts.find(p=>p.type==='answer').starred])""")
            self.assertEqual(before, ["Star on GitHub" + (" ↗" if mode=="page" else ""), None, 0],
                             "Never trigger feedback actions from typing or an untrusted click")
            self.assertEqual((after,calls,starred), (label,[mode],result=="starred"),
                             "Only a confirmed star hides the button, never opening the repo page")

    def star_card(self, then, first="", mode="direct"):
        """The real page after a click on the star. Its long timers are kept in __timers, so nothing waits 4 or 17 real seconds."""
        from ghost import feedback
        with mock.patch.object(feedback, "star_mode", return_value=mode), \
                mock.patch.dict(os.environ, GHOST_FEEDBACK_URL="http://localhost:1"):
            m = feedback.moment()
        return self.card_eval(m, SPY + """
        window.__timers = [];
        const realTimer = window.setTimeout, realClear = window.clearTimeout;
        window.setTimeout = (fn, ms) => ms >= 4000 && ms !== 6000 ? __timers.push({fn, ms, on: true}) + 1e6 : realTimer(fn, ms);
        window.clearTimeout = id => { if (id > 1e6) __timers[id - 1e6 - 1].on = false; else realClear(id); };
        window.fire = ms => __timers.filter(t => t.on && t.ms === ms).forEach(t => { t.on = false; t.fn(); });
        window.fetch = async (url, options) => { window.sent = JSON.parse(options.body); return {status:200, json:async()=>({ok:true})}; };
        window.star = document.querySelector('[data-star]');
        window.look = () => [star.textContent, star.classList.contains('working'), star.disabled, star.getAttribute('aria-busy')];
        window.calls = () => __posts.filter(p => p.star).length;
        window.answers = () => __posts.filter(p => p.type === 'answer').map(p => [p.feedback, p.chosen, p.note, p.starred]);
        window.typeNote = text => { const f = document.querySelector('[data-feedback-note]'); f.value = text;
                                    f.dispatchEvent(new Event('input')); };
        feedbackStarClick({isTrusted: true}); %s; 0""" % first, then)

    def test_a_pending_star_never_locks_the_card(self):
        working = ["Star on GitHub", True, True, "true"]
        for act, result, chosen in (("GHOST.press('escape')", "closed", None), ("GHOST.press('space')", "later", None),
                                    ("document.querySelector('[data-close]').click()", "closed", None),
                                    ("document.querySelector('[data-later]').click()", "later", None),
                                    ("document.querySelector('[data-result=never]').click()", "never", None),
                                    ("GHOST.press('2'); GHOST.press('escape')", "closed", 1),
                                    ("document.querySelector('[data-choice=\"4\"]').click(); GHOST.press('space')", "later", 4)):
            with self.subTest(act=act):
                look, answers = self.star_card("(() => { const l = look(); typeNote('faster'); %s; return JSON.stringify([l, answers()]); })()" % act)
                self.assertEqual(look, working, "Show the quiet working state on the star button while it waits: fix starShow in window/card.html")
                self.assertEqual(answers, [[result, chosen, "faster", False]],
                                 "Only the star button may wait for GitHub: fix feedbackKey in window/card.html")

    def test_send_works_while_a_star_is_pending(self):
        shown, sent, before, after, answers = self.star_card("""(() => {
            const shown = document.querySelector('.outcome').innerText, before = look();
            GHOST.starResult('starred',1);
            const after = look();
            GHOST.press('escape');
            return JSON.stringify([shown, window.sent, before, after, answers()]);
        })()""", first="typeNote('faster'); GHOST.press('1'); GHOST.press('return')")
        self.assertIn("Sent. Thank you.", shown, "Send must not wait for GitHub: fix feedbackKey in window/card.html")
        self.assertEqual(sent["note"], "faster", "Send the note typed while the star was pending")
        self.assertEqual(before, ["Star on GitHub", True, True, "true"], "Keep the star waiting on the thank-you screen")
        self.assertEqual(after, ["Starred. Thank you.", False, True, "false"], "A star that lands after the send still shows")
        self.assertEqual(answers, [["sent", 0, "faster", True]], "Keep a star that lands after the send in the answer")

    def test_a_star_that_cannot_reach_github_says_so_and_can_be_tried_again(self):
        for mode, words in (("direct", "Star on GitHub"), ("page", "Star on GitHub \u2197")):
            with self.subTest(mode=mode):
                said, back, again, stale, late, answers = self.star_card("""(() => {
                    GHOST.starResult('failed',1);
                    const said = look();
                    fire(4000);
                    const back = look();
                    feedbackStarClick({isTrusted: true}); GHOST.starResult('failed',2);
                    feedbackStarClick({isTrusted: true});               // tried again while it still says it could not
                    fire(4000);                                         // the first message's clock must not touch the new try
                    const again = [look(), calls()];
                    const stale = __timers.filter(t => t.on).map(t => t.ms);
                    fire(17000);                                        // no answer at all from the window
                    GHOST.starResult('starred',3);                        // ...and then a late yes
                    const late = look();
                    fire(4000); GHOST.starResult('failed',3);
                    late.push(star.textContent);
                    GHOST.press('escape');
                    return JSON.stringify([said, back, again, stale, late, answers()]);
                })()""", mode=mode)
                self.assertEqual(said, ["Could not reach GitHub", False, False, "false"], "Say it when both ways fail: fix starResult in window/card.html")
                self.assertEqual(back, [words, False, False, "false"], "Return the button to its own words after a few seconds: fix starResult")
                self.assertEqual(again, [[words, True, True, "true"], 3], "A new click starts over: fix feedbackStarClick")
                self.assertEqual(stale, [17000], "Only the newest click's clock may run: clear starTimer in window/card.html")
                self.assertEqual(late, ["Starred. Thank you.", False, True, "false", "Starred. Thank you."],
                                 "A late yes wins, and nothing takes it back: fix starResult")
                self.assertEqual(answers, [["closed", None, "", True]], "Remember the star that did land")

    def test_retry_ignores_an_older_star_and_shows_both_failures(self):
        pending, visible, attempts = self.star_card("""(() => {
            fire(17000); feedbackStarClick({isTrusted:true});
            GHOST.starResult('failed',1); GHOST.starResult('starred',1);
            const pending=look();
            GHOST.starResult('failed',2);
            return JSON.stringify([pending,star.getClientRects().length && document.querySelector('.outcome').innerText,
                                   __posts.filter(p=>p.star).map(p=>p.attempt)]);
        })()""", first="window.fetch=async()=>({status:400}); GHOST.press('1'); GHOST.press('return')")
        self.assertIn("Could not reach GitHub", str(visible), "Move the pending star onto the failure panel in feedbackOutcome")
        self.assertEqual(pending[1:], [True, True, "true"], "Ignore older native results while the retry is pending")
        self.assertEqual(attempts, [1, 2], "Send the click number through the native draft bridge")

    def test_failed_star_stays_visible_when_send_fails_second(self):
        visible = self.star_card("JSON.stringify(document.querySelector('.outcome').innerText)",
                                 first="""window.fetch=async()=>({status:400});
                                 GHOST.press('2'); GHOST.press('return'); GHOST.starResult('failed',1)""")
        self.assertIn("Could not send right now", visible, "Show the failed Send on the outcome panel")
        self.assertIn("Could not reach GitHub", visible, "Keep the star error when replacing the form")

    def test_a_real_paste_longer_than_the_limit_keeps_the_full_preview(self):
        """An edit the way a person makes one: setting field.value skips the browser's own maxlength, and a cut paste sends its start."""
        from ghost import feedback
        for size, shown in ((500, "a" * 500), (501, "a" * 501), (900, "a" * 900)):
            with self.subTest(size=size):
                typed, box = self.card_eval(feedback.moment(), """
                document.querySelector('[data-feedback-note]').focus();
                document.execCommand('insertText', false, 'a'.repeat(%d)); 0""" % size, """JSON.stringify([
                document.querySelector('[data-feedback-note]').value.length, document.querySelector('[data-note-preview]').textContent])""")
                self.assertEqual(typed, size, "The field cut the paste before the scrub saw it: no maxlength on the note in window/card.html")
                self.assertEqual(box, shown, "Show the full scrubbed length for corrections: fix feedbackPreview in window/card.html")

    def test_shown_sent_and_stored_are_the_same_text(self):
        from ghost import feedback
        from ghost.state import State
        for raw, expected in (("my password is hunter2, see ~/notes/a", "my password is (removed), see (removed)"),
                              ('  api "~/my folder/x"  mailed me@example.org ', "api (removed) mailed (removed)"),
                              ("x" + " /a/b" * 49 + " end", "x" + " (removed)" * 49 + " end")):
            with self.subTest(note=raw[:50]), tempfile.TemporaryDirectory() as folder, \
                    mock.patch.dict(os.environ, GHOST_FEEDBACK="1", GHOST_FEEDBACK_TEST="1", GHOST_SHOW_CMD="fake", GHOST_TEST_GH="",
                                    GHOST_FEEDBACK_URL="http://localhost:1"):
                shown, sent, reply = self.card_eval(feedback.moment(), SPY + """
                window.fetch = async (url, options) => { window.noteSent = JSON.parse(options.body); return {status:200, json:async()=>({ok:true})}; };
                const f = document.querySelector('[data-feedback-note]');
                f.value = %s; f.dispatchEvent(new Event('input'));
                window.noteShown = document.querySelector('[data-note-preview]').textContent;
                GHOST.press('2'); GHOST.press('return'); 0""" % json.dumps(raw), """(() => { GHOST.press('escape');
                    return JSON.stringify([noteShown, noteSent, __posts.find(p => p.type === 'answer')]); })()""")
                state = State(os.path.join(folder, "state"))
                with mock.patch.object(fork, "_run_window", return_value=reply):
                    feedback.run(state)
                row = state.read_json(feedback.FILE, {})["history"][-1]
                self.assertEqual(shown, expected, "Show the scrubbed note: fix feedbackPreview in window/card.html")
                self.assertEqual((sent["note"], row["note"], row["result"]), (shown, shown, "sent"),
                                 "The box, the inbox and feedback.json must hold the same text: make clean() in ghost/feedback.py and "
                                 "feedbackPreview in window/card.html do the same steps")

    def test_inbox_limit_before_send_and_after_a_correction(self):
        from ghost import feedback
        with mock.patch.dict(os.environ, GHOST_FEEDBACK_URL="http://127.0.0.1:1"):
            m = feedback.moment()
        for raw, expected in (("x" + " /a/b" * 99 + " end", "x" + " (removed)" * 99 + " end"),
                              ("a" * 480 + " password hunter2 ok", "a" * 480 + " password (removed) ok"),
                              ("👍" * 501, "👍" * 501),
                              ("a" * 501, "a" * 501)):
            with self.subTest(size=len(expected)):
                shown, warning, armed, calls, ready, sent, result = self.card_eval(m, SPY + """
                (()=>{ window.requests=[];
                window.fetch=async(url,options)=>{
                    const note=JSON.parse(options.body).note; requests.push(note);
                    return {status:Array.from(note).length>500?400:200,json:async()=>({ok:true})};
                };
                const f=document.querySelector('[data-feedback-note]'), btn=document.querySelector('[data-result=sent]');
                const type=value=>{f.value=value; f.dispatchEvent(new Event('input'))};
                GHOST.press('3'); type(%s); GHOST.press('3');
                window.limitProbe=[document.querySelector('[data-note-preview]').textContent,
                    document.querySelector('.feedback').innerText,btn.classList.contains('on')];
                btn.click(); GHOST.press('return');
                window.limitProbe.push(requests.length);
                type('a'.repeat(478)+' password hunter2 ok');
                window.limitProbe.push(btn.classList.contains('on'));
                GHOST.press('return'); })(); 0""" % json.dumps(raw),
                "JSON.stringify([...window.limitProbe,window.requests,document.querySelector('.outcome').innerText])")
                self.assertEqual(shown, expected, "Keep the complete scrubbed text available for correction")
                self.assertEqual((armed, calls), (False, 0), "Block click and Return before sending any oversized preview")
                excess = len(expected) - 500
                self.assertIn(f"{excess} character{'s' if excess != 1 else ''} too long", warning,
                              "Show the exact excess before Send")
                self.assertIn("Sent. Thank you.", result, "Confirm the corrected note with the inbox before closing")
                self.assertEqual((ready, sent), (True, ["a"*478+" password (removed) ok"]),
                                 "Rearm Send at exactly 500 scrubbed characters and submit once")

    def test_feedback_inbox(self):
        from ghost import feedback
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        received = []

        class Inbox(BaseHTTPRequestHandler):
            def reply(self, code):
                self.send_response(code)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Methods", "POST")
                self.end_headers()

            def do_OPTIONS(self):
                self.reply(204)

            def do_POST(self):
                received.append((self.headers.get("Cookie"), self.headers.get("Content-Type"),
                                 json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.reply(int(self.path[1:]))
                self.wfile.write(b'{"ok":true}')

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Inbox) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                for status in (200, 400, 429, 500):
                    url = "http://127.0.0.1:%d/%d" % (server.server_port, status)
                    with mock.patch.dict(os.environ, GHOST_FEEDBACK_URL=url):
                        m = feedback.moment()
                    first = SPY + """
                    GHOST.press('1');
                    const f = document.querySelector('[data-feedback-note]');
                    f.value = "Fewer tokens at ~/private/app hide abc.def123.ghi.jkl and abc123/def456/ghi789";
                    f.dispatchEvent(new Event('input'));
                    GHOST.press('return'); GHOST.press('return'); 0"""
                    text, replies = self.card_eval(m, first, """(() => {
                       const text = document.querySelector('.feedback').innerText;
                       GHOST.press('escape');
                       return JSON.stringify([text,__posts.filter(x=>x.type==='answer')]);
                    })()""")
                    self.assertEqual(len(received), (200,400,429,500).index(status)+1, "Post exactly once per deliberate Send")
                    self.assertEqual(received[-1], (None, "application/json", dict(answer="It's great: I'd miss it if it was gone",
                                     note="Fewer tokens at (removed) hide (removed) and (removed)",
                                     version=m["card"]["version"], macos=m["card"]["macos"])),
                                     "Send only the scrubbed answer, optional note, version and macOS")
                    self.assertIn("Sent. Thank you." if status == 200 else "Could not send right now.", text,
                                  "Report the actual inbox result")
                    self.assertEqual([r["feedback"] for r in replies], ["sent" if status == 200 else "failed"],
                                     "Return the acknowledged outcome on close")
            finally:
                server.shutdown()
                worker.join()

    def test_feedback_network_failures(self):
        from ghost import feedback
        for response in ("throw new Error('offline')", "return {status:200,json:async()=>({ok:false})}",
                         "return new Promise((_,reject)=>options.signal.onabort=reject)"):
            first = SPY + """
            const oldTimer=window.setTimeout;
            window.setTimeout=(fn,ms)=>oldTimer(fn,ms===6000?0:ms);
            window.fetch=async(url,options)=>{window.body=JSON.parse(options.body); %s};
            GHOST.press('5'); GHOST.press('return'); 0""" % response
            with mock.patch.dict(os.environ, GHOST_FEEDBACK_URL="http://localhost:1"):
                m = feedback.moment()
            text, body = self.card_eval(m, first, "JSON.stringify([document.querySelector('.feedback').innerText,window.body])")
            self.assertIn("Could not send right now.", text, "Display an error on timeout, offline or invalid acknowledgement")
            self.assertEqual(set(body), {"answer","version","macos"}, "Omit the empty note")

    def test_a_markup_payload_in_every_field_is_only_words(self):
        for kind, size in (("ship", "small"), ("rename", "small"), ("compare", "medium"), ("review", "medium"), ("assign", "medium"),
                           ("taste", "large")):
            with self.subTest(kind=kind):
                out = self.card_eval(card_moment(kind, size, lambda w: EVIL % w), "0", PROBE)
                self.assertEqual((out["ready"], out["pwned"], out["injected"]), ("1", None, 0))
                self.assertIn("<img src=x onerror=", out["text"])

    def test_a_script_opening_inside_a_title_does_not_break_the_page(self):
        evil = lambda w: "<!--<script>" + w
        out = self.card_eval(card_moment("ship", "small", evil), "0", PROBE)
        self.assertEqual(out["ready"], "1")
        self.assertIn("<!--<script>title", out["text"])


STATE = "JSON.stringify({mark: window.__mark || null, url: location.href})"


class TestNavigation(WindowCase):
    """Blocker 4: after the first load nothing moves the card page: not a script, not a link, not a reload."""

    def assert_stays(self, attempt):
        m = card_moment("ship", "small", lambda w: w)
        out = self.card_eval(m, "window.__mark = 1; setTimeout(() => { %s }, 0); 0" % attempt, STATE)
        self.assertEqual(out["mark"], 1, "the card page was replaced by: " + attempt)
        self.assertTrue(out["url"].startswith("file:///ghost-card/card.html"), out["url"])

    def test_a_script_cannot_move_the_page(self):
        self.assert_stays("location.href = 'data:text/html,gone'")
        self.assert_stays("location.replace('about:blank')")

    def test_a_reload_is_refused(self):
        self.assert_stays("location.reload()")

    def test_a_meta_refresh_is_refused(self):
        self.assert_stays("const m = document.createElement('meta'); m.httpEquiv = 'refresh'; m.content = '0;url=about:blank'; "
                          "document.head.appendChild(m)")

    def test_a_link_is_not_followed(self):
        self.assert_stays("const a = document.createElement('a'); a.href = 'data:text/html,gone'; document.body.appendChild(a); a.click()")

    def test_the_taste_builds_load_in_their_frames_and_their_scripts_run(self):
        """Lane 18: with no drawn picture, a build runs its own scripts (it was frozen on "Loading..." before), in a frame without the
        card page's origin: the card page cannot reach into it."""
        draw = ("<html><body>Loading...<script>document.body.textContent='%s';"
                "setInterval(function(){parent.postMessage(document.body.textContent,'*')},50)</script></body></html>")
        m = card_moment("taste", "large", lambda w: w)
        m["card"]["pages"] = [draw % "one", draw % "two"]
        m["card"]["html"] = cards.page(m["card"])
        out = self.card_eval(m, "window.__got = []; addEventListener('message', e => window.__got.push(String(e.data))); 0",
                             "JSON.stringify({got: [...new Set(window.__got)].sort(), "
                             "reach: [...document.querySelectorAll('iframe')].map(f => f.contentDocument === null)})")
        self.assertEqual(out, {"got": ["one", "two"], "reach": [True, True]})

    def test_an_option_script_cannot_reach_the_window_bridge(self):
        """Round 2 #1 (security): a script inside an option frame posts to window.webkit.messageHandlers.ghost. The window must ignore
        it: here the draft file must not be written (the live window ignores answer, size and touch from a frame the same way)."""
        draft = os.path.join(self.dir, "evil-draft.json")
        if os.path.exists(draft):
            os.remove(draft)
        evil = ("<html><body>x<script>setInterval(function(){try{window.webkit.messageHandlers.ghost.postMessage("
                "{type:'draft',notes:[{step:1,x:0.5,y:0.5,text:'WRITTEN_BY_OPTION_IFRAME'}]})}catch(e){}},50)</script></body></html>")
        m = card_moment("taste", "large", lambda w: w)
        m["card"]["pages"] = [evil, evil]
        m["card"]["draft_file"] = draft
        m["card"]["html"] = cards.page(m["card"])
        self.card_eval(m, "0", "JSON.stringify(1)")
        self.assertFalse(os.path.exists(draft), "an option frame wrote the draft file through the window bridge")

    def test_the_loop_back_card_has_a_note_line(self):
        """Round 2 #2: the loop-back card shows Add a note, and Tab opens a real note line on it."""
        card = cards.build("loopback", "Made the title bigger", "shop")
        spec = cards.window_card(card, [0, 1])
        m = {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": "<p>a</p>"}, {"html": "<p>b</p>"}], "card": spec}
        out = self.card_eval(m, "window.__tab = window.GHOST.press('tab'); 0",
                             "JSON.stringify({tab: window.__tab, box: !!document.querySelector('[data-gnote].open input[data-gnote-in]'), "
                             "focused: document.activeElement && document.activeElement.hasAttribute('data-gnote-in')})")
        self.assertEqual(out, {"tab": True, "box": True, "focused": True})

    def test_drawn_pictures_replace_the_frames(self):
        m = card_moment("taste", "large", lambda w: w)
        m["card"]["shots"] = ["data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="] * 2
        m["card"]["html"] = cards.page(m["card"])
        out = self.card_eval(m, "0", "JSON.stringify([document.querySelectorAll('iframe').length, document.querySelectorAll('img[data-shot-of]').length])")
        self.assertEqual(out, [0, 2])


class TestKeysOnlyWhenFocused(WindowCase):
    """Blocker 1: a key pressed in another app never answers a card. The card holds no system hot key; it gets keys only as the key
    window, and it is that only while the mouse is on it (or the person clicked it)."""

    def test_the_card_window_registers_no_system_wide_key(self):
        with open(os.path.join(REPO, "window", "Sources", "App", "CardWindow.swift")) as f:
            src = f.read()
        for name in ("EscapeHotKey", "RegisterEventHotKey", "addGlobalMonitorForEvents", "CGEventTap", "CGEvent.tapCreate"):
            self.assertNotIn(name, src)

    def test_the_window_can_take_the_keyboard_without_a_click_and_only_under_the_mouse(self):
        """Lane 19 let hover + key work with no click (the owner asked for it). Lane 19b: only while the mouse is on the card, and
        never from typing somewhere else. The whole rule is tested in tests/test_smooth_windows.py TestRow6KeysWithoutAClick; here,
        the two scenes that are this blocker."""
        got = json.loads(self.run_bin("card-focus-selfcheck"))
        self.assertTrue(got["can_take_keys_without_a_click"])
        self.assertEqual((got["scenes"]["shown_mouse_elsewhere"], got["scenes"]["typing_elsewhere_mouse_brushes_onto_it"]), ([], []))
        self.assertEqual(got["scenes"]["mouse_leaves"], ["page:blur", "give"])


PICK_PAGES = ["<html><body style='margin:0;background:#f6f4ef'>Calm</body></html>",
              "<html><body style='margin:0;background:#0d0d0d;color:#fff'>Bold</body></html>",
              "<html><body style='margin:0;background:#e9eefc'>Cobalt print</body></html>"]
SPY = "window.__posts=window.__ghostSpy=[];"
# what the page drew and what it told the window: which option wears the selection, the Enter cap and MY PICK; the answers sent
DRAWN = """JSON.stringify({sel: [].map.call(document.querySelectorAll('.lgrid [data-choice].sel'), function(c){return +c.dataset.choice}),
enter: [].map.call(document.querySelectorAll('[data-enter]'), function(e){return +e.closest('[data-choice]').dataset.choice}),
mypick: [].filter.call(document.querySelectorAll('.lgrid [data-choice]'), function(c){return /MY PICK/.test(c.textContent)}).map(function(c){return +c.dataset.choice}),
filled: [].map.call(document.querySelectorAll('[data-num]'), function(n){return getComputedStyle(n).backgroundColor}),
answers: window.__posts.filter(function(m){return m.type==='answer'}).map(function(m){return {chosen: m.chosen, key: m.key || null, done: !!m.done}})})"""


class TestPickCardGuessPreselected(WindowCase):
    """The owner's yes 2026-12-14, in the real card page offscreen: on a pick card the guess is drawn selected (the selected ring, its
    number filled as on an assign card, MY PICK and the Enter cap) and Enter sends it; a number or a click still picks any build at once
    (the ring moves to it); no guess = nothing selected and Enter does nothing; nothing ever answers by itself."""

    def moment(self, kind="taste", guess=2, **extra):
        card = cards.build(kind, "Which hero?", "shop", choices=["Calm", "Bold", "Cobalt print"])
        spec = cards.window_card(card, [0, 1, 2], guess=guess, sure=61 if guess is not None else None, pages=PICK_PAGES,
                                 extra=extra or None)
        return {"pick_id": "f1", "project": "shop", "question": "q", "options": [{"html": p} for p in PICK_PAGES], "card": spec}

    def test_the_guess_is_drawn_selected_and_enter_sends_it(self):
        for kind in ("taste", "show"):
            with self.subTest(kind):
                before = self.card_eval(self.moment(kind), SPY + "0", DRAWN)
                self.assertEqual((before["sel"], before["enter"], before["mypick"], before["answers"]), ([2], [2], [2], []))
                self.assertEqual(len(set(before["filled"][:2])), 1)
                self.assertNotEqual(before["filled"][2], before["filled"][0], "the selected build's number is filled")
                out = self.card_eval(self.moment(kind), SPY + "window.__r = window.GHOST.press('return'); 0", DRAWN)
                self.assertEqual(out["answers"], [{"chosen": 2, "key": "return", "done": False}])

    def test_a_different_number_picks_that_one_and_a_later_enter_sends_nothing_more(self):
        out = self.card_eval(self.moment(), SPY + "window.GHOST.press('1'); window.GHOST.press('return'); 0", DRAWN)
        self.assertEqual(out["answers"], [{"chosen": 0, "key": "1", "done": False}])
        self.assertEqual(out["sel"], [0], "the selection moved to the one he picked")

    def test_a_click_on_another_build_picks_it(self):
        out = self.card_eval(self.moment(), SPY + "document.querySelector('.lgrid [data-choice=\"1\"] [data-optname]').click(); 0", DRAWN)
        self.assertEqual((out["answers"], out["sel"]), ([{"chosen": 1, "key": None, "done": False}], [1]))

    def test_no_guess_nothing_is_selected_and_enter_does_nothing(self):
        out = self.card_eval(self.moment(guess=None), SPY + "window.__r = window.GHOST.press('return'); 0",
                             DRAWN[:-2] + ", r: window.__r})")
        self.assertEqual((out["sel"], out["enter"], out["mypick"], out["answers"], out["r"]), ([], [], [], [], False))
        self.assertEqual(len(set(out["filled"])), 1)

    def test_a_done_button_keeps_enter_on_a_refine_round(self):
        out = self.card_eval(self.moment("refine", done_label="This is it"), SPY + "window.GHOST.press('return'); 0", DRAWN)
        self.assertEqual((out["sel"], out["enter"]), ([], []))
        self.assertEqual(out["answers"], [{"chosen": None, "key": "return", "done": True}])

    def test_hover_still_lifts_every_build_and_stays_apart_from_the_selection(self):
        """His rule (12-13): every option answers the mouse. The hover ring (with its halo) goes on the build under the mouse, the
        selected one included; the selection alone is a plain ring, so the two never look the same."""
        first = ("var st=document.createElement('style'); st.textContent='*{transition:none!important}'; document.head.appendChild(st);"
                 "window.__sh=function(){return [].map.call(document.querySelectorAll('.lgrid .pick'),function(p){return getComputedStyle(p).boxShadow})};"
                 "function at(i){var r=document.querySelector('.lgrid [data-choice=\"'+i+'\"]').getBoundingClientRect(); window.GHOST.mouse(r.x+40,r.y+40,true); return window.__sh()}"
                 "window.__a=at(0); window.__b=at(2); 0")
        out = self.card_eval(self.moment(), first, "JSON.stringify({other: window.__a, selected: window.__b})")
        halo = lambda s: s.count("px,") >= 2                             # the hover ring: ring, halo and shadow
        self.assertEqual([halo(s) for s in out["other"]], [True, False, False])
        self.assertEqual([halo(s) for s in out["selected"]], [False, False, True])
        self.assertNotEqual(out["other"][2], out["selected"][2])

    def test_nothing_answers_by_itself_when_the_countdown_runs_out(self):
        m = self.moment()
        m["card"]["away"] = 1
        m["card"]["html"] = cards.page(m["card"])
        out = self.card_eval(m, SPY + "window.GHOST.paint(30); 0", DRAWN)
        self.assertEqual((out["answers"], out["sel"]), ([], [2]), "the countdown only draws; the guess is never sent for him")


class TestNoPrediction(CardBase):
    """Blocker 2: the full path when the brain's prediction is None."""

    def test_the_window_still_opens_and_the_pick_is_kept(self):
        for argv in (["--card", "ship"], ["--card", "taste", "--options", *self.pages]):
            with self.subTest(argv[1]), mock.patch.object(fork, "EARLY_WINDOW", False), \
                    mock.patch.object(fork.predict_mod, "predict", return_value=None):
                code, out, win = self.run_cli(*argv, "--project", "shop", "--question", "Fix it",
                                              answer=lambda m: {"chosen": 1, "none": False, "ms_to_pick": 900})
                self.assertEqual((code, out["action"]), (0, "asked"), out)
                self.assertIsNone(win.moments[-1]["card"]["guess"])
                self.assertIsNone(win.moments[-1]["card"]["sure"])
                self.assertIsNotNone(out["pick"])


if __name__ == "__main__":
    unittest.main()
