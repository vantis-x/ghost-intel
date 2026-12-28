import unittest
from ghost import wake


class ProjectParsing(unittest.TestCase):
    def test_project_with_computed_suffix_is_unknown(self):
        cmd = 'ghost-fork ask --project "Pine$(printf North)" --question Title --options a.html b.html'
        self.assertEqual(wake.card_projects(cmd), [None], 'Keep the substitution marked as dynamic throughout parsing')


if __name__ == '__main__':
    unittest.main()
