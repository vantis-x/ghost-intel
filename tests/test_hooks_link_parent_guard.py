from pathlib import Path
from unittest.mock import patch

from tests.support import HermeticCase


class LinkedConfigGuard(HermeticCase):
    def test_config_inside_the_repository_is_rejected_before_install(self):
        from scripts import hooks_install

        home = Path.home()
        repo = home / 'checkout'
        (repo / 'src').mkdir(parents=True)
        (home / 'current').symlink_to(repo / 'src', target_is_directory=True)
        requested = home / 'current' / '..' / '.claude'
        with patch.object(hooks_install, 'REPO', str(repo)):
            with self.assertRaisesRegex(hooks_install.Stop, 'repository'):
                hooks_install.install(str(requested), dry=True)
        self.assertFalse((repo / '.claude').exists())
        self.assertFalse((home / '.claude').exists())
