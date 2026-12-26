"""FX determinism, input controls and Black equity valuation.

The two-hop scenarios repeat 100 valuations within one unchanged context.
Even when the cross rates agree, the quote risk must be reproducible.
The inconsistent quotes are deliberate. Require a stable price and hedge for the selected route.
"""

import math
import unittest

import quantsupport as qs

TODAY = qs.Date(2026, 2, 24)
FIXING = TODAY - "1D"
DELIVERY = TODAY + "1Y"
NOTIONAL = 1_000_000.0
STRIKE = 1.09
SPOT = (("EUR", "USD", 1.1),)
EQUITY = qs.MarketIndex.equity("SPX")
REPETITIONS = 100


def crosses(chf_usd):
    """The GBP route implies 1.10 USD per EUR. The CHF route implies chf_usd."""
    return (
        ("EUR", "GBP", 0.88),
        ("GBP", "USD", 1.25),
        ("EUR", "CHF", 1.00),
        ("CHF", "USD", chf_usd),
    )


def market(spots=SPOT, observations=(), equity_spot=None):
    """Flat ACT/365 continuous rates and USD reporting under a USD CSA."""
    currencies = [
        (qs.MarketIndex.SOFR, "USD", 0.04),
        (qs.MarketIndex.collateral("EUR", "USD"), "EUR", 0.02),
    ]
    fixings = qs.FixingStore()
    for base, quote, level in observations:
        fixings.add(qs.MarketIndex.fx_pair(base, quote), FIXING, level)
    spot_store = qs.FxStore()
    for base, quote, level in spots:
        spot_store.add(base, quote, level)
    curves, quotes, surfaces = [], [], []
    if equity_spot is not None:
        fixings.add(EQUITY, TODAY, equity_spot)
        currencies.append((EQUITY, "USD", 0.05))
        labels = [
            f"EquityCall_USD_SPX_{term}_Absolute_{strike}"
            for term in ("6M", "1Y", "2Y")
            for strike in (60, 100, 160)
        ]
        quotes.extend({"identifier": label, "mid": 0.20} for label in labels)
        surfaces.append(
            qs.VolatilitySurfaceConfiguration.from_dict(
                {
                    "market_index": {"Equity": "SPX"},
                    "quotes": labels,
                    "smile_type": "Strike",
                    "volatility_type": "Black",
                }
            )
        )
    for index, currency, rate in currencies:
        labels = [f"ZeroRate_{currency}_{index}_{term}" for term in ("0D", "2Y")]
        curves.append(qs.CurveConfiguration(index, labels, "Actual365", "Linear"))
        quotes.extend({"identifier": label, "mid": rate} for label in labels)
    return qs.PricingContext(
        qs.QuoteStore.from_dict({"reference_date": str(TODAY), "quotes": quotes}),
        curves,
        fx=spot_store,
        fixings=fixings,
        volatility_surfaces=surfaces,
        csa_policy=qs.SingleCurveCSADiscountPolicy("USD", "SOFR"),
    )


def forward(settlement=None, base="EUR", strike=STRIKE):
    instrument = qs.FxForward(
        "EURUSD",
        DELIVERY,
        base,
        "USD",
        forward_price=strike,
        fixing_date=FIXING if settlement else None,
        settlement_currency=settlement,
    )
    return qs.Trade(instrument, TODAY - "1M", notional=NOTIONAL)


def call():
    return qs.Trade(qs.EquityOption("SPX", EQUITY, DELIVERY, 100.0, "Call"), TODAY)


def valuation_summary(result):
    return f"price={result.price}, sensitivities={result.raw_sensitivities}"


class CurrencyPaths(unittest.TestCase):
    def assert_repeatable_prices(self, context, trade):
        prices = {round(context.evaluate(trade, ["Value"]).price, 8) for _ in range(REPETITIONS)}
        self.assertEqual(
            len(prices), 1, f"{REPETITIONS} unchanged valuations returned USD {sorted(prices)}"
        )
        return prices.pop()

    def test_direct_spot_takes_precedence_over_crosses(self):
        with market(spots=SPOT + crosses(1.101)) as context:
            price = self.assert_repeatable_prices(context, forward())
        expected = NOTIONAL * (1.10 * math.exp(-0.02) - STRIKE * math.exp(-0.04))
        self.assertAlmostEqual(price, expected, delta=1e-7)

    def test_consistent_crosses_give_one_forward_price(self):
        with market(spots=crosses(1.10)) as context:
            price = self.assert_repeatable_prices(context, forward())
        expected = NOTIONAL * (1.10 * math.exp(-0.02) - STRIKE * math.exp(-0.04))
        self.assertAlmostEqual(price, expected, delta=1e-7)

    def test_consistent_crosses_give_one_hedge(self):
        trade = forward()
        with market(spots=crosses(1.10)) as context:
            hedges = set()
            for _ in range(REPETITIONS):
                risk = context.evaluate(trade, ["Value", "Sensitivities"]).raw_sensitivities
                hedge = tuple(
                    sorted(
                        (name, round(value, 6))
                        for name, value in risk
                        if not name.startswith("ZeroRate_") and abs(value) > 1e-8
                    )
                )
                self.assertTrue(hedge, "No spot exposure for deliverable forward")
                hedges.add(hedge)
        self.assertEqual(
            len(hedges), 1, f"{REPETITIONS} unchanged valuations returned {sorted(hedges)}"
        )

    def test_differing_crosses_cannot_randomize_forward_pv(self):
        with market(spots=crosses(1.101)) as context:
            self.assert_repeatable_prices(context, forward())

    def test_direct_fixing_takes_precedence_over_crosses(self):
        with market(observations=SPOT + crosses(1.101)) as context:
            price = self.assert_repeatable_prices(context, forward("USD"))
        self.assertAlmostEqual(price, NOTIONAL * (1.10 - STRIKE) * math.exp(-0.04), delta=1e-7)

    def test_differing_historical_crosses_cannot_randomize_ndf_pv(self):
        with market(observations=crosses(1.101)) as context:
            self.assert_repeatable_prices(context, forward("USD"))


class MarketInputValidation(unittest.TestCase):
    def test_positive_eur_fixing_gives_finite_ndf_price_and_risk(self):
        with market(observations=SPOT) as context:
            result = context.evaluate(forward("EUR"), ["Value", "Sensitivities"])
        expected = NOTIONAL * (1.10 - STRIKE) * math.exp(-0.02)
        self.assertAlmostEqual(result.price, expected, delta=1e-7)
        self.assertTrue(all(math.isfinite(value) for _, value in result.raw_sensitivities))

    def test_zero_fx_fixing_must_be_rejected_before_ndf_division(self):
        try:
            with market(observations=(("EUR", "USD", 0.0),)) as context:
                result = context.evaluate(forward("EUR"), ["Value", "Sensitivities"])
        except (ValueError, qs.QuantSupportError):
            return
        self.fail(valuation_summary(result))

    def test_nonfinite_fx_spot_must_be_rejected(self):
        try:
            with market(spots=(("EUR", "USD", float("nan")),)) as context:
                result = context.evaluate(forward(), ["Value", "Sensitivities"])
        except (ValueError, qs.QuantSupportError):
            return
        self.fail(valuation_summary(result))

    def test_same_currency_pair_must_be_rejected_by_forward(self):
        try:
            with market() as context:
                result = context.evaluate(forward(base="USD"), ["Value", "Sensitivities"])
        except (ValueError, qs.QuantSupportError):
            return
        self.fail("USD/USD accepted. " + valuation_summary(result))

    def test_same_currency_pair_is_rejected_by_index(self):
        with self.assertRaises((ValueError, qs.QuantSupportError)):
            qs.MarketIndex.fx_pair("USD", "USD")

    def test_equity_call_delta_matches_spot_bump(self):
        def evaluate(spot):
            with market(equity_spot=spot) as context:
                return context.evaluate(call(), ["Value", "Sensitivities"])

        delta = dict(evaluate(100).raw_sensitivities)["EQ:SPX"]
        bump = 0.001
        difference = (evaluate(100 + bump).price - evaluate(100 - bump).price) / (2 * bump)
        self.assertAlmostEqual(delta, difference, delta=1e-7)

    def test_zero_equity_spot_cannot_return_nan_delta(self):
        """Reject the invalid Black input or return the zero limit for a positive-strike call."""
        try:
            with market(equity_spot=0.0) as context:
                result = context.evaluate(call(), ["Value", "Sensitivities"])
        except (ValueError, qs.QuantSupportError):
            return
        self.assertEqual(result.price, 0)
        self.assertEqual(dict(result.raw_sensitivities)["EQ:SPX"], 0, valuation_summary(result))


if __name__ == "__main__":
    unittest.main()
