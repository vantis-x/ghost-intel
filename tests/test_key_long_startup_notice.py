import json
import os
import subprocess
import sys
from pathlib import Path
from tests.support import Base, REPO, patient


class LongStartupNotice(Base):
    def test_long_folder_names_receive_separate_one_time_notices(self):
        hook = os.path.join(REPO, 'hooks/session-start.sh')
        env = dict(os.environ, GHOST_STATE=self.state.root, GHOST_HOME=REPO, GHOST_PYTHON=sys.executable, GHOST_NUDGE='0', GHOST_AUTOSEED='0')
        for suffix in ('a', 'b'):
            folder = Path(self.tmp, 'p' * 239 + suffix)
            folder.mkdir()
            outputs = []
            for _ in range(2):
                result = subprocess.run(['/bin/bash', hook], cwd=folder, env=env, input=json.dumps({'cwd': str(folder)}), text=True, capture_output=True, timeout=patient(20))
                self.assertEqual(result.returncode, 0, result.stderr)
                outputs.append(result.stdout)
            self.assertIn('the history seed is off', outputs[0])
            self.assertNotIn('the history seed is off', outputs[1])
        markers = list(Path(self.state.path('notices')).iterdir())
        self.assertEqual(len(markers), 2)
        for marker in markers:
            self.assertLess(len(os.fsencode(marker.name)), 255)
            self.assertEqual(marker.stat().st_mode & 0o077, 0)
