from ghost import builds
from ghost.state import State
from tests.support import Base


class TestLegacyBuildOwner(Base):
    def test_an_old_build_remains_available_to_its_owner_after_another_project_plans_the_same_name(self):
        old = {'project': 'Cedar', 'build': 'homepage',
               'plan': {'asks': [], 'decided': [], 'made': 1},
               'rounds': [{'round': 1, 'action': 'asked', 'chosen': 0,
                           'picked_label': 'Larger heading', 'fork_id': 'old-round', 'at': 2}],
               'checks': [{'project': 'Cedar', 'action': 'done', 'check_id': 'old-check', 'at': 3}]}
        self.state.write_json('builds/homepage.json', old)
        builds.plan(self.state, 'Maple', 'homepage')
        reopened = State(self.state.root)
        other = builds.finish(reopened, 'Maple', 'homepage', [])
        owner = builds.finish(reopened, 'Cedar', 'homepage', [])
        self.assertEqual((owner['rounds'], owner['passed']), (1, True))
        self.assertEqual((other['rounds'], other['passed']), (0, False))
        again = builds.finish(State(self.state.root), 'Cedar', 'homepage', [])
        self.assertEqual((again['rounds'], again['passed']), (1, True))
