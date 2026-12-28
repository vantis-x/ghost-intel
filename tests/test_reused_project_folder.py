import json
import os
from pathlib import Path
from unittest.mock import patch

from tests import support


class ReusedFolder(support.Base):
    def test_mid_build_update_leaves_the_replacement_projects_files_intact(self):
        from ghost import llm, reflect

        root = Path(self.tmp)
        old, moved = root / 'prototype', root / 'juniper'
        (old / '.git').mkdir(parents=True)
        (root / '.claude').mkdir()
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude',
                          GHOST_PROJECT='juniper', GHOST_STATE=self.state.root,
                          CLAUDE_CONFIG_DIR=str(root / '.claude'), CODEX_HOME=str(root / '.codex'))
        phrase = 'Keep the Juniper launch under wraps until Friday'

        def record(i, note):
            fid = 'f2026121800000%d-abc00%d' % (i, i)
            self.state.append_jsonl('forks.jsonl', dict(event='fork', fork_id=fid, project='juniper',
                                                        question='Which headline?', options=['A', 'B'], card='taste'))
            self.state.append_jsonl('record.jsonl', dict(pick_id=fid, project='juniper', chosen=1, n=2, note=note))

        def model(system, prompt, cache, tag, *args, **kwargs):
            if tag.startswith('reflect:'):
                return '{"actions":[]}'
            lines = []
            if phrase in prompt:
                lines.append(dict(what='Restrict visibility before launch', why='Avoid an early announcement',
                                  evidence=[dict(card='abc002', words=phrase)]))
            return json.dumps(dict(project=dict(lines=lines), general=dict(lines=[])))

        self.addCleanup(os.chdir, os.getcwd())
        with patch.object(llm, 'call', model):
            os.chdir(old)
            record(1, 'Keep it brief')
            reflect.run(self.state, 'juniper', folder=str(old))
            self.assertTrue((old / 'CLAUDE.md').is_file())
            old.rename(moved)
            (old / '.git').mkdir(parents=True)
            other = old / 'CLAUDE.md'
            other.write_bytes(b'Maple team instructions\r\n')
            os.chdir(moved)
            for i in range(2, 6):
                record(i, phrase if i == 2 else 'Keep the headline readable')
            result = reflect.maybe(self.state, 'juniper')

        self.assertIn('done', result)
        self.assertNotIn(phrase, other.read_text(), 'Juniper notes appeared in Maple instructions')
        self.assertEqual(other.read_bytes(), b'Maple team instructions\r\n')
        self.assertEqual(set(os.listdir(old)), {'.git', 'CLAUDE.md'})
