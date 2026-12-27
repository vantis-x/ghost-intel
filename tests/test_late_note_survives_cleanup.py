from ghost import builds, cards, fork
from ghost.state import State
from tests.support import Base, FakeWindow


class TestLateNoteCleanup(Base):
    def test_note_only_answer_survives_stale_job_repeated_finish_and_delivery(self):
        builds.plan(self.state, 'Maple', 'home')
        question = 'What should the heading say?'
        card = cards.build('rename', question, 'Maple', old='Orders', new='Purchases')
        out = fork.ask('Maple', question, [], self.state, build='home', card=card,
                       runner=FakeWindow({'later': True}))
        fid = out['later']
        rel = 'later/' + fid + '.json'
        stale_job = self.state.read_json(rel, None)
        note = 'Use Purchase history instead.'
        answer = {'chosen': None, 'note': note, 'signals': {'note_only': True}, 'ms_to_pick': 900}
        self.assertEqual(fork.run_later(self.state, fid, runner=FakeWindow(answer)), 'picked')
        original, = fork.later_status(self.state, [fid])['picks']
        self.assertEqual(original['action'], 'note')
        self.assertIsNone(original['chosen'])
        self.assertTrue(original['change'])
        self.state.write_json(rel, stale_job)
        reopened = State(self.state.root)
        for _ in range(2):
            builds.finish(reopened, 'Maple', 'home', reopened.read_jsonl('forks.jsonl'))
            fork.close_build_later(reopened, 'Maple', 'home')
        result, = fork.later_status(reopened, [fid])['picks']
        self.assertEqual(result['action'], 'note')
        self.assertEqual(result['note'], note)
        self.assertTrue(result['change'])
        self.assertTrue(result['again'])
        self.assertEqual(result['delivered_at'], original['delivered_at'])
        self.assertEqual(fork.waiting_list(reopened, 'Maple'), [])
