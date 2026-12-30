from unittest.mock import patch
from tests.support import Base


class LegacySeedForget(Base):
    def test_upgrade_preserves_an_explicit_opt_out_under_the_old_fallback_key(self):
        from ghost import autoseed, seed
        from ghost.state import State
        project = '東京'
        self.state.write_json('seeds/unknown.json', {'project': project, 'status': 'forgotten', 'forgotten_from': project, 'repo_key': 'repo-one', 'at': 100})
        self.state.write_json('seeds/_migrated-lane10.json', {'at': 90})
        with patch.object(autoseed, 'repo_root', return_value=self.tmp), patch.object(autoseed, 'has_ui_history', return_value=True), patch.object(seed, 'repo_key', return_value='repo-one'), patch.object(seed, 'run', return_value=('', {'added': 1, 'model_calls': 1})) as read_history:
            for _ in range(2):
                reopened = State(self.state.root)
                status, calls = autoseed.seed_project(reopened, project, self.tmp)
                self.assertIn(status, ('done', 'forgotten'))
                self.assertEqual(calls, 0)
                self.assertEqual(seed.read_record(reopened, project)['status'], 'forgotten')
                self.assertIsNone(seed.read_record(reopened, '大阪'))
            read_history.assert_not_called()
