"""A command Ghost Intel suggests must hand every name to the next step unchanged, in each shell an agent may paste it into."""
import os
import subprocess

from ghost.state import State
from tests.support import Base, FakeWindow, ForkBase, click_at, patient

SHELLS = [[path] + flags for path, flags in (('/bin/sh', []), ('/bin/bash', ['--noprofile', '--norc']), ('/bin/zsh', ['-f']),
                                             ('/bin/dash', [])) if os.path.exists(path)]
FIX = ('Quote each value with shlex.quote where ghost/fork.py writes the suggested command; '
       'never put a name between double quotes by hand.')
ODD = ['  two  spaces  ', '`id`', '$(id)', 'back\\slash', 'tab\there', 'line\nbreak', '#x', 'a;b&c|d>e<f', '$HOME', '${HOME}',
       '$1$1$1', '%s %d %%', 'a=b']
PROJECTS = ODD + ['ends\\', '!!', '~', '*', "'", '"', '\'\'""', '$$', 'é夏🙂', '\x7f\x01', 'x' * 200]
BUILDS = ODD + ['x' * 50000]


def words(command, **env):
    """What each shell on this machine hands a program for `command` -> one list of arguments per shell."""
    out = []
    for shell in SHELLS:
        raw = subprocess.check_output(shell + ['-c', r"printf '%s\0' " + command],
                                      env=dict(env, PATH=''), timeout=patient(5))
        out.append((shell[0], raw.decode().split('\0')[:-1]))
    return out


class TestLoopbackLiteralShells(Base):
    def suggested(self, project, build):
        from ghost import cards, fork

        # its own memory: a name seen before must not change whether the card is shown
        state = State(os.path.join(self.tmp, 'state-%d' % len(os.listdir(self.tmp))))
        answer = fork.ask(project, 'Ship it?', [], state, build=build, card=cards.build('ship', 'Ship it?', project),
                          runner=FakeWindow(click_at(0, cards=2, note='Make it clearer')))
        command = answer['loop_back'].split('ghost-fork ', 1)[1]
        self.assertEqual((command.count('<screenshot or page>'), command.count('"<what you changed>"')), (1, 1))
        return command.replace('<screenshot or page>', 'result.png').replace('<what you changed>', 'Made it clearer')

    def arrives(self, project, build):
        want = ['loopback', '--project', project] + (['--build', build] if build else []) + [
            '--after', 'result.png', '--question', 'Made it clearer']
        for shell, argv in words(self.suggested(project, build), HOME='/wrong/home', x='wrong'):
            self.assertEqual(argv, want, '%s changed a name in the suggested follow-up. %s' % (shell, FIX))

    def test_odd_project_names_arrive_unchanged_in_every_shell(self):
        self.assertTrue(SHELLS, 'No shell found under /bin to run the suggested command in. Run this test on a Mac or Linux machine.')
        for project in PROJECTS:
            with self.subTest(project=project):
                self.arrives(project, 'refresh')

    def test_odd_build_names_arrive_unchanged_in_every_shell(self):
        for build in BUILDS:
            with self.subTest(build=build[:40]):
                self.arrives('Shop', build)

    def test_no_build_and_a_repeated_ask_give_the_same_command(self):
        for build in (None, ''):
            with self.subTest(build=build):
                self.arrives('Summer $50', build)
        self.assertEqual(self.suggested('Summer $50', 'b $1'), self.suggested('Summer $50', 'b $1'))


class TestSectionHintLiteralShells(ForkBase):
    def test_the_section_to_change_arrives_unchanged_in_every_shell(self):
        from ghost import fork

        for selector in ('#prices', '[data-plan="$5 a month"]', "a[href$='.pdf']", 'main > .plan:nth-child(2)', '.a`id`', '.b\\:c'):
            with self.subTest(selector=selector):
                answer = fork.satisfied('Shop', self.files[0], self.state, 'home', sections=['Prices=' + selector],
                                        runner=FakeWindow({'chosen': 1, 'note': 'Bigger numbers'}))
                self.assertEqual((answer['action'], answer['section']), ('refine', 'Prices'))
                hint = answer['why'].split('refine or loopback ', 1)[1].split(' (loopback frames', 1)[0]
                for shell, argv in words(hint, HOME='/wrong/home'):
                    self.assertEqual(argv, ['--section', selector], '%s changed the section to show. %s' % (shell, FIX))
