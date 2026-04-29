import unittest

from cpp_grader.compare import compare_output


class CompareOutputTests(unittest.TestCase):
    def test_trim_compare_ignores_outer_whitespace(self):
        passed, _ = compare_output("  3\n", "3", "trim")
        self.assertTrue(passed)

    def test_float_compare_uses_tolerance(self):
        passed, _ = compare_output("3.14159", "3.1416", "float", tolerance=0.001)
        self.assertTrue(passed)


if __name__ == "__main__":
    unittest.main()
