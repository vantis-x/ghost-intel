"""A note on a card without a picture must retain the exact build name."""
import os
import subprocess

from tests.support import Base, FakeWindow, click_at, patient


class TestLoopbackLiteralBuild(Base):
    def test_build_name_survives_repeated_shell_variables_and_quotes(self):
        from ghost import cards, fork

        project = 'Order summary'
        build = 'Owner\'s "Summer Sale" $ROUND ${ROUND} $20'
        question = 'Ship the revised summary?'
        card = cards.build('ship', question, project)
        answer = fork.ask(project, question, [], self.state, build=build, card=card,
                          runner=FakeWindow(click_at(0, cards=2, note='Make totals clearer')))
        self.assertIsNone(answer['chosen_path'])
        command = answer['loop_back'].split('ghost-fork ', 1)[1]
        command = command.replace('<screenshot or page>', 'result.png')
        command = command.replace('<what you changed>', 'Made totals clearer')
        raw = subprocess.check_output(
            ['/bin/bash', '--noprofile', '--norc', '-c', r"printf '%s\0' " + command],
            cwd=self.tmp, env={'HOME': os.environ['HOME'], 'PATH': '', 'ROUND': 'different'},
            timeout=patient(5))
        argv = raw.decode().split('\0')[:-1]
        self.assertEqual(argv[0], 'loopback')
        self.assertEqual(argv[argv.index('--build') + 1], build,
                         'The suggested follow-up changed the name of the original build')
        self.assertNotIn('--before', argv)
        self.assertEqual(len(argv), 9)
        self.assertCountEqual(list(zip(argv[1::2], argv[2::2])), [
            ('--project', project), ('--build', build), ('--after', 'result.png'),
            ('--question', 'Made totals clearer')])
