"""Only a person's answered taste or refine card may receive a reason."""
from ghost import decisions
from tests.support import Base, page


class UnpredictedEligibility(Base):
    def test_optional_prediction_preserves_answer_and_project_checks(self):
        base = dict(event='fork', project='Maple', card='taste', action='asked',
                    chosen=0, options=[page(1), page(2)], prediction=None,
                    question='How should purchases appear?', build='orders', ts=1)
        what = 'Show purchases with the newest order first'
        why = 'Customers can find their latest purchase quickly'
        invalid = [
            {'action': 'act'},
            {'action': 'away'},
            {'action': 'unanswered'},
            {'action': 'none', 'chosen': None},
            {'action': 'asked', 'chosen': None, 'note': 'Use larger text'},
            {'event': 'ms'},
            {'card': 'show'},
            {'card': 'approve'},
            {'card': 'loopback'},
            {'card': 'satisfied'},
            {'project': 'Cedar'},
        ]
        for index, changes in enumerate(invalid):
            with self.subTest(changes=changes):
                fid = 'f123-bad%d' % index
                row = dict(base, fork_id=fid)
                row.update(changes)
                self.state.append_jsonl('forks.jsonl', row)
                with self.assertRaisesRegex(ValueError, 'not an answered pick'):
                    decisions.said(self.state, 'Maple', what, why=why, card=fid)
        self.assertEqual(self.state.read_jsonl('decided.jsonl'), [])
        fid = 'f123-abcdef'
        self.state.append_jsonl('forks.jsonl', dict(base, fork_id=fid))
        result = decisions.said(self.state, 'Maple', what, why=why, card=fid)
        self.assertEqual(result['id'], fid)
        saved, = self.state.read_jsonl('decided.jsonl')
        self.assertEqual((saved['card'], saved['chosen'], saved['why']), (fid, 0, why))
