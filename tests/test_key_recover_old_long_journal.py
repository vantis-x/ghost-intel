from tests.support import Base


class RecoverOldLongJournal(Base):
    def test_upgrade_finishes_an_existing_long_name_journal_exactly_once(self):
        from ghost import learn, memory
        from ghost.state import State
        project = 'j' * 240
        line = memory.new_line('P1', 'Use a narrow opening panel.', 'layout', 'panel', 1)
        lean = {'lines': [line], 'next': 2, 'pick_no': 1, 'learned': []}
        sheet = {'lines': [], 'next': 1, 'pick_no': 1, 'learned': ['old-click']}
        journal = {'jid': 'old-click', 'files': [['lean/' + project + '.json', lean], ['sheet.json', sheet]], 'archive': [], 'record': [{'pick_id': 'old-click', 'project': project, 'chosen': 1, 'action': 'ask'}]}
        self.state.write_json(learn.JOURNAL, journal)
        reopened = State(self.state.root)
        learn.recover(reopened)
        self.assertIsNone(reopened.read_json(learn.JOURNAL, None))
        self.assertFalse(learn.recover(reopened))
        self.assertEqual([row['text'] for row in memory.lean(reopened, project).lines], [line['text']])
        self.assertEqual([row['pick_id'] for row in reopened.read_jsonl('record.jsonl')], ['old-click'])
        self.assertEqual(memory.lean(reopened, 'Birch').lines, [])
