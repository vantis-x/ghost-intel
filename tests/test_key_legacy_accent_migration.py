import unicodedata
from tests.support import Base


class LegacyAccentMigration(Base):
    def test_old_owned_files_move_once_even_when_the_first_reopen_uses_decomposed_text(self):
        from ghost import memory, seed
        from ghost.state import State
        owner = 'Café'
        alias = unicodedata.normalize('NFD', owner)
        line = memory.new_line('P1', 'Keep the tasting menu visible.', 'layout', 'menu', 4)
        self.state.write_json('lean/caf.json', {'lines': [line], 'next': 2, 'pick_no': 4, 'learned': ['old-pick']})
        self.state.write_json('seeds/caf.json', {'project': owner, 'status': 'forgotten', 'at': 123})
        self.state.append_jsonl('forks.jsonl', {'event': 'fork', 'fork_id': 'old-pick', 'project': owner, 'action': 'asked'})
        for spelling in (alias, owner, alias):
            reopened = State(self.state.root)
            lean = memory.lean(reopened, spelling)
            self.assertEqual([row['text'] for row in lean.lines], [line['text']])
            self.assertEqual((lean.pick_no, lean.next_id), (4, 2))
            self.assertEqual(seed.read_record(reopened, spelling)['status'], 'forgotten')
            self.assertEqual(lean.rel, 'lean/%s.json' % memory.safe_name(owner))
            self.assertEqual(memory.lean(reopened, 'Cafe').lines, [])
            self.assertEqual(memory.lean(reopened, 'Caf').lines, [])
