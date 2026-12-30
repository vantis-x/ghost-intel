from tests.support import Base


class LegacyBuildOwner(Base):
    def test_truncated_legacy_build_is_claimed_only_by_its_stored_full_name(self):
        from ghost import builds
        from ghost.state import State
        prefix = 'q' * 80
        owner, other = prefix + '-first', prefix + '-second'
        self.state.write_json('builds/' + prefix + '.json', {'build': owner, 'project': 'Maple', 'rounds': [], 'checks': [{'project': 'Maple', 'action': 'done', 'at': 1, 'fork_id': 'legacy-check'}]})
        self.assertFalse(builds.finish(self.state, 'Maple', other, [])['passed'])
        for _ in range(2):
            reopened = State(self.state.root)
            self.assertTrue(builds.finish(reopened, 'Maple', owner, [])['passed'])
            self.assertFalse(builds.finish(reopened, 'Maple', other, [])['passed'])
            self.assertEqual(len(builds.load(reopened, owner, 'Maple')['checks']), 1)
