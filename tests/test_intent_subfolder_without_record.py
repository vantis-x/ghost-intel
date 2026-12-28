"""A pick from a subfolder plants no second instructions file, also right after a move or an update of Ghost Intel."""
import json
import os
from pathlib import Path
from unittest.mock import patch

from tests import support

NOTE = 'Keep the Juniper launch under wraps until Friday'
FIX = ('Fix: ghost/intent.py _place() must find the project\'s root also when no record with a device and inode holds it: walk up '
       'to the folder whose project-intent block is this project\'s, or write no project file. Never use the bare subfolder.')


class SubfolderWithoutRecord(support.Base):
    def setUp(self):
        super().setUp()
        from ghost import llm
        self.home = Path(self.tmp).resolve()
        self.juniper, self.maple, self.worker = self.home / 'juniper', self.home / 'maple', self.home / 'plugin'
        for d in (self.juniper / '.git', self.maple / '.git', self.worker, self.home / '.claude'):
            d.mkdir(parents=True)
        (self.juniper / 'CLAUDE.md').write_text('Juniper instructions\n')
        (self.maple / 'CLAUDE.md').write_text('Maple team instructions\n')
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude', GHOST_STATE=self.state.root,
                          CLAUDE_CONFIG_DIR=str(self.home / '.claude'), CODEX_HOME=str(self.home / '.codex'))
        self.addCleanup(os.chdir, os.getcwd())
        self.card, self.n = None, 0

        def model(system, prompt, cache, tag, *args, **kwargs):
            if tag.startswith('reflect:'):
                return '{"actions":[]}'
            if tag.startswith('intent:'):
                lines = [dict(what='Restrict visibility before launch', why='Avoid an early announcement',
                              evidence=[dict(card=self.card, words=NOTE)])] if self.card and NOTE in prompt else []
                return json.dumps(dict(project=dict(lines=lines), general=dict(lines=[])))
            return self.fake(system, prompt, cache, tag, *args, **kwargs)
        p = patch.object(llm, 'call', model)
        p.start()
        self.addCleanup(p.stop)

    def picks(self, project, n):
        for _ in range(n):
            self.n += 1
            support.seed_pick(self.state, self.n, 'Which headline?', project=project)

    def record(self, project, folder, old=False):
        """One update made in the project's own folder. old = its record as the version before this change left it: a path only."""
        from ghost import reflect
        self.picks(project, 1)
        reflect.run(self.state, project, folder=str(folder))
        rel = 'intent/%s.json' % project
        rec = self.state.read_json(rel, {})
        self.assertEqual(rec.get('folder'), str(folder))
        if old:
            rec.pop('where', None)
            self.state.write_json(rel, rec)

    def pick_from(self, folder):
        from ghost import fork
        self.picks('juniper', 9)
        os.chdir(folder)
        out = fork.ask('juniper', 'Which headline?', list('ABCD'), self.state,
                       runner=support.FakeWindow(support.click_at(1, note=NOTE)),
                       show={'given': [support.page(i) for i in range(1, 5)]}, spawner=lambda st, fid: None)
        self.card = out['fork_id'][-6:]
        os.chdir(self.worker)
        self.assertEqual(fork.learn_pending(self.state, out['fork_id']), 'learned')

    def test_the_first_pick_after_a_move_made_in_a_subfolder(self):
        self.record('juniper', self.juniper)
        moved = self.home / 'moved'
        self.juniper.rename(moved)
        (moved / 'src').mkdir()
        self.pick_from(moved / 'src')
        self.assertEqual(os.listdir(moved / 'src'), [], 'A second instructions file was made in a subfolder. ' + FIX)

    def test_a_project_recorded_before_this_change(self):
        self.record('juniper', self.juniper, old=True)
        (self.juniper / 'src').mkdir()
        self.pick_from(self.juniper / 'src')
        self.assertEqual(os.listdir(self.juniper / 'src'), [], 'A second instructions file was made in a subfolder. ' + FIX)
