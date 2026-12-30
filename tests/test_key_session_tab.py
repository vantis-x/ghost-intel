import json
import os
import subprocess
import sys
from pathlib import Path
from tests.support import Base, REPO, patient


class SessionTab(Base):
    def test_json_folder_name_selects_only_its_own_page(self):
        from ghost import memory
        projects = {'Lake\town': 'Keep the violet banner.', 'Laketown': 'Keep the copper banner.', 'Lakeown': 'Keep the silver banner.'}
        for name, note in projects.items():
            lean = memory.lean(self.state, name)
            lean.add(note, 'layout', 'banner', general=False)
            lean.save()
        folder = Path(self.tmp, 'Lake\town')
        folder.mkdir()
        env = dict(os.environ, GHOST_HOME=REPO, GHOST_STATE=self.state.root, GHOST_PYTHON=sys.executable, GHOST_NUDGE='0')
        result = subprocess.run(['/bin/bash', os.path.join(REPO, 'hooks/session-start.sh')], cwd=folder, env=env, input=json.dumps({'cwd': str(folder)}), text=True, capture_output=True, timeout=patient(20))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(projects[folder.name], result.stdout)
        for name, note in projects.items():
            if name != folder.name:
                self.assertNotIn(note, result.stdout)
