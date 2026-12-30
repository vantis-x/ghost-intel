import unittest
from ghost import memory

class Carry(unittest.TestCase):
    def test_short(self):
        name = "京都"
        line = memory.new_line("P1", "Keep the 京都 launch date of May 12 in the header.", "layout", "header", 1)
        line.pop("general")
        self.assertFalse(memory.looks_general(line, memory.safe_name(name), [name]), "Exclude the full name even when short")
