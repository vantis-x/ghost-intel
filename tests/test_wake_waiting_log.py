"""Checking waiting cards must leave another project's late answer for its owner."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from tests.support import FakeWindow, ForkBase, REPO, click_at, patient


class WaitingLogWake(ForkBase):
    def test_only_the_original_session_receives_the_pick_and_note_once(self):
        from ghost import fork

        os.environ.update(GHOST_STATE=self.state.root, GHOST_PYTHON=sys.executable,
                          GHOST_WAKE_LIMIT='1', GHOST_WAKE_POLL='0.05',
                          GHOST_CARD_CHECK='0', PYTHONDONTWRITEBYTECODE='1')
        paths = self.files[:2]
        question = 'Which Cedar heading?'
        command = shlex.join(['ghost-fork', 'ask', '--project', 'Cedar', '--question', question, '--options', *paths])
        away = fork.ask('Cedar', question, paths, self.state, runner=FakeWindow({'away': True}))
        self.assertEqual(away['action'], 'away')
        fid = away['later']
        log = json.dumps(away)
        note = 'Use the compact heading for Cedar only'
        job = self.state.read_json('later/' + fid + '.json', None)
        choice = 1 - job['guess']
        answer = click_at(job['order'].index(choice), cards=2, note=note)
        self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(answer)), 'picked')
        rel = 'later/' + fid + '.result.json'
        saved = self.state.read_json(rel, None)
        self.assertEqual(saved['note'], note)
        self.assertEqual(saved['chosen_path'], paths[choice])
        self.assertNotIn(note, log)

        def stop(session, cmd, output):
            transcript = Path(self.tmp, session + '.jsonl')
            blocks = [{'type': 'tool_use', 'id': 'call', 'name': 'Bash', 'input': {'command': cmd}},
                      {'type': 'tool_result', 'tool_use_id': 'call', 'content': output}]
            transcript.write_text(''.join(json.dumps({'type': role, 'message': {'role': role, 'content': [block]}}) + '\n'
                                          for role, block in zip(('assistant', 'user'), blocks)), encoding='utf-8')
            event = {'session_id': session, 'transcript_path': str(transcript), 'cwd': self.tmp, 'hook_event_name': 'Stop'}
            result = subprocess.run(['bash', os.path.join(REPO, 'hooks', 'stop-wake.sh')], cwd=self.tmp,
                                    input=json.dumps(event), capture_output=True, text=True, timeout=patient(15))
            return result.returncode, result.stdout, result.stderr

        waiting = json.dumps({'action': 'waiting', 'waiting': fork.waiting_list(self.state, 'Maple'),
                              'line': '0 cards waiting for an answer'})
        self.assertEqual(stop('reader', 'cat previous.log', log), (0, '', ''))
        maple = stop('mapleSession', 'ghost-fork waiting --project Maple && cat previous.log', waiting + '\n' + log)
        after_maple = self.state.read_json(rel, None)
        cedar = stop('cedarSession', command, log)
        self.assertEqual(maple, (0, '', ''), 'Maple must stay silent when checking its waiting cards')
        self.assertEqual(after_maple, saved, 'Checking Maple must not mark Cedar’s answer delivered')
        self.assertEqual(cedar[:2], (2, ''))
        self.assertIn(fid, cedar[2])
        self.assertIn(paths[choice], cedar[2])
        self.assertIn(note, cedar[2])
        stamp = self.state.read_json(rel, None)['delivered_at']
        self.assertTrue(stamp)
        self.assertEqual(stop('cedarSession', command, log), (0, '', ''))
        self.assertEqual(self.state.read_json(rel, None)['delivered_at'], stamp)
