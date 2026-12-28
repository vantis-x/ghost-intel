"""Review round 1: a command that is written on a line but never ran must not make a printed card this session's.

A card with no owner note was taken whenever the line named its project. `ghost-fork ask --project Palm ... || ghost-fork ask
--project Fern ...; cat fern.log` names Fern, but the Fern ask never runs when the Palm ask answers. The real hook script runs as a
real process against a throwaway state folder. Run one file: python3 -m unittest tests.test_wake_review_unrun_command
"""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from unittest import mock

from tests.support import FakeWindow, ForkBase, REPO, click_at, patient

HOOK = os.path.join(REPO, 'hooks', 'stop-wake.sh')
SESSION_ENV = 'CLAUDE_CODE_SESSION_ID'      # what Claude Code sets for the commands and hooks of a session


class UnrunCase(ForkBase):
    def setUp(self):
        super().setUp()
        os.environ.update(GHOST_STATE=self.state.root, GHOST_PYTHON=sys.executable, GHOST_WAKE_LIMIT='1',
                          GHOST_WAKE_POLL='0.05', GHOST_CARD_CHECK='0', PYTHONDONTWRITEBYTECODE='1')
        self.asked = 0

    def command(self, project, question, paths):
        return shlex.join(['ghost-fork', 'ask', '--project', project, '--question', question, '--options', *paths])

    def card(self, project, note, session=None):
        """An answered card of `project`: (the command that asked it, the away answer it printed, the saved late answer).
        session = the Claude Code session its shell named (None: the shell named none, so the card has no owner note)."""
        from ghost import fork
        self.asked += 1
        question, paths = 'Which heading %d?' % self.asked, self.files[:2]
        with mock.patch.dict(os.environ, {SESSION_ENV: session} if session else {}):
            reply = fork.ask(project, question, paths, self.state, runner=FakeWindow({'away': True}))
        self.assertEqual(reply['action'], 'away')
        fid = reply['later']
        job = self.state.read_json('later/' + fid + '.json', None)
        click = click_at(job['order'].index(1 - job['guess']), cards=2, note=note)
        self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(click)), 'picked')
        return self.command(project, question, paths), reply, self.saved(reply)

    def saved(self, card):
        """The late answer on disk, for an away answer or an earlier copy of the late answer itself."""
        return self.state.read_json('later/' + card['fork_id'] + '.result.json', None)

    def stop(self, session, command, replies, hook_session=None):
        """One Stop of `session`: one Bash call (`command`) that printed `replies`, one per line.
        hook_session = the session id Claude Code puts in the hook's own environment (None: an older one that sets none)."""
        transcript = Path(self.tmp, session + '.jsonl')
        output = '\n'.join(r if isinstance(r, str) else json.dumps(r) for r in replies)
        blocks = [{'type': 'tool_use', 'id': 'call', 'name': 'Bash', 'input': {'command': command}},
                  {'type': 'tool_result', 'tool_use_id': 'call', 'content': output}]
        transcript.write_text(''.join(json.dumps({'type': role, 'message': {'role': role, 'content': [block]}}) + '\n'
                                      for role, block in zip(('assistant', 'user'), blocks)), encoding='utf-8')
        event = {'session_id': session, 'transcript_path': str(transcript), 'cwd': self.tmp, 'hook_event_name': 'Stop'}
        env = dict(os.environ, **({SESSION_ENV: hook_session} if hook_session else {}))
        done = subprocess.run(['bash', HOOK], cwd=self.tmp, input=json.dumps(event), capture_output=True, text=True,
                              timeout=patient(15), env=env)
        return done.returncode, done.stdout, done.stderr

    def assert_woken_with(self, got, mine, others):
        code, out, err = got
        self.assertEqual((code, out), (2, ''), err)
        self.assertIn(mine['note'], err)
        self.assertIn(mine['fork_id'], err)
        for other in others:
            self.assertNotIn(other['fork_id'], err)
            self.assertNotIn(other['note'], err)
            self.assertEqual(self.saved(other), other, 'another session’s answer must stay unread')


class AfterOr(UnrunCase):
    def test_a_fern_ask_after_or_never_ran_so_a_printed_fern_card_is_not_taken(self):
        fern_cmd, fern, fern_saved = self.card('Fern', 'Fern note for its own session')
        palm_cmd, palm, palm_saved = self.card('Palm', 'Palm note')
        line = palm_cmd + ' || ' + fern_cmd + '; cat fern.log'
        self.assert_woken_with(self.stop('palmSession', line, [palm, fern]), palm_saved, [fern_saved])
        self.assertEqual(self.stop('palmSession', line, [palm, fern]), (0, '', ''))          # again: still not its card
        self.assertEqual(self.saved(fern), fern_saved)
        self.assert_woken_with(self.stop('fernSession', fern_cmd, [fern]), fern_saved, [])

    def test_an_earlier_palm_card_printed_beside_the_real_one_is_not_taken(self):
        """One Palm command, two Palm cards with no owner: the hook cannot tell its own from the one the log printed, so it takes
        neither. When the earlier card's session has taken its own, the real one is handed over."""
        early_cmd, early, early_saved = self.card('Palm', 'Note of the earlier session')
        palm_cmd, palm, palm_saved = self.card('Palm', 'Palm note')
        fern_cmd = self.command('Fern', 'Which heading?', self.files[2:])
        line = palm_cmd + ' || ' + fern_cmd + '; cat palm.log'
        self.assertEqual(self.stop('palmSession', line, [palm, early]), (0, '', ''))
        self.assertEqual((self.saved(early), self.saved(palm)), (early_saved, palm_saved))
        self.assert_woken_with(self.stop('earlySession', early_cmd, [early]), early_saved, [palm_saved])
        self.assert_woken_with(self.stop('palmSession', line, [palm, early]), palm_saved, [])

    def test_the_same_when_this_sessions_own_card_has_its_owner_written_down(self):
        fern_cmd, fern, fern_saved = self.card('Fern', 'Fern note for its own session')
        early_cmd, early, early_saved = self.card('Palm', 'Note of the earlier session')
        palm_cmd, palm, palm_saved = self.card('Palm', 'Palm note', session='palmSession')
        for hook_session in (None, 'palmSession'):                    # with and without the id in the hook's own environment
            with self.subTest(hook_session=hook_session):
                line = palm_cmd + ' || ' + fern_cmd + '; cat fern.log palm.log'
                handed_over = bool(self.saved(palm).get('delivered_at'))
                got = self.stop('palmSession', line, [palm, fern, early], hook_session)
                if handed_over:
                    self.assertEqual(got, (0, '', ''))                # its own card was handed over on the first pass
                else:
                    self.assert_woken_with(got, palm_saved, [fern_saved, early_saved])
                self.assertEqual((self.saved(fern), self.saved(early)), (fern_saved, early_saved))

    def test_a_session_that_names_its_id_takes_no_card_without_an_owner(self):
        """Claude Code gave this session an id, so every card it makes has an owner note. A card with none is not its own, however
        its command line reads."""
        pine_cmd, pine, pine_saved = self.card('Pine', 'Pine note')
        self.assertEqual(self.stop('newSession', pine_cmd, [pine], hook_session='newSession'), (0, '', ''))
        self.assertEqual(self.saved(pine), pine_saved)
        self.assertFalse(Path(self.state.root, 'later', pine['later'] + '.owner').exists())
        self.assert_woken_with(self.stop('olderSession', pine_cmd, [pine], hook_session='someOtherId'), pine_saved, [])


class NotSureItRan(UnrunCase):
    def test_lines_that_do_not_show_the_command_made_the_card_take_nothing(self):
        fern_cmd, fern, fern_saved = self.card('Fern', 'Fern note for its own session')
        error = json.dumps({'action': 'error', 'error': 'option file not found: a.html'})
        live = json.dumps({'action': 'asked', 'fork_id': 'f20261227000000-live01', 'chosen': 0, 'chosen_path': '/w/a.html'})
        computed = fern_cmd.replace('--project Fern', '--project "Fe$(printf rn)"')
        self.assertNotEqual(computed, fern_cmd)
        lines = {'after an or': ('true || ' + fern_cmd + '; cat fern.log', [fern]),
                 'after an or, in a group': ('true || { ' + fern_cmd + '; }; cat fern.log', [fern]),
                 'after an or, inside bash -c': ('bash -c ' + shlex.quote('true || ' + fern_cmd) + '; cat fern.log', [fern]),
                 'after an or, inside $()': ('echo "$(true || ' + fern_cmd + ')"; cat fern.log', [fern]),
                 'inside an if that was false': ('if false; then ' + fern_cmd + '; fi; cat fern.log', [fern]),
                 'inside a loop that ran no round': ('for f in; do ' + fern_cmd + '; done; cat fern.log', [fern]),
                 'its answer sent to a file': (fern_cmd + ' >/dev/null; cat fern.log', [fern]),
                 'the command failed': (fern_cmd + '; cat fern.log', [error, fern]),
                 'the command was answered at once': (fern_cmd + '; cat fern.log', [live, fern]),
                 'two fern cards shown for one command': (fern_cmd + '; cat fern.log', [fern, self.card('Fern', 'Second Fern note')[1]]),
                 'a project worked out by the shell': (computed + '; cat fern.log', [fern]),
                 'a project in a variable': (fern_cmd.replace('--project Fern', '--project "$P"') + '; cat fern.log', [fern]),
                 'a pattern for a project': (fern_cmd.replace('--project Fern', '--project Fer?') + '; cat fern.log', [fern]),
                 'a variable that may carry another project': (fern_cmd + ' $EXTRA; cat fern.log', [fern])}
        for n, (name, (line, replies)) in enumerate(lines.items()):
            with self.subTest(line=name):
                self.assertEqual(self.stop('stranger%d' % n, line, replies), (0, '', ''), line)
                self.assertEqual(self.saved(fern), fern_saved, 'the answer must stay unread: ' + name)
                self.assertFalse(Path(self.state.root, 'later', fern['later'] + '.owner').exists(), name)
        self.assert_woken_with(self.stop('fernSession', fern_cmd, [fern]), fern_saved, [])

    def test_two_real_asks_on_one_line_are_both_handed_over(self):
        palm_cmd, palm, palm_saved = self.card('Palm', 'Palm note')
        fern_cmd, fern, fern_saved = self.card('Fern', 'Fern note')
        code, out, err = self.stop('bothSession', palm_cmd + ' && ' + fern_cmd, [palm, fern])
        self.assertEqual((code, out), (2, ''), err)
        for saved in (palm_saved, fern_saved):
            self.assertIn(saved['note'], err)


if __name__ == '__main__':
    import unittest
    unittest.main()
