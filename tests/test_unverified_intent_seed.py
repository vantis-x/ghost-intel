import os
from pathlib import Path
from unittest.mock import patch

from tests import support


class MissingPickFolder(support.Base):
    def test_repeated_updates_without_a_current_folder_never_trust_an_old_seed(self):
        from ghost import llm, reflect

        root = Path(self.tmp)
        old, worker = root / 'orchard', root / 'worker'
        (old / '.git').mkdir(parents=True)
        worker.mkdir()
        (root / '.claude').mkdir()
        (root / '.codex').mkdir()
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude,codex',
                          GHOST_STATE=self.state.root, CLAUDE_CONFIG_DIR=str(root / '.claude'),
                          CODEX_HOME=str(root / '.codex'))
        self.state.write_json('seeds/orchard.json', {'dir': str(old), 'status': 'seeded'})
        old.rename(root / 'moved')
        (old / '.git').mkdir(parents=True)
        (old / 'AGENTS.md').write_bytes(b'Instructions for the new tenant\n')
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(worker)

        def model(system, prompt, cache, tag, *args, **kwargs):
            if tag.startswith('reflect:'):
                return '{"actions":[]}'
            return '{"project":{"lines":[]},"general":{"lines":[]}}'

        with patch.object(llm, 'call', model):
            for batch in range(2):
                for i in range(12):
                    support.seed_pick(self.state, 12 * batch + i, 'Which layout?', project='orchard')
                result = reflect.maybe(self.state, 'orchard')
                self.assertIn('done', result)

        self.assertEqual((old / 'AGENTS.md').read_bytes(), b'Instructions for the new tenant\n')
        self.assertFalse((old / 'CLAUDE.md').exists(), 'A remembered folder alone authorized a new file')
        self.assertEqual(list(worker.iterdir()), [], 'The worker folder is not the project')
