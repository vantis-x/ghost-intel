"""Replaying a saved answer must not make it newer. Old logs still use their original row order."""
import os
from subprocess import CompletedProcess
from unittest.mock import patch

from tests.support import ForkBase, page


class ReplayedAnswerOrder(ForkBase):
    def test_click_order_survives_replay_and_coexists_with_legacy_records(self):
        from ghost import decisions, fork

        os.environ.update(GHOST_STATE=self.state.root, GHOST_CARD_CHECK='0', GHOST_PILL='0',
                          GHOST_MOTION='0', GHOST_BLIND='1', GHOST_SHOW_CMD='fixture-picker')
        question = 'How should files be arranged?'
        first = {}

        def ask(paths, runner):
            return fork.ask('Library', question, paths, self.state, build='browse',
                            runner=runner, spawner=lambda *_: None)

        def wait_before_opening(path, timeout):
            # The request made first reaches the picker second.
            first.update(ask(self.files[:2], fork.default_runner))
            return fork.default_runner(path, timeout)

        def picker(*args, **kwargs):
            return CompletedProcess([], 0, stdout='{"chosen": 0, "none": false, "signals": {}}')

        with patch.object(fork, '_window_proc', picker):
            last = ask(self.files[2:], wait_before_opening)
        old_id, new_id = first['fork_id'], last['fork_id']
        rows = self.state.read_jsonl('forks.jsonl')
        self.assertEqual([r['fork_id'] for r in rows], [old_id, new_id])
        decisions.said(self.state, 'Library', 'Group files into folders by month', card=new_id)
        decisions.said(self.state, 'Library', 'List the files in a single column', card=old_id)

        # A retry appends exactly the original record, with no new picker interaction.
        self.state.append_jsonl('forks.jsonl', rows[0])
        # Same question on another page, from before answer order was recorded.
        # The old request timestamps deliberately disagree with the saved row order.
        legacy = dict(event='fork', project='Library', build='shared', question=question,
                      card='taste', action='asked', options=[page(1), page(2)],
                      prediction={'descs': ['A flat list', 'A gallery of previews']})
        self.state.append_jsonl('forks.jsonl', dict(legacy, fork_id='legacy-first', chosen=0, ts=900))
        self.state.append_jsonl('forks.jsonl', dict(legacy, fork_id='legacy-last', chosen=1, ts=1))
        self.state.append_jsonl('forks.jsonl', dict(legacy, fork_id='invalid', chosen=True, ts=1000))

        listed, total = decisions.listing(self.state, 'Library', 'archive')
        self.assertEqual(total, 2)
        self.assertEqual({d['build']: (d['id'], d['decided']) for d in listed},
                         {'browse': (new_id, 'Group files into folders by month'),
                          'shared': ('legacy-last', 'A gallery of previews')},
                         'A repeated write must not undo the latest click or reorder older page decisions')
        own, count = decisions.listing(self.state, 'Library', 'browse')
        self.assertEqual((count, [d['id'] for d in own]), (1, ['legacy-last']))
