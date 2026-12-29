from ghost import cards, fork
from ghost.state import State
from tests.support import Base, FakeWindow, click_at


class TestDeferredApprovalFreshRequest(Base):
    def test_damaged_held_approval_requests_a_fresh_card_and_stays_closed_on_retry(self):
        question = 'Approve the export?'
        card = cards.build('approve', question, 'Oak', what='Export the project list')
        reply = fork.ask('Oak', question, [], self.state, card=card,
                         runner=FakeWindow({'timed_out': True}))
        fid = reply['fork_id']
        rel = 'later/' + fid + '.json'
        job = self.state.read_json(rel, None)
        self.assertTrue(job['held'])
        job['order'] = [1, 0]
        self.state.write_json(rel, job)
        window = FakeWindow(click_at(0, cards=2))
        fork.waiting_open(self.state, project='Oak', runner=window, spawner=lambda *_: None)
        reopened = State(self.state.root)
        fork.run_later(reopened, fid, runner=window, spawner=lambda *_: None)
        status = fork.later_status(reopened, [fid])
        self.assertNotIn(fid, status['waiting'])
        self.assertEqual(len(status['picks']), 1, 'The asking agent needs to know to ask again')
        result = status['picks'][0]
        self.assertIsNone(result.get('pick'), result)
        self.assertIsNone(result.get('chosen'), result)
        self.assertIsNone(result.get('guess'), result)
        self.assertFalse(result.get('change'), result)
        self.assertRegex(result.get('why', '').lower(), r'ask.{0,40}again|fresh|new (?:approval|card|request)|re-?ask|resubmit')
        self.assertEqual(window.calls, 0)
        self.assertFalse(any(r.get('fork_id') == fid and r.get('chosen') is not None
                             for r in reopened.read_jsonl(fork.FORKS)))
        self.assertIsNone(reopened.read_json('pending/' + fid + '.json', None))

        # A new, intact card can still grant permission explicitly.
        fresh = fork.ask('Oak', question, [], reopened,
                         card=cards.build('approve', question, 'Oak', what='Export the project list'),
                         runner=FakeWindow({'later': True}))
        new_id = fresh['fork_id']
        self.assertNotEqual(new_id, fid)
        fork.run_later(reopened, new_id, runner=FakeWindow(click_at(1, cards=2, key='return')),
                       spawner=lambda *_: None)
        approved, = fork.later_status(reopened, [new_id])['picks']
        self.assertEqual((approved['pick'], approved['chosen'], approved['guess']), ('Approve', 1, None))
        self.assertTrue(approved['change'])
