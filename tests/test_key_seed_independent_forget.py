from tests.support import Base


class IndependentSeedForget(Base):
    def test_forgetting_one_project_does_not_remove_another_projects_history_or_opt_it_out(self):
        from ghost import memory, seed
        from ghost.state import State
        first, second = 'north+studio', 'north=studio'
        seed.write_record(self.state, first, {'status': 'seeded', 'repo_key': 'repo-first'})
        seed.write_record(self.state, second, {'status': 'seeded', 'repo_key': 'repo-second'})
        sheet = memory.sheet(self.state)
        sheet.ctx = [{'id': 'one', 'kind': 'notes', 'project': first, 'text': 'Use a tall header.'}, {'id': 'two', 'kind': 'notes', 'project': second, 'text': 'Use short captions.'}]
        sheet.save()
        seed.forget(first, self.state)
        reopened = State(self.state.root)
        self.assertEqual(seed.read_record(reopened, first)['status'], 'forgotten')
        self.assertEqual(seed.read_record(reopened, second)['status'], 'seeded')
        self.assertEqual([row['id'] for row in memory.sheet(reopened).ctx], ['two'])
        seed.forget(first, reopened)
        self.assertEqual([row['id'] for row in memory.sheet(reopened).ctx], ['two'])
