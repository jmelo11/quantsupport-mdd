"""Regression tests for the evidence and decision rule, separate from financial tests."""

import unittest
from math import inf, nan

from run import Register, measure


class ComparisonTests(unittest.TestCase):
    def test_limit_is_inclusive_in_either_direction(self):
        for observed in (0.75, 1.25):
            row = measure("Boundary", "USD", 1, observed, 0.25)
            self.assertEqual(row["result"], "PASS")
            self.assertEqual(row["signed_error"], observed - 1)
            self.assertEqual(row["absolute_error"], 0.25)

    def test_precision_is_not_the_printed_value(self):
        self.assertEqual(
            measure("Same displayed value", "USD", 1, 1 + 1e-10, 1e-11)["result"], "FAIL"
        )
        self.assertEqual(measure("Failed rejection", "flag", 1, 0, 0)["result"], "FAIL")

    def test_invalid_inputs_cannot_pass(self):
        for values in [(nan, 1, 1), (1, inf, 1), (1, 0, -1), (1, 2, nan), (1e308, -1e308, 1e308)]:
            with self.assertRaises(ValueError):
                measure("Invalid sample", "USD", *values)

    def test_no_silent_omissions(self):
        with self.assertRaisesRegex(ValueError, "Missing test IDs"):
            Register().export({})

    def test_label_changes_require_review(self):
        with self.assertRaisesRegex(ValueError, "Classification needs review"):
            Register().add(
                "01", "Changed", "Inputs", "Explanation", [("Unreviewed case", "USD", 1, 1, 0)]
            )


if __name__ == "__main__":
    unittest.main()
