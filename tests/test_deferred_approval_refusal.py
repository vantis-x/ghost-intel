"""A damaged waiting card must never turn a person's Hold off into permission."""
import json
from pathlib import Path

from ghost import cards, fork
from ghost.state import State
from tests.support import Base, FakeWindow, click_at


class TestDeferredApprovalRefusal(Base):
    def test_one_changed_digit_cannot_turn_hold_off_into_approve(self):
        def defer():
            question = 'Approve the export?'
            card = cards.build('approve', question, 'Oak', what='Export the project list')
            reply = fork.ask('Oak', question, [], self.state, card=card,
                             runner=FakeWindow({'later': True}))
            self.assertEqual((reply['action'], reply['pick'], reply['chosen']), ('away', None, None))
            return reply['fork_id']

        def decline(path, timeout):
            card = json.loads(Path(path).read_text())['card']
            shown = json.JSONDecoder().raw_decode(card['html'].split('const CARD = ', 1)[1])[0]
            labels = [choice['label'] for choice in shown['choices']]
            self.assertEqual(labels, ['Hold off', 'Approve'])
            self.assertEqual(shown['keys']['1'], 0)
            # The real small card sends the clicked button's position.
            return click_at(labels.index('Hold off'), cards=2)

        control = defer()
        self.assertEqual(fork.run_later(State(self.state.root), control, runner=decline,
                                        spawner=lambda *_: None), 'picked')
        intact, = fork.later_status(self.state, [control])['picks']
        self.assertEqual((intact['pick'], intact['chosen'], intact['guess']), ('Hold off', 0, None))

        fid = defer()
        path = Path(self.state.path('later', fid + '.json'))
        before = path.read_bytes()
        job = json.loads(before)
        self.assertEqual(job['order'], [0, 1])
        job['order'][0] = 1
        damaged = json.dumps(job, indent=1).encode()
        self.assertEqual(len(damaged), len(before))
        self.assertEqual(sum(a != b for a, b in zip(before, damaged)), 1)
        path.write_bytes(damaged)

        fork.run_later(State(self.state.root), fid, runner=decline, spawner=lambda *_: None)
        results = fork.later_status(self.state, [fid])['picks']
        rows = [r for r in self.state.read_jsonl(fork.FORKS) if r.get('fork_id') == fid]
        self.assertFalse(any(r.get('pick') == 'Approve' or r.get('chosen') == 1 for r in results),
                         'The person refused, but the agent received permission: %r' % results)
        self.assertFalse(any(r.get('chosen') is not None for r in rows), rows)
        self.assertTrue(all(r.get('pick') is None and not r.get('change') for r in results), results)
