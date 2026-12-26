"""Calendar, schedule, and zero-rate tests for the public Python interface.

The holiday sets are the 2026 regular weekday closures in the official tables:
https://www.nyse.com/markets/hours-calendars
https://www.frbservices.org/about/holiday-schedules
The Fed's Saturday July 4 holiday does not close Reserve Banks on Friday July 3.
"""

import math
import unittest
from datetime import date, timedelta

import quantsupport as qs

YEAR = [date(2026, 1, 1) + timedelta(days=offset) for offset in range(365)]
COMMON_US_CLOSURES = {"01-01", "01-19", "02-16", "05-25", "06-19", "09-07", "11-26", "12-25"}


class CalendarTests(unittest.TestCase):
    def assert_market_calendar(self, market, extra_closures):
        calendar = qs.Calendar.UnitedStates(market)
        expected = COMMON_US_CLOSURES | set(extra_closures)
        observed = {
            day.isoformat()[5:] for day in YEAR if day.weekday() < 5 and calendar.is_holiday(day)
        }
        self.assertSetEqual(observed, expected, calendar.name())

    def test_nyse_2026(self):
        self.assert_market_calendar(qs.UnitedStatesMarket.Nyse, {"04-03", "07-03"})

    def test_federal_reserve_2026(self):
        self.assert_market_calendar(qs.UnitedStatesMarket.FederalReserve, {"10-12", "11-11"})

    def test_sofr_new_year_control(self):
        self.assertEqual(str(qs.Calendar.UnitedStates().adjust("2026-01-01")), "2026-01-02")

    def test_brazil_holiday_list_with_weekends(self):
        calendar = qs.Calendar.Brazil()
        holidays = calendar.holiday_list("2026-01-01", "2026-01-05", True)
        self.assertEqual(list(map(str, holidays)), ["2026-01-01", "2026-01-03", "2026-01-04"])

    def test_brazil_exchange_holiday_list_without_weekends(self):
        calendar = qs.Calendar.Brazil(qs.BrazilMarket.Exchange)
        holidays = calendar.holiday_list("2026-01-01", "2026-01-05", False)
        self.assertEqual(list(map(str, holidays)), ["2026-01-01"])

    def test_business252_control(self):
        self.assertEqual(qs.DayCounter.Business252.day_count("2026-01-01", "2026-01-06"), 2)

    def test_business_day_lists_follow_market_overrides(self):
        # Close Wednesday and reopen Saturday. The number of days alone cannot detect this.
        errors = {}
        markets = [
            qs.Calendar.UnitedStates(),
            qs.Calendar.Brazil(),
            qs.Calendar.Chile,
            qs.Calendar.TARGET,
            qs.Calendar.Japan,
        ]
        # The previous Python release did not expose the Colombian calendar.
        if hasattr(qs.Calendar, "Colombia"):
            markets.append(qs.Calendar.Colombia)
        for calendar in markets:
            local = calendar.with_added_holiday("2026-03-04").with_removed_holiday("2026-03-07")
            dates = [date(2026, 3, n) for n in range(4, 8)]
            expected = [str(d) for d in dates if local.is_business_day(d)]
            self.assertEqual(expected, ["2026-03-05", "2026-03-06", "2026-03-07"])
            actual = list(map(str, local.business_day_list(dates[0], dates[-1])))
            if actual != expected:
                errors[calendar.name()] = actual
        self.assertFalse(errors, f"Expected March 5, 6, 7 only. Got {errors}")


class ScheduleTests(unittest.TestCase):
    def check_cds_rolls(self, rule):
        # Unadjusted dates isolate the quarterly roll from holiday handling.
        rolls = [date(year, month, 20) for year in (2025, 2026, 2027) for month in (3, 6, 9, 12)]
        differences = []
        for start in YEAR:
            expected_start = max(day for day in rolls if day <= start)
            schedule = qs.Schedule(start, "2027-12-20", tenor="3M", rule=rule)
            actual = str(schedule.dates[0])
            if actual != str(expected_start):
                differences.append((str(start), str(expected_start), actual))
        self.assertFalse(
            len(differences),
            f"{len(differences)}/365 wrong rolls. First (trade, expected, actual): {differences[:1]}",
        )

    def test_cds_quarterly_anchor(self):
        self.check_cds_rolls(qs.DateGenerationRule.CDS)

    def test_cds2015_quarterly_anchor(self):
        self.check_cds_rolls(qs.DateGenerationRule.CDS2015)

    def test_cds_on_roll_control(self):
        dates = qs.Schedule(
            "2026-03-20", "2026-12-20", tenor="3M", rule=qs.DateGenerationRule.CDS2015
        ).dates
        self.assertEqual(
            list(map(str, dates)), ["2026-03-20", "2026-06-20", "2026-09-20", "2026-12-20"]
        )

    def test_monthly_period_frequency_round_trip(self):
        mismatches = {}
        for name in (
            "Annual",
            "Semiannual",
            "EveryFourthMonth",
            "Quarterly",
            "Bimonthly",
            "Monthly",
        ):
            frequency = getattr(qs.Frequency, name)
            period = qs.Period.from_frequency(frequency)
            if period.frequency() != frequency:
                mismatches[str(period)] = (name, str(period.frequency()))
        self.assertFalse(mismatches, f"Period: (expected, observed) {mismatches}")

    def test_act_act_leap_year_control(self):
        self.assertAlmostEqual(
            qs.DayCounter.ActualActual.year_fraction("2023-12-31", "2024-03-01"),
            1 / 365 + 60 / 366,
            places=14,
        )


def zero_curve(rates, **settings):
    return qs.ZeroRateTermStructure("2026-01-01", ["2026-01-01", "2027-01-01"], rates, **settings)


class ZeroCurveTests(unittest.TestCase):
    def test_no_periodic_discount_from_nonperiodic_frequency(self):
        accepted = {}
        for frequency in (qs.Frequency.Once, qs.Frequency.NoFrequency, qs.Frequency.OtherFrequency):
            try:
                curve = zero_curve([0.05, 0.05], compounding="Compounded", frequency=frequency)
                accepted[str(frequency)] = curve.discount_factor("2027-01-01")
            except (ValueError, qs.QuantSupportError):
                continue
        self.assertFalse(accepted, f"Invalid periodic frequencies returned discounts: {accepted}")

    def test_periodic_discount_control(self):
        curve = zero_curve([0.05, 0.05], compounding="Compounded", frequency="Quarterly")
        self.assertAlmostEqual(curve.discount_factor("2027-01-01"), (1 + 0.05 / 4) ** -4, places=14)
        self.assertAlmostEqual(curve.forward_rate("2026-01-01", "2027-01-01"), 0.05, places=14)

    def test_zero_on_loglinear_grid_cannot_corrupt_positive_pillar(self):
        try:
            curve = zero_curve([0, 0.01], interpolator="LogLinear")
            rate = curve.zero_rate("2027-01-01")
        except (ValueError, qs.QuantSupportError):
            return
        self.assertAlmostEqual(rate, 0.01, places=14)

    def test_loglinear_interpolation_cannot_return_nan(self):
        try:
            curve = zero_curve([-0.01, 0.01], interpolator="LogLinear")
            rate = curve.zero_rate_from_time(0.5)
        except (ValueError, qs.QuantSupportError):
            return
        self.assertTrue(math.isfinite(rate), f"Interpolated rate was {rate}")

    def test_valid_loglinear_zero_rates(self):
        curve = zero_curve([0.01, 0.04], interpolator="LogLinear")
        self.assertAlmostEqual(curve.zero_rate_from_time(0.5), 0.02, places=14)

    def test_negative_rates_under_linear_interpolation(self):
        curve = zero_curve([-0.01, 0.01], interpolator="Linear")
        self.assertEqual(curve.zero_rate_from_time(0.5), 0.0)


if __name__ == "__main__":
    unittest.main()
