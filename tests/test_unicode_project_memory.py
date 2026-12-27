from ghost import learn, memory, page
from ghost.state import State
from tests.support import Base, moment


class TestUnicodeProjectMemory(Base):
    def test_a_learned_project_rule_only_reaches_its_own_session_page(self):
        project = '東京'
        rule = 'Keep orchid orders in rows'
        self.fake.learn = lambda prompt: {
            'supports': [], 'contradicts': [], 'rewrite': [],
            'new': [{'scope': 'project', 'topic': 'layout', 'stance': 'rows',
                     'where': 'orders', 'area': 'layout', 'text': rule, 'why': 'Fast scanning'}]}
        m = moment(1, [2, 9, 4, 1], project=project)
        prediction = {'pick': 0, 'second': None, 'reason': 'Test choice', 'sure': 40,
                      'line': 'none', 'pick_id': m['pick_id'], 'project': project,
                      'descs': ['A', 'B', 'C', 'D'], 'order': [0, 1, 2, 3]}
        learn.learn(m, prediction, {'chosen': 1, 'ms_to_pick': 15000, 'action': 'ask'},
                    project, self.state)
        reopened = State(self.state.root)
        self.assertIn(rule, page.render(reopened, project))
        self.assertNotIn(rule, page.render(reopened, 'Maple'))
        self.assertNotIn(rule, page.render(reopened, '大阪'))
        self.assertEqual(memory.lean(reopened, '大阪').lines, [])
        self.assertEqual(memory.sheet(reopened).lines, [])
