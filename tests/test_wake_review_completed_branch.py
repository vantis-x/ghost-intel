import unittest
from unittest.mock import patch
from ghost import wake


class IndependentAsk(unittest.TestCase):
    def test_unconditional_ask_after_a_completed_branch_still_wakes(self):
        cmd = 'if true; then echo ready; fi; ghost-fork ask --project Birch --question Title --options a.html b.html'
        with patch.object(wake, '_owner', return_value=None), patch.object(wake, '_card_project', return_value='Birch'), patch.object(wake, 'status', return_value='ready'):
            ids = wake._takes('fixture', 'asker', wake.card_projects(cmd), [('away', 'f1-birch')], recorded=False)
        self.assertEqual(ids, ['f1-birch'], 'Limit the conditional flag to the branch that introduced it')


if __name__ == '__main__':
    unittest.main()