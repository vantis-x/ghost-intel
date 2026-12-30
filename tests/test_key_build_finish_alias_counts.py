from tests.support import Base


class FinishAliasCounts(Base):
    def test_finish_counts_the_matching_projects_saved_forks_under_equivalent_spelling(self):
        from ghost import builds
        build = 'home'
        rows = [{'event': 'fork', 'fork_id': 'one', 'project': 'My App', 'build': builds.safe(build), 'action': 'asked'}, {'event': 'fork', 'fork_id': 'two', 'project': 'myapp', 'build': builds.safe(build), 'action': 'act'}, {'event': 'fork', 'fork_id': 'three', 'project': 'Other App', 'build': builds.safe(build), 'action': 'asked'}]
        result = builds.finish(self.state, 'myapp', build, rows)
        self.assertEqual((result['asked'], result['acted']), (1, 1))
