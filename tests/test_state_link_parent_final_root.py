import stat
from pathlib import Path

from tests.support import HermeticCase


class LinkedStateRoot(HermeticCase):
    def test_nested_parent_steps_preserve_the_final_state_link_permissions(self):
        from ghost.state import State

        home = Path.home()
        project = home / 'Project'
        (project / 'drafts' / 'today').mkdir(parents=True)
        (home / 'workspace' / 'links').mkdir(parents=True)
        (home / 'workspace' / 'links' / 'latest').symlink_to(project / 'drafts' / 'today', target_is_directory=True)
        backing = home / 'shared'
        backing.mkdir()
        marker = backing / 'existing.txt'
        marker.write_text('keep')
        marker.chmod(0o644)
        (project / 'ghost_state').symlink_to(backing, target_is_directory=True)
        requested = home / 'workspace' / 'links' / 'latest' / '..' / '..' / 'ghost_state'
        self.assertTrue(requested.samefile(backing))
        memory = State(str(requested))
        memory.write_json('sample.json', {'pick': 2})
        self.assertTrue((backing / 'sample.json').is_file())
        self.assertEqual(stat.S_IMODE(marker.stat().st_mode), 0o644)
        self.assertTrue((project / 'ghost_state').is_symlink())
        self.assertFalse((home / 'workspace' / 'ghost_state').exists())
