"""A newer click owns its own reason even when only the older click had a prediction."""
from ghost import decisions
from tests.support import Base, page


class LatestUnpredictedPick(Base):
    def test_repeated_card_uses_the_latest_answer_without_inheriting_an_old_reason(self):
        fid = 'f123-abcdef'
        row = dict(event='fork', fork_id=fid, project='Maple', card='taste',
                   action='asked', options=[page(1), page(2)], chosen=0,
                   prediction={'descs': ['A table', 'A grid']},
                   question='How should orders appear?', build='orders', ts=1)
        self.state.append_jsonl('forks.jsonl', row)
        decisions.said(self.state, 'Maple', 'Show orders in a compact table',
                       why='It fits more orders on the screen', card=fid)
        self.state.append_jsonl('forks.jsonl', dict(row, chosen=1, prediction=None, ts=2))
        what = 'Show each order in a separate card'
        why = 'Customers can distinguish similar purchases'
        decisions.said(self.state, None, what, card=fid)
        listed, total = decisions.listing(self.state, 'Maple')
        self.assertEqual(total, 1)
        self.assertEqual(listed[0]['decided'], what)
        self.assertNotIn('why', listed[0])
        decisions.said(self.state, None, what, why=why, card=fid)
        decisions.said(self.state, None, what, why=why, card=fid)
        listed, total = decisions.listing(self.state, 'Maple')
        self.assertEqual(total, 1)
        self.assertEqual((listed[0]['id'], listed[0]['decided'], listed[0]['why']),
                         (fid, what, why))
        self.assertEqual(self.state.read_jsonl('decided.jsonl')[-1]['chosen'], 1)
        self.state.append_jsonl('forks.jsonl', dict(row, action='none', chosen=None,
                                                   prediction=None, ts=3))
        with self.assertRaisesRegex(ValueError, 'not an answered pick'):
            decisions.said(self.state, None, what, why=why, card=fid)
        self.assertEqual(decisions.listing(self.state, 'Maple'), ([], 0))
