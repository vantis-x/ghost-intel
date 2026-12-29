"""The next page must offer the last layout picked, even when the first prediction finishes last."""
import json
import os
import shlex
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

from tests.support import ForkBase, REPO, patient


class SlowPrediction(ForkBase):
    def test_last_click_owns_the_next_plan_and_reuse(self):
        from ghost import builds, decisions, fork, predict

        log = Path(self.tmp, 'clicks.jsonl')
        os.environ.update(GHOST_STATE=self.state.root, GHOST_CARD_CHECK='0',
                          GHOST_PILL='0', GHOST_MOTION='0', GHOST_ROBOT_PICK='0',
                          GHOST_ROBOT_LOG=str(log), GHOST_ROBOT_TYPE='Use rows',
                          GHOST_SHOW_CMD=shlex.join([sys.executable, '-B',
                              os.path.join(REPO, 'scripts', 'robot-picker.py'), 'show']))
        for i, path in enumerate(self.files):
            layout = 'rows' if i < 2 else 'cards'
            Path(path).write_text('<html><body><h1>Orders in %s</h1>%s</body></html>' %
                                  (layout, '<div>Order</div>' * (i + 1)))

        answered, predicting, release = Event(), Event(), Event()
        original = predict.predict
        limit = patient(10)

        def delayed(moment, project, state, descs=None):
            if 'Orders in rows' in moment['options'][0]:
                predicting.set()
                if not release.wait(3 * limit):
                    raise RuntimeError('First prediction was never released')
            return original(moment, project, state, descs)

        def first_window(path, timeout):
            result = fork.default_runner(path, timeout)
            answered.set()
            return result

        def ask(paths, runner):
            return fork.ask('Shop', 'How should orders be listed?', paths, self.state,
                            runner=runner, spawner=lambda *_: None, build='home')

        with patch.object(fork, 'EARLY_WINDOW', True), patch.object(fork, 'GUESS_WAIT', 3 * limit), \
                patch.object(predict, 'predict', delayed), ThreadPoolExecutor(max_workers=1) as pool:
            slow = pool.submit(ask, self.files[:2], first_window)
            try:
                self.assertTrue(answered.wait(limit), 'The first picker never answered')
                self.assertTrue(predicting.wait(limit), 'The first prediction never started')
                os.environ['GHOST_ROBOT_TYPE'] = 'Use cards'
                newer = ask(self.files[2:], fork.default_runner)
                self.assertFalse(slow.done(), 'The first answer must still be waiting')
            finally:
                release.set()
            older = slow.result(timeout=limit)

        ids = [older['fork_id'], newer['fork_id']]
        self.assertEqual([json.loads(line)['fork_id'] for line in log.read_text().splitlines()], ids)
        self.assertEqual([older['note'], newer['note']], ['Use rows', 'Use cards'])
        events = self.state.read_jsonl('forks.jsonl')
        self.assertEqual([(r['fork_id'], r['note']) for r in events],
                         [(ids[1], 'Use cards'), (ids[0], 'Use rows')])
        for fid, layout in zip(ids, ('rows', 'cards')):
            self.assertEqual(fork.run_pending(self.state, fid), 'learned')
            decisions.said(self.state, 'Shop', 'Show recent orders in ' + layout, card=fid)

        plan = builds.plan(self.state, 'Shop', 'archive')
        self.assertEqual([(d['id'], d['decided'], d.get('note')) for d in plan['decided_before']],
                         [(ids[1], 'Show recent orders in cards', 'Use cards')],
                         'A slow prediction brought back rows after the person chose cards')
        reused = decisions.reused(self.state, 'archive', 'Order layout', ids[1], project='Shop')
        self.assertEqual((reused['action'], reused['from']), ('reused', ids[1]))
        with self.assertRaisesRegex(ValueError, 'not a decision standing'):
            decisions.reused(self.state, 'archive', 'Order layout', ids[0], project='Shop')
