import unittest
from unittest.mock import MagicMock, patch
from ghost import cards, fork


class WaitingCardTest(unittest.TestCase):
    def setUp(self):
        self.files = {}
        self.state = MagicMock()
        self.state.read_json.side_effect = self.files.get
        self.state.write_json.side_effect = self.files.__setitem__
        self.state.read_jsonl.return_value = []
        self.state.path.side_effect = lambda rel: rel
        for p in (patch('os.path.lexists', self.files.__contains__),
                  patch('os.remove', lambda key: self.files.pop(key, None)),
                  patch.object(fork, '_waiting_changed')):
            p.start()
            self.addCleanup(p.stop)

    def test_old_approval(self):
        card = cards.build('approve', 'Export?', 'Oak', what='Export list')
        page = cards.window_card(card, [0, 1])
        self.assertEqual(page['choices'][0]['label'], 'Hold off')
        with patch.object(fork, '_asking_session', return_value=None):
            fork._go_away({'later': True}, {'card': page}, [0, 1], lambda: None,
                          {'question': 'Export?'}, {'card': 'approve'}, {}, card['choices'],
                          2, 'Oak', 'a', self.state, {'card': card}, None)
        job = self.files['later/a.json']
        job.pop('seal', None)
        job['show']['card']['kind'] = 'approv'
        job['order'] = [1, 1]
        with patch.object(fork, '_later_lock', return_value=42), patch('os.close'), \
                patch.object(fork, '_run_window', return_value={'chosen': 0}), \
                patch.object(fork, '_append_fork'), patch.object(fork.learn_mod, 'quick'):
            fork.run_later(self.state, 'a', runner=MagicMock(), spawner=MagicMock())
        result = self.files['later/a.result.json']
        self.assertEqual((result['action'], result.get('pick')), ('unanswered', None),
                         'Reject an unverified approval when its saved kind disagrees with its page.')


if __name__ == '__main__':
    unittest.main()
