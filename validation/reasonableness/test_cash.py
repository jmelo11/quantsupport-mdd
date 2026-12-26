"""Credit and fixed-income checks. Run with python -m unittest -v test_cash."""

import unittest
from datetime import date
from math import exp

import quantsupport as qs

TODAY = "2026-02-24"
MATURITY = "2028-02-24"
PRINCIPAL = 1_000_000
CREDIT = {"Credit": "CLIENT-A"}
CDS_LABEL = "Cds_CLIENT-A_USD"


def pricing_context(rate=0.0, credit_curve=None, extra_quotes=()):
    """Flat USD ACT/365 discounting, continuous rates, no settlement delay."""
    labels = [f"ZeroRate_USD_SOFR_{term}" for term in ("1D", "1Y", "2Y", "30Y")]
    quotes = [{"identifier": label, "mid": rate} for label in labels]
    quote_store = qs.QuoteStore.from_dict(
        {"reference_date": TODAY, "quotes": quotes + list(extra_quotes)}
    )
    curve = qs.CurveConfiguration(
        "SOFR", labels, day_counter="Actual365", interpolator="Linear", enable_extrapolation=True
    )
    return qs.PricingContext(
        quote_store,
        [curve],
        credit_curves=[] if credit_curve is None else [credit_curve],
        csa_policy=qs.SingleCurveCSADiscountPolicy("USD", "SOFR"),
    )


def price_cds(
    spreads=(0.01, 0.015),
    frequency="Quarterly",
    interpolation="LogLinear",
    discount_rate=0.04,
    calibration_recovery=0.4,
    quote_label=CDS_LABEL,
):
    """Price the 2Y calibration CDS with its own quote as the contractual coupon."""
    labels = [f"{quote_label}_{term}" for term in ("1Y", "2Y")]
    extra_quotes = [{"identifier": label, "mid": quote} for label, quote in zip(labels, spreads)]
    curve = qs.CreditCurveConfiguration.from_dict(
        {
            "market_index": CREDIT,
            "currency": "USD",
            "discount_index": "SOFR",
            "recovery": calibration_recovery,
            "quotes": labels,
            "premium_frequency": frequency,
            "day_counter": "Actual360",
            "interpolator": interpolation,
        }
    )
    instrument = qs.CreditDefaultSwap(
        "CDS",
        TODAY,
        MATURITY,
        spreads[-1],
        "USD",
        CREDIT,
        "SOFR",
        recovery=0.4,
        premium_frequency=frequency,
        day_counter="Actual360",
    )
    trade = qs.Trade(instrument, TODAY, notional=PRINCIPAL)
    with pricing_context(discount_rate, curve, extra_quotes) as context:
        return context.evaluate(trade, ["Value", "FairRate", "Sensitivities"])


class CreditCalibrationTests(unittest.TestCase):
    def assert_rejected(self, reason, **settings):
        """Check that the engine rejects inconsistent calibration inputs before reporting PV."""
        try:
            result = price_cds(**settings)
        except qs.QuantSupportError as error:
            self.assertRegex(
                str(error), r"(?i)credit|cds|recovery|quote|currency|spread|hazard|pillar"
            )
            return
        self.fail(
            f"{reason} accepted. 2Y par = {result.fair_rate * 1e4:.6f} bp, "
            f"PV = USD {result.price:,.6f} per million"
        )

    def test_loglinear_reprices_quarterly_cds(self):
        result = price_cds(spreads=(0.05, 0.10))
        self.assertAlmostEqual(result.price, 0, delta=0.01)
        self.assertAlmostEqual(result.fair_rate, 0.10, delta=1e-8)

    def test_linear_reprices_quarterly_cds(self):
        """Keep all market inputs and premium dates unchanged, changing only interpolation."""
        result = price_cds(spreads=(0.05, 0.10), interpolation="Linear")
        self.assertAlmostEqual(
            result.price,
            0,
            delta=0.01,
            msg=f"USD per million. 2Y par {result.fair_rate * 1e4:.6f} bp vs input 1000 bp",
        )

    def test_all_zero_spreads_are_feasible(self):
        result = price_cds(spreads=(0, 0), frequency="Annual")
        self.assertAlmostEqual(result.price, 0, delta=0.01)

    def test_infeasible_positive_spread_rejected(self):
        self.assert_rejected("100 bp then 1 bp", spreads=(0.01, 0.0001), frequency="Annual")

    def test_infeasible_zero_spread_rejected(self):
        """Protection on defaults in year one still has value over the full two years."""
        self.assert_rejected("100 bp then 0 bp", spreads=(0.01, 0), frequency="Annual")

    def test_negative_recovery_rejected(self):
        self.assert_rejected("Calibration recovery of -20%", calibration_recovery=-0.20)

    def test_zero_rates_cannot_replace_cds_quotes(self):
        self.assert_rejected(
            "Term SOFR zero rates as CDS quotes", quote_label="ZeroRate_USD_TermSOFR3m"
        )

    def test_entity_matches_calibration_quotes(self):
        self.assert_rejected("CLIENT-B quotes for CLIENT-A", quote_label="Cds_CLIENT-B_USD")

    def test_currency_matches_calibration_quotes(self):
        self.assert_rejected("EUR quotes in USD calibration", quote_label="Cds_CLIENT-A_EUR")

    def test_frozen_and_recalibrated_discount_risk_are_distinct(self):
        """Reconcile the direct discount derivative and a separate recalibration scenario."""

        def price(rate):
            return price_cds(frequency="Annual", discount_rate=rate)

        base = price(0.04)
        raw = sum(value for label, value in base.raw_sensitivities if label.startswith("ZeroRate_"))
        # At par, the two discounted net cash flows are opposite. Their direct
        # parallel rate derivative is the first cash flow in present-value units.
        fraction = 365 / 360
        half_premium = 0.01 * fraction / 2
        survival = (0.6 - half_premium) / (0.6 + half_premium)
        first_net = PRINCIPAL * exp(-0.04) * (0.01 - 0.015) * fraction * (1 + survival) / 2
        self.assertAlmostEqual(raw * 1e-4, first_net * 1e-4, delta=1e-5)
        recalibrated = (price(0.0401).price - price(0.0399).price) / 2
        self.assertAlmostEqual(recalibrated, 0, delta=1e-5)


class FixedIncomeTests(unittest.TestCase):
    def check_yield(self, years, compounding):
        """At zero discount rates and zero spread every coupon is worth its face amount."""
        maturity = date(2026 + years, 2, 24)
        bond = qs.FixedRateBond(
            "BOND",
            TODAY,
            str(maturity),
            PRINCIPAL,
            0.05,
            "USD",
            "SOFR",
            day_counter="Actual360",
            payment_frequency="Annual",
            compounding=compounding,
        )
        trade = qs.Trade(bond, TODAY, pricing_anchor=qs.BondPricingAnchor.z_spread(0.0))
        expected_price = PRINCIPAL * (1 + 0.05 * (maturity - date.fromisoformat(TODAY)).days / 360)
        with pricing_context() as context:
            price = context.evaluate(trade, ["Value"]).price
            self.assertAlmostEqual(price, expected_price, delta=0.01)
            try:
                result = context.evaluate(trade, ["YieldToMaturity", "ModifiedDuration"])
            except qs.QuantSupportError as error:
                self.fail(f"{years}Y, PV USD {price:,.2f}, expected yield 0%. Got {error}")
        self.assertAlmostEqual(result.ytm, 0, delta=1e-10)
        self.assertGreater(result.modified_duration, 0)

    def test_nineteen_year_simple_yield(self):
        self.check_yield(19, "Simple")

    def test_twenty_year_simple_yield(self):
        self.check_yield(20, "Simple")

    def test_twenty_year_continuous_yield(self):
        self.check_yield(20, "Continuous")

    def test_bullet_loan_prepayment_conserves_principal(self):
        """At 100% CPR, the first coupon and the full principal settle in year one."""
        coupon = qs.FixedRateCoupon(rate=qs.InterestRate(rate=0.06, day_counter="Actual365"))
        loan = qs.Loan(
            "BULLET",
            TODAY,
            MATURITY,
            PRINCIPAL,
            [coupon],
            "USD",
            repayment="Bullet",
            payment_frequency="Annual",
            prepayment=qs.PrepaymentModelConfiguration.constant_annual_cpr(1.0),
        )
        with pricing_context(0.04) as context:
            value = context.evaluate(qs.Trade(loan, TODAY), ["Value"]).price
        self.assertAlmostEqual(value, PRINCIPAL * 1.06 * exp(-0.04), delta=0.01)


if __name__ == "__main__":
    unittest.main()
