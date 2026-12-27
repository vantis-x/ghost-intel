"""A saved explanation must reach the next page even without model ratings or a learn record."""
from ghost import builds, decisions
from tests.support import Base, page


class UnpredictedReadback(Base):
    def test_saved_reason_survives_readback_and_can_be_reused_only_in_its_project(self):
        fid = 'f123-abcdef'
        what = 'Open order details beside the purchase list'
        why = 'Customers can keep their place while checking an order'
        self.state.append_jsonl('forks.jsonl', {
            'event': 'fork', 'fork_id': fid, 'project': 'Maple', 'build': 'orders',
            'card': 'taste', 'action': 'asked', 'chosen': 1, 'ts': 1,
            'question': 'Where do order details open?',
            'options': [page(1), page(2)], 'prediction': None,
        })
        self.state.append_jsonl('decided.jsonl', {
            'card': fid, 'project': 'Maple', 'chosen': 1,
            'what': what, 'why': why, 'at': 2,
        })
        self.assertEqual(decisions.listing(self.state, 'Maple', build='orders'), ([], 0))
        self.assertEqual(decisions.listing(self.state, 'Cedar'), ([], 0))
        plan = builds.plan(self.state, 'Maple', 'returns', sections=['hero'])
        self.assertIn('decided_before', plan)
        entry, = plan['decided_before']
        self.assertEqual((entry['id'], entry['decided'], entry['why'], entry['build']),
                         (fid, what, why, 'orders'))
        self.assertNotIn('picture', entry)
        result = decisions.reused(self.state, 'returns', 'order details', fid)
        self.assertEqual((result['from'], result['carried']), (fid, 1))
        builds.plan(self.state, 'Cedar', 'other-page', sections=['hero'])
        with self.assertRaises(ValueError):
            decisions.reused(self.state, 'other-page', 'order details', fid)
