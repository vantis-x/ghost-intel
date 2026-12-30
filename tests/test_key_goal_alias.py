import json
import os
from pathlib import Path
from unittest.mock import patch
from tests.support import Base, seed_pick


class GoalAlias(Base):
    def test_a_goal_stated_under_one_spelling_reaches_the_same_project_under_another(self):
        from ghost import builds, intent, llm
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude', GHOST_STATE=self.state.root)
        home = Path(self.tmp, 'home')
        (home / '.claude').mkdir(parents=True)
        goal = 'Help new visitors book a first tasting quickly'
        builds.plan(self.state, 'My App', 'home', goal=goal)
        seed_pick(self.state, 1, 'How should the opening read?', project='myapp')
        reply = json.dumps({'project': {'lines': []}, 'general': {'lines': []}})
        texts = {}
        for name in ('My App', 'myapp'):
            with patch.object(llm, 'ask', return_value=reply):
                texts[name] = intent.write(self.state, name, home=str(home)).get('project_text', '')
            if os.path.exists(self.state.path('intent', 'myapp.json')):
                os.unlink(self.state.path('intent', 'myapp.json'))
        self.assertIn(goal, texts['My App'])
        self.assertIn(goal, texts['myapp'], 'intent.stated_goals must be keyed by memory.safe_name')
