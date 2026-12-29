from ghost import cards, fork
from tests.support import Base, FakeWindow, click_at


class TestDeferredApprovalSavedPaths(Base):
    def test_saved_option_names_cannot_contradict_the_refusal(self):
        question = 'Approve the export?'
        card = cards.build('approve', question, 'Oak', what='Export the project list')
        reply = fork.ask('Oak', question, [], self.state, card=card,
                         runner=FakeWindow({'later': True}))
        fid = reply['fork_id']
        rel = 'later/' + fid + '.json'
        job = self.state.read_json(rel, None)
        self.assertEqual(job['paths'], ['Hold off', 'Approve'])
        self.assertEqual(job['order'], [0, 1])
        job['paths'].reverse()
        self.state.write_json(rel, job)
        window = FakeWindow(click_at(0, cards=2))
        fork.run_later(self.state, fid, runner=window, spawner=lambda *_: None)
        results = fork.later_status(self.state, [fid])['picks']
        self.assertFalse(any(r.get('chosen_path') == 'Approve' for r in results), results)
        self.assertEqual(window.calls, 0, 'The saved option names disagree with the approval labels')
