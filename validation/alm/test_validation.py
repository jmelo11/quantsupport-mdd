"""Negative controls on the evidence procedure, separate from engine and financial tests."""

import csv
import json
import shutil
import tempfile
import unittest
from math import inf, nan
from pathlib import Path

from benchmarks import reset_reference
from run import STORE, compare, csv_text, decision, verify, write_json


class DecisionTests(unittest.TestCase):
    def test_limit_is_inclusive_and_applied_before_rounding(self):
        for observed in (0.75, 1.25):
            row = decision("A03", 23, "Income", "EUR", 1.0, 0.25, observed)
            self.assertEqual(row["result"], "PASS")
            self.assertEqual(row["signed_error"], observed - 1.0)
        row = decision("A03", 23, "Income", "EUR", 1.0, 1e-10, 1.0 + 1e-9)
        self.assertEqual(row["result"], "FAIL")

    def test_zero_and_negative_references_do_not_hide_losses(self):
        row = decision("A05", 23, "Delta", "EUR", 0.0, 0, 0.01)
        self.assertEqual((row["result"], row["relative_error"]), ("FAIL", "NA"))
        loss = decision("D01", 28, "Rate risk", "EUR/bp", -2, 0, -3)
        self.assertEqual((loss["signed_error"], loss["relative_error"]), (-1, 0.5))

    def test_rejects_nonfinite_arithmetic_or_negative_limits(self):
        for reference, limit, observed in [(nan, 0, 1), (0, inf, 1), (0, -1, 1), (-1e308, 1, 1e308)]:
            with self.assertRaises(ValueError):
                decision("B01", 24, "Gap", "EUR", reference, limit, observed)

    def test_exact_and_euler_references_agree_only_in_the_degenerate_controls(self):
        for reversion, volatility in [(0, 0.01), (0.03, 0)]:
            self.assertEqual(reset_reference(reversion, volatility, True),
                             reset_reference(reversion, volatility, False))
        _, discrete = reset_reference(0.03, 0.01, True)
        _, continuous = reset_reference(0.03, 0.01, False)
        self.assertGreater(discrete - continuous, 2)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.copy = shutil.copytree(STORE, Path(temporary.name) / "evidence")

    def decisions(self):
        rows, _ = compare(self.copy)
        return {row["id"]: row for row in rows}

    def test_an_outlying_scramble_cannot_be_averaged_away(self):
        file = self.copy / "measurements.json"
        raw = json.loads(file.read_text())
        raw["reset"]["65536"]["307"]["I06"] += 4.0
        write_json(file, raw)
        row = self.decisions()["I06"]
        self.assertEqual(row["result"], "FAIL")
        self.assertGreater(row["absolute_error"], 3.9)

    def test_architecture_check_detects_renames_and_changed_column_order(self):
        file = self.copy / "architecture.json"
        layers = json.loads(file.read_text())
        columns = layers["data_frame_columns"]
        columns[0], columns[1] = columns[1], columns[0]
        columns[2][0] = "incorrect_heading"
        write_json(file, layers)
        self.assertEqual(self.decisions()["H03"]["observed"], 3)

    def test_a_missing_test_is_not_a_passing_run(self):
        file = self.copy / "test-map.csv"
        file.write_text("\n".join(file.read_text().splitlines()[:-1]) + "\n")
        with self.assertRaises(AssertionError):
            self.decisions()

    def test_changed_path_amount_is_detected_before_and_after_aggregation(self):
        file = self.copy / "study/scenarios.csv"
        with file.open(newline="") as stream:
            paths = list(csv.DictReader(stream))
        paths[0]["nii_3M"] = float(paths[0]["nii_3M"]) + 512
        file.write_text(csv_text(paths))
        with self.assertRaisesRegex(AssertionError, "scenarios.csv"):
            verify(self.copy)
        rows = self.decisions()
        self.assertEqual(rows["E01"]["result"], "FAIL")
        self.assertAlmostEqual(rows["E01"]["signed_error"], -1.0, places=8)
        self.assertEqual(rows["E05"]["result"], "PASS")

    def test_the_notebook_must_match_the_fresh_report(self):
        file = self.copy / "measurements.json"
        raw = json.loads(file.read_text())
        raw["stdout_sha256"]["notebook"] = "0" * 64
        write_json(file, raw)
        self.assertEqual(self.decisions()["H06"]["result"], "FAIL")

    def test_bad_quote_decision_does_not_pass_on_the_strength_of_the_text(self):
        file = self.copy / "study/quote_grid.csv"
        with file.open(newline="") as stream:
            quotes = list(csv.DictReader(stream))
        quotes[0]["miss_pct"] = 31
        file.write_text(csv_text(quotes))
        with self.assertRaisesRegex(AssertionError, "Decision disagrees"):
            self.decisions()


if __name__ == "__main__":
    unittest.main()
