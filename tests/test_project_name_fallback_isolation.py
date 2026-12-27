from pathlib import Path

from ghost import memory, page
from ghost.state import State
from tests.support import Base


class TestProjectNameFallback(Base):
    def test_distinct_non_ascii_and_symbol_names_survive_reopening_and_page_writes(self):
        prefix = '界' * 1000
        names = ['서울', '台北', 'مكة', 'Москва', '🌲', '🌳', '!!!', '???',
                 prefix + '東', prefix + '西']
        expected = {}
        paths = {}
        for i, name in enumerate(names):
            text = 'Show inventory group %d in its own panel.' % i
            expected[name] = text
            lean = memory.lean(self.state, name)
            lean.add(text, 'layout', 'panels', general=False)
            lean.save()
            paths[name] = Path(page.write(self.state, name))
        self.assertEqual(len(set(paths.values())), len(names))
        reopened = State(self.state.root)
        for name in reversed(names):
            with self.subTest(name=name[-8:]):
                lean = memory.lean(reopened, name)
                self.assertEqual([line['text'] for line in lean.lines], [expected[name]])
                self.assertEqual(Path(page.write(reopened, name)), paths[name])
                self.assertIn(expected[name], paths[name].read_text(encoding='utf-8'))
                self.assertEqual(paths[name].resolve().parent, Path(self.state.path('pages')).resolve())
