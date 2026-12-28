"""Two sessions in one project retain separate late answers across repeated Stops."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from tests.support import FakeWindow, ForkBase, REPO, click_at, patient


class SameProjectSessions(ForkBase):
    def test_an_established_owner_keeps_its_pick_when_another_session_in_the_same_project_asks(self):
        from ghost import fork

        os.environ.update(GHOST_STATE=self.state.root, GHOST_PYTHON=sys.executable,
                          GHOST_WAKE_LIMIT='0.15', GHOST_WAKE_POLL='0.03', GHOST_CARD_CHECK='0',
                          PYTHONDONTWRITEBYTECODE='1')

        def stop(session, command, output):
            path = Path(self.tmp, session + '.jsonl')
            call = {'type': 'tool_use', 'name': 'Bash', 'id': 'call-' + session, 'input': {'command': command}}
            result = {'type': 'tool_result', 'tool_use_id': call['id'], 'content': output}
            path.write_text(''.join(json.dumps({'type': role, 'sessionId': session,
                                               'message': {'role': role, 'content': [block]}}) + '\n'
                                    for role, block in zip(('assistant', 'user'), (call, result))), encoding='utf-8')
            event = {'session_id': session, 'transcript_path': str(path), 'cwd': self.tmp, 'hook_event_name': 'Stop'}
            p = subprocess.run(['bash', os.path.join(REPO, 'hooks', 'stop-wake.sh')], cwd=self.tmp,
                               input=json.dumps(event), capture_output=True, text=True, timeout=patient(15))
            return p.returncode, p.stdout, p.stderr

        def ask(question, paths):
            cmd = shlex.join(['ghost-fork', 'ask', '--project', 'Cedar', '--question', question, '--options', *paths])
            reply = fork.ask('Cedar', question, paths, self.state, runner=FakeWindow({'away': True}))
            self.assertEqual(reply['action'], 'away')
            return cmd, reply

        first_cmd, first = ask('Which header?', self.files[:2])
        first_text = json.dumps(first)
        self.assertEqual(stop('firstSession', first_cmd, first_text), (0, '', ''))
        second_cmd, second = ask('Which footer?', self.files[2:])
        self.assertNotEqual(first['later'], second['later'])
        for reply, note in ((first, 'Header only'), (second, 'Footer only')):
            fid = reply['later']
            self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(click_at(0, cards=2, note=note))), 'picked')
        rel = 'later/' + first['later'] + '.result.json'
        original = self.state.read_json(rel, None)
        self.assertEqual(original['note'], 'Header only')
        mixed = json.dumps(second) + '\n' + first_text
        second_result = stop('secondSession', second_cmd + ' && cat earlier.log', mixed)
        after_second = self.state.read_json(rel, None)
        first_result = stop('firstSession', first_cmd, first_text)
        self.assertEqual(second_result[:2], (2, ''))
        self.assertIn('Footer only', second_result[2])
        self.assertNotIn('Header only', second_result[2])
        self.assertNotIn(first['later'], second_result[2])
        self.assertEqual(after_second, original, 'The project name alone does not identify the asking session')
        self.assertEqual(first_result[:2], (2, ''))
        self.assertIn('Header only', first_result[2])
        self.assertNotIn('Footer only', first_result[2])
        self.assertEqual(stop('firstSession', first_cmd, first_text), (0, '', ''))
