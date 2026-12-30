from tests.support import Base


class LegacyPrivateCarry(Base):
    def test_old_project_names_with_spaces_do_not_become_shared_advice(self):
        from ghost import memory, page
        private = 'Keep the Blue Finch launch date of May 12 in the header.'
        line = memory.new_line('P1', private, 'layout', 'header', 1, where='header')
        line.pop('general')
        self.state.write_json('lean/bluefinch.json', {'lines': [line], 'next': 2, 'pick_no': 1, 'learned': []})
        self.state.append_jsonl('forks.jsonl', {'event': 'fork', 'fork_id': 'old1', 'project': 'Blue Finch', 'action': 'asked'})
        other = page.render(self.state, 'Maple')
        self.assertNotIn(private, other)
        self.assertNotIn(private, [row['text'] for row in memory.sheet(self.state).lines])
        self.assertIn(private, page.render(self.state, 'Blue Finch'))
        self.assertNotIn(private, page.render(self.state, 'Maple'))
