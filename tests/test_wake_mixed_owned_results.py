"""A genuine ask in mixed output must still wake its owner without consuming a sibling project's answer."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from tests.support import FakeWindow, ForkBase, REPO, click_at, patient


class MixedOwnedResults(ForkBase):
    def test_one_real_ask_and_repeated_foreign_output_deliver_only_the_real_ask(self):
        from ghost import fork

        os.environ.update(GHOST_STATE=self.state.root, GHOST_PYTHON=sys.executable,
                          GHOST_WAKE_LIMIT='1', GHOST_WAKE_POLL='0.05', GHOST_CARD_CHECK='0',
                          PYTHONDONTWRITEBYTECODE='1')

        def defer(project, paths):
            question = 'Which heading for ' + project + '?'
            command = shlex.join(['ghost-fork', 'ask', '--project', project, '--question', question, '--options', *paths])
            reply = fork.ask(project, question, paths, self.state, runner=FakeWindow({'away': True}))
            self.assertEqual(reply['action'], 'away')
            return command, reply

        def answer(reply, note):
            fid = reply['later']
            job = self.state.read_json('later/' + fid + '.json', None)
            click = click_at(job['order'].index(1 - job['guess']), cards=2, note=note)
            self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(click)), 'picked')
            rel = 'later/' + fid + '.result.json'
            self.assertEqual(self.state.read_json(rel, None)['note'], note)
            return rel

        def stop(session, command, content):
            path = Path(self.tmp, session + '.jsonl')
            call = {'type': 'tool_use', 'name': 'Bash', 'id': 't', 'input': {'command': command}}
            result = {'type': 'tool_result', 'tool_use_id': 't', 'content': content}
            path.write_text(''.join(json.dumps({'type': role, 'message': {'role': role, 'content': [block]}}) + '\n'
                                    for role, block in zip(('assistant', 'user'), (call, result))), encoding='utf-8')
            event = {'session_id': session, 'transcript_path': str(path), 'cwd': self.tmp, 'hook_event_name': 'Stop'}
            return subprocess.run(['bash', os.path.join(REPO, 'hooks', 'stop-wake.sh')], cwd=self.tmp,
                                  input=json.dumps(event), capture_output=True, text=True, timeout=patient(15))

        cedar_cmd, cedar = defer('Cedar', self.files[:2])
        maple_cmd, maple = defer('Maple', self.files[2:])
        cedar_rel = answer(cedar, 'Cedar heading note')
        maple_rel = answer(maple, 'Maple heading note')
        original = self.state.read_json(cedar_rel, None)
        mixed = [{'type': 'text', 'text': json.dumps(reply)} for reply in (cedar, maple, cedar)]
        result = stop('mapleOwner', 'cat previous.log && ' + maple_cmd + ' && cat previous.log', mixed)
        after_maple = self.state.read_json(cedar_rel, None)
        owner = stop('cedarOwner', cedar_cmd, json.dumps(cedar))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(maple['later'], result.stderr)
        self.assertEqual(result.stderr.count('Maple heading note'), 1)
        self.assertNotIn(cedar['later'], result.stderr)
        self.assertNotIn('Cedar heading note', result.stderr)
        self.assertNotIn(original['chosen_path'], result.stderr)
        self.assertEqual(after_maple, original)
        self.assertTrue(self.state.read_json(maple_rel, None)['delivered_at'])
        self.assertEqual(owner.returncode, 2, owner.stderr)
        self.assertIn('Cedar heading note', owner.stderr)
        self.assertNotIn(maple['later'], owner.stderr)
