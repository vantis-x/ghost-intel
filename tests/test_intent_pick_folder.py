"""The project's intent file is written only into the folder a pick was made in, while that is still the same folder."""
import json
import os
from pathlib import Path
from unittest.mock import patch

from tests import support

NOTE = 'Keep the Juniper launch under wraps until Friday'
START = '<!-- ghost-intel:project-intent:start -->'
FIX = ('Fix: ghost/fork.py saves intent.here() with the pick (_pick_folder) and ghost/intent.py write() uses a folder only '
       'while _same() says it is still that one. Never fall back to a remembered path.')


class PickFolder(support.Base):
    def setUp(self):
        super().setUp()
        from ghost import llm
        self.home = Path(self.tmp)
        self.old, self.moved, self.worker = self.home / 'prototype', self.home / 'juniper', self.home / 'plugin'
        for d in (self.old / '.git', self.worker, self.home / '.claude'):
            d.mkdir(parents=True)
        (self.old / 'CLAUDE.md').write_text('Juniper instructions\n')
        os.environ.update(GHOST_INTENT_FILES='1', GHOST_INTENT_AGENTS='claude', GHOST_PROJECT='juniper',
                          GHOST_STATE=self.state.root, CLAUDE_CONFIG_DIR=str(self.home / '.claude'),
                          CODEX_HOME=str(self.home / '.codex'))
        self.addCleanup(os.chdir, os.getcwd())
        self.cards = []                              # the short ids of the cards asked here: the writer cites the newest one

        def model(system, prompt, cache, tag, *args, **kwargs):
            if tag.startswith('reflect:'):
                return '{"actions":[]}'
            if tag.startswith('intent:'):
                lines = [dict(what='Restrict visibility before launch', why='Avoid an early announcement',
                              evidence=[dict(card=self.cards[-1], words=NOTE)])] if NOTE in prompt and self.cards else []
                return json.dumps(dict(project=dict(lines=lines), general=dict(lines=[])))
            return self.fake(system, prompt, cache, tag, *args, **kwargs)
        model_patch = patch.object(llm, 'call', model)
        model_patch.start()
        self.addCleanup(model_patch.stop)

    def picks(self, start, n):
        for i in range(start, start + n):
            support.seed_pick(self.state, i, 'Which headline?', project='juniper')

    def ask(self, answer, **kw):
        """One real ask from the folder the test stands in. -> (the answer, the fork ids handed to the background step)."""
        from ghost import fork
        started = []
        out = fork.ask('juniper', 'Which headline?', list('ABCD'), self.state, runner=support.FakeWindow(answer),
                       show={'given': [support.page(i) for i in range(1, 5)]},
                       spawner=lambda st, fid: started.append(fid), **kw)
        self.cards.append(out['fork_id'][-6:])
        return out, started

    def newcomer(self):
        """The project moves away and another one takes its old path. -> the newcomer's instructions file."""
        self.old.rename(self.moved)
        (self.old / '.git').mkdir(parents=True)
        maple = self.old / 'CLAUDE.md'
        maple.write_bytes(b'Maple team instructions\n')
        return maple

    def test_a_pick_learned_only_after_the_move_never_follows_its_old_path(self):
        from ghost import fork, reflect
        os.chdir(self.old)
        self.picks(0, 1)
        reflect.run(self.state, 'juniper', folder=str(self.old))
        before = (self.old / 'CLAUDE.md').read_bytes()
        self.assertIn(START.encode(), before)
        self.picks(1, 9)
        out, started = self.ask(support.click_at(1, note=NOTE))
        self.assertEqual((out['action'], started), ('asked', [out['fork_id']]))
        maple = self.newcomer()                      # after the pick was saved, before its learn ran (a retry can be days later)
        os.chdir(self.worker)
        self.assertEqual(fork.learn_pending(self.state, out['fork_id']), 'learned')
        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n', 'Maple got a Juniper update. ' + FIX)
        self.assertEqual(set(os.listdir(self.old)), {'.git', 'CLAUDE.md'}, FIX)
        self.assertEqual(os.listdir(self.worker), [], 'The background step wrote where it runs. ' + FIX)
        self.assertEqual((self.moved / 'CLAUDE.md').read_bytes(), before, 'A moved folder is not guessed at: ' + FIX)
        saved = self.state.read_json('intent/juniper.json', {})
        self.assertIsNone(saved.get('folder'), 'The old path was kept as the project folder. ' + FIX)

        os.chdir(self.moved)                         # the person is not stuck: the next picks, made where the project is now
        self.picks(10, 9)
        out, started = self.ask(support.click_at(1, note=NOTE))
        os.chdir(self.worker)
        self.assertEqual(fork.learn_pending(self.state, started[0]), 'learned')
        text = (self.moved / 'CLAUDE.md').read_text()
        self.assertIn(NOTE, text, 'The note never reached the project where it is now. ' + FIX)
        self.assertTrue(text.startswith('Juniper instructions\n'), text)
        self.assertEqual(text.count(START), 1, 'A second update added a second block instead of replacing the first')
        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n')
        self.assertEqual(os.listdir(self.worker), [])

    def test_a_card_answered_later_writes_where_it_was_asked_not_where_the_late_step_runs(self):
        from ghost import fork
        os.chdir(self.old)
        self.picks(0, 11)
        out, _ = self.ask({'chosen': None, 'none': False, 'later': True}, later_spawner=lambda st, fid: None)
        self.assertEqual(out['action'], 'away', out)
        os.chdir(self.worker)                        # later-run starts in the plugin's own folder
        self.assertEqual(fork.run_later(self.state, out['fork_id'], runner=lambda p, t: support.click_at(1, note=NOTE)), 'picked')
        self.assertIn(NOTE, (self.old / 'CLAUDE.md').read_text(),
                      'A card answered later lost the folder it was asked from: save it in later/<fork>.json (_go_away). ' + FIX)
        self.assertEqual(os.listdir(self.worker), [], 'The late step wrote into the folder it runs in. ' + FIX)

    def test_a_late_answer_after_the_move_leaves_the_newcomer_alone(self):
        from ghost import fork, reflect
        os.chdir(self.old)
        self.picks(0, 1)
        reflect.run(self.state, 'juniper', folder=str(self.old))     # the project's file was written here once, before the move
        self.picks(1, 9)
        out, _ = self.ask({'away': True}, later_spawner=lambda st, fid: None)
        maple = self.newcomer()
        os.chdir(self.old)                           # `ghost-fork waiting --open` typed in the newcomer's folder
        self.assertEqual(fork.run_later(self.state, out['fork_id'], runner=lambda p, t: support.click_at(1, note=NOTE)), 'picked')
        self.assertEqual(maple.read_bytes(), b'Maple team instructions\n', 'Maple got a Juniper update. ' + FIX)
        self.assertNotIn(NOTE, (self.moved / 'CLAUDE.md').read_text())
        self.assertEqual(set(os.listdir(self.old)), {'.git', 'CLAUDE.md'})

    def test_the_folder_is_saved_with_a_pick_only_while_the_intent_files_are_on(self):
        os.chdir(self.old)
        out, _ = self.ask(support.click_at(1))
        where = self.state.read_json('pending/%s.json' % out['fork_id'], {}).get('where')
        st = os.stat(self.old)
        self.assertEqual(where, {'dir': os.getcwd(), 'dev': st.st_dev, 'ino': st.st_ino},
                         'The pick did not keep the folder it was made in. ' + FIX)
        os.environ.pop('GHOST_INTENT_FILES')
        out, _ = self.ask(support.click_at(1))
        self.assertNotIn('where', self.state.read_json('pending/%s.json' % out['fork_id'], {}),
                         'With the intent files off a pick stores no folder path (docs/privacy.md says so): keep the intent.on() '
                         'test in fork._pick_folder')
        out, _ = self.ask({'later': True}, later_spawner=lambda st, fid: None)
        self.assertNotIn('where', self.state.read_json('later/%s.json' % out['fork_id'], {}))

    def test_a_damaged_or_made_up_saved_folder_never_authorizes_a_write(self):
        from ghost import intent
        self.picks(0, 1)
        os.chdir(self.worker)
        good, st, file = str(self.old), os.stat(self.old), self.old / 'CLAUDE.md'
        ids = dict(dev=st.st_dev, ino=st.st_ino)
        odd = [None, '', 0, True, [], {}, 'x' * 100000, str(self.home / 'gone'), str(file), good + '\0',
               {'dir': good}, {'dir': good, 'dev': None, 'ino': None}, {'dir': good, 'dev': True, 'ino': True},
               {'dir': good, 'dev': str(st.st_dev), 'ino': str(st.st_ino)}, dict(ids, dir=good, ino=st.st_ino + 1),
               dict(ids, dir=os.path.relpath(good)), dict(ids, dir=5), dict(ids, dir=[good]), dict(ids, dir=good + '\0'),
               dict(ids, dir='/' + 'x' * 100000), dict(dir=str(file), dev=os.stat(file).st_dev, ino=os.stat(file).st_ino),
               dict(ids), [good, st.st_dev, st.st_ino]]
        for folder in odd:
            with self.subTest(folder=repr(folder)[:80]):
                out = intent.write(self.state, 'juniper', folder=folder, home=str(self.home))
                self.assertEqual((out.get('project'), out.get('folder')), ([], intent.NO_FOLDER), FIX)
                self.assertEqual(file.read_bytes(), b'Juniper instructions\n', FIX)
                self.assertEqual(os.listdir(self.worker), [])
                self.assertIsNone(self.state.read_json('intent/juniper.json', {}).get('folder'))
        for folder in (good, dict(ids, dir=good), intent.here(good)):       # the control: the real folder is written, each way it is named
            file.write_text('Juniper instructions\n')
            out = intent.write(self.state, 'juniper', folder=folder, home=str(self.home))
            self.assertEqual([r['file'] for r in out['project'] if r['status'] != 'refused'], [str(file)], out)
            self.assertNotIn('folder', out)
            self.assertIn(START, file.read_text())

    def test_a_link_left_at_the_old_path_still_leads_to_the_same_project(self):
        os.chdir(self.old)
        self.picks(0, 9)
        out, started = self.ask(support.click_at(1, note=NOTE))
        self.old.rename(self.moved)
        self.old.symlink_to(self.moved, target_is_directory=True)
        os.chdir(self.worker)
        from ghost import fork
        self.assertEqual(fork.learn_pending(self.state, started[0]), 'learned')
        self.assertIn(NOTE, (self.moved / 'CLAUDE.md').read_text(), 'The same folder reached through a link was refused. ' + FIX)

    def test_a_folder_that_is_gone_is_no_folder_and_the_pick_is_still_taken(self):
        from ghost import intent
        gone = self.home / 'gone'
        gone.mkdir()
        os.chdir(gone)
        gone.rmdir()
        self.assertIsNone(intent.here(), 'here() must answer None, never raise, when the command stands in a deleted folder')
        out, started = self.ask(support.click_at(1))
        self.assertEqual((out['action'], started), ('asked', [out['fork_id']]))
        self.assertNotIn('where', self.state.read_json('pending/%s.json' % out['fork_id'], {}))
