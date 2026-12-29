"""Keep a recorded page choice when an update interrupts delivery, without reopening the old card."""
from unittest.mock import patch

from ghost import builds, cardcheck, cards, fork
from ghost.state import State
from tests.support import FakeWindow, ForkBase, click_at


class WorkerStopped(BaseException):
    pass


class TestPageCardRecovery(ForkBase):
    def interrupt(self, away, chosen=None, **answer):
        fid = away['later']
        rel = 'later/%s.json' % fid
        job = self.state.read_json(rel, None)
        if chosen is not None:
            answer = click_at(job['order'].index(chosen), cards=len(job['order']), **answer)
        with patch.object(fork, '_publish_late', side_effect=WorkerStopped), self.assertRaises(WorkerStopped):
            fork.run_later(self.state, fid, runner=FakeWindow(answer))
        row, = [r for r in self.state.read_jsonl(fork.FORKS) if r.get('fork_id') == fid]
        self.assertEqual(row['chosen'], chosen, 'Save the original option number before publishing the answer.')
        job.pop('seal', None)
        return job

    def recover(self, job):
        fid = job['fork_id']
        with self.state.lock():
            self.state.write_json('later/%s.json' % fid, job)
        state = State(self.state.root)
        first, = fork.later_status(state, [fid])['picks']
        again, = fork.later_status(state, [fid])['picks']
        self.assertEqual(again, dict(first, again=True), 'Return the published pick on retry without writing a second answer.')
        self.assertEqual(len([r for r in state.read_jsonl(fork.FORKS) if r.get('fork_id') == fid]), 1,
                         'Publish the saved row without recording a second click.')
        return first

    def test_two_pages_shown_from_four_keep_the_original_file_number(self):
        self.set_sure(99, evidence=8)
        with patch.object(cardcheck, 'check', return_value=None):
            away = fork.ask('Oak', 'Which heading?', self.files, self.state, show={'usual': 3}, runner=FakeWindow({'away': True}))
        job = self.interrupt(away, 3)
        self.assertEqual(len(job['order']), 2, 'Exercise the choice between two of the four original pages.')
        pick = self.recover(job)
        self.assertEqual((pick['chosen'], pick['chosen_path'], pick['guess']), (3, self.files[3], away['chosen']),
                         'Use the recorded file number directly, even when the window showed fewer pages.')

    def test_recover_only_the_page_identified_by_the_log(self):
        for field in (None, 'project', 'question', 'paths', 'order', 'guess', 'kind', 'seal'):
            with self.subTest(changed=field), patch.object(cardcheck, 'check', return_value=None):
                self.fresh_state(field or 'intact')
                card = cards.build('satisfied', 'Which section?', 'Oak', choices=['Title', 'Footer'])
                away = fork.ask('Oak', 'Which section?', self.files[:2], self.state, card=card, runner=FakeWindow({'away': True}))
                job = self.interrupt(away, 1, note='Change the footer')
                if field in ('paths', 'order'):
                    job[field].reverse()
                elif field in ('project', 'question'):
                    job[field] += '!'
                elif field == 'guess':
                    job['guess'] = bool(job['guess'])
                elif field == 'kind':
                    job['show']['card']['kind'] = 'approve'
                elif field == 'seal':
                    job['seal'] = None
                pick = self.recover(job)
                if field is None:
                    self.assertEqual((pick['action'], pick.get('pick'), pick.get('note')), ('asked', self.files[1], 'Change the footer'),
                                     'Use the logged page and note when only the fingerprint is absent.')
                else:
                    self.assertEqual((pick['action'], pick['chosen_path'], pick['change']), ('unanswered', None, False),
                                     'Refuse to publish a page answer from a mismatched waiting file.')

    def test_a_refine_pick_or_done_settles_its_pending_round_once(self):
        for done in (False, True):
            with self.subTest(done=done), patch.object(cardcheck, 'check', return_value=None):
                self.fresh_state('done' if done else 'pick')
                builds.plan(self.state, 'Oak', 'Home')
                away = fork.refine('Oak', self.files[0], self.files[1:3], ['Title', 'Footer'], self.state, 'Home',
                                   runner=FakeWindow({'later': True}))
                job = self.interrupt(away, done=True) if done else self.interrupt(away, 1, note='Keep this footer')
                pick = self.recover(job)
                self.assertEqual((pick['action'], pick['chosen_path']), ('done', None) if done else ('asked', self.files[2]),
                                 'Recover the recorded refine decision before closing the pending round.')
                rec = builds.load(self.state, 'Home', 'Oak')
                self.assertFalse(rec.get('pending'), 'Clear the pending round after its recorded answer is published.')
                self.assertEqual([(r['fork_id'], r['picked_label']) for r in rec['rounds']], [(away['later'], None if done else 'Footer')],
                                 'Keep exactly one round with the label of the recorded option.')

    def test_show_keeps_the_full_order_and_action_without_a_guess(self):
        paths = [self.state.path('option-%d.txt' % i) for i in range(12)]
        labels = ['Heading %d' % i for i in range(len(paths))]
        for path, label in zip(paths, labels):
            with open(path, 'w') as f:
                f.write(label)
        for action in ('picked', 'more', 'further', 'none'):
            with self.subTest(action=action):
                away = fork.show('Oak', 'Which heading?', paths, self.state, summaries=labels, runner=FakeWindow({'later': True}))
                job = self.interrupt(away, none=True) if action == 'none' else self.interrupt(away, 11, show_action=action)
                pick = self.recover(job)
                self.assertEqual((pick['action'], pick.get('pick'), pick['guess']), (action, None if action == 'none' else paths[11], None),
                                 'Use the full show order and its recorded action without inventing a guess.')
