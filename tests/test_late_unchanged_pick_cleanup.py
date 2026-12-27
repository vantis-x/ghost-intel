from ghost import builds, cards, fork
from tests.support import Base, FakeWindow, click_at


class TestUnchangedPickCleanup(Base):
    def test_confirmation_beats_unanswered_while_a_truly_unanswered_sibling_still_closes(self):
        project, build = 'Cedar', 'home'
        builds.plan(self.state, project, build)

        def defer(question):
            card = cards.build('rename', question, project, old='Orders', new='Purchases')
            return fork.ask(project, question, [], self.state, build=build, card=card,
                            runner=FakeWindow({'away': True}))

        first = defer('Choose the heading')
        second = defer('Choose the menu label')
        fid = first['later']
        rel = 'later/' + fid + '.json'
        job = self.state.read_json(rel, None)
        answer = click_at(job['order'].index(first['chosen']), cards=2)
        self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(answer)), 'picked')
        self.state.write_json(rel, job)
        builds.finish(self.state, project, build, self.state.read_jsonl('forks.jsonl'))
        closed = fork.close_build_later(self.state, project, build)
        status = fork.later_status(self.state, [fid, second['later']])
        answers = {row['fork_id']: row for row in status['picks']}
        self.assertEqual(answers[fid]['action'], 'asked')
        self.assertEqual(answers[fid]['chosen'], first['chosen'])
        self.assertEqual(answers[fid]['pick'], first['pick'])
        self.assertFalse(answers[fid]['change'])
        self.assertEqual(answers[second['later']]['action'], 'unanswered')
        self.assertEqual([row['fork_id'] for row in closed], [second['later']])
        self.assertEqual(status['waiting'], [])
        self.assertEqual(fork.close_build_later(self.state, project, build), [])
