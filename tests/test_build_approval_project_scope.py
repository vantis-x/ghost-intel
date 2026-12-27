from unittest.mock import patch

from ghost import builds, cardcheck, fork
from ghost.state import State
from tests.support import FakeWindow, ForkBase


class TestBuildApprovalScope(ForkBase):
    def test_same_build_name_cannot_transfer_approval_between_projects(self):
        build = 'homepage'
        builds.plan(self.state, 'Cedar', build)
        with patch.object(cardcheck, 'check', return_value=None):
            review = fork.satisfied('Cedar', self.files[0], self.state, build,
                                    runner=FakeWindow({'done': True, 'chosen': None, 'ms_to_pick': 900}))
        self.assertEqual(review['action'], 'done')
        builds.plan(self.state, 'Maple', build)
        reopened = State(self.state.root)
        rows = reopened.read_jsonl('forks.jsonl')
        maple = builds.finish(reopened, 'Maple', build, rows)
        cedar = builds.finish(reopened, 'Cedar', build, rows)
        self.assertFalse(maple['passed'], maple)
        self.assertEqual(maple['rounds'], 0)
        self.assertTrue(cedar['passed'], cedar)
        self.assertFalse(builds.finish(reopened, 'Cedar', 'checkout', rows)['passed'])
