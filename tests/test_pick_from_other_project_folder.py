"""A pick asked for one project while standing in another known project's folder must not put its notes there."""
import json
import os
from pathlib import Path
from unittest.mock import patch

from tests import support

NOTE = 'Keep the Juniper launch under wraps until Friday'
FIX = ('Fix: the folder a pick was made in is only where the command stood. Before writing, check that it is the folder of the '
       'project the pick is for (not one recorded for another project, not a subfolder of the project), else leave it alone.')


class PickFromOtherFolder(support.Base):
    def setUp(self):
        super().setUp()
        from ghost import llm, reflect
        self.home = Path(self.tmp).resolve()
        self.juniper, self.maple, self.worker = self.home / 'juniper', self.home / 'maple', self.home / 'plugin'
        for d in (self.juniper / '.git', self.maple / '.git', self.worker, self.home / '.claude'):
            d.mkdir(parents=True)
        (self.juniper / 'CLAUDE.md').write_text('Juniper instructions\n')
        (self.maple / 'CLAUDE.md').write_text('Maple team instructions\n')
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude', GHOST_STATE=self.state.root,
                          CLAUDE_CONFIG_DIR=str(self.home / '.claude'), CODEX_HOME=str(self.home / '.codex'))
        self.addCleanup(os.chdir, os.getcwd())
        self.card = None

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
        # both projects are known, each in its own folder, and neither ever moves
        for name, folder in (('juniper', self.juniper), ('maple', self.maple)):
            self.state.write_json('seeds/%s.json' % name, {'dir': str(folder), 'status': 'seeded'})
        support.seed_pick(self.state, 0, 'Which headline?', project='juniper')
        support.seed_pick(self.state, 20, 'Which headline?', project='maple')
        reflect.run(self.state, 'juniper', folder=str(self.juniper))
        reflect.run(self.state, 'maple', folder=str(self.maple))
        for i in range(1, 10):
            support.seed_pick(self.state, i, 'Which headline?', project='juniper')

    def pick_from(self, folder):
        from ghost import fork
        os.chdir(folder)
        out = fork.ask('juniper', 'Which headline?', list('ABCD'), self.state,
                       runner=support.FakeWindow(support.click_at(1, note=NOTE)),
                       show={'given': [support.page(i) for i in range(1, 5)]}, spawner=lambda st, fid: None)
        self.card = out['fork_id'][-6:]
        os.chdir(self.worker)
        self.assertEqual(fork.learn_pending(self.state, out['fork_id']), 'learned')

    def test_a_juniper_pick_asked_from_maples_folder_leaves_maples_file_alone(self):
        before = (self.maple / 'CLAUDE.md').read_text()
        self.pick_from(self.maple)
        after = (self.maple / 'CLAUDE.md').read_text()
        self.assertNotIn(NOTE, after, 'Juniper\'s private note is in Maple\'s instructions. ' + FIX)
        self.assertEqual(after, before, FIX)
