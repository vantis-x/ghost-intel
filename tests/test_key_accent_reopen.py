import unicodedata
from pathlib import Path
from tests.support import Base


class AccentReopen(Base):
    def test_equivalent_accent_spellings_reopen_the_same_saved_note_and_page(self):
        from ghost import memory, page
        from ghost.state import State
        first = 'Café'
        second = unicodedata.normalize('NFD', first)
        note = 'Keep the opening menu in a single column.'
        lean = memory.lean(self.state, first)
        lean.add(note, 'layout', 'column', general=False)
        lean.save()
        original = Path(page.write(self.state, first))
        reopened = State(self.state.root)
        self.assertIn(note, page.render(reopened, second))
        self.assertEqual(memory.lean(reopened, second).rel, lean.rel)
        self.assertEqual(Path(page.write(reopened, second)), original)
        self.assertNotIn(note, page.render(reopened, 'Cafe'))
        self.assertNotIn(note, page.render(reopened, 'Caf'))
