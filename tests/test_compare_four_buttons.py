import html
import json
import subprocess

from tests.support import HermeticCase


# Read button identities from the rendered markup and exercise the real click handler.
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
  const window = {__ghostSpy: []};
  const document = {getElementById: () => root, fonts: {ready: new Promise(() => {})}};
  vm.runInNewContext(script, {
    window, document, performance, URLSearchParams, screen: {availHeight: 900},
    CSS: {supports: () => false}, location: {search: '?still&theme=dark'},
    addEventListener() {}, setInterval() {}
  });
  return {root, posts: window.__ghostSpy};
}
const buttons = load().root.innerHTML.matchAll(/<[^>]*\bdata-choice="(\d+)"[^>]*>[\s\S]*?<span class="lbl">([^<]*)<\/span>/g);
const rows = [];
for (const [markup, choice, label] of buttons) {
  const {root, posts} = load();
  const button = {dataset: {choice}};
  root.click({target: {closest: s => s === '[data-choice]' ? button : null}});
  const classes = markup.match(/class="([^"]*)"/)[1].split(/\s+/);
  const cap = markup.match(/<span class="cap">([^<]*)<\/span>/);
  rows.push([label, classes.includes('on'), cap ? cap[1] : '', posts.filter(m => m.type === 'answer')]);
}
console.log(JSON.stringify(rows));
"""


class TestCompareButtons(HermeticCase):
    def test_four_choices_keep_their_own_click_targets_and_only_the_last_has_enter(self):
        from ghost import cards

        card = cards.build('compare', 'Which version?', 'demo', choices=' Keep , ,Revise, A & B, Use <new> ')
        card['details']['after'] = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=='
        spec = cards.window_card(card, [0, 1, 2, 3], guess=1)
        raw = subprocess.check_output(['node', '-e', PAGE], input=spec['html'], text=True, timeout=10)
        rows = [(html.unescape(label), active, html.unescape(cap), [cards.answer(a, card)['pick'] for a in answers])
                for label, active, cap, answers in json.loads(raw)]
        self.assertEqual(rows, [
            ('Keep', False, '', ['Keep']),
            ('Revise', False, '', ['Revise']),
            ('A & B', False, '', ['A & B']),
            ('Use <new>', True, '⏎', ['Use <new>']),
        ], 'Each Compare button must send its own label. Only the last button should look actionable and show Enter.')
