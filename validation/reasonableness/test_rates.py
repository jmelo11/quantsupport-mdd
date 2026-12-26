"""Test signed swaption replication, delayed caplets, Black inputs and unpaid fixings."""

import unittest
from math import exp, expm1, fsum, isfinite

import quantsupport as qs

TODAY = "2026-02-24"
START = "2027-02-24"
END = "2028-02-24"
NOTIONAL = 1_000_000.0
INDEX = "TermSOFR3m"
USD_TOLERANCE = 0.00001


def rate_market(sigma=0.01, projection=0.04, observations=()):
    """Continuous ACT/365 term and SOFR curves. Discount all payments at 4%."""
    quotes, curves = [], []
    for index, rate in [("SOFR", 0.04), (INDEX, projection)]:
        names = [f"ZeroRate_USD_{index}_{tenor}" for tenor in ("0D", "3Y")]
        curves.append(qs.CurveConfiguration(index, names, "Actual365", "Linear"))
        quotes.extend({"identifier": name, "mid": rate} for name in names)
    model = {"HullWhite": {"alpha": 0.1, "parameter_source": {"Fixed": {"sigma": sigma}}}}
    configurations = [
        qs.PricerConfiguration.from_dict(
            {
                "instrument_type": family,
                "pricer": "HullWhiteClosedForm",
                "models": [{"market_index": INDEX, "model": model}],
            }
        )
        for family in ("CapletFloorlet", "EuropeanSwaption")
    ]
    fixings = qs.FixingStore()
    for day, rate in observations:
        fixings.add(INDEX, day, rate)
    return qs.PricingContext(
        qs.QuoteStore.from_dict({"reference_date": TODAY, "quotes": quotes}),
        curves,
        fixings=fixings,
        pricer_configurations=configurations,
        csa_policy=qs.SingleCurveCSADiscountPolicy("USD", "SOFR"),
    )


def price(context, instrument, trade_date=TODAY):
    trade = qs.Trade(instrument, trade_date, notional=NOTIONAL)
    return context.evaluate(trade, ["Value"]).price


def caplet(payment, sigma):
    """Use the ACT/360 default for Term SOFR 3M in both binding revisions."""
    instrument = qs.CapletFloorlet(
        "CAP",
        START,
        START,
        "2027-05-24",
        payment,
        0.03,
        "USD",
        INDEX,
        "Caplet",
    )
    with rate_market(sigma=sigma) as context:
        return price(context, instrument)


def deterministic_caplet(lag_days):
    """89 calendar days accrue interest. Only discounting extends through the lag."""
    coupon = max(0.0, expm1(0.04 * 89 / 365) - 0.03 * 89 / 360)
    return NOTIONAL * coupon * exp(-0.04 * (365 + 89 + lag_days) / 365)


def payer_swap_value(projection):
    """One annual fixed coupon against four quarterly Term SOFR payments."""
    floating = fsum(
        expm1(projection * (end - start) / 365) * exp(-0.04 * end / 365)
        for start, end in [(365, 454), (454, 546), (546, 638), (638, 730)]
    )
    fixed = 0.04 * 365 / 360 * exp(-0.04 * 2)
    return NOTIONAL * (floating - fixed)


def swaption_difference(projection, sigma):
    options = [
        qs.EuropeanSwaption(
            "SWO",
            START,
            END,
            0.04,
            NOTIONAL,
            "USD",
            INDEX,
            direction,
            fixed_leg_frequency="Annual",
            floating_leg_frequency="Quarterly",
            day_counter="Actual360",
        )
        for direction in ("Payer", "Receiver")
    ]
    with rate_market(sigma=sigma, projection=projection) as context:
        return price(context, options[0]) - price(context, options[1])


def black_caplet(rate):
    """The unshifted Black model requires an admissible forward before taking its log."""
    nodes = ["ZeroRate_USD_SOFR_0D", "ZeroRate_USD_SOFR_2Y"]
    surface = [
        f"CapletFloorlet_USD_SOFR_3M_{expiry}_Absolute_{strike}_Straddle_Black"
        for expiry in ("3M", "1Y", "2Y")
        for strike in (0.03, 0.04, 0.05)
    ]
    quotes = [{"identifier": label, "mid": rate} for label in nodes]
    quotes.extend({"identifier": label, "mid": 0.2} for label in surface)
    option = qs.CapletFloorlet(
        "BLACK", START, START, "2027-05-24", "2027-05-24", 0.04, "USD", "SOFR", "Caplet"
    )
    with qs.PricingContext(
        qs.QuoteStore.from_dict({"reference_date": TODAY, "quotes": quotes}),
        [qs.CurveConfiguration("SOFR", nodes, "Actual365", "Linear")],
        volatility_surfaces=[
            qs.VolatilitySurfaceConfiguration.from_dict({"market_index": "SOFR", "quotes": surface})
        ],
        csa_policy=qs.SingleCurveCSADiscountPolicy("USD", "SOFR"),
    ) as context:
        return context.evaluate(
            qs.Trade(option, TODAY, notional=NOTIONAL), ["Value", "Sensitivities"]
        )


class BlackInputTests(unittest.TestCase):
    def assert_finite_result(self, result):
        bad = [label for label, amount in result.raw_sensitivities if not isfinite(amount)]
        self.assertTrue(
            isfinite(result.price) and not bad,
            f"price={result.price}, non-finite sensitivities={bad}",
        )

    def test_positive_forward_has_finite_price_and_risks(self):
        self.assert_finite_result(black_caplet(0.04))

    def test_negative_forward_must_be_rejected(self):
        try:
            result = black_caplet(-0.01)
        except qs.QuantSupportError:
            return
        self.fail(f"Expected a domain error for a negative forward. Returned USD {result.price}.")

    def test_zero_forward_is_rejected_or_has_finite_risks(self):
        try:
            result = black_caplet(0.0)
        except qs.QuantSupportError:
            return
        self.assert_finite_result(result)
        self.assertAlmostEqual(result.price, 0.0, delta=USD_TOLERANCE)


class RatesTests(unittest.TestCase):
    def assert_dollars(self, observed, reference):
        self.assertAlmostEqual(
            observed,
            reference,
            delta=USD_TOLERANCE,
            msg=f"USD observed={observed:.8f}, expected={reference:.8f}, difference={observed - reference:.8f}",
        )

    def test_standard_caplet_near_zero_volatility(self):
        self.assert_dollars(caplet("2027-05-24", 1e-8), deterministic_caplet(0))

    def test_lagged_caplet_zero_volatility(self):
        self.assert_dollars(caplet("2027-05-26", 0), deterministic_caplet(2))

    def test_lagged_caplet_near_zero_volatility(self):
        """The in-the-money caplet must approach its deterministic payoff continuously."""
        self.assert_dollars(caplet("2027-05-26", 1e-8), deterministic_caplet(2))

    def test_payer_minus_receiver_identical_curves(self):
        self.assert_dollars(swaption_difference(0.04, 0.01), payer_swap_value(0.04))

    def test_underlying_swap_two_curves(self):
        receiver = qs.Swap(
            "IRS",
            START,
            END,
            NOTIONAL,
            0.04,
            "USD",
            INDEX,
            fixed_leg_frequency="Annual",
            floating_leg_frequency="Quarterly",
            day_counter="Actual360",
        )
        with rate_market(projection=0.05) as context:
            self.assert_dollars(-price(context, receiver), payer_swap_value(0.05))

    def test_payer_minus_receiver_two_curves(self):
        self.assert_dollars(swaption_difference(0.05, 0.01), payer_swap_value(0.05))

    def test_deterministic_swaption_two_curves(self):
        self.assert_dollars(swaption_difference(0.05, 0.0), payer_swap_value(0.05))

    def value_seasoned_swap(self, observations):
        swap = qs.Swap(
            "SEASONED",
            "2025-07-15",
            "2026-07-15",
            NOTIONAL,
            0.04,
            "USD",
            INDEX,
            fixed_leg_frequency="Quarterly",
            floating_leg_frequency="Quarterly",
            day_counter="Actual360",
        )
        with rate_market(observations=observations) as context:
            return price(context, swap, "2025-07-10")

    def test_settled_fixings_do_not_affect_value(self):
        low = self.value_seasoned_swap(
            [("2025-07-15", 0.01), ("2025-10-15", 0.01), ("2026-01-15", 0.041)]
        )
        high = self.value_seasoned_swap(
            [("2025-07-15", 0.09), ("2025-10-15", 0.09), ("2026-01-15", 0.041)]
        )
        self.assert_dollars(low, high)
        self.assert_dollars(low, self.outstanding_coupons())

    @staticmethod
    def outstanding_coupons():
        """Pay observed Jan–Apr and projected Apr–Jul rates against 4% fixed."""
        observed = (0.04 - 0.041) * 90 / 360 * exp(-0.04 * 50 / 365)
        projected = (0.04 * 91 / 360 - expm1(0.04 * 91 / 365)) * exp(-0.04 * 141 / 365)
        return NOTIONAL * (observed + projected)

    def test_missing_current_fixing_rejected(self):
        with self.assertRaisesRegex(qs.QuantSupportError, "2026-01-15"):
            self.value_seasoned_swap([("2025-07-15", 0.04), ("2025-10-15", 0.04)])

    def test_only_unsettled_coupons_need_fixings_for_value(self):
        """Keep the January 2026 fixing and omit observations for paid coupons."""
        expected = self.outstanding_coupons()
        try:
            actual = self.value_seasoned_swap([("2026-01-15", 0.041)])
        except qs.QuantSupportError as error:
            self.fail(f"Expected USD {expected:.8f} with all outstanding fixings. Got {error}")
        self.assert_dollars(actual, expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
