"""A waiting card is shown and answered only while its file is what was saved. Anything else is closed unshown, and the agent
that asked is told to ask again: a changed file must never decide what a click means."""
import copy
import json
import os
from pathlib import Path
from unittest.mock import patch

from ghost import builds, cardcheck, cards, fork, tour, window as window_mod
from ghost.state import State
from tests.support import FakeWindow, ForkBase, click_at

FIX =("Read a waiting card only through fork._later_job. It must close a file that does not match the fingerprint saved with the "
       "card (fork._seal, written by fork._go_away), write the ask-again answer (fork._close_damaged) and never open the window.")
# when a card comes back, and what an older file may lack (each is read through its own guard): never what a click means
MAY_DIFFER = ('held', 'not_before', 'reopens', 'created', 'why', 'finishes', 'where')
OTHER_SESSION = '11111111-2222-3333-4444-555555555555'
QUESTION = 'Approve “Übung” 🚀 </script> export?'


class WorkerStopped(BaseException):
    pass


def changed(value):
    """The same kind of value, one step away: what one flipped character leaves behind."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, str):
        return value[:-1] + chr(ord(value[-1]) ^ 1) if value else 'x'
    if isinstance(value, list):
        return [0]
    if isinstance(value, dict):
        return {'x': 0}
    return 0


def walk(node, at=()):
    """Every place in a saved card: (path, is a dict). Empty lists and dicts count as values."""
    if isinstance(node, dict) and node:
        yield at, True
        for key in node:
            yield from walk(node[key], at + (key,))
    elif isinstance(node, list) and node:
        for i, item in enumerate(node):
            yield from walk(item, at + (i,))
    else:
        yield at, False


def reach(node, at):
    for step in at:
        node = node[step]
    return node


class TestWaitingCardFingerprint(ForkBase):
    def card(self, kind='approve', how='later', project='Oak', build=None, question=QUESTION):
        made = cards.build(kind, question, project, what='Export the project list')
        out = fork.ask(project, question, [], self.state, card=made, build=build, runner=FakeWindow({how: True}))
        self.assertEqual(out['action'], 'away')
        return out['fork_id']

    def file(self, fid):
        return Path(self.state.path('later', fid + '.json'))

    def saved(self, fid, sealed=False):
        job = json.loads(self.file(fid).read_bytes())
        if sealed:
            self.assertIn('seal', job, 'A waiting card was saved with no fingerprint. ' + FIX)
        return job

    def save(self, fid, job):
        self.file(fid).write_bytes(json.dumps(job, indent=1).encode())

    def reads(self, label):
        """A person who reads the buttons on the page they are shown and clicks the one that says `label`."""
        def window(path, timeout):
            page = json.loads(Path(path).read_text())['card']['html']
            spec = json.JSONDecoder().raw_decode(page.split('const CARD = ', 1)[1])[0]
            return click_at([choice['label'] for choice in spec['choices']].index(label), cards=len(spec['choices']))
        return window

    def asks_again(self, fid, clicked=False):
        state = State(self.state.root)
        status = fork.later_status(state, [fid])
        self.assertEqual(len(status['picks']), 1, 'The asking agent was not told to ask again: %r. %s' % (status, FIX))
        answer = status['picks'][0]
        self.assertEqual((answer['action'], answer.get('pick'), answer['chosen'], answer['chosen_path'], answer['guess'], answer['change']),
                         ('unanswered', None, None, None, None, False), 'A changed card gave an answer. ' + FIX)
        self.assertIn('ask again', answer['why'])
        self.assertIn('nothing is approved', answer['why'])
        self.assertEqual([k for k in ('project', 'question') if k in answer], [],
                         'The answer names a project or a question read from a file that is not this card. ' + FIX)
        self.assertEqual(status['waiting'], [])
        self.assertFalse(self.file(fid).exists(), 'The changed card is still in the queue. ' + FIX)
        self.assertNotIn(fid, [row['fork_id'] for row in fork.waiting_list(state)])
        if not clicked:
            self.assertFalse(any(row.get('fork_id') == fid and row.get('chosen') is not None for row in state.read_jsonl(fork.FORKS)),
                             'A click was recorded from a changed card. ' + FIX)
        return answer

    def test_any_one_changed_value_or_name_in_a_waiting_approval_closes_it_unshown(self):
        fid = self.card()
        original = self.file(fid).read_bytes()
        job = self.saved(fid)
        result = Path(self.state.path('later', fid + '.result.json'))
        tried = 0
        for at, is_dict in walk(job):
            if at and at[0] in MAY_DIFFER:
                continue
            damaged = copy.deepcopy(job)
            if is_dict:                              # one more name in this part of the card
                reach(damaged, at)['added'] = 0
                what = 'a name added'
            else:
                parent = reach(damaged, at[:-1])
                parent[at[-1]] = changed(parent[at[-1]])
                what = 'a changed value'
            variants = [(what, damaged)]
            if at and isinstance(reach(job, at[:-1]), dict):
                gone = copy.deepcopy(job)
                del reach(gone, at[:-1])[at[-1]]
                variants.append(('a missing name', gone))
            for what, version in variants:
                with self.subTest(at='/'.join(map(str, at)) or 'the card', change=what):
                    self.save(fid, version)
                    window = FakeWindow(click_at(1, cards=2, key='return'))      # the worst click: Approve
                    self.assertEqual(fork.run_later(State(self.state.root), fid, runner=window), 'gone', FIX)
                    self.assertEqual(window.calls, 0, 'A changed card was shown. ' + FIX)
                    self.asks_again(fid)
                    tried += 1
                    result.unlink()
                    self.file(fid).write_bytes(original)
        self.assertGreater(tried, 40, 'The saved card had too few parts to try: the test no longer covers it.')
        # and the card as saved, back in place, still takes the person's real answer
        self.assertEqual(fork.run_later(State(self.state.root), fid, runner=self.reads('Approve')), 'picked')
        approved, = fork.later_status(self.state, [fid])['picks']
        self.assertEqual((approved['pick'], approved['chosen'], approved['change']), ('Approve', 1, True))

    def test_every_way_into_a_changed_card_closes_it(self):
        def run(state, fid, window):
            fork.run_later(state, fid, runner=window)

        def read(state, fid, window):
            fork.later_status(state, [fid])

        def listed(state, fid, window):
            self.assertEqual(fork.waiting_list(state, 'Oak'), [], 'A changed card is listed as waiting. ' + FIX)

        def opened(state, fid, window):
            self.assertEqual(fork.waiting_open(state, runner=window, spawner=lambda *_: None), [])

        def finished(state, fid, window):
            builds.finish(state, 'Oak', 'home', state.read_jsonl(fork.FORKS))
            self.assertEqual(fork.close_build_later(state, 'Oak', 'home'), [], 'Finish read a changed card. ' + FIX)

        builds.plan(self.state, 'Oak', 'home')
        for way in (run, read, listed, opened, finished):
            for how in ('later', 'timed_out'):
                with self.subTest(way=way.__name__, card=how):
                    fid = self.card(how=how, build='home')
                    job = self.saved(fid)
                    job['order'] = [1, 0]
                    self.save(fid, job)
                    window = FakeWindow(click_at(0, cards=2))
                    way(State(self.state.root), fid, window)
                    self.assertEqual(window.calls, 0, 'A changed card was shown. ' + FIX)
                    self.asks_again(fid)

    def test_an_approval_saved_with_conflicting_buttons_cannot_grant_permission(self):
        for field in ('order', 'paths', 'buttons', 'rendered', 'keys', 'flag', 'action'):
            with self.subTest(field=field):
                fid = self.card()
                job = self.saved(fid)
                page = job['window_moment']['card']
                if field == 'buttons':
                    page['choices'].reverse()
                elif field == 'rendered':
                    page['html'] = cards.page(dict(page, choices=page['choices'][::-1]))
                elif field == 'keys':
                    page['keys']['1'] = 1
                    page['html'] = cards.page(page)
                elif field == 'flag':
                    page['keys']['1'] = False
                    page['html'] = cards.page(page)
                elif field == 'action':
                    page['action'] = 0
                    page['html'] = cards.page(page)
                else:
                    job[field].reverse()
                fork._go_away({'later': True}, job['window_moment'], job['order'], lambda: job['pred'], job['moment'],
                              job['row'], job['base'], job['paths'], job['n'], 'Oak', fid, self.state, job['show'], None)
                window = FakeWindow(click_at(0, cards=2, key='1'))
                fork.run_later(State(self.state.root), fid, runner=window)
                self.assertEqual(window.calls, 0, 'Check the approval order and button labels even when the fingerprint matches.')
                self.asks_again(fid)

    def test_a_changed_card_of_any_kind_never_answers_with_the_other_button(self):
        for kind, refusal, action in (('ship', 'Not yet', 'Ship it'), ('rename', 'Keep it', 'Rename it'), ('compare', 'Undo it', 'Looks good')):
            with self.subTest(card=kind):
                intact = self.card(kind)
                self.assertEqual(fork.run_later(State(self.state.root), intact, runner=self.reads(refusal)), 'picked')
                kept, = fork.later_status(self.state, [intact])['picks']
                self.assertEqual(kept['pick'], refusal)
                fid = self.card(kind)
                job = self.saved(fid)
                self.assertEqual(job['order'], [0, 1])
                job['order'][0] = 1
                self.save(fid, job)
                fork.run_later(State(self.state.root), fid, runner=self.reads(refusal))
                answers = fork.later_status(self.state, [fid])['picks']
                self.assertFalse(any(a.get('pick') == action or a.get('chosen') == 1 for a in answers),
                                 'The person clicked %s and the agent read %s. %s' % (refusal, action, FIX))
                self.asks_again(fid)
        with patch.object(cardcheck, 'check', return_value=None):
            out = fork.ask('Maple', 'Which heading?', self.files[:2], self.state, runner=FakeWindow({'away': True}))
        fid = out['later']
        job = self.saved(fid)
        job['order'].reverse()                       # a look choice: the pages change places behind the same two cards
        self.save(fid, job)
        window = FakeWindow(click_at(0, cards=2))
        fork.run_later(State(self.state.root), fid, runner=window)
        self.assertEqual(window.calls, 0, 'A changed look choice was shown. ' + FIX)
        self.asks_again(fid)

    def test_a_click_saved_before_the_damage_is_not_published_from_the_changed_card(self):
        def stopped_after_the_click(damage):
            fid = self.card()
            with patch.object(fork, '_publish_late', side_effect=WorkerStopped()):
                with self.assertRaises(WorkerStopped):
                    fork.run_later(State(self.state.root), fid, runner=self.reads('Hold off'))
            row, = [r for r in self.state.read_jsonl(fork.FORKS) if r.get('fork_id') == fid]
            self.assertEqual(row['chosen'], 0)
            job = self.saved(fid)
            damage(job)
            self.save(fid, job)
            return fid

        whole = stopped_after_the_click(lambda job: None)
        refused, = fork.later_status(State(self.state.root), [whole])['picks']
        self.assertEqual((refused['pick'], refused['chosen']), ('Hold off', 0))
        for name, damage in (('labels', lambda job: job['show']['card']['choices'].reverse()),
                             ('paths', lambda job: job['paths'].reverse())):
            with self.subTest(changed=name):
                fid = stopped_after_the_click(damage)
                answers = fork.later_status(State(self.state.root), [fid])['picks']
                self.assertFalse(any('Approve' in (a.get('pick'), a.get('chosen_path')) for a in answers),
                                 'The saved click was Hold off and the agent read Approve: %r. %s' % (answers, FIX))
                self.asks_again(fid, clicked=True)

    def test_an_update_recovers_only_the_matching_saved_choice_without_reopening_the_card(self):
        for kind, choices, pos, expected, damage in (
                ('compare', None, 1, 'Looks good', None), ('compare', 'Keep both,Use the first,Use the second', 0, 'Keep both', None),
                ('compare', None, 0, None, 'labels'), ('compare', None, 1, None, 'project'), ('compare', None, 1, None, 'order'),
                ('compare', None, 1, None, 'bad seal'), ('approve', None, 0, None, 'labels')):
            with self.subTest(kind=kind, choices=choices, damage=damage):
                self.fresh_state(kind + '-' + (damage or expected))
                card = cards.build(kind, QUESTION, 'Oak', choices=choices, what='Export the project list')
                fid = fork.ask('Oak', QUESTION, [], self.state, card=card, runner=FakeWindow({'later': True}))['later']
                click = click_at(pos, cards=len(card['choices']), note='Keep the headings')
                with patch.object(fork, '_publish_late', side_effect=WorkerStopped()), self.assertRaises(WorkerStopped):
                    fork.run_later(self.state, fid, runner=FakeWindow(click))
                job = self.saved(fid)
                job.pop('seal', None)
                if damage == 'labels':
                    job['show']['card']['choices'].reverse()
                elif damage == 'project':
                    job['project'] = 'Maple'
                elif damage == 'order':
                    job['order'].reverse()
                elif damage == 'bad seal':
                    job['seal'] = None
                self.save(fid, job)

                state = State(self.state.root)
                self.assertEqual(fork.waiting_list(state), [], 'Resolve a recorded click before listing older waiting cards.')
                if damage:
                    self.asks_again(fid, clicked=True)
                    continue
                answer, = fork.take_later(state, [fid])
                self.assertEqual((answer.get('pick'), answer['chosen'], answer.get('note')),
                                 (expected, pos, 'Keep the headings'), 'Recover the recorded comparison choice across an update.')
                again, = fork.take_later(State(state.root), [fid])
                self.assertEqual(again, dict(answer, again=True), 'Publish the saved choice once and reuse it on retry.')
                self.assertEqual(len([r for r in state.read_jsonl(fork.FORKS) if r.get('fork_id') == fid]), 1,
                                 'Publish the recorded choice without recording a second click.')

    def test_a_file_with_no_card_in_it_is_closed_once_and_stays_closed(self):
        whole = self.file(self.card()).read_bytes()
        files = {'empty': b'', 'blank': b' \n', 'null': b'null', 'a list': b'[]', 'no fields': b'{}', 'a number': b'0',
                 'a flag': b'true', 'a word': b'"Approve"', 'an order': b'[0, 1]', 'half a card': whole[:len(whole) // 2],
                 'not text': b'\xff\xfe\x00', 'nested too deep': b'[' * 200000, 'a wrong fingerprint': b'{"seal": 1}',
                 'no fingerprint': b'{"seal": null}', 'huge': b'"' + b'a' * 5000000 + b'"'}
        for name, content in files.items():
            with self.subTest(file=name):
                fid = self.card()
                self.file(fid).write_bytes(content)
                window = FakeWindow(click_at(1, cards=2, key='return'))
                self.assertEqual(fork.run_later(State(self.state.root), fid, runner=window), 'gone')
                first = self.asks_again(fid)
                self.file(fid).write_bytes(content)      # the same damage again: nothing new is written, the answer is the same one
                self.assertEqual(fork.run_later(State(self.state.root), fid, runner=window), 'gone')
                again = self.asks_again(fid)
                self.assertEqual(window.calls, 0, 'A file with no card in it opened the window. ' + FIX)
                self.assertEqual((again['at'], again['delivered_at'], again.get('again')), (first['at'], first['delivered_at'], True))
        fid = self.card()
        self.file(fid).unlink()
        self.file(fid).mkdir()                           # a folder where the card was
        window = FakeWindow(click_at(1, cards=2, key='return'))
        self.assertEqual(fork.run_later(State(self.state.root), fid, runner=window), 'gone')
        self.assertEqual(window.calls, 0)
        self.asks_again(fid)
        fid = self.card()
        self.file(fid).unlink()                          # a card that is simply gone is not a damaged one: nothing is made up for it
        self.assertEqual(fork.run_later(State(self.state.root), fid, runner=FakeWindow(click_at(1, cards=2))), 'gone')
        status = fork.later_status(self.state, [fid])
        self.assertEqual((status['picks'], status['unknown']), ([], [fid]))

    def test_another_cards_file_under_this_id_gives_no_answer_to_either(self):
        def copied(mine, other):
            self.file(mine).write_bytes(self.file(other).read_bytes())

        def linked(mine, other):
            self.file(mine).unlink()
            self.file(mine).symlink_to(self.file(other))

        for put in (copied, linked):
            with self.subTest(how=put.__name__):
                mine, other = self.card(), self.card(project='Maple', question='Export the Maple list?')
                put(mine, other)
                window = FakeWindow(click_at(1, cards=2, key='return'))
                fork.run_later(State(self.state.root), mine, runner=window)
                self.assertEqual(window.calls, 0, "Another card's file was shown under this card's id. " + FIX)
                self.asks_again(mine)
                status = fork.later_status(self.state, [other])
                self.assertEqual((status['picks'], status['waiting']), ([], [other]), 'The other card was answered by this one. ' + FIX)
                self.assertEqual(fork.run_later(State(self.state.root), other, runner=self.reads('Hold off')), 'picked')
                held, = fork.later_status(self.state, [other])['picks']
                self.assertEqual((held['pick'], held['chosen']), ('Hold off', 0))

    def test_an_answer_already_published_stands_when_its_leftover_card_is_changed(self):
        fid = self.card()
        whole = self.saved(fid)
        self.assertEqual(fork.run_later(State(self.state.root), fid, runner=self.reads('Approve')), 'picked')
        whole['order'] = [1, 0]
        self.save(fid, whole)                            # the card is back in the queue, changed, after its answer went out
        window = FakeWindow(click_at(0, cards=2))
        self.assertEqual(fork.run_later(State(self.state.root), fid, runner=window), 'gone')
        self.assertEqual(window.calls, 0)
        answer, = fork.later_status(self.state, [fid])['picks']
        self.assertEqual((answer['pick'], answer['chosen'], answer['action']), ('Approve', 1, 'asked'))
        self.assertFalse(self.file(fid).exists())

    def test_a_file_with_no_fingerprint_is_never_a_card_whatever_it_says_it_is(self):
        def older(job):
            pass

        def renamed_kind(job):                           # no longer reads as an approval, and its buttons change places
            job['show']['card']['kind'] = 'approv'
            job['order'] = [1, 1]

        def other_kind(job):
            job['show']['card']['kind'] = job['window_moment']['card']['kind'] = 'ship'
            job['order'] = [1, 0]

        for kind in ('approve', 'ship', 'compare'):
            for change in (older, renamed_kind, other_kind):
                with self.subTest(card=kind, file=change.__name__):
                    fid = self.card(kind)
                    job = self.saved(fid, sealed=True)
                    del job['seal']
                    change(job)
                    self.save(fid, job)
                    refusal = cards.KINDS[kind][2][0]
                    fork.run_later(State(self.state.root), fid, runner=self.reads(refusal))
                    answers = fork.later_status(self.state, [fid])['picks']
                    self.assertFalse(any(a.get('pick') or a.get('chosen') is not None for a in answers),
                                     'A file with no fingerprint answered for the person: %r. %s' % (answers, FIX))
                    self.asks_again(fid)
        for name, partial in (('an order', {'order': [0, 1]}), ('an id', {'fork_id': None}), ('a stub', {'project': 'Oak', 'question': 'q'})):
            with self.subTest(file=name):
                fid = self.card()
                if 'fork_id' in partial:
                    partial = dict(partial, fork_id=fid)
                self.save(fid, partial)
                self.asks_again(fid)
                self.save(fid, dict(partial, fork_id=fid, seal=fork._seal(dict(partial, fork_id=fid))))    # its own fingerprint, still no card
                os.remove(self.state.path('later', fid + '.result.json'))
                self.asks_again(fid)

    def test_a_time_or_a_count_that_is_no_number_closes_that_card_and_spares_the_others(self):
        missing = object()
        odd = {'created': ['invalid', None, missing, True, [1], {}, float('nan'), float('inf'), 10 ** 400],
               'not_before': ['soon', True, [0], {}, float('nan'), -float('inf'), 10 ** 400],
               'reopens': ['twice', 1.5, True, [1], {}]}
        whole = self.card()
        for field, values in odd.items():
            for value in values:
                with self.subTest(field=field, value='missing' if value is missing else repr(value)):
                    fid = self.card()
                    job = self.saved(fid)
                    if value is missing:
                        del job[field]
                    else:
                        job[field] = value
                    self.save(fid, job)
                    listed = [row['fork_id'] for row in fork.waiting_list(State(self.state.root))]
                    self.assertEqual(listed, [whole], 'One damaged card hid or broke the list of the others. ' + FIX)
                    self.asks_again(fid)
        for field, value in (('created', 0), ('not_before', 0), ('not_before', None), ('reopens', 2), ('reopens', None)):
            with self.subTest(field=field, still_a_card=value):
                job = self.saved(whole)
                job[field] = value
                self.save(whole, job)
                self.assertIsNotNone(fork._later_job(State(self.state.root), whole))
        job = self.saved(whole)
        job.update(created=fork.time.time(), reopens=0)
        self.save(whole, job)
        self.assertEqual(fork.run_later(State(self.state.root), whole, runner=self.reads('Approve')), 'picked')

    def test_a_file_that_does_not_read_asks_again_whoever_reads_it_first(self):
        def resumed(state, fid):
            started = []
            fork._resume_later(state, lambda st, card: started.append(card))
            self.assertEqual(started, [])

        def counted(state, fid):
            status = fork.later_status(state)
            self.assertEqual((status['waiting'], [a['fork_id'] for a in status['arrived']]), ([], [fid]))

        def asked_by_another_session(state, fid):
            with patch.dict(os.environ, {fork.WAKE_SESSION_ENV: OTHER_SESSION}):
                status = fork.later_status(state, [fid])
            self.assertEqual((status['picks'], status['waiting'], status.get('unknown')), ([], [], [fid]))

        def toured(state, fid):
            self.assertFalse(tour._status(state, fid, None)[0])

        def opened(state, fid):
            with patch.object(window_mod, 'start_pill', lambda: None), patch.object(fork, 'spawn_later', lambda *_: self.fail('started')):
                self.assertEqual(fork.waiting_open(state), [])

        for first in (resumed, counted, asked_by_another_session, toured, opened):
            for name, cut in (('half a card', lambda raw: raw[:len(raw) // 2]), ('empty', lambda raw: b''), ('a list', lambda raw: b'[]')):
                with self.subTest(first=first.__name__, file=name):
                    fid = self.card()
                    self.file(fid).write_bytes(cut(self.file(fid).read_bytes()))
                    first(State(self.state.root), fid)
                    self.asks_again(fid)
                    os.remove(self.state.path('later', fid + '.result.json'))

    def test_resting_and_holding_keep_the_fingerprint_and_the_card_still_answers(self):
        fid = self.card(how='timed_out')
        seal = self.saved(fid, sealed=True)['seal']
        for unanswered, outcome in (({'timed_out': True}, 'held'), ({'later': True}, 'rested'), ({'away': True}, 'held')):
            self.assertEqual(fork.run_later(State(self.state.root), fid, runner=FakeWindow(unanswered)), outcome)
            job = self.saved(fid)
            self.assertEqual((job['seal'], fork._seal(job)), (seal, seal), 'A wait changed what the fingerprint covers. ' + FIX)
        started = []                                     # a click on the pill: its rest ends now, the file is written again
        with patch.object(window_mod, 'start_pill', lambda: None), patch.object(fork, 'spawn_later', lambda state, fid: started.append(fid)):
            fork.waiting_open(State(self.state.root))
        job = self.saved(fid)
        self.assertEqual((started, job['seal'], job['not_before']), ([fid], seal, 0))
        self.assertEqual(fork.run_later(State(self.state.root), fid, runner=self.reads('Approve')), 'picked')
        approved, = fork.later_status(self.state, [fid])['picks']
        self.assertEqual((approved['pick'], approved['chosen'], approved['guess'], approved['change']), ('Approve', 1, None, True))

    def test_a_file_with_no_card_does_not_stop_the_cards_behind_it_from_coming_back(self):
        first, second = sorted([self.card(), self.card()])
        self.file(first).write_bytes(b'[]')
        started = []
        fork._resume_later(self.state, lambda state, fid: started.append(fid))
        self.assertEqual(started, [second],
                         'A waiting file that is not a card stopped the others, or got a step of its own. In fork._resume_later '
                         'read each card through fork._later_job: it closes that file and the loop goes on.')
        self.asks_again(first)
        self.assertTrue(os.path.exists(self.file(second)))
