from pathlib import Path
from unittest.mock import patch

from tests.support import HermeticCase


class LinkedStateGuard(HermeticCase):
    def test_protected_tree_is_checked_before_creating_memory(self):
        from ghost import state

        home = Path.home()
        frozen = home / 'data'
        (frozen / 'src').mkdir(parents=True)
        (home / 'current').symlink_to('data/src', target_is_directory=True)
        requested = home / 'current' / '..' / 'ghost_state'
        with patch.object(state, 'DATA_TREES', (str(frozen),)):
            with self.assertRaisesRegex(ValueError, 'data'):
                state.State(str(requested))
        self.assertFalse((frozen / 'ghost_state').exists())
        self.assertFalse((home / 'ghost_state').exists())
