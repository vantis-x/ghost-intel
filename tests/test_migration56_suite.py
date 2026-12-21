import unittest
from unittest import mock
from tests.support import HermeticCase
from ghost import llm


class MigratedSuite(HermeticCase):
    def test_existing_command_and_cache_regressions_pass_with_the_target_model(self):
        names = ['tests.test_llm.Unset', 'tests.test_llm.Custom.test_cache_keys_differ_between_unset_and_set']
        suite = unittest.TestLoader().loadTestsFromNames(names)
        result = unittest.TestResult()
        with mock.patch.object(llm, 'MODEL', 'claude-sonnet-5-6'), mock.patch.object(llm, '_CLEAN', self.tmp):
            suite.run(result)
        self.assertGreaterEqual(result.testsRun, 4, 'Expected the existing text, picture, empty setting and custom cache regressions')
        self.assertFalse(result.skipped, result.skipped)
        self.assertTrue(result.wasSuccessful(), '\n'.join(str(case) + '\n' + trace for case, trace in result.failures + result.errors))


if __name__ == '__main__':
    unittest.main()
