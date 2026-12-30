import unittest
from ghost import memory

class Project(unittest.TestCase):
    def test_edge_tab(self):
        self.assertFalse(memory.same_project("Pine\t","Pine"), "Preserve edge tabs in project keys")
