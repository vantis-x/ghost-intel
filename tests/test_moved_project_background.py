import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests import support


class MovedProject(support.Base):
    def test_background_pick_updates_only_the_moved_project(self):
        from ghost import fork, llm, reflect

        home = Path(self.tmp)
        old, moved, worker = home / 'prototype', home / 'juniper', home / 'plugin'
        worker.mkdir()
        (old / '.git').mkdir(parents=True)
        (old / 'CLAUDE.md').write_text('Juniper instructions\n')
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude',
                          GHOST_PROJECT='juniper', GHOST_STATE=self.state.root,
                          CLAUDE_CONFIG_DIR=str(home / '.claude'), CODEX_HOME=str(home / '.codex'))
        (home / '.claude').mkdir()
        note = 'Keep the Juniper launch under wraps until Friday'
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(old)

        def model(system, prompt, cache, tag, *args, **kwargs):
            if tag.startswith('reflect:'):
                return '{"actions":[]}'
            if tag.startswith('intent:'):
                lines = []
                if note in prompt:
                    lines.append(dict(what='Restrict visibility before launch', why='Avoid an early announcement',
                                      evidence=[dict(card=pick['fork_id'][-6:], words=note)]))
                return json.dumps(dict(project=dict(lines=lines), general=dict(lines=[])))
            return self.fake(system, prompt, cache, tag, *args, **kwargs)

        with patch.object(llm, 'call', model):
            support.seed_pick(self.state, 0, 'Which headline?', project='juniper')
            first = reflect.run(self.state, 'juniper', folder=str(old))
            self.assertIn('project-intent:start', (old / 'CLAUDE.md').read_text(), first)
            old.rename(moved)
            (old / '.git').mkdir(parents=True)
            maple = old / 'CLAUDE.md'
            maple.write_bytes(b'Maple team instructions\n')
            os.chdir(moved)
            for i in range(1, 10):
                support.seed_pick(self.state, i, 'Which headline?', project='juniper')

            # Replay the detached command offline, including its working directory.
            window = support.FakeWindow(support.click_at(1, note=note))
            options = [support.page(i) for i in range(1, 5)]
            with patch.object(fork, 'REPO', str(worker)), patch.object(fork.subprocess, 'Popen') as start:
                pick = fork.ask('juniper', 'Which headline?', list('ABCD'), self.state,
                                runner=window, show={'given': options}, spawner=fork.spawn_learn)
            self.assertEqual(pick['action'], 'asked', pick)
            command = start.call_args.args[0]
            launch = start.call_args.kwargs
            os.chdir(launch.get('cwd') or moved)
            with patch.dict(os.environ, launch.get('env') or dict(os.environ), clear=True), redirect_stdout(io.StringIO()):
                self.assertEqual(fork.main(command[command.index('learn-pending'):]), 0)

        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n',
                         'Maple received an update meant for Juniper')
        text = (moved / 'CLAUDE.md').read_text()
        self.assertIn('Juniper instructions', text)
        self.assertIn(note, text, 'The new note never reached the moved project')
