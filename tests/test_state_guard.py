"""The state folder guard (ghost/state.py): never inside a data/ tree, under any spelling. Temp folders only."""
import os, sys, unittest
from unittest import mock


from tests.support import REPO, HermeticCase
from ghost.state import State
import ghost.state


class TestStateNeverInsideData(HermeticCase):
    def test_the_whole_data_tree_is_blocked(self):
        for data in ghost.state.DATA_TREES:                    # this checkout's data/ (and the main checkout's, from a linked worktree)
            for p in (data, data + "/ghost_state", data + "/brain", data + "/bench/x"):
                with self.assertRaises(ValueError, msg=p):
                    State(p)
        self.assertEqual(ghost.state.DATA_TREES[0], os.path.join(REPO, "data"))


class TestDataGuardIsNotFooledByCase(HermeticCase):
    """A stand-in checkout with a data/ folder, in a temp tree: other spellings of data/ must still be refused."""

    def setUp(self):
        super().setUp()
        import ghost.state as gs
        self.gs = gs
        self.MAIN = os.path.join(os.path.realpath(self.tmp), "checkout")
        os.makedirs(os.path.join(self.MAIN, "data"))
        trees = mock.patch.object(gs, "DATA_TREES", (os.path.join(self.MAIN, "data"),))
        trees.start()
        self.addCleanup(trees.stop)
        self.made = []
        mk = mock.patch.object(gs.os, "makedirs", lambda p, *a, **k: self.made.append(p))     # nothing is ever created
        mk.start()
        self.addCleanup(mk.stop)

    def test_other_spellings_of_the_data_folder_are_refused(self):
        paths = [self.MAIN + "/DATA/ghost_state", self.MAIN + "/Data/brain/ghost_state", self.MAIN + "/data/ghost_state"]
        sysvol = "/System/Volumes/Data" + self.MAIN + "/data/ghost_state"
        if os.path.isdir(os.path.dirname(sysvol)):
            paths.append(sysvol)
        for p in paths:
            with self.subTest(p=p):
                with self.assertRaises(ValueError):
                    State(p)
        self.assertEqual(self.made, [])

    def test_a_symlink_to_a_not_yet_existing_folder_under_data_is_refused(self):
        if not os.path.isdir(self.MAIN + "/DATA"):
            self.skipTest("this file system cares about case: the walk-up case does not arise")
        link = os.path.join(self.tmp, "ghost_state")
        target = self.MAIN + "/DATA/never_made_xyz/ghost_state"
        self.assertFalse(os.path.exists(os.path.dirname(target)))
        os.symlink(target, link)
        real = os.path.realpath(link)
        self.assertTrue(self.gs._inside(link, real, self.MAIN + "/data"))     # the walk-up check itself
        with self.assertRaises(ValueError):
            State(link)
        self.assertEqual(self.made, [])

    def test_a_folder_next_to_data_is_still_fine(self):
        State(self.MAIN + "/ghost_state_elsewhere")
        State(self.MAIN + "/database/ghost_state")
        roots = (self.MAIN + "/ghost_state_elsewhere", self.MAIN + "/database/ghost_state")   # lane 36: a new root is made first, 700
        self.assertEqual(self.made, [p for r in roots for p in (r, r + "/lean", r + "/cache")])

    def test_same_folder_by_device_and_inode_in_a_temp_tree(self):
        tmp = os.path.join(self.tmp, "other")
        os.mkdir(tmp)                                                    # os.makedirs is stubbed out in this class
        os.mkdir(os.path.join(tmp, "data"))
        with mock.patch.object(self.gs, "DATA_TREES", (os.path.join(tmp, "data"),)):
            with self.assertRaises(ValueError):
                State(os.path.join(tmp, "data", "x", "ghost_state"))
            if os.path.exists(os.path.join(tmp, "DATA")):                # a file system that ignores case
                with self.assertRaises(ValueError):
                    State(os.path.join(tmp, "DATA", "x", "ghost_state"))


if __name__ == "__main__":
    unittest.main()
