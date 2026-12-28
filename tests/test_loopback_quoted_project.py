"""Folder names containing both kinds of quotes must arrive intact."""
import os
import subprocess

from tests.support import Base, FakeWindow, click_at, patient


class TestLoopbackQuotedProject(Base):
    def test_nested_quotes_and_unicode_survive_without_build_or_before(self):
        from ghost import cards, fork

        project = 'José\'s "Blue Sky" [夏]'
        question = 'Ship the new page?'
        result = fork.ask(project, question, [], self.state,
                          card=cards.build('ship', question, project),
                          runner=FakeWindow(click_at(0, cards=2, note='Make the heading larger')))
        command = result['loop_back'].split('ghost-fork ', 1)[1]
        self.assertEqual(command.count('<screenshot or page>'), 1)
        self.assertEqual(command.count('<what you changed>'), 1)
        command = command.replace('<screenshot or page>', 'updated.png')
        command = command.replace('<what you changed>', 'Enlarged the heading')
        raw = subprocess.check_output(
            ['/bin/bash', '--noprofile', '--norc', '-c', r"printf '%s\0' " + command],
            cwd=self.tmp, env={'HOME': os.environ['HOME'], 'PATH': ''}, timeout=patient(5))
        argv = raw.decode().split('\0')[:-1]
        self.assertEqual(argv[0], 'loopback')
        self.assertEqual(argv[argv.index('--project') + 1], project,
                         'Quotes in a folder name split the project into separate arguments')
        self.assertNotIn('--build', argv)
        self.assertNotIn('--before', argv)
        self.assertEqual(len(argv), 7)
        self.assertCountEqual(list(zip(argv[1::2], argv[2::2])), [
            ('--project', project), ('--after', 'updated.png'), ('--question', 'Enlarged the heading')])
