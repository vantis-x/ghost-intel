import json
from pathlib import Path

from tests.support import HermeticCase


class LinkedInstall(HermeticCase):
    def test_install_twice_adds_each_hook_once_only_in_the_requested_config(self):
        from scripts import hooks_install

        cedar, maple = Path.home() / 'Cedar', Path.home() / 'Maple Studio'
        wrong, target = cedar / '.claude', maple / '.claude'
        wrong.mkdir(parents=True)
        target.mkdir(parents=True)
        (maple / 'src').mkdir()
        (cedar / 'current').symlink_to('../Maple Studio/src', target_is_directory=True)
        original = b'{"model":"cedar"}\n'
        (wrong / 'settings.json').write_bytes(original)
        backing = maple / 'preferences.json'
        backing.write_text('{"model":"maple"}')
        settings = target / 'settings.json'
        settings.symlink_to('../preferences.json')
        requested = '~/Cedar/current/../.claude'
        self.assertTrue(Path(requested).expanduser().samefile(target))
        hooks_install.install(requested)
        hooks_install.install(requested)
        self.assertEqual((wrong / 'settings.json').read_bytes(), original)
        self.assertEqual(list(wrong.iterdir()), [wrong / 'settings.json'])
        self.assertTrue(settings.is_symlink())
        config = json.loads(backing.read_text())
        self.assertEqual(config['model'], 'maple')
        scripts = {'SessionStart': 'session-start.sh', 'UserPromptSubmit': 'prompt-nudge.sh',
                   'PreToolUse': 'fork-nudge.sh', 'Stop': 'stop-wake.sh'}
        self.assertEqual(set(config['hooks']), set(scripts))
        for event, filename in scripts.items():
            group, = config['hooks'][event]
            hook, = group['hooks']
            self.assertIn(filename, hook['command'])
            self.assertTrue((target / 'ghost-intel-hooks' / 'hooks' / filename).is_file())
