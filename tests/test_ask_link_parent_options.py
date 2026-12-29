import os
from pathlib import Path

from tests.support import FakeWindow, ForkBase, click_at


class LinkedOptions(ForkBase):
    def test_display_return_and_history_agree_on_the_clicked_file(self):
        from ghost import fork

        os.environ.update(GHOST_CARD_CHECK='0', GHOST_MOTION='0')
        self.set_sure(40)
        cedar, maple = Path.home() / 'Cedar', Path.home() / 'Maple'
        cedar.mkdir(parents=True)
        (maple / 'src').mkdir(parents=True)
        (cedar / 'current').symlink_to(maple / 'src', target_is_directory=True)
        for project in (cedar, maple):
            for name in ('A', 'B'):
                html = f'<html><body><h1>{project.name}-{name}</h1></body></html>'
                (project / f'{name}.html').write_text(html)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(cedar)
        files = ['current/../A.html', 'current/../B.html']
        window = FakeWindow(click_at(0, cards=2))
        answer = self.ask(window, files=files)
        self.assertEqual(window.calls, 1)
        shown = window.shown[0]
        self.assertEqual(len(shown), 2)
        for name in ('A', 'B'):
            self.assertEqual(sum('Maple-' + name in html for html in shown), 1)
        self.assertFalse(any('Cedar-' in html for html in shown))
        chosen = 0 if 'Maple-A' in shown[0] else 1
        expected = [maple / 'A.html', maple / 'B.html']
        self.assertEqual(answer['chosen'], chosen)
        self.assertTrue(Path(answer['chosen_path']).is_absolute())
        self.assertTrue(expected[chosen].samefile(answer['chosen_path']))
        row, = self.state.read_jsonl(fork.FORKS)
        self.assertEqual((row['fork_id'], row['chosen']), (answer['fork_id'], chosen))
        self.assertEqual(row['options'], [p.read_text() for p in expected])
        self.assertEqual(len(row['paths']), 2)
        for path, saved in zip(expected, row['paths']):
            self.assertTrue(path.samefile(saved))
