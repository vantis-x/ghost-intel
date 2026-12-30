import os
from tests.support import FakeWindow, ForkBase


class DeferredBuildAlias(ForkBase):
    def test_finish_closes_the_matching_alias_once_and_leaves_other_projects_waiting(self):
        from ghost import builds, fork
        os.environ['GHOST_CARD_CHECK'] = '0'
        build = 'home'
        waiting = {}
        for project in ('My App', 'Other App'):
            builds.plan(self.state, project, build)
            answer = fork.ask(project, 'Which opening?', self.files[:2], self.state, build=build, runner=FakeWindow({'later': True}))
            self.assertEqual(answer['action'], 'away')
            waiting[project] = answer['later']
        builds.finish(self.state, 'myapp', build, self.state.read_jsonl(fork.FORKS))
        closed = fork.close_build_later(self.state, 'myapp', build, ended=True)
        self.assertEqual([row['fork_id'] for row in closed], [waiting['My App']])
        self.assertEqual(fork.close_build_later(self.state, 'My App', build, ended=True), [])
        self.assertEqual([row['fork_id'] for row in fork.waiting_list(self.state)], [waiting['Other App']])
        result = fork.later_status(self.state, [waiting['My App']])
        self.assertEqual(result['picks'][0]['action'], 'unanswered')
