import base64
import os
from pathlib import Path
from unittest import mock

from ghost import fork
from tests.test_cards import CardBase, Capture
from tests.test_lane_22b import solid


class TestSavedPixels(CardBase):
    def test_compare_the_picture_last_shown_when_only_the_stylesheet_changes(self):
        folder = Path(self.tmp)
        page = folder / 'index.html'
        style = folder / 'theme.css'
        page.write_text('<html><head><link rel="stylesheet" href="theme.css"></head><body>Review</body></html>', encoding='utf-8')
        colors = {'red': (220, 20, 30), 'blue': (15, 65, 210), 'green': (20, 190, 65)}
        explicit = solid(str(folder / 'builder.png'), (180, 40, 190))

        def draw(where, tmp, name, section=None):
            if not str(where).endswith('.html'):
                return where
            color = style.read_text(encoding='utf-8').split(':')[1].strip(' ;}')
            return solid(os.path.join(tmp, name + '.png'), colors[color])

        def show(color, before=None):
            style.write_text('body {background: ' + color + ';}', encoding='utf-8')
            window = Capture({'chosen': 0, 'ms_to_pick': 400, 'signals': {}})
            fork.loopback('shop', 'Review the colors', self.state, str(page), before=before,
                          item='colors', build='b1', runner=window)
            return window.moments[-1]['card']['details']

        with mock.patch.object(fork, '_as_picture', side_effect=draw), mock.patch.object(fork.see_mod, 'motion', return_value=None):
            first = show('red')
            self.assertFalse(first.get('before'))
            self.assertRegex(first.get('before_note', '').lower(), r'no before|no earlier|no previous')
            second = show('blue', before=explicit)
            self.assertEqual(base64.b64decode(second['before'].split(',', 1)[1]), Path(explicit).read_bytes(),
                             'The picture supplied by the builder must win over the saved page')
            self.assertNotEqual(first['after'], second['after'])
            third = show('green')

        self.assertNotEqual(second['after'], third['after'], 'The stylesheet changed the displayed picture')
        self.assertEqual(third.get('before'), second['after'],
                         'The last blue picture must survive a stylesheet edit even when the HTML stays identical')
        self.assertNotEqual(third['before'], third['after'])
