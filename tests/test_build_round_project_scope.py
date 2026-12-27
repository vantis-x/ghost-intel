from unittest.mock import patch

from ghost import builds, cardcheck, fork
from ghost.state import State
from tests.support import FakeWindow, ForkBase, click_at


class TestBuildRoundScope(ForkBase):
    def test_interleaved_round_numbers_history_and_counts_stay_with_their_project(self):
        build = 'landing'
        for project in ('Cedar', 'Maple'):
            builds.plan(self.state, project, build)
        rounds = []
        histories = []

        def pick(path, timeout):
            import json
            with open(path, encoding='utf-8') as stream:
                histories.append(json.load(stream).get('history', []))
            return click_at(0, cards=2)

        with patch.object(cardcheck, 'check', return_value=None):
            for project in ('Cedar', 'Maple', 'Cedar'):
                out = fork.refine(project, self.files[0], self.files[1:3],
                                  [project + ' headline', project + ' footer'], self.state,
                                  build, runner=pick)
                self.assertEqual(out['action'], 'asked')
                rounds.append(out['round'])
        self.assertEqual(rounds, [1, 1, 2])
        self.assertEqual(histories[:2], [[], []])
        self.assertEqual(len(histories[2]), 1)
        self.assertIn('Cedar', histories[2][0])
        self.assertNotIn('Maple', histories[2][0])
        reopened = State(self.state.root)
        rows = reopened.read_jsonl('forks.jsonl')
        self.assertEqual(builds.finish(reopened, 'Maple', build, rows)['rounds'], 1)
        self.assertEqual(builds.finish(reopened, 'Cedar', build, rows)['rounds'], 2)
