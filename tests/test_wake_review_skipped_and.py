import unittest
from unittest.mock import patch
from ghost import wake


class SkippedAsk(unittest.TestCase):
    def test_skipped_ask_does_not_add_a_logged_card_to_the_wait(self):
        cmd = 'false && ghost-fork ask --project Fern --question Title --options a.html b.html; cat fern.log'
        with patch.object(wake, '_owner', return_value=None), patch.object(wake, '_card_project', return_value='Fern'), patch.object(wake, 'status', return_value='ready'):
            ids = wake._takes('fixture', 'reader', wake.card_projects(cmd), [('away', 'f1-logged')], recorded=False)
        self.assertEqual(ids, [], 'Exclude the skipped ask before assigning the logged card to a waiter')


if __name__ == '__main__':
    unittest.main()