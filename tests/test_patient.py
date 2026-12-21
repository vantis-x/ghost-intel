"""Lane 21f: the one helper every fixed wait in the tests goes through (tests/support.py patient). A quiet machine waits exactly
as before (factor 1); a busy one waits longer, in step with its load, up to 8 times; GHOST_TEST_SLOW sets it by hand."""
import os, unittest
from unittest import mock

from tests import support


class TestPatient(unittest.TestCase):
    def factor(self, load, cpus=18, override=""):
        with mock.patch.object(os, "getloadavg", lambda: (load, load, load)), mock.patch.object(os, "cpu_count", lambda: cpus), \
                mock.patch.object(support, "_SLOW_OVERRIDE", override):
            return support.patient_factor(), support.patient(2), support.patient_list("4,0.3,0")

    def test_a_quiet_machine_waits_exactly_as_before(self):
        for load in (0.0, 2.5, 12.0, 18.0):
            self.assertEqual(self.factor(load), (1.0, 2, "4,0.3,0"), load)

    def test_a_busy_machine_waits_in_step_with_its_load(self):
        self.assertEqual(self.factor(27.0), (1.5, 3.0, "6,0.45,0"))
        self.assertEqual(self.factor(54.0)[0], 3.0)

    def test_the_stretch_is_capped(self):
        self.assertEqual(self.factor(1000.0)[0], support.SLOW_CAP)
        self.assertEqual(support.SLOW_CAP, 8.0)

    def test_ghost_test_slow_sets_it_by_hand_within_the_same_floor_and_cap(self):
        self.assertEqual(self.factor(100.0, override="1")[0], 1.0)
        self.assertEqual(self.factor(0.0, override="2.5")[0], 2.5)
        self.assertEqual(self.factor(0.0, override="0.2")[0], 1.0)
        self.assertEqual(self.factor(0.0, override="99")[0], 8.0)
        self.assertEqual(self.factor(27.0, override="junk")[0], 1.5)

    def test_no_load_reading_means_no_stretch(self):
        def broken():
            raise OSError("no load average here")
        with mock.patch.object(os, "getloadavg", broken), mock.patch.object(support, "_SLOW_OVERRIDE", ""):
            self.assertEqual(support.patient_factor(), 1.0)


if __name__ == "__main__":
    unittest.main()
