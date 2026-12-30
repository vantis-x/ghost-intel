from tests.support import Base


class SharedGeneralSurvives(Base):
    def test_the_move_never_hands_the_shared_general_file_to_a_project_named_general(self):
        from ghost import memory
        from ghost.state import State
        shared = {'lines': [{'id': 'G1', 'what': 'Keep one clear action', 'evidence': []}], 'how': 'Direct', 'not_general': []}
        self.state.write_json('intent/general.json', shared)
        self.state.append_jsonl('forks.jsonl', {'event': 'fork', 'fork_id': 'g1', 'project': 'General', 'action': 'asked'})
        reopened = State(self.state.root)
        memory.lean(reopened, 'Maple')
        self.assertEqual(reopened.read_json('intent/general.json', None), shared, 'memory._rekey must skip intent/general.json: it is the shared file')
        self.assertIsNone(reopened.read_json('intent/%s.json' % memory.safe_name('General'), None))
