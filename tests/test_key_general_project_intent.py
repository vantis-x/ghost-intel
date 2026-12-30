import json
import os
from pathlib import Path
from unittest.mock import patch
from tests.support import Base, seed_pick


class GeneralProjectIntent(Base):
    def test_an_unrelated_pick_does_not_erase_the_general_projects_first_instruction(self):
        from ghost import intent, llm, memory
        project = 'General'
        folder = Path(self.tmp, project)
        folder.mkdir()
        (folder / '.git').mkdir()
        home = Path(self.tmp, 'home')
        (home / '.claude').mkdir(parents=True)
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude', GHOST_STATE=self.state.root)
        first = seed_pick(self.state, 1, 'How should the opening read?', project=project)
        rule = 'Keep the opening focused on one clear action'
        initial = {'project': {'lines': [{'what': rule, 'why': 'Help readers start quickly', 'evidence': [{'card': first}]}]}, 'general': {'lines': []}}
        empty = {'project': {'lines': []}, 'general': {'lines': []}}
        with patch.object(llm, 'ask', side_effect=[json.dumps(initial), json.dumps(empty)]):
            out = intent.write(self.state, project, folder=str(folder), home=str(home))
            self.assertIn('project_text', out, out)
            self.assertIn(rule, (folder / 'CLAUDE.md').read_text())
            seed_pick(self.state, 2, 'How should the footer read?', project=project)
            out = intent.write(self.state, project, folder=str(folder), home=str(home))
            self.assertIn('project_text', out, out)
        self.assertIn(rule, (folder / 'CLAUDE.md').read_text())
        self.assertNotEqual(memory.safe_name(project), 'general')
        self.assertNotIn(rule, json.dumps(self.state.read_json('intent/general.json', {})))
        self.assertIn(rule, json.dumps(self.state.read_json('intent/%s.json' % memory.safe_name(project), {})))
