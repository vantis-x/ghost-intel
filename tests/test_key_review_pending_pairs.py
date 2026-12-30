import os
from unittest.mock import patch
from tests.support import Base


class ReviewPendingPairs(Base):
    def test_finishing_one_review_leaves_the_other_job_available_for_retry(self):
        from ghost import fork, review
        from ghost.state import State
        pairs = [('shop--mobile', 'home'), ('shop', 'mobile--home')]
        for project, run in pairs:
            answer = review.needs_work(run, [review.note(1, 0.5, 0.5, 'Adjust ' + project)])
            review.save_run(self.state, project, [{'n': 1, 'title': 'Opening'}], answer)
            marker = fork._review_marker(self.state, project, run)
            self.state.write_json(os.path.relpath(marker, self.state.root), {'project': project, 'run_id': run})
        with patch.object(review, 'learn_review') as learning:
            self.assertEqual(fork.review_learn(self.state, *pairs[0]), 'learned')
            restarted = State(self.state.root)
            queued = []
            fork._resume_review_learns(restarted, lambda state, project, run: queued.append((project, run)))
            self.assertEqual(queued, [pairs[1]])
            self.assertEqual(fork.review_learn(restarted, *pairs[1]), 'learned')
            self.assertEqual(fork.review_learn(restarted, *pairs[0]), 'gone')
            self.assertEqual([c.args[1] for c in learning.call_args_list], ['shop--mobile', 'shop'])
            self.assertEqual(os.listdir(restarted.path(fork.REVIEW_PENDING)), [])
