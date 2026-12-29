import json
import os
from pathlib import Path

from tests.support import FakeWindow, ForkBase, click_at


class LinkedPick(ForkBase):
    def test_private_pick_and_note_stay_in_the_requested_project(self):
        from ghost import fork
        from ghost.state import State

        home = Path.home()
        cedar, maple = home / 'Cedar', home / 'Maple'
        for project in (cedar, maple):
            (project / 'ghost_state').mkdir(parents=True)
        (maple / 'src').mkdir()
        (cedar / 'current').symlink_to('../Maple/src', target_is_directory=True)
        requested = cedar / 'current' / '..' / 'ghost_state'
        self.assertTrue(requested.samefile(maple / 'ghost_state'))
        os.environ.update(GHOST_STATE=str(requested), GHOST_CARD_CHECK='0', GHOST_MOTION='0')
        self.set_sure(40)
        note = 'Keep the private order totals in rows'
        window = FakeWindow(click_at(1, note=note))
        queued = []
        answer = fork.ask('Maple', 'Which layout?', self.files, State(fork.state_folder()),
                          runner=window, spawner=lambda state, fid: queued.append(fid))
        self.assertEqual(answer['action'], 'asked')
        self.assertEqual(queued, [answer['fork_id']])
        self.assertEqual(fork.run_pending(State(fork.state_folder()), queued[0]), 'learned')
        self.assertEqual(list((cedar / 'ghost_state').iterdir()), [], 'Cedar received Maple memory')
        for filename, key in [('forks.jsonl', 'fork_id'), ('record.jsonl', 'pick_id')]:
            lines = (maple / 'ghost_state' / filename).read_text().splitlines()
            self.assertEqual(len(lines), 1)
            row = json.loads(lines[0])
            self.assertEqual((row[key], row['note']), (answer['fork_id'], note))
