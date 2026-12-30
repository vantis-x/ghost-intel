import unicodedata
from tests.support import Base


class TwoOldSpellings(Base):
    def old_state(self):
        from ghost import memory
        nfc = 'Café'
        nfd = unicodedata.normalize('NFD', nfc)
        for key, name, text, status in (('caf', nfc, 'Keep the menu visible.', 'seeded'), ('cafe', nfd, 'Use short captions.', 'forgotten')):
            self.state.write_json('lean/%s.json' % key, {'lines': [memory.new_line('P1', text, 'layout', key, 1)], 'next': 2, 'pick_no': 1, 'learned': []})
            self.state.write_json('seeds/%s.json' % key, {'project': name, 'status': status})
            self.state.append_jsonl('forks.jsonl', {'event': 'fork', 'fork_id': key, 'project': name, 'action': 'asked'})
        return nfc

    def test_an_opt_out_saved_under_the_other_accent_spelling_survives_the_move(self):
        from ghost import seed
        from ghost.state import State
        name = self.old_state()
        self.assertEqual(seed.read_record(State(self.state.root), name)['status'], 'forgotten', 'memory._rekey must keep the opt-out when two old records belong to one project')

    def test_notes_saved_under_both_accent_spellings_stay_with_their_project(self):
        from ghost import memory
        from ghost.state import State
        name = self.old_state()
        reopened = State(self.state.root)
        self.assertEqual(sorted(l['text'] for l in memory.lean(reopened, name).lines), ['Keep the menu visible.', 'Use short captions.'], 'memory._rekey must join two old files of one project')
        self.assertEqual(memory.lean(reopened, 'Cafe').lines, [], 'the leftover file must not become the memory of the project Cafe')
