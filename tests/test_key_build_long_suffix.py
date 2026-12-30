from tests.support import Base


class BuildLongSuffix(Base):
    def test_build_dates_after_a_long_common_prefix_keep_their_own_rounds_and_approval(self):
        from ghost import builds
        from ghost.state import State
        project = 'Orchard'
        prefix = 'storefront-' + 'a' * 100
        first, second = prefix + '-2026-12-28', prefix + '-2026-12-29'
        builds.record_round(self.state, first, {'project': project, 'fork_id': 'pick-first', 'round': 1, 'chosen': 1, 'action': 'asked', 'at': 1}, project)
        builds.record_check(self.state, first, {'project': project, 'fork_id': 'approve-first', 'action': 'done', 'at': 2}, project)
        reopened = State(self.state.root)
        result = builds.finish(reopened, project, second, [])
        self.assertEqual((result['rounds'], result['passed']), (0, False))
        builds.record_round(reopened, second, {'project': project, 'fork_id': 'pick-second', 'round': 1, 'chosen': 0, 'action': 'asked', 'at': 3}, project)
        self.assertEqual([r['fork_id'] for r in builds.load(reopened, first, project)['rounds']], ['pick-first'])
        self.assertEqual([r['fork_id'] for r in builds.load(reopened, second, project)['rounds']], ['pick-second'])
        self.assertTrue(builds.finish(reopened, project, first, [])['passed'])
