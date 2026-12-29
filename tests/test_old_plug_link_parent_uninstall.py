import importlib.util
import os
import subprocess
import unittest
from pathlib import Path

from tests import support

REPO = Path(support.__file__).resolve().parent.parent


class LinkedOldRemover(support.HermeticCase):
    def test_only_the_requested_old_install_is_removed(self):
        spec = importlib.util.spec_from_file_location('old_plug_install', REPO / 'tests' / 'fixtures' / 'old_plug_install.py')
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        home = Path(os.path.realpath(self.tmp)) / 'projects'
        cedar, maple = home / 'Cedar', home / 'Maple'
        for project in (cedar, maple):
            (project / '.claude').mkdir(parents=True)
            (project / '.claude' / 'settings.json').write_text('{"model": "local"}\n')
            old.install(str(project / '.claude'), False)
        (maple / 'src').mkdir()
        (cedar / 'current').symlink_to('../Maple/src', target_is_directory=True)
        requested = str(cedar / 'current') + '/../.claude'
        self.assertTrue(os.path.samefile(requested, maple / '.claude'))
        done = subprocess.run(['bash', str(REPO / 'scripts' / 'old-plug' / 'uninstall.sh'), '--target', requested],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        left = {p.name: (p / '.claude' / 'ghost-intel-plug' / 'manifest.json').is_file() for p in (cedar, maple)}
        self.assertEqual(left, {'Cedar': True, 'Maple': False},
                         'The old uninstaller cleaned the wrong project. Clean --target in scripts/old-plug/remove_plug.py by '
                         'following a folder link before the ".." after it, not with os.path.abspath.')


if __name__ == '__main__':
    unittest.main()
