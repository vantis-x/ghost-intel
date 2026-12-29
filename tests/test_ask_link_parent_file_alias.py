import os
from pathlib import Path

from tests.support import FakeWindow, ForkBase, click_at


class LinkedFileOption(ForkBase):
    def test_final_html_link_keeps_its_name_and_format_in_answer_and_history(self):
        from ghost import fork

        os.environ.update(GHOST_CARD_CHECK='0', GHOST_MOTION='0')
        self.set_sure(40)
        home = Path.home()
        project = home / 'Project'
        (project / 'src').mkdir(parents=True)
        (home / 'active').symlink_to('Project/src', target_is_directory=True)
        names = ['left.html', 'right.html']
        for name in names:
            (home / name).write_text(f'<p>Other {name}</p>')
            content = project / (name + '.txt')
            content.write_text(f'<h1>Requested {name}</h1>')
            (project / name).symlink_to(content.name)
        result = self.ask(FakeWindow(click_at(0, cards=2)), files=['~/active/../' + n for n in names])
        row, = self.state.read_jsonl(fork.FORKS)
        self.assertEqual(row['options'], [(project / n).read_text() for n in names])
        self.assertEqual(len(row['paths']), 2)
        for path, name in list(zip(row['paths'], names)) + [(result['chosen_path'], names[result['chosen']])]:
            link = Path(path)
            self.assertTrue(link.is_absolute())
            self.assertTrue(link.parent.samefile(project))
            self.assertEqual(link.name, name)
            self.assertTrue(link.is_symlink())
