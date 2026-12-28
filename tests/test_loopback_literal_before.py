"""The comparison must use the exact local file chosen on the first card."""
import os
import shlex
import subprocess

from tests.support import Base, FakeWindow, click_at, patient


class TestLoopbackLiteralBefore(Base):
    def test_selected_picture_path_with_dollars_and_spaces_stays_one_argument(self):
        from ghost import fork, tour

        os.environ['GHOST_SHELL'] = os.path.join(self.tmp, 'missing-browser')
        folder = os.path.join(self.tmp, "Designer's $50 drafts")
        os.mkdir(folder)
        options = [os.path.join(folder, name) for name in ('Blue $VERSION.png', 'Green $VERSION.png')]
        for path, color in zip(options, [(0, 75, 210), (80, 163, 24)]):
            tour.png(path, 32, 32, [], color)
        after = os.path.join(self.tmp, 'Updated $50 result.png')
        tour.png(after, 32, 32, [], (180, 35, 12))
        result = fork.ask('Shop', 'Which color?', options, self.state, build='refresh',
                          runner=FakeWindow(click_at(0, cards=2, note='Increase contrast')))
        chosen = result['chosen_path']
        self.assertIn(chosen, options)
        command = result['loop_back'].split('ghost-fork ', 1)[1]
        command = command.replace('<screenshot or page>', shlex.quote(after))
        command = command.replace('<what you changed>', 'Increased contrast')
        raw = subprocess.check_output(
            ['/bin/bash', '--noprofile', '--norc', '-c', r"printf '%s\0' " + command],
            cwd=self.tmp, env={'HOME': os.environ['HOME'], 'PATH': '', 'VERSION': 'other'},
            timeout=patient(5))
        argv = raw.decode().split('\0')[:-1]
        self.assertEqual(argv[0], 'loopback')
        before = argv[argv.index('--before') + 1]
        self.assertEqual(before, chosen, 'The follow-up points at a different comparison picture')
        self.assertTrue(os.path.samefile(before, chosen))
        self.assertEqual(len(argv), 11)
        self.assertCountEqual(list(zip(argv[1::2], argv[2::2])), [
            ('--project', 'Shop'), ('--build', 'refresh'), ('--before', chosen),
            ('--after', after), ('--question', 'Increased contrast')])
