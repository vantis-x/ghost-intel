"""A confirmation must be saved under the same project as the original pick."""
import contextlib
import io
import json
import os
import shlex
import subprocess

from tests.support import Base, FakeWindow, click_at, patient


class TestLoopbackLiteralProject(Base):
    def test_looks_good_stays_with_the_original_dollar_amount_project(self):
        from ghost import fork, tour

        os.environ['GHOST_STATE'] = self.state.root
        os.environ['GHOST_SHELL'] = os.path.join(self.tmp, 'missing-browser')
        paths = [os.path.join(self.tmp, name) for name in ('rows.png', 'tiles.png', 'new result.png')]
        for path, color in zip(paths, [(180, 35, 12), (0, 75, 210), (80, 163, 24)]):
            tour.png(path, 32, 32, [], color)

        for project in ('Summer 50', 'Summer $50'):
            with self.subTest(project=project):
                first = fork.ask(project, 'How should orders appear?', paths[:2], self.state,
                                 runner=FakeWindow(click_at(0, cards=2, note='Raise the contrast')))
                self.assertEqual(first['note'], 'Raise the contrast')
                command = first['loop_back'].split('ghost-fork ', 1)[1]
                command = command.replace('<screenshot or page>', shlex.quote(paths[2]))
                command = command.replace('<what you changed>', 'Raised contrast')
                # Let Bash expand the actual suggestion, then give its arguments to the real CLI.
                raw = subprocess.check_output(
                    ['/bin/bash', '--noprofile', '--norc', '-c', r"printf '%s\0' " + command],
                    cwd=self.tmp, env={'HOME': os.environ['HOME'], 'PATH': ''}, timeout=patient(5))
                argv = raw.decode().split('\0')[:-1]
                self.assertEqual(argv[0], 'loopback')
                self.assertEqual(argv[argv.index('--after') + 1], paths[2])
                self.assertEqual(argv[argv.index('--question') + 1], 'Raised contrast')
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = fork.main(argv, runner=FakeWindow(click_at(1, cards=2)))
                self.assertEqual(code, 0, output.getvalue())
                second = json.loads(output.getvalue())
                self.assertEqual((second['pick'], second['closed']), ('Looks good', True))
                ids = [first['fork_id'], second['fork_id']]
                saved = [(row['pick_id'], row['project']) for row in self.state.read_jsonl('record.jsonl')
                         if row.get('pick_id') in ids]
                self.assertEqual(saved, [(fid, project) for fid in ids],
                                 'The confirmation was saved under a different project from the first pick')
