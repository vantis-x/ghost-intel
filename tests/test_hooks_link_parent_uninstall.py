from pathlib import Path

from tests.support import HermeticCase


class LinkedUninstall(HermeticCase):
    def test_only_the_requested_installation_is_removed(self):
        from scripts import hooks_install

        cedar, maple = Path.home() / 'Cedar', Path.home() / 'Maple'
        original = b'{ "model": "local" }\n'
        for project in (cedar, maple):
            config = project / '.claude'
            config.mkdir(parents=True)
            (config / 'settings.json').write_bytes(original)
            hooks_install.install(str(config))
        other = cedar / '.claude' / 'settings.json'
        before = other.read_bytes()
        (maple / 'src').mkdir()
        (cedar / 'active').symlink_to(maple / 'src', target_is_directory=True)
        hooks_install.uninstall(str(cedar / 'active' / '..' / '.claude'))
        self.assertEqual(other.read_bytes(), before)
        self.assertEqual((maple / '.claude' / 'settings.json').read_bytes(), original)
        self.assertFalse((maple / '.claude' / 'ghost-intel-hooks').exists())
