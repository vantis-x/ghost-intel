import json
import os
import subprocess
import sys
from tests.support import Base, REPO, patient


class StableProjectKeys(Base):
    def test_full_name_identity_is_stable_in_fresh_interpreters(self):
        from ghost import memory
        names = ['north+shop', 'north=shop', '北京-store', '上海-store', 'a' * 2500 + 'b', 'a' * 2500 + 'c']
        expected = [memory.safe_name(name) for name in names]
        code = 'import json,sys\nfrom ghost import memory\nprint(json.dumps([memory.safe_name(n) for n in json.load(sys.stdin)]))'
        for seed in ('11', '9987'):
            result = subprocess.run([sys.executable, '-B', '-c', code], cwd=REPO, env=dict(os.environ, GHOST_STATE=self.state.root, PYTHONHASHSEED=seed), input=json.dumps(names), capture_output=True, text=True, timeout=patient(20))
            self.assertEqual(result.returncode, 0, result.stderr)
            actual = json.loads(result.stdout)
            self.assertEqual(actual, expected)
            self.assertEqual(len(set(actual)), len(names))
            self.assertTrue(all(len(os.fsencode(key + '.json')) < 255 for key in actual))
