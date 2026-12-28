"""A medium word card (compare, loop-back, review) takes 2 to 4 choices: each one is a button, and Enter answers one that is drawn."""
import html
import json
import os
import re
import struct
import subprocess

from tests.support import REPO, HermeticCase, patient
from tests.test_card_window import WindowCase


# The card page runs with a stand-in document; the buttons are read from what it drew, and the keys and clicks go to its own handlers.
PAGE = r"""
const vm = require('node:vm');
const page = require('node:fs').readFileSync(0, 'utf8');
const script = page.slice(page.indexOf('<script>') + 8, page.lastIndexOf('</script>'));
function load() {
  const root = {
    addEventListener(type, fn) { this[type] = fn; },
    querySelector: () => null, querySelectorAll: () => [],
    firstElementChild: {classList: {add() {}, remove() {}}}
  };
  const window = {__ghostSpy: []}, keys = {};
  const document = {getElementById: () => root, fonts: {ready: new Promise(() => {})}};
  vm.runInNewContext(script, {
    window, document, performance, URLSearchParams, screen: {availHeight: 900},
    CSS: {supports: () => false}, location: {search: '?still&theme=dark'},
    addEventListener(type, fn) { keys[type] = fn; }, setInterval() {}
  });
  const answers = () => window.__ghostSpy.filter(m => m.type === 'answer').map(m => m.chosen);
  return {root, answers, enter: () => keys.keydown({key: 'Enter', target: null, preventDefault() {}, stopPropagation() {}})};
}
const drawn = load().root.innerHTML;
const buttons = [];
for (const [markup, choice, label] of drawn.matchAll(/<div class="btn[^>]*\bdata-choice="(\d+)"[^>]*>[\s\S]*?<span class="lbl">([^<]*)<\/span>/g)) {
  const {root, answers} = load();
  const button = {dataset: {choice}};
  root.click({target: {closest: s => s === '[data-choice]' ? button : null}});
  const cap = markup.match(/<span class="cap">([^<]*)<\/span>/);
  buttons.push({label, on: markup.match(/class="([^"]*)"/)[1].split(/\s+/).includes('on'), cap: cap ? cap[1] : '', click: answers()});
}
const once = load(); once.enter();
const twice = load(); twice.enter(); twice.enter();
console.log(JSON.stringify({buttons, enter: once.answers(), twice: twice.answers(),
                            later: drawn.includes('data-later'), also: drawn.includes('data-also')}));
"""

KINDS = ('compare', 'loopback', 'review')
ODD = ['Keep ' + 'very ' * 60 + 'long', 'A & B "quoted" <b>', "Rock 'n' roll \u2028 \U0001F47B", 'Use\u00a0it']
HOW = ('Fix: window/card.html draws the buttons of a medium word card in wordBtns(). It must draw one button per entry of the '
       "card's choices, in order, and put the action styling and the Enter cap only on the choice Enter answers (C.action).")


class TestWordCardButtons(HermeticCase):
    def card(self, kind, labels, **more):
        from ghost import cards

        card = cards.build(kind, 'Which version?', 'demo', choices=','.join(labels) if labels else None, **more)
        return card, cards.window_card(card, list(range(len(card['choices']))))

    def drawn(self, card, spec):
        """What a person meets on the card: every button with its words, its look, and the label the agent gets for a click, Enter
        pressed once and Enter pressed twice."""
        from ghost import cards

        raw = subprocess.check_output(['node', '-e', PAGE], input=spec['html'], text=True, timeout=patient(30))
        out = json.loads(raw)
        pick = lambda chosen: [cards.answer({'chosen': c}, card)['pick'] for c in chosen]
        for b in out['buttons']:
            b.update(label=html.unescape(b['label']), cap=html.unescape(b['cap']), click=pick(b['click']))
        out.update(enter=pick(out['enter']), twice=pick(out['twice']))
        return out

    def test_every_choice_is_a_button_and_only_the_last_is_the_action(self):
        for kind in KINDS:
            for labels in (None, ['Undo', 'Apply'], ['Undo', 'Edit', 'Apply'], ['Undo', 'Edit', 'Split', 'Apply'], ODD):
                with self.subTest(kind=kind, labels=labels):
                    card, spec = self.card(kind, labels)
                    want = card['choices']
                    got = self.drawn(card, spec)
                    self.assertEqual([(b['label'], b['on'], b['cap'], b['click']) for b in got['buttons']],
                                     [(l, l == want[-1], '⏎' if l == want[-1] else '', [l]) for l in want],
                                     'A %s card with choices %r must show each choice as its own button. %s' % (kind, want, HOW))
                    self.assertTrue(got['later'], 'The Later button must stay on a %s card. %s' % (kind, HOW))
                    self.assertEqual(got['also'], kind == 'loopback',
                                     '"Looks good, and also" belongs on the loop-back card only. ' + HOW)

    def test_enter_answers_a_choice_the_card_shows_and_only_once(self):
        for kind in KINDS:
            for n in (2, 3, 4):
                with self.subTest(kind=kind, n=n):
                    card, spec = self.card(kind, ['Undo', 'Edit', 'Split', 'Apply'][:n])
                    got = self.drawn(card, spec)
                    action = [b['label'] for b in got['buttons'] if b['on'] and b['cap'] == '⏎']
                    self.assertEqual((got['enter'], got['twice']), (action, action),
                                     'Enter on a %s card with %d choices must answer the one button drawn as the action, once. %s'
                                     % (kind, n, HOW))
                    self.assertEqual(len(action), 1, 'Exactly one button of a %s card may wear Enter. %s' % (kind, HOW))

    def test_a_review_with_notes_counts_them_on_the_action_and_keeps_the_other_words(self):
        for labels in (['Needs work', 'Send notes'], ['Needs work', 'Run again', 'Send notes'],
                       ['Needs work', 'Run again', 'Ask Sam', 'Send notes']):
            with self.subTest(labels=labels):
                card, spec = self.card('review', labels, steps='Open|Sign in', notes='Slow: the list lags #1|Typo: in the title')
                got = self.drawn(card, spec)
                self.assertEqual([(b['label'], b['on'], b['click']) for b in got['buttons']],
                                 [(l, False, [l]) for l in labels[:-1]] + [('Send 2 notes', True, ['Send notes'])],
                                 'The note count is drawn on the action only, and the agent still gets its own label. In '
                                 'window/card.html the review branch must set SHOWN[C.action], never a fixed button number.')
                self.assertEqual(got['enter'], ['Send notes'], 'Enter on a review card sends the notes. ' + HOW)


# Where the buttons of the card land in the real page (WebKit, never on screen), against the card's own edges.
FIT = """(() => {
  const win = document.querySelector('.win').getBoundingClientRect();
  const box = b => { const r = b.getBoundingClientRect(), l = b.querySelector('.lbl');
    return {choice: b.dataset.choice === undefined ? null : +b.dataset.choice, on: b.classList.contains('on'),
            left: Math.round(r.left - win.left), right: Math.round(win.right - r.right), width: Math.round(r.width),
            cut: !!l && l.scrollWidth > l.clientWidth}; };
  return JSON.stringify([...document.querySelectorAll('.macts .btn')].map(box));
})()"""


class TestWordCardButtonsFit(WindowCase):
    # a 4-choice compare card before and after the fix, drawn by card-render
    PICTURES = os.path.join(REPO, 'docs', 'pictures', 'compare-every-choice')

    def boxes(self, kind, labels):
        from ghost import cards

        card = cards.build(kind, 'Which version?', 'demo', choices=','.join(labels))
        moment = {'pick_id': 'f1', 'project': 'demo', 'question': 'q', 'card': cards.window_card(card, list(range(len(labels)))),
                  'options': [{'html': '<p>x</p>'}] * len(labels)}
        return self.card_eval(moment, '0', FIT)

    def test_every_button_stays_on_the_card_with_the_action_far_right(self):
        short = ['Undo', 'Edit', 'Split', 'Apply']
        huge = ['%s %s' % (word, 'and then some more words ' * 8) for word in ('Undo', 'Edit', 'Split', 'Apply')]
        for kind in KINDS:
            for labels in (short[1:], short, huge[1:], huge):
                with self.subTest(kind=kind, labels=[l[:12] for l in labels]):
                    boxes = self.boxes(kind, labels)
                    choices = [b for b in boxes if b['choice'] is not None]
                    self.assertEqual([b['choice'] for b in choices if not b['on']] + [b['choice'] for b in choices if b['on']],
                                     list(range(len(labels))),
                                     'Every choice of a %s card needs a button, the action last. %s' % (kind, HOW))
                    off = [b for b in boxes if b['left'] < 0 or b['right'] < 0 or b['width'] < 48]
                    self.assertEqual(off, [], 'A button of a %s card is off the card or crushed. In window/card.html the holds in '
                                     '.macts must be able to shrink (min-width:0) while the action keeps its width.' % kind)
                    action = [b for b in choices if b['on']][0]
                    self.assertTrue(all(b['right'] >= action['right'] for b in boxes),
                                    'The action of a %s card must be the button furthest right (.macts order in window/card.html).' % kind)
                    if labels[-1] == short[-1]:
                        self.assertEqual([b['choice'] for b in choices if b['cut']], [],
                                         'Short words on a %s card must be drawn whole: no button may cut them. Give the holds '
                                         'their natural width in wordBtns() (window/card.html).' % kind)

    def test_a_four_choice_compare_card_is_whole_on_a_laptop_and_on_a_phone_wide_screen(self):
        from ghost import cards

        card = cards.build('compare', 'Which version of the hero?', 'demo', choices='Undo it,Edit the copy,Try another,Looks good',
                           steps='Headline cut to 6 words|Black button')
        path = os.path.join(self.dir, 'compare.json')
        with open(path, 'w') as f:
            json.dump({'pick_id': 'f1', 'project': 'demo', 'question': 'q', 'later': True, 'options': [{'html': '<p>x</p>'}] * 4,
                       'card': cards.window_card(card, [0, 1, 2, 3], away=20)}, f)

        def pixels(png):
            with open(png, 'rb') as f:
                return struct.unpack('>II', f.read(24)[16:24])

        for w, h in ((1440, 900), (375, 812)):
            with self.subTest(width=w):
                out = os.path.join(self.dir, '%d.png' % w)
                r = subprocess.run([self.bin, 'card-render', '--moment', path, '--out', out, '--size', '%dx%d' % (w, h), '--at', '6'],
                                   capture_output=True, text=True, timeout=patient(90))
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                x, y, cw, ch = (int(v) for v in re.search(r'card (\d+) (\d+) (\d+) (\d+)', r.stdout + r.stderr).groups())
                self.assertTrue(x >= 0 and y >= 0 and x + cw <= w and y + ch <= h,
                                'the 4-choice compare card (%d wide at %d, %d tall at %d) is cut off on a %dx%d screen: its buttons '
                                'must fit the card the window places there (.macts in window/card.html)' % (cw, x, ch, y, w, h))
                drawn = pixels(out)
                for when in ('before', 'after'):
                    name = 'compare-%s-%d.png' % (when, w)
                    kept = pixels(os.path.join(self.PICTURES, name))
                    self.assertEqual(kept[0] * drawn[1], kept[1] * drawn[0],
                                     'docs/pictures/compare-every-choice/%s is not a %dx%d picture: draw it again with `ghost-window '
                                     'card-render --size %dx%d --at 6`' % (name, w, h, w, h))
