"""A waiting card has one owner, the session that asked it. Only that session's Stop hook is handed the late pick and note.

The real hook script runs as a real process against a throwaway state folder. No Claude, no window, no model call.
Run one file: python3 -m unittest tests.test_wake_owner
"""
import ast
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
import unittest
from unittest import mock

from tests.support import FakeWindow, ForkBase, HermeticCase, REPO, click_at, patient

HOOK = os.path.join(REPO, 'hooks', 'stop-wake.sh')
SESSION_ENV = 'CLAUDE_CODE_SESSION_ID'      # what Claude Code sets for the commands its agent runs (the Stop hook's session_id)


class OwnerCase(ForkBase):
    def setUp(self):
        super().setUp()
        os.environ.update(GHOST_STATE=self.state.root, GHOST_PYTHON=sys.executable, GHOST_WAKE_LIMIT='1',
                          GHOST_WAKE_POLL='0.05', GHOST_CARD_CHECK='0', PYTHONDONTWRITEBYTECODE='1')

    def ask_command(self, project, question, paths, flag='--project'):
        return shlex.join(['ghost-fork', 'ask', flag, project, '--question', question, '--options', *paths])

    def away(self, project, question, paths, session=None):
        """A card nobody answered. session = the Claude Code session the asking command ran in (None: its shell did not say)."""
        from ghost import fork
        env = {SESSION_ENV: session} if session is not None else {}
        with mock.patch.dict(os.environ, env):
            reply = fork.ask(project, question, paths, self.state, runner=FakeWindow({'away': True}))
        self.assertEqual(reply['action'], 'away')
        return reply

    def answer(self, reply, note):
        from ghost import fork
        fid = reply['later']
        job = self.state.read_json('later/' + fid + '.json', None)
        click = click_at(job['order'].index(1 - job['guess']), cards=2, note=note)
        self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(click)), 'picked')
        return self.state.read_json('later/' + fid + '.result.json', None)

    def result(self, reply):
        return self.state.read_json('later/' + reply['later'] + '.result.json', None)

    def owner_note(self, reply):
        return Path(self.state.root, 'later', reply['later'] + '.owner')

    def stop(self, session, command, output, failed=False):
        """One Stop of `session`, whose transcript holds one Bash call (`command`) and what it printed (`output`)."""
        transcript = Path(self.tmp, session + '.jsonl')
        blocks = [{'type': 'tool_use', 'id': 'call', 'name': 'Bash', 'input': {'command': command}},
                  {'type': 'tool_result', 'tool_use_id': 'call', 'content': output, 'is_error': failed}]
        transcript.write_text(''.join(json.dumps({'type': role, 'message': {'role': role, 'content': [block]}}) + '\n'
                                      for role, block in zip(('assistant', 'user'), blocks)), encoding='utf-8')
        event = {'session_id': session, 'transcript_path': str(transcript), 'cwd': self.tmp, 'hook_event_name': 'Stop'}
        done = subprocess.run(['bash', HOOK], cwd=self.tmp, input=json.dumps(event), capture_output=True, text=True,
                              timeout=patient(15))
        return done.returncode, done.stdout, done.stderr


class MadeInASession(OwnerCase):
    def test_delivery_rechecks_each_owner_before_stamping_any_answer(self):
        from ghost import wake
        first = self.away('Larch', 'Heading?', self.files[:2], session='author')
        second = self.away('Larch', 'Footer?', self.files[2:], session='author')
        self.answer(first, 'Keep the heading')
        saved = self.answer(second, 'Only the footer')
        deliver = wake.deliver

        def handoff(*args, **kwargs):
            self.owner_note(second).write_text('other\n', encoding='utf-8')
            return deliver(*args, **kwargs)

        with mock.patch.object(wake, 'deliver', handoff):
            code, err = wake.wait(self.state.root, 'author', [first['later'], second['later']])
        self.assertEqual(code, 2, err)
        self.assertIn('Keep the heading', err)
        self.assertTrue(self.result(first).get('delivered_at'), 'Stamp only the answer still owned by this session')
        self.assertNotIn(saved['note'], err, 'Recheck the owner inside the delivery lock before reading each answer')
        self.assertEqual(self.result(second), saved, 'Leave the other answer unread when its owner changed during handoff')
        code, out, err = self.stop('other', self.ask_command('Larch', 'Footer?', self.files[2:]), json.dumps(second))
        self.assertEqual((code, out), (2, ''), err)
        self.assertIn(saved['note'], err)

    def test_the_session_that_made_the_card_owns_it_before_any_stop_even_inside_one_project(self):
        """Two sessions in ONE project. The second runs its own real ask and prints the first one's log in the same command, before
        the first session ever stopped. The project name cannot tell them apart: the session written down with the card does."""
        first = self.away('Cedar', 'Which header?', self.files[:2], session='firstSession')
        second = self.away('Cedar', 'Which footer?', self.files[2:], session='secondSession')
        self.assertEqual(self.owner_note(first).read_text(encoding='utf-8'), 'firstSession\n')
        saved = self.answer(first, 'Header note for the first session only')
        self.answer(second, 'Footer note')
        first_cmd = self.ask_command('Cedar', 'Which header?', self.files[:2])
        second_cmd = self.ask_command('Cedar', 'Which footer?', self.files[2:])
        mixed = json.dumps(second) + '\n' + json.dumps(first)
        code, out, err = self.stop('secondSession', second_cmd + ' && cat first.log', mixed)
        self.assertEqual((code, out), (2, ''), err)
        self.assertIn('Footer note', err)
        self.assertNotIn(first['later'], err)
        self.assertNotIn(saved['note'], err)
        self.assertEqual(self.result(first), saved, 'the first session’s answer must stay unread until its own Stop')
        # even a command that looks exactly like the first session's ask does not make the card the second session's
        self.assertEqual(self.stop('secondSession', first_cmd, json.dumps(first)), (0, '', ''))
        self.assertEqual(self.result(first), saved)
        code, out, err = self.stop('firstSession', first_cmd, json.dumps(first))
        self.assertEqual((code, out), (2, ''), err)
        self.assertIn(saved['note'], err)
        self.assertEqual(self.stop('firstSession', first_cmd, json.dumps(first)), (0, '', ''))      # handed over once

    def test_a_shell_that_names_no_usable_session_leaves_the_card_to_the_first_claim(self):
        from ghost import fork
        for odd in ('', '   ', 'two words', '../../escape', 'x' * 81, 'né'):
            with self.subTest(session=odd):
                reply = self.away('Cedar', 'Which header %r?' % odd, self.files[:2], session=odd)
                self.assertFalse(self.owner_note(reply).exists(), 'only a plain session id may become a file’s content')
        from ghost import wake
        self.assertEqual((fork.SESSION_ENV, wake.SESSION_ENV), (SESSION_ENV, SESSION_ENV))
        with mock.patch.dict(os.environ, {SESSION_ENV: ' paddedSession \n'}):
            self.assertEqual(fork._asking_session(), 'paddedSession')

    def test_a_card_that_expires_unanswered_takes_its_owner_note_with_it(self):
        from ghost import fork
        reply = self.away('Cedar', 'Which header?', self.files[:2], session='firstSession')
        fid = reply['later']
        self.assertTrue(self.owner_note(reply).exists())
        job = self.state.read_json('later/' + fid + '.json', None)
        job['created'] = 0                                           # asked long ago: older than a day
        self.state.write_json('later/' + fid + '.json', job)
        self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow({'away': True})), 'expired')
        left = [n for n in os.listdir(os.path.join(self.state.root, 'later')) if n.startswith(fid)]
        self.assertEqual(left, [], 'an expired card leaves nothing behind: fork._drop_later removes its owner note with it')


class NoSessionRecorded(OwnerCase):
    """Cards made before owners were kept, or by a ghost-fork whose shell named no session: the first fitting claim owns them."""

    def test_only_the_matching_tool_result_in_this_session_can_establish_ownership(self):
        from ghost import wake
        ask = self.ask_command('Aspen', 'Which row?', self.files[:2])
        transcript = Path(self.tmp, 'reader.jsonl')
        event = json.dumps({'session_id': 'reader', 'transcript_path': str(transcript)})

        def call(cmd):
            return {'type': 'tool_use', 'id': 'a', 'name': 'Bash', 'input': {'command': cmd}}

        def response(text):
            return {'type': 'tool_result', 'tool_use_id': 'a', 'content': text}

        for name, session, before in [
                ('copied session', 'earlier', [call(ask)]),
                ('reused id', 'reader', [call(ask), call('cat past.log')]),
                ('completed id', 'reader', [call(ask), response('{"action":"asked","fork_id":"another"}')]),
                ('usage only', 'reader', [call(ask + ' --help; cat past.log')])]:
            with self.subTest(name=name):
                card = self.away('Aspen', 'Which row?', self.files[:2])
                saved = self.answer(card, 'Keep this row private')
                rows = [json.dumps({'sessionId': session, 'message': {'content': [block]}})
                        for block in before + [response(json.dumps(card))]]
                transcript.write_text('\n'.join(rows) + '\n', encoding='utf-8')
                self.assertEqual(wake.run(event), (0, ''), 'Match each answer to its own session and one unfinished card call')
                self.assertEqual(self.result(card), saved, 'Keep unrelated results undelivered')
                self.assertFalse(self.owner_note(card).exists(), 'Leave the card for the session that asked')

    def test_conflicting_card_ids_never_assign_or_deliver_the_wrong_answer(self):
        cmd = self.ask_command('Elm', 'Which row?', self.files[:2])
        card = self.away('Elm', 'Which row?', self.files[:2])
        saved = self.answer(card, 'Private row')
        result = 'later/' + card['later'] + '.result.json'
        for source in ('transcript', 'result'):
            with self.subTest(source=source):
                printed = dict(card, fork_id='another') if source == 'transcript' else card
                on_disk = dict(saved, fork_id='another') if source == 'result' else saved
                self.state.write_json(result, on_disk)
                self.assertEqual(self.stop('reader', cmd, json.dumps(printed)), (0, '', ''),
                                 'Require the away reply and saved answer to identify the same card')
                self.assertFalse(self.owner_note(card).exists(), 'Reject contradictory card ids before claiming ownership')
                self.assertEqual(self.result(card), on_disk, 'Leave the conflicting answer unread')

    def test_skipped_or_silenced_ask_leaves_the_answer_for_its_own_session(self):
        question = 'Which index?'
        ask = self.ask_command('Alder', question, self.files[:2])
        immediate = Path(self.tmp, 'ghost-fork')
        immediate.write_text("#!/bin/sh\necho '{\"action\":\"asked\",\"fork_id\":\"other\"}'\n", encoding='utf-8')
        immediate.chmod(0o700)
        skipped = 'test -e absent && ' + ask
        lines = [skipped + '; cat past.log', skipped + ' || cat past.log', skipped + '\ncat past.log',
                 'cat past.log && ' + skipped, 'test -d absent &&\n { :; ' + ask + '; }; cat past.log',
                 'test -e absent && ( :; ' + ask + ' ); cat past.log',
                 'bash -c ' + shlex.quote(skipped) + '; cat past.log',
                 'echo "$(' + skipped + ')"; cat past.log', 'test -e absent && eval ' + shlex.quote(ask) + '; cat past.log',
                 ask + ' | cat past.log', 'result=$(' + ask + '); cat past.log',
                 'test -e absent && echo data | ' + ask + '; cat past.log',
                 'true || echo data | ' + ask + '; cat past.log', '{ ' + ask + '; } >out; cat past.log',
                 '(' + ask + ') | cat past.log', 'describe() { ' + ask + '; }; cat past.log']
        for line in lines:
            with self.subTest(line=line):
                card = self.away('Alder', question, self.files[:2])
                saved = self.answer(card, 'Only the index')
                Path(self.tmp, 'past.log').write_text(json.dumps(card) + '\n', encoding='utf-8')
                env = dict(os.environ, PATH=self.tmp + ':/bin:/usr/bin')
                ran = subprocess.run(['bash', '-c', line], cwd=self.tmp, env=env, capture_output=True, text=True, timeout=patient(10))
                self.assertEqual(ran.stdout.strip(), json.dumps(card), 'Print only the saved away reply in this shell fixture')
                self.assertEqual(self.stop('reader', line, ran.stdout, failed=ran.returncode != 0), (0, '', ''),
                                 'Require the asking command to run and print its own answer before taking a card')
                self.assertFalse(self.owner_note(card).exists(), 'Leave the card unclaimed when the shell skipped the ask')
                self.assertEqual(self.result(card), saved, 'Leave the delivery time alone until the original session wakes')
                code, out, err = self.stop('author', ask, json.dumps(card))
                self.assertEqual((code, out), (2, ''), err)
                self.assertIn(saved['note'], err)
                self.assertEqual(self.stop('author', ask, json.dumps(card)), (0, '', ''), 'Stamp the delivery once')

    def test_nested_branches_end_before_the_next_independent_ask(self):
        other = self.away('Willow', 'Which row?', self.files[:2])
        saved = self.answer(other, 'Only the row')
        inside = self.ask_command('Willow', 'Which row?', self.files[:2])
        setups = ['if test -f absent; then if true; then :; fi; ' + inside + '; fi;',
                  '(if false; then ' + inside + '; fi);', 'row=$(if false; then ' + inside + '; fi);',
                  'for file in; do while test -f absent; do :; done; ' + inside + '; done\n',
                  'case a in b) ' + inside + ';; esac;', 'true || { :; ' + inside + '; };',
                  'test -e absent && ' + inside + ';']
        for n, setup in enumerate(setups):
            with self.subTest(setup=setup):
                question = 'Which column %d?' % n
                mine = self.away('Spruce', question, self.files[2:])
                note = 'Column %d' % n
                self.answer(mine, note)
                line = setup + ' ' + self.ask_command('Spruce', question, self.files[2:]) + '; cat earlier.log'
                code, out, err = self.stop('author', line, json.dumps(mine) + '\n' + json.dumps(other))
                self.assertEqual((code, out), (2, ''), 'Resume matching independent asks after each completed shell branch')
                self.assertIn(note, err)
                self.assertNotIn(saved['note'], err)
                self.assertEqual(self.result(other), saved, 'Keep inner commands conditional until the outer branch ends')

    def test_only_a_card_making_command_for_the_cards_own_project_can_take_it(self):
        shapes = {'--project=Cedar': lambda q, paths: 'ghost-fork ask --project=Cedar --question %s --options %s'
                                                      % (shlex.quote(q), shlex.join(paths)),
                  '--proj Cedar': lambda q, paths: self.ask_command('Cedar', q, paths, flag='--proj'),
                  'bash -c': lambda q, paths: 'bash -c ' + shlex.quote(self.ask_command('Cedar', q, paths)),
                  'show': lambda q, paths: 'ghost-fork show --project Cedar --question %s --options %s' % (shlex.quote(q), shlex.join(paths))}
        for n, (name, build) in enumerate(shapes.items()):
            with self.subTest(owner_command=name):
                question = 'Which header %d?' % n
                reply = self.away('Cedar', question, self.files[:2])
                saved = self.answer(reply, 'Note %d' % n)
                log = json.dumps(reply)
                strangers = ['ghost-fork ask --project "$P" --question x --options a.html b.html && cat other.log',
                             'ghost-fork ask --project $(cat name.txt) --options a.html b.html; cat other.log',
                             'ghost-fork ask --options a.html b.html; cat other.log',
                             'ghost-fork ask --project; cat other.log',
                             'ghost-fork ask --project cedar --options a.html b.html; cat other.log',
                             'ghost-fork ask --project Cedar2 --project Maple --options a.html b.html; cat other.log',
                             'ghost-fork later --project Cedar; ghost-fork waiting --project Cedar; ghost-fork plan --project Cedar --build b; cat other.log',
                             'ghost-fork finish --project Cedar --build b && ghost-fork stats --project Cedar && cat other.log',
                             'echo ghost-fork ask --project Cedar; cat other.log', '']
                for k, cmd in enumerate(strangers):
                    self.assertEqual(self.stop('stranger%d' % k, cmd, log), (0, '', ''), cmd)
                self.assertEqual(self.result(reply), saved, 'no stranger may mark the answer delivered')
                self.assertFalse(self.owner_note(reply).exists(), 'a session that may not take the card writes nothing')
                code, out, err = self.stop('ownerSession', build(question, self.files[:2]), log)
                self.assertEqual((code, out), (2, ''), '%s: %s' % (name, err))
                self.assertIn('Note %d' % n, err)
                self.assertEqual(self.owner_note(reply).read_text(encoding='utf-8'), 'ownerSession\n')

    def test_the_first_session_to_take_a_card_keeps_it_for_good(self):
        reply = self.away('Cedar', 'Which header?', self.files[:2])
        command, log = self.ask_command('Cedar', 'Which header?', self.files[:2]), json.dumps(reply)
        self.assertEqual(self.stop('firstSession', command, log), (0, '', ''))       # no answer yet: it waits its limit, and owns the card
        saved = self.answer(reply, 'Header note')
        for _ in range(2):                                                           # repeated: still not theirs
            self.assertEqual(self.stop('secondSession', command, log + '\n' + log), (0, '', ''))
        self.assertEqual(self.result(reply), saved)
        code, out, err = self.stop('firstSession', command, log)
        self.assertEqual((code, out), (2, ''), err)
        self.assertEqual(err.count('Header note'), 1)

    def test_an_owner_note_that_cannot_be_read_gives_the_pick_to_nobody(self):
        command = self.ask_command('Cedar', 'Which header?', self.files[:2])
        odd = {'empty': b'', 'blank lines': b'\n\n', 'two ids': b'ownerSession otherSession\n', 'a path': b'../ownerSession\n',
               'second id after padding': b'ownerSession' + b' ' * 512 + b'otherSession\n',
               'huge': b'ownerSession' * 100000, 'not text': b'\xff\xfe\x00owner', 'a folder': None}
        for name, content in odd.items():
            with self.subTest(note=name):
                reply = self.away('Cedar', 'Which header (%s)?' % name, self.files[:2])
                saved = self.answer(reply, 'Private note')
                note = self.owner_note(reply)
                if content is None:
                    note.mkdir()
                else:
                    note.write_bytes(content)
                self.assertEqual(self.stop('ownerSession', command, json.dumps(reply)), (0, '', ''))
                self.assertEqual(self.result(reply), saved, 'a card whose owner cannot be read is handed to no session')


class OneWinner(HermeticCase):
    def test_of_many_sessions_that_take_one_card_at_the_same_moment_exactly_one_wins(self):
        from ghost import wake
        later = Path(self.tmp, 'ghost_state', 'later')
        later.mkdir(parents=True)
        code = ('import os, sys, time\nsys.path.insert(0, sys.argv[1])\nfrom ghost import wake\n'
                'go, end = sys.argv[4], time.time() + float(sys.argv[5])\n'
                'open(go + "." + sys.argv[3], "w").close()\n'
                'while not os.path.exists(go) and time.time() < end:\n    time.sleep(0.001)\n'
                'print(int(os.path.exists(go) and wake._claim(sys.argv[2], sys.argv[3], "f1-aaaaaa")))\n')
        go = Path(self.tmp, 'go')                                    # every process is loaded and waiting before any may take the card
        names = ['session%d' % n for n in range(12)]
        procs = [subprocess.Popen([sys.executable, '-c', code, REPO, str(later.parent), name, str(go), str(patient(60))],
                                  stdout=subprocess.PIPE, text=True) for name in names]
        self.addCleanup(lambda: [p.kill() for p in procs if p.poll() is None])
        end = time.time() + patient(30)
        while not all(os.path.exists('%s.%s' % (go, name)) for name in names) and time.time() < end:
            time.sleep(0.01)
        self.assertTrue(all(os.path.exists('%s.%s' % (go, name)) for name in names), 'the claiming processes never started')
        go.write_text('')
        won = [n for n, p in enumerate(procs) if p.communicate(timeout=patient(30))[0].strip() == '1']
        self.assertEqual(len(won), 1, 'exactly one session may own a card; wake._claim must create the note in one step')
        winner = 'session%d' % won[0]
        self.assertEqual((later / 'f1-aaaaaa.owner').read_text(encoding='utf-8'), winner + '\n')
        self.assertEqual(sorted(os.listdir(later)), ['f1-aaaaaa.owner'], 'no temp file may stay behind')
        self.assertTrue(wake._claim(str(later.parent), winner, 'f1-aaaaaa'))
        self.assertFalse(wake._claim(str(later.parent), 'lateSession', 'f1-aaaaaa'))
        self.assertFalse(wake._claim(str(Path(self.tmp, 'missing')), winner, 'f1-aaaaaa'), 'no state folder: nothing to own')


class CardMakers(unittest.TestCase):
    def test_which_commands_and_projects_a_line_names(self):
        from ghost import wake
        cases = {'ghost-fork ask --project Cedar --options a b': ['Cedar'],
                 'ghost-fork show --project "My Site" --options a b': ['My Site'],
                 "ghost-fork refine --project='it''s' --build b": ['its'],
                 'ghost-fork loopback --pr Cedar --after a.html': ['Cedar'],
                 'ghost-fork ask --project A --project B --options a b': ['B'],
                 'ghost-fork ask --project Cedar; /opt/x/bin/ghost-fork show --project Maple; ghost-fork waiting --project Oak': ['Cedar', 'Maple'],
                 'env X=1 timeout 60 ghost-fork ask --project Cedar | tail -1': ['Cedar'],
                 "bash -lc 'cd site && ghost-fork ask --project Cedar'": ['Cedar'],
                 'eval "ghost-fork ask --project Cedar"': ['Cedar'],
                 'out=$(ghost-fork ask --project Cedar)': ['Cedar'],
                 'ghost-fork ask --project "$P"': [None], 'ghost-fork ask --project `cat p`': [None],
                 'ghost-fork ask --project $(cat p) --options a b': [None], 'ghost-fork ask --project': [None],
                 'ghost-fork ask --project=': [None], 'ghost-fork ask': [None], 'ghost-fork ask --question --p': [None],
                 # anything the shell works out makes the project unknown, wherever it stands in the command
                 'ghost-fork ask --project "Pine$(printf North)"': [None], 'ghost-fork ask --project Pine`printf North`': [None],
                 'ghost-fork ask --project "Pine${X}"': [None], 'ghost-fork ask --project Pine$X': [None],
                 'ghost-fork ask --project Pine*': [None], 'ghost-fork ask --project P?ne': [None], 'ghost-fork ask --project [Pp]ine': [None],
                 'ghost-fork ask --project {Pine,Oak}': [None], 'ghost-fork ask --project ~': [None], 'ghost-fork ask --project=~/site': [None],
                 'ghost-fork ask --project Pine --options "$A" b.html': [None], 'ghost-fork ask --project Pine $EXTRA': [None],
                 'ghost-fork ask --project Pine --question "$(cat q.txt)"': [None], "ghost-fork ask --project Pine --question $'a\\tb'": [None],
                 # plain text stays plain: single quotes, an escaped sign, a lone brace group
                 "ghost-fork ask --project '$P'": ['$P'], 'ghost-fork ask --project "a\\$b"': ['a$b'], 'ghost-fork ask --project Pine\\*': ['Pine*'],
                 "ghost-fork ask --project 'Pine*' --question 'Which? [a] {b} ~c'": ['Pine*'], '{ ghost-fork ask --project Pine; }': ['Pine'],
                 # written after a ||, a command may never have run: it names nothing
                 'ghost-fork ask --project Palm || ghost-fork ask --project Fern': ['Palm'], 'true || ghost-fork ask --project Fern': [],
                 'true ||\n ghost-fork ask --project Fern': [], 'true || { ghost-fork ask --project Fern; }': [],
                 'true || (cd x; ghost-fork ask --project Fern)': [], "bash -c 'true || ghost-fork ask --project Fern'": [],
                 'echo "$(true || ghost-fork ask --project Fern)"': [], 'true || echo `ghost-fork ask --project Fern`': [],
                 'true || eval "ghost-fork ask --project Fern"': [], 'ghost-fork plan --project P --build b || true; ghost-fork ask --project P': ['P'],
                 'ghost-fork ask --project Palm | tail -1; ghost-fork ask --project Fern': ['Palm', 'Fern'],
                 # nor does a command inside an if, a loop or a case, or one whose answer goes to a file
                 'if true; then ghost-fork ask --project Fern; fi': [], 'if false; then :; else ghost-fork ask --project Fern; fi': [],
                 'if ghost-fork ask --project Fern; then :; fi': [], 'for f in a b; do ghost-fork ask --project Fern; done': [],
                 'while true; do ghost-fork ask --project Fern; break; done': [], 'case x in x) ghost-fork ask --project Fern;; esac': [],
                 'if true; then :; fi; ghost-fork ask --project Fern': ['Fern'],
                 'ghost-fork ask --project Fern >/dev/null': [], 'ghost-fork ask --project Fern > out.json; cat out.json': [],
                 'ghost-fork ask --project Fern >> out.log': [], 'ghost-fork ask --project Fern 1>out': [],
                 'ghost-fork ask --project Fern &>/dev/null': [], '>out ghost-fork ask --project Fern': [],
                 'ghost-fork ask --project Fern >/dev/null; ghost-fork ask --project Palm': ['Palm'],
                 'ghost-fork ask --project Fern 2>/dev/null': ['Fern'], 'ghost-fork ask --project Fern 2>&1 | tail -1': ['Fern'],
                 'ghost-fork ask --project Fern >&2': ['Fern'], 'ghost-fork ask --project Fern < /dev/null': ['Fern'],
                 'ghost-fork ask --project Palm && ghost-fork ask --project Fern': ['Palm', 'Fern'],
                 'ghost-fork': [], '': [], 'ghost-fork waiting --project Cedar && cat previous.log': [],
                 'ghost-fork later --fork-id f1 --project Cedar': [], 'ghost-fork plan --project Cedar --build b': [],
                 'ghost-fork finish --project Cedar --build b': [], 'ghost-fork asks --project Cedar': [],
                 "grep 'ghost-fork ask --project Cedar' log": [], 'echo ghost-fork ask --project Cedar': [],
                 'cat <<EOF\nghost-fork ask --project Cedar\nEOF': [], 'ghost-fork ask --project Cedar ' + 'x ' * 50000: ['Cedar'],
                 'ghost-fork ask --project ' + 'C' * 5000: ['C' * 5000]}
        for cmd, expected in cases.items():
            self.assertEqual(wake.card_projects(cmd), expected, cmd[:120])

    def test_the_wake_knows_every_command_that_can_leave_a_card(self):
        """Read from ghost/fork.py itself: the commands whose branch in _command can reach _go_away (the one place a card is kept)."""
        from ghost import wake
        tree = ast.parse(Path(REPO, 'ghost', 'fork.py').read_text(encoding='utf-8'))
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}

        def called(node):
            return {c.func.id for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
        reach = {'_go_away'}
        while True:
            more = {name for name, node in funcs.items() if name not in reach and called(node) & reach}
            if not more:
                break
            reach |= more
        made = set()
        for node in ast.walk(funcs['_command']):
            if isinstance(node, ast.If):
                names = {c.comparators[0].value for c in ast.walk(node.test)
                         if isinstance(c, ast.Compare) and ast.unparse(c.left) == 'args.cmd' and isinstance(c.comparators[0], ast.Constant)}
                if names and any(called(stmt) & reach for stmt in node.body):
                    made |= names
        self.assertTrue({'ask', 'show'} <= made, 'this test no longer reads ghost/fork.py right: fix how it finds the commands')
        self.assertEqual(sorted(wake.CREATORS), sorted(made),
                         'ghost/wake.py CREATORS must list exactly the ghost-fork commands that can answer "away" and keep a card: '
                         'add the new command there (or remove the one that no longer keeps a card), else its late pick wakes nobody')


if __name__ == '__main__':
    unittest.main()
