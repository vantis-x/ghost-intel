"""Which folder a project's intent file goes into: the folder that holds that project's notes, held open through the last write."""
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests import support

NOTE = 'Keep the Juniper launch under wraps until Friday'
START = '<!-- ghost-intel:project-intent:start -->'
FIX = ('Fix: ghost/intent.py _place() picks the folder (the nearest folder above the pick that holds a project\'s notes decides: '
       'its own -> that folder, another\'s -> not there), _hold() keeps it open, and adapters.put(pin=...) writes through it.')


class ProjectHome(support.Base):
    def setUp(self):
        super().setUp()
        from ghost import llm
        self.home = Path(self.tmp).resolve()
        self.worker = self.home / 'plugin'
        for d in (self.worker, self.home / '.claude'):
            d.mkdir(parents=True)
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude', GHOST_STATE=self.state.root,
                          CLAUDE_CONFIG_DIR=str(self.home / '.claude'), CODEX_HOME=str(self.home / '.codex'))
        self.addCleanup(os.chdir, os.getcwd())
        self.card, self.n = None, 0

        def model(system, prompt, cache, tag, *args, **kwargs):
            if tag.startswith('reflect:'):
                return '{"actions":[]}'
            if tag.startswith('intent:'):
                lines = [dict(what='Restrict visibility before launch', why='Avoid an early announcement',
                              evidence=[dict(card=self.card, words=NOTE)])] if self.card and NOTE in prompt else []
                return json.dumps(dict(project=dict(lines=lines), general=dict(lines=[])))
            return self.fake(system, prompt, cache, tag, *args, **kwargs)
        model_patch = patch.object(llm, 'call', model)
        model_patch.start()
        self.addCleanup(model_patch.stop)

    def project(self, name, folder, text):
        """A project with its own instructions, recorded in its folder by one update made there."""
        from ghost import reflect
        (folder / '.git').mkdir(parents=True)
        (folder / 'CLAUDE.md').write_text(text)
        self.picks(name, 1)
        out = reflect.run(self.state, name, folder=str(folder))
        self.assertIn(START, (folder / 'CLAUDE.md').read_text(), out)
        return folder / 'CLAUDE.md'

    def picks(self, project, n):
        for _ in range(n):
            self.n += 1
            support.seed_pick(self.state, self.n, 'Which headline?', project=project)

    def pick(self, project, folder):
        """Nine quiet picks, then one real ask with the note made while standing in `folder`, learned by the background step."""
        from ghost import fork
        self.picks(project, 9)
        os.chdir(folder)
        out = fork.ask(project, 'Which headline?', list('ABCD'), self.state, runner=support.FakeWindow(support.click_at(1, note=NOTE)),
                       show={'given': [support.page(i) for i in range(1, 5)]}, spawner=lambda st, fid: None)
        self.card = out['fork_id'][-6:]
        os.chdir(self.worker)
        self.assertEqual(fork.learn_pending(self.state, out['fork_id']), 'learned')

    def test_the_nearest_project_above_the_pick_decides_and_the_note_goes_to_its_own_folder(self):
        mono = self.project('mono', self.home / 'mono', 'Mono instructions\n')
        web = self.project('web', self.home / 'mono' / 'apps' / 'web', 'Web instructions\n')
        before = web.read_bytes()
        sub = self.home / 'mono' / 'apps' / 'web' / 'src'
        sub.mkdir()
        self.pick('mono', sub)                        # asked for the outer project from deep inside the inner one
        self.assertEqual(os.listdir(sub), [], 'A file was planted where the command stood. ' + FIX)
        self.assertEqual(web.read_bytes(), before, 'The inner project got the outer project\'s note. ' + FIX)
        self.assertIn(NOTE, mono.read_text(), 'The note did not reach the project\'s own folder. ' + FIX)
        self.assertEqual(mono.read_text().count(START), 1)
        self.assertEqual(os.listdir(self.worker), [])

    def test_a_renamed_folder_is_not_locked_by_its_old_name_and_a_subfolder_pick_goes_to_its_root(self):
        self.project('prototype', self.home / 'prototype', 'Shop instructions\n')
        (self.home / 'prototype').rename(self.home / 'shop')        # the project is named after its folder: now it is "shop"
        root = self.home / 'shop' / 'CLAUDE.md'
        self.pick('shop', self.home / 'shop')
        self.assertIn('# shop: project intent', root.read_text(), 'The old name still held the renamed folder. ' + FIX)
        self.assertEqual(root.read_text().count(START), 1)
        sub = self.home / 'shop' / 'src'
        sub.mkdir()
        self.pick('shop', sub)
        self.assertEqual(os.listdir(sub), [], 'A second instructions file was made in a subfolder. ' + FIX)
        self.assertIn(NOTE, root.read_text(), FIX)

    def swap(self, old, moved):
        """The project moves away and another one takes its path. -> the newcomer's instructions file."""
        old.rename(moved)
        (old / '.git').mkdir(parents=True)
        (old / 'CLAUDE.md').write_bytes(b'Maple team instructions\n')
        return old / 'CLAUDE.md'

    def write_while(self, when):
        """One update into `prototype`, with the folder swapped at the named step of the file write. -> (answer, Maple's file)."""
        from ghost import adapters, intent
        old, moved = self.home / 'prototype', self.home / 'juniper'
        (old / '.git').mkdir(parents=True)
        (old / 'CLAUDE.md').write_text('Juniper instructions\n')
        self.picks('juniper', 1)
        real, done = adapters._temporary, []

        def hook(folder, name, pin):
            if when == 'before' and folder == str(old):
                done.append(self.swap(old, moved))
            out = real(folder, name, pin)
            if when == 'after' and folder == str(old):
                done.append(self.swap(old, moved))
            return out
        os.chdir(self.worker)
        with patch.object(adapters, '_temporary', hook):
            out = intent.write(self.state, 'juniper', folder=intent.here(str(old)), home=str(self.home))
        self.assertEqual(len(done), 1, 'the swap never happened: the test no longer reaches the project file write')
        return out, done[0], moved

    def test_a_folder_swapped_in_during_the_file_write_gets_nothing(self):
        out, maple, moved = self.write_while('before')
        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n', 'The newcomer got the note in the last step. ' + FIX)
        self.assertEqual(set(os.listdir(maple.parent)), {'.git', 'CLAUDE.md'}, 'Something was left in the newcomer. ' + FIX)
        self.assertEqual([r['status'] for r in out['project']], ['refused'], out)
        self.assertNotIn(START, (moved / 'CLAUDE.md').read_text())

    def test_a_folder_that_moves_during_the_file_write_still_gets_its_own_note(self):
        out, maple, moved = self.write_while('after')      # the temp file is in the project; then it moves away
        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n', FIX)
        self.assertEqual(set(os.listdir(maple.parent)), {'.git', 'CLAUDE.md'})
        text = (moved / 'CLAUDE.md').read_text()
        self.assertTrue(text.startswith('Juniper instructions\n') and START in text,
                        'The write did not follow the folder it had checked: %r. %s' % (out['project'], FIX))
        self.assertEqual([n for n in os.listdir(moved) if n.endswith('.tmp')], [], 'A temp file was left behind')

    def test_a_late_answer_whose_saved_folder_is_only_a_path_writes_nowhere(self):
        from ghost import fork
        old, moved = self.home / 'prototype', self.home / 'juniper'
        (old / '.git').mkdir(parents=True)
        (old / 'CLAUDE.md').write_text('Juniper instructions\n')
        self.picks('juniper', 11)
        os.chdir(old)
        out = fork.ask('juniper', 'Which headline?', list('ABCD'), self.state, runner=support.FakeWindow({'later': True}),
                       show={'given': [support.page(i) for i in range(1, 5)]}, spawner=lambda st, fid: None,
                       later_spawner=lambda st, fid: None)
        self.card = out['fork_id'][-6:]
        rel = 'later/%s.json' % out['fork_id']
        job = self.state.read_json(rel, {})
        self.assertEqual(job['where']['dir'], os.getcwd())
        maple = self.swap(old, moved)
        self.state.write_json(rel, dict(job, where=str(old)))        # what an older or damaged file could hold: the path alone
        os.chdir(self.worker)
        self.assertEqual(fork.run_later(self.state, out['fork_id'], runner=lambda p, t: support.click_at(1, note=NOTE)), 'picked')
        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n',
                         'A saved path with no device and inode was read again as if it were fresh: keep fork._saved_folder on '
                         'what later/ and pending/ give back. ' + FIX)
        self.assertEqual(os.listdir(self.worker), [])
        odd = (str(old), {'dir': str(old)}, [str(old), 1, 2], None, {'dir': 5, 'dev': 1, 'ino': 2}, {'dir': str(old), 'dev': True, 'ino': 2})
        self.assertEqual([fork._saved_folder(x) for x in odd], [None] * len(odd))

    def test_ship_it_hands_over_the_folder_as_the_command_saw_it(self):
        from ghost import fork
        old, moved = self.home / 'prototype', self.home / 'juniper'
        (old / '.git').mkdir(parents=True)
        (old / 'CLAUDE.md').write_text('Juniper instructions\n')
        self.picks('juniper', 2)
        os.chdir(old)
        with patch.object(fork.subprocess, 'Popen') as start:
            fork.spawn_reflect(self.state, 'juniper', None)
        argv = start.call_args.args[0]
        st = os.stat(old)
        self.assertEqual(argv[-4:], ['--dir-id', '%d:%d' % (st.st_dev, st.st_ino), '--dir', os.getcwd()],
                         'Ship-it must pass the folder\'s device and inode, read in the asking command (fork.spawn_reflect).')
        maple = self.swap(old, moved)                 # between the ship-it answer and the background step
        os.chdir(self.worker)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(fork.main(argv[argv.index('reflect'):]), 0)
        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n', 'Ship-it wrote into the newcomer. ' + FIX)
        self.assertEqual(set(os.listdir(old)), {'.git', 'CLAUDE.md'})
