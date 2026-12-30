from tests.support import Base


class ReservedSeedMarker(Base):
    def test_a_project_cannot_read_or_overwrite_the_internal_migration_record(self):
        from ghost import memory, seed
        from ghost.state import State
        marker = 'seeds/_migrated-lane10.json'
        internal = {'at': 123, 'projects': 7, 'redo_user_notes': True}
        self.state.write_json(marker, internal)
        project = '_MIGRATED-LANE10'
        self.assertNotEqual(memory.safe_name(project), '_migrated-lane10')
        self.assertIsNone(seed.read_record(self.state, project))
        seed.write_record(self.state, project, {'status': 'forgotten'})
        reopened = State(self.state.root)
        self.assertEqual(reopened.read_json(marker, None), internal)
        self.assertEqual(seed.read_record(reopened, project)['status'], 'forgotten')
        self.assertTrue(seed.user_notes_pending(reopened))
