"""Which answer to a repeated question stands is told by when the person answered, never by where its row landed in the log."""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import CompletedProcess
from threading import Event
from unittest.mock import patch

from tests.support import FakeWindow, ForkBase, click_at, page, patient

FIX = ('Order answered picks by the answered_at kept on their fork rows (ghost/decisions.py _picks); '
       'a row with no usable answered_at keeps its place in the log')


def row(fork_id, chosen, question, project='Library', build='shared', **extra):
    return dict(event='fork', project=project, build=build, question=question, card='taste', action='asked',
                options=[page(1), page(2)], prediction={'descs': ['A flat list', 'A gallery of previews']},
                fork_id=fork_id, chosen=chosen, ts=1, **extra)


class SavedOrder(ForkBase):
    """Rows as they sit in the log, written by hand: no window, no model."""

    def standing(self, project='Library'):
        from ghost import decisions
        listed, total = decisions.listing(self.state, project, 'archive')
        self.assertEqual(total, len(listed), 'Keep each case under the listing cap so every standing decision is checked')
        return {d['question']: d['id'] for d in listed}

    def log(self, *rows):
        for r in rows:
            self.state.append_jsonl('forks.jsonl', r)

    def test_a_stamp_that_is_no_time_keeps_its_place_in_the_log(self):
        self.assertEqual(self.standing(), {}, 'An empty log carries nothing over')
        q = 'How should files be shown?'
        odd = {'missing': None, 'true': True, 'text': 'soon', 'digits': '1798000000', 'nan': float('nan'),
               'inf': float('inf'), 'minus inf': float('-inf'), 'negative': -5, 'zero': 0, 'list': [1798000000],
               'dict': {'at': 1798000000}, 'tomorrow': time.time() + 86400, 'far future': 1e300}
        for name, value in odd.items():
            # answered in this order: slow, first, odd. The slow row was written last.
            self.log(row('first', 0, q, project=name, answered_at=500),
                     row('odd', 1, q, project=name, **({} if value is None else {'answered_at': value})),
                     row('slow', 0, q, project=name, answered_at=400))
        for name in odd:
            with self.subTest(answered_at=name):
                self.assertEqual(self.standing(name), {q: 'odd'},
                                 'A row whose answered_at is not a time that has passed counts as answered where it sits in '
                                 'the log. ' + FIX)

    def test_a_repeated_row_and_an_old_row_do_not_reorder_answers(self):
        again, legacy = 'How should repeated files be shown?', 'How should old files be shown?'
        first, last = row('again-first', 0, again, answered_at=100), row('again-last', 1, again, answered_at=200)
        self.log(first, last, first, first, first,
                 row('legacy-first', 0, legacy), row('stamped-last', 1, legacy, answered_at=300),
                 row('stamped-slow', 0, legacy, answered_at=250))
        self.assertEqual(self.standing(), {again: 'again-last', legacy: 'stamped-last'},
                         'A row written again, or written late, is not a newer answer. ' + FIX)
        self.log(row('legacy-late', 0, legacy))
        self.assertEqual(self.standing()[legacy], 'legacy-late',
                         'A row with no answered_at written after stamped rows is the newest answer. ' + FIX)

    def test_a_pick_written_again_after_none_of_these_stays_withdrawn(self):
        from ghost import decisions
        q = 'How should withdrawn files be shown?'
        pick = row('same-card', 0, q, answered_at=100)
        self.log(pick, dict(pick, action='none', chosen=None, answered_at=200), pick)
        self.assertEqual(decisions.listing(self.state, 'Library', 'archive'), ([], 0),
                         'The last answer on this card was none of these; writing the older pick again must not bring it back. ' + FIX)

    def test_a_long_log_keeps_the_last_answer_to_every_question(self):
        from ghost import decisions
        count = 1500
        for i in range(count):
            q = 'How should folder %s be shown?' % '-'.join('abcdefghij'[int(c)] for c in str(i))
            self.log(dict(row('new-%d' % i, 1, q, answered_at=2000.5 + i), ts=i),
                     dict(row('old-%d' % i, 0, q, answered_at=1000.5 + i), ts=i))
        listed, total = decisions.listing(self.state, 'Library', 'archive')
        self.assertEqual(total, count)
        self.assertEqual([d['id'] for d in listed], ['new-%d' % i for i in range(count - 1, count - 1 - decisions.CAP, -1)],
                         'Each question keeps the answer given last, however long the log. ' + FIX)


class LiveOrder(ForkBase):
    """Real asks whose rows land out of order because one of them waits for its prediction."""
    QUESTION = 'How should orders be listed?'

    def setUp(self):
        super().setUp()
        os.environ.update(GHOST_STATE=self.state.root, GHOST_CARD_CHECK='0', GHOST_PILL='0', GHOST_MOTION='0',
                          GHOST_SHOW_CMD='fixture-picker')
        for i, path in enumerate(self.files):
            Path(path).write_text('<html><body><h1>Orders in %s</h1>%s</body></html>' %
                                  ('rows' if i < 2 else 'cards', '<div>Order</div>' * (i + 1)))

    def ask(self, paths, runner):
        from ghost import fork
        return fork.ask('Shop', self.QUESTION, paths, self.state, runner=runner, build='home')

    def overlapped(self, slow_paths, slow_marker, meanwhile):
        """Answer `slow_paths` at once, hold its prediction, run meanwhile() (a newer answer), then let the prediction finish.
        -> (the slow ask's answer, what meanwhile() returned)."""
        from ghost import fork, predict
        answered, predicting, release = Event(), Event(), Event()
        original, limit = predict.predict, patient(10)

        def delayed(moment, project, state, descs=None):
            if slow_marker in moment['options'][0]:
                predicting.set()
                if not release.wait(3 * limit):
                    raise RuntimeError('The held prediction was never released')
            return original(moment, project, state, descs)

        def window(path, timeout):
            answer = FakeWindow(click_at(0, cards=2))(path, timeout)
            answered.set()
            return answer

        with patch.object(fork, 'EARLY_WINDOW', True), patch.object(fork, 'GUESS_WAIT', 3 * limit), \
                patch.object(predict, 'predict', delayed), ThreadPoolExecutor(max_workers=1) as pool:
            slow = pool.submit(self.ask, slow_paths, window)
            try:
                self.assertTrue(answered.wait(limit), 'The first window never answered')
                self.assertTrue(predicting.wait(limit), 'The first prediction never started')
                between = meanwhile()
                self.assertFalse(slow.done(), 'The first answer must still be waiting for its prediction')
            finally:
                release.set()
            return slow.result(timeout=limit), between

    def decided(self, **words):
        from ghost import decisions
        for fid, what in words.items():
            decisions.said(self.state, 'Shop', what, card=fid)
        listed, total = decisions.listing(self.state, 'Shop', 'archive')
        return [(d['id'], d['decided']) for d in listed], total

    def test_a_window_that_gives_no_time_is_stamped_before_the_prediction_wait(self):
        older, newer = self.overlapped(self.files[:2], 'Orders in rows',
                                       lambda: self.ask(self.files[2:], FakeWindow(click_at(0, cards=2))))
        self.assertNotIn('answered_at', newer, 'The answer the agent reads stays as it was')
        saved = self.state.read_jsonl('forks.jsonl')
        self.assertEqual([r['fork_id'] for r in saved], [newer['fork_id'], older['fork_id']])
        self.assertEqual(self.decided(**{older['fork_id']: 'Show recent orders in rows',
                                         newer['fork_id']: 'Show recent orders in cards'}),
                         ([(newer['fork_id'], 'Show recent orders in cards')], 1),
                         'Cards was answered last. In _take_click, keep answered_at on the fork row before get_pred() waits. ' + FIX)

    def test_a_card_answered_late_while_a_newer_one_waits_is_the_last_answer(self):
        from ghost import fork
        waiting = self.ask(self.files[:2], FakeWindow({'later': True}))
        self.assertEqual(waiting['action'], 'away')

        def answer_the_waiting_card():
            return fork.run_later(self.state, waiting['later'], runner=FakeWindow(click_at(0, cards=2)))

        live, result = self.overlapped(self.files[2:], 'Orders in cards', answer_the_waiting_card)
        self.assertEqual(result, 'picked')
        saved = self.state.read_jsonl('forks.jsonl')
        self.assertEqual([r['fork_id'] for r in saved], [waiting['later'], live['fork_id']])
        self.assertEqual(self.decided(**{waiting['later']: 'Show recent orders in rows',
                                         live['fork_id']: 'Show recent orders in cards'}),
                         ([(waiting['later'], 'Show recent orders in rows')], 1),
                         'The waiting card was answered after the live one. run_later must keep the late click\'s own answered_at. ' + FIX)

    def test_the_answer_time_is_read_while_the_card_still_holds_the_picker(self):
        from ghost import fork, window
        real, reads = time.time, []

        def clock():
            now = real()
            reads.append((now, window.picker_busy()))
            return now

        def picker(*args, **kwargs):
            return CompletedProcess([], 0, stdout=json.dumps({'chosen': 0, 'none': False, 'signals': {}, 'answered_at': 1}))

        with patch.object(fork, '_window_proc', picker), patch.object(time, 'time', clock):
            out = self.ask(self.files[:2], fork.default_runner)
        saved, = self.state.read_jsonl('forks.jsonl')
        self.assertEqual((saved['fork_id'], saved['action']), (out['fork_id'], 'asked'))
        self.assertEqual([held for at, held in reads if at == saved.get('answered_at')], [True],
                         'Read the clock inside default_runner\'s `with window_mod.turn(...)` block, right after the window '
                         'answers and before the picker lock is let go (the window\'s own answered_at is never used), and '
                         'keep that time on the fork row as answered_at')
