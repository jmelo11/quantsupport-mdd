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

    def test_known_zero_and_projection_only_income_cannot_be_interchanged(self):
        file = self.copy / "market-review.json"
        raw = json.loads(file.read_text())
        zero, projected = raw["coupons"][7], raw["coupons"][10]
        self.assertEqual(zero["stored"], 0.0)
        self.assertTrue(zero["anchor"])
        self.assertFalse(projected["anchor"])
        zero["pricer"], projected["alm"] = projected["alm"], zero["pricer"]
        write_json(file, raw)
        rows = self.decisions()
        for key in ("M08", "M11"):
            self.assertEqual(rows[key]["result"], "FAIL")
        self.assertEqual(rows["M07"]["result"], "PASS")

    def test_future_publication_cannot_enter_either_consumer(self):
        file = self.copy / "market-review.json"
        raw = json.loads(file.read_text())
        future = raw["coupons"][14]
        self.assertEqual(future["fixing"], "2026-01-16")
        for key in ("pricer", "alm", "income"):
            future[key] = raw["principal"] * future["stored"] * 365 / 360
        write_json(file, raw)
        self.assertEqual(self.decisions()["M15"]["result"], "FAIL")

    def test_an_incorrect_slope_fails_even_when_coupon_amounts_are_correct(self):
        file = self.copy / "market-review.json"
        raw = json.loads(file.read_text())
        raw["coupons"][6]["gradient"] = 0.0
        raw["coupons"][8]["up"][0] += 0.01
        write_json(file, raw)
        rows = self.decisions()
        for key in ("M24", "M26"):
            self.assertEqual(rows[key]["result"], "FAIL")
        for key in ("M07", "M09"):
            self.assertEqual(rows[key]["result"], "PASS")

    def test_opposite_path_errors_cannot_hide_behind_the_mean(self):
        file = self.copy / "market-review.json"
        raw = json.loads(file.read_text())
        panel = raw["calendars"][1]
        panel["interim"]["benchmarks"][0] += 0.0001
        panel["observed"]["income"][0] -= 20
        panel["observed"]["income"][1] += 20
        write_json(file, raw)
        rows = self.decisions()
        for key in ("M41", "M44"):
            self.assertEqual(rows[key]["result"], "FAIL")
        for key in ("M42", "M43"):
            self.assertEqual(rows[key]["result"], "PASS")

    def test_both_policy_merge_orders_must_reproduce_the_approval_threshold(self):
        file = self.copy / "calendar-decisions.csv"
        with file.open(newline="") as stream:
            paths = list(csv.DictReader(stream))
        for index, key in [(0, "base_first"), (-1, "extra_first")]:
            paths[index][key] = 1 - int(paths[index][key])
        file.write_text(csv_text(paths))
        rows = self.decisions()
        for key in ("M40", "M45"):
            self.assertEqual(rows[key]["result"], "FAIL")
            self.assertEqual(rows[key]["observed"], 1)

    def test_implementation_conventions_cover_the_adapter_and_the_core(self):
        file = self.copy / "architecture.json"
        layers = json.loads(file.read_text())
        layers["module_implementations"].append("python/src/alm/mod.rs")
        layers["ambiguous_imports"].append("rust/src/alm/models/funding.rs")
        layers["exposed_fields"].append("python/src/alm/simulation.rs")
        layers["restricted_visibility"].append("rust/src/alm/position.rs")
        write_json(file, layers)
        rows = self.decisions()
        for key in ("H04", "H09", "H10", "H11"):
            self.assertEqual(rows[key]["result"], "FAIL")

    def test_a_missing_test_is_not_a_passing_run(self):
        file = self.copy / "test-map.csv"
        file.write_text("\n".join(file.read_text().splitlines()[:-1]) + "\n")
        with self.assertRaises(AssertionError):
            self.decisions()

    def test_changed_path_amount_is_detected_before_and_after_aggregation(self):
        file = self.copy / "study/scenarios.csv"
        with file.open(newline="") as stream:
            paths = list(csv.DictReader(stream))
        paths[0]["nii_plan"] = float(paths[0]["nii_plan"]) + len(paths)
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

    def test_binding_pricing_imports_are_checked_separately_from_rust(self):
        file = self.copy / "architecture.json"
        layers = json.loads(file.read_text())
        layers["pricing_to_alm"].append("src/pricing/context.rs")
        write_json(file, layers)
        rows = self.decisions()
        self.assertEqual(rows["H07"]["result"], "FAIL")
        self.assertEqual(rows["H02"]["result"], "PASS")

    def test_a_single_registration_order_can_fail_the_candidate(self):
        file = self.copy / "registration-order.csv"
        with file.open(newline="") as stream:
            observations = list(csv.DictReader(stream))
        observations[-1]["lending_eur"] = 100_000
        file.write_text(csv_text(observations))
        rows = self.decisions()
        self.assertEqual(rows["J01"]["result"], "PASS")
        self.assertEqual(rows["J02"]["result"], "FAIL")
        self.assertEqual(rows["J02"]["absolute_error"], 50_000)

    def test_duplicate_order_cannot_replace_a_missing_permutation(self):
        file = self.copy / "registration-order.csv"
        rows = file.read_text().splitlines()
        rows[-1] = rows[-2]
        file.write_text("\n".join(rows) + "\n")
        with self.assertRaises(AssertionError):
            self.decisions()

    def test_one_interim_cone_value_is_checked_even_if_terminal_nii_is_right(self):
        file = self.copy / "study/nii_cone.csv"
        with file.open(newline="") as stream:
            observations = list(csv.DictReader(stream))
        observations[4]["P25"] = float(observations[4]["P25"]) + 1
        file.write_text(csv_text(observations))
        rows = self.decisions()
        self.assertEqual(rows["K02"]["result"], "FAIL")
        self.assertEqual(rows["K03"]["result"], "PASS")

    def test_altered_prepayment_and_maturity_bucket_are_detected(self):
        for name, column in [("production", "prepaid"), ("repricing_mortgages", "≤1m"),
                             ("funding_mortgages", "1–3m")]:
            file = self.copy / "study" / f"{name}.csv"
            with file.open(newline="") as stream:
                values = list(csv.DictReader(stream))
            values[3][column] = float(values[3][column]) + 0.1
            file.write_text(csv_text(values))
        rows = self.decisions()
        for key in ("K06", "K09", "K10"):
            self.assertEqual(rows[key]["result"], "FAIL")
        self.assertEqual(rows["K05"]["result"], "PASS")

    def test_a_one_cent_change_in_the_printed_rust_mean_fails(self):
        file = self.copy / "rust-study.txt"
        file.write_text(file.read_text().replace("122162.90", "122162.91", 1))
        rows = self.decisions()
        self.assertEqual(rows["L01"]["result"], "FAIL")
        self.assertEqual(rows["L05"]["result"], "PASS")

    def test_matching_outputs_do_not_hide_different_notebook_source(self):
        file = self.copy / "measurements.json"
        raw = json.loads(file.read_text())
        raw["study_source_sha256"]["notebook"] = "0" * 64
        write_json(file, raw)
        rows = self.decisions()
        self.assertEqual(rows["H08"]["result"], "FAIL")
        self.assertEqual(rows["H06"]["result"], "PASS")

    def test_a_basis_point_label_on_a_cpr_percentage_point_is_rejected(self):
        file = self.copy / "study/sensitivities.csv"
        with file.open(newline="") as stream:
            impacts = list(csv.DictReader(stream))
        next(row for row in impacts if row["parameter"] == "cpr_shift")["shock"] = "+1 bp"
        file.write_text(csv_text(impacts))
        with self.assertRaisesRegex(AssertionError, "Wrong displayed shock for cpr_shift"):
            self.decisions()

    def test_one_sided_moves_must_recover_the_reported_central_difference(self):
        file = self.copy / "study/sensitivities.csv"
        with file.open(newline="") as stream:
            impacts = list(csv.DictReader(stream))
        impacts[0]["down_EUR"] = float(impacts[0]["down_EUR"]) + 0.5
        file.write_text(csv_text(impacts))
        with self.assertRaisesRegex(AssertionError, "Inconsistent moves for benchmark_shift"):
            self.decisions()

    def test_bad_rate_stress_decision_is_detected(self):
        file = self.copy / "study/stresses.csv"
        with file.open(newline="") as stream:
            cases = list(csv.DictReader(stream))
        cases[-1]["clears_floor"] = str(1 - int(cases[-1]["clears_floor"]))
        file.write_text(csv_text(cases))
        with self.assertRaisesRegex(AssertionError, "Decision disagrees"):
            self.decisions()

    def test_one_bad_mortgage_allocation_is_not_averaged_away(self):
        file = self.copy / "study/production.csv"
        with file.open(newline="") as stream:
            months = list(csv.DictReader(stream))
        months[2]["allocation_error"] = 1e-4
        file.write_text(csv_text(months))
        rows = self.decisions()
        self.assertEqual(rows["K08"]["result"], "FAIL")
        self.assertEqual(rows["K07"]["result"], "PASS")

    def test_a_switch_on_the_opening_date_belongs_to_the_indexed_book(self):
        # Alter both reports consistently. A check of total switches alone would pass.
        file = self.copy / "study/controls.csv"
        with file.open(newline="") as stream:
            (counts,) = csv.DictReader(stream)
        counts["already_indexed"], counts["conversions"] = 15, 15
        file.write_text(csv_text([counts]))
        report = self.copy / "rust-study.txt"
        report.write_text(report.read_text().replace("16 mixed mortgages", "15 mixed mortgages")
                          .replace("14 fixed-to-floating", "15 fixed-to-floating"))
        rows = self.decisions()
        self.assertEqual(rows["K16"]["result"], "FAIL")
        self.assertEqual(rows["K17"]["result"], "PASS")

    def test_a_wrong_year_end_funding_increment_is_detected(self):
        file = self.copy / "study/controls.csv"
        with file.open(newline="") as stream:
            (totals,) = csv.DictReader(stream)
        totals["extra_debt"] = float(totals["extra_debt"]) + 0.01
        file.write_text(csv_text([totals]))
        rows = self.decisions()
        self.assertEqual(rows["K17"]["result"], "FAIL")
        self.assertEqual(rows["E01"]["result"], "PASS")

    def test_bad_funding_rate_or_liquidity_premium_cannot_hide_behind_total_nii(self):
        file = self.copy / "study/rates.csv"
        with file.open(newline="") as stream:
            rates = list(csv.DictReader(stream))
        rates[4]["funding_Existing"] = float(rates[4]["funding_Existing"]) + 0.0001
        rates[-1]["lp_New"] = float(rates[-1]["lp_New"]) + 0.0001
        file.write_text(csv_text(rates))
        rows = self.decisions()
        self.assertEqual(rows["K13"]["result"], "FAIL")
        self.assertEqual(rows["K14"]["result"], "FAIL")
        self.assertEqual(rows["K12"]["result"], "PASS")

    def test_one_wrong_published_fixing_changes_the_opening_map_and_month_one_income(self):
        file = self.copy / "study/market.json"
        market = json.loads(file.read_text())
        market["fixings"]["2026-01-15"] += 0.005
        write_json(file, market)
        rows = self.decisions()
        for key in ("K20", "K21", "K22"):
            self.assertEqual(rows[key]["result"], "FAIL")
        self.assertEqual(rows["K19"]["result"], "PASS")

    def test_a_missing_exact_maturity_is_detected_before_reconciling_balances(self):
        file = self.copy / "study/matching.csv"
        with file.open(newline="") as stream:
            observations = list(csv.DictReader(stream))
        observations[1]["observations"] = int(observations[1]["observations"]) - 1
        file.write_text(csv_text(observations))
        with self.assertRaises(AssertionError):
            self.decisions()

    def test_one_unbalanced_maturity_fails_despite_a_balanced_bucket(self):
        file = self.copy / "study/matching.csv"
        with file.open(newline="") as stream:
            observations = list(csv.DictReader(stream))
        observations[1]["max_funding"] = 0.01
        observations[8]["max_repricing"] = 0.01
        file.write_text(csv_text(observations))
        rows = self.decisions()
        for key in ("K23", "K24"):
            self.assertEqual(rows[key]["result"], "FAIL")
        for key in ("K09", "K10", "K11"):
            self.assertEqual(rows[key]["result"], "PASS")

    def test_benchmark_retiming_is_checked_separately_from_combined_interest(self):
        file = self.copy / "study/monthly_book.csv"
        with file.open(newline="") as stream:
            amounts = list(csv.DictReader(stream))
        amounts[1]["plan_adjustment"] = float(amounts[1]["plan_adjustment"]) + 0.01
        file.write_text(csv_text(amounts))
        rows = self.decisions()
        self.assertEqual(rows["K18"]["result"], "FAIL")
        self.assertEqual(rows["K03"]["result"], "PASS")

    def test_one_incorrect_net_map_is_checked_after_matching(self):
        file = self.copy / "rust-study.txt"
        file.write_text(file.read_text().replace("Net funding          0.000", "Net funding          0.001", 1))
        rows = self.decisions()
        self.assertEqual(rows["L11"]["result"], "PASS")
        self.assertEqual(rows["L12"]["result"], "FAIL")

    def test_a_published_rate_cannot_be_substituted_for_the_april_reset(self):
        file = self.copy / "study/controls.csv"
        with file.open(newline="") as stream:
            (totals,) = csv.DictReader(stream)
        totals["april_reset"] = totals["opening_reset"]
        file.write_text(csv_text([totals]))
        self.assertEqual(self.decisions()["L13"]["result"], "FAIL")

    def test_selected_path_gap_is_compared_to_the_matching_python_path(self):
        file = self.copy / "rust-study.txt"
        file.write_text(file.read_text().replace("0.883   1.326", "0.885   1.326", 1))
        rows = self.decisions()
        self.assertEqual(rows["L09"]["result"], "FAIL")
        self.assertEqual(rows["L10"]["result"], "PASS")


if __name__ == "__main__":
    unittest.main()
