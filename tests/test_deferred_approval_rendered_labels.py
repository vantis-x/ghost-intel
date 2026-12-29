import json
from pathlib import Path

from ghost import cards, fork
from tests.support import Base, FakeWindow, click_at


class TestDeferredApprovalRenderedLabels(Base):
    def test_hold_off_in_the_saved_page_cannot_be_returned_as_approve(self):
        question = 'Approve the export?'
        card = cards.build('approve', question, 'Oak', what='Export the project list')
        reply = fork.ask('Oak', question, [], self.state, card=card,
                         runner=FakeWindow({'later': True}))
        fid = reply['fork_id']
        rel = 'later/' + fid + '.json'
        job = self.state.read_json(rel, None)
        window_card = job['window_moment']['card']
        self.assertEqual(job['order'], [0, 1])
        self.assertEqual(job['show']['card']['choices'], ['Hold off', 'Approve'])
        self.assertEqual([c['label'] for c in window_card['choices']], ['Hold off', 'Approve'])
        # Only the embedded page is damaged. The other saved copies still agree.
        changed = dict(window_card, choices=list(reversed(window_card['choices'])))
        window_card['html'] = cards.page(changed)
        self.state.write_json(rel, job)
        shown = []

        def refuse(path, timeout):
            html = json.loads(Path(path).read_text())['card']['html']
            spec = json.JSONDecoder().raw_decode(html.split('const CARD = ', 1)[1])[0]
            labels = [choice['label'] for choice in spec['choices']]
            shown.append(labels)
            return click_at(labels.index('Hold off'), cards=2)

        fork.run_later(self.state, fid, runner=refuse, spawner=lambda *_: None)
        results = fork.later_status(self.state, [fid])['picks']
        self.assertFalse(any(r.get('pick') == 'Approve' or r.get('chosen') == 1 for r in results),
                         'Clicking the visible Hold off button gave permission: %r' % results)
        self.assertNotIn(['Approve', 'Hold off'], shown)
