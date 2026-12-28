import unittest
from ghost import intent


class CurrentHome(unittest.TestCase):
    def test_different_working_directory_cannot_replace_a_verified_home(self):
        home = intent.here("tests")
        elsewhere = intent.here("ghost")
        self.assertNotEqual(home, elsewhere)
        where = intent._place(elsewhere, "cedar", {"cedar": home})
        self.assertNotEqual(where, elsewhere,
                            "Keep the verified home or skip when the command runs in an unrelated directory.")


if __name__ == "__main__":
    unittest.main()