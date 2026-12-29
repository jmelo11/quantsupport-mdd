"""Observe fixing publication and report timing through the public Python API.

Produce raw coupon amounts and curve shocks. The independent calculations
in benchmarks.market_cases use only these records and the opening zero rates.
"""

import json
from collections.abc import Callable
from pathlib import Path

import quantsupport as qs

data_file = Path(__file__).with_name("market.json")
if not data_file.exists():
    data_file = Path(__file__).resolve().parents[3] / "quantsupport-python/examples/alm/data/market.json"

snapshot = json.loads(data_file.read_text())
opening = snapshot["quotes"]["reference_date"]
euribor = qs.MarketIndex.EURIBOR12m
liquidity = qs.MarketIndex.other("EUR-LP")
eur = qs.Currency.EUR
principal = 100_000.0
bump = 0.000001  # 0.01 bp in each direction


def opening_market(volatility: float, fixing: str = opening, stored: float | None = None,
                   anchor: bool = True) -> qs.PricingContext:
    """Hold both curves fixed. Future store entries deliberately test look-ahead."""
    history = qs.FixingStore()
    if stored is not None:
        history.add(euribor, fixing, stored)

    dynamics = qs.SimulationConfiguration.from_dict({
        "market_index": "EURIBOR12m",
        "model": {"Lgm": {"lambda": 0.03, "parameter_source": {"Fixed": {"sigma": volatility}}}},
        "n_paths": 16,
        "horizon": "12M",
        "seed": 73,
    })
    market = qs.PricingContext(
        qs.QuoteStore.from_dict(snapshot["quotes"]),
        qs.CurveConfiguration.from_dict_list(snapshot["curves"]),
        fixings=history,
        anchor_fixings=anchor,
        simulations=[dynamics],
        csa_policy=qs.SingleCurveCSADiscountPolicy(eur, euribor),
    )
    market.pricer_configurations = [qs.PricerConfiguration.loan()]
    return market


def amount_or_missing_history(calculate: Callable[[], float]) -> float | None:
    """Preserve the expected missing-history failure and propagate all others."""
    try:
        return calculate()
    except qs.QuantSupportError as error:
        if "[not_found]" not in str(error) or "EURIBOR12m" not in str(error) or "fixing" not in str(error):
            raise
        return None


def observe_coupon(fixing: str, start: str, maturity: str, lag: int,
                   anchor: bool, stored: float | None) -> dict:
    """Report one undiscounted annual coupon in EUR on both execution paths."""
    mortgage = qs.Loan(
        "Visibility", start, maturity, principal, [qs.FloatingRateCoupon(euribor)],
        eur, repayment=qs.LoanRepaymentStructure.bullet(), payment_frequency="Annual",
        fixing_frequency="Annual", index_tenor="12M", fixing_lag=lag,
    )
    trade = qs.Trade(mortgage, start, qs.Side.LongReceive)
    simulation = qs.ALMSimulation(euribor, maturity)
    simulation.add_portfolio(qs.Portfolio("Mortgage", [trade]))
    record = dict(fixing=fixing, anchor=anchor, stored=stored)

    with opening_market(0.0, fixing, stored, anchor) as market:
        def coupon_amount() -> float:
            flows = market.evaluate(trade, [qs.Request.Cashflows()]).cashflows
            return float(flows.loc[flows.type == "FloatingRateCoupon", "amount"].item())

        def annual_income() -> float:
            return float(simulation.simulate(paths=1).earnings.to_frame().income.sum())

        record["pricer"] = amount_or_missing_history(coupon_amount)
        record["alm"] = amount_or_missing_history(annual_income)
        if record["pricer"] is None or record["alm"] is None:
            return record

        risk = simulation.sensitivities(paths=1)
        record["income"] = risk.income
        record["gradient"] = sum(
            value for name, value in risk.gradient.items() if name.startswith("curve.EURIBOR12m.")
        )
        for name, shift in [("down", -bump), ("up", bump)]:
            shock = qs.Shock("EURIBOR12m", shift, qs.ScenarioType.Absolute)
            with qs.Scenario([shock]):
                record[name] = [coupon_amount(), annual_income()]
    return record


def observe_calendars(volatility: float) -> dict:
    """Compare a pure report with a real observation placed on the same March date."""
    loans = qs.Portfolio("Mortgage", currency=eur)
    terms = qs.MakeLoan(
        currency=eur, day_counter=qs.DayCounter.Actual360, tenor="3Y",
        repayment=qs.LoanRepaymentStructure.bullet(), payment_frequency="Annual",
    )
    production = qs.FixedVolumeOrigination(principal, frequency="Quarterly")
    production.add_template(1.0, terms, qs.FTPPricing(euribor, liquidity, margin=0.01))
    loans.set_origination(production)
    march = "2026-03-16"
    april = "2026-04-15"

    def projection(reports: list[str]) -> qs.ALMSimulation:
        plan = qs.ALMSimulation(euribor, "2026-07-15", reports=reports, roll_down=[liquidity])
        plan.add_portfolio(loans)
        return plan

    def outcomes(result: qs.ALMResults) -> dict:
        trades = result.trades.sort_values(["scenario", "date"])
        rows = result.earnings.to_frame()
        return {
            "paths": trades.scenario.tolist(),
            "dates": trades.date.astype(str).tolist(),
            "principal": trades.principal.tolist(),
            "benchmarks": trades.benchmark.tolist(),
            "customer_rates": trades.customer_rate.tolist(),
            "income": rows.groupby("scenario").nii.sum().tolist(),
            "reports": sorted(rows.date.astype(str).unique().tolist()),
            "recorded": len(result.earnings.fixings()),
        }

    plan = projection([april])
    interim = projection([march, april])
    with opening_market(volatility):
        original = plan.simulate(paths=16, seed=73)
        split = interim.simulate(paths=16, seed=73)
        interim.record_fixings(euribor, [march])
        common, revised = qs.ALMSimulation.simulate_together([plan, interim], paths=16, seed=73)
    return dict(volatility=volatility, original=outcomes(original), interim=outcomes(split),
                common=outcomes(common), observed=outcomes(revised))


def market_observations() -> dict:
    """Exercise 18 publication cuts and two volatilities on paired policies."""
    dates = [
        ("2026-01-13", opening, "2027-01-15", 2),
        (opening, opening, "2027-01-15", 0),
        ("2026-01-16", "2026-01-16", "2027-01-16", 0),
    ]
    return {
        "bump": bump, "principal": principal,
        "coupons": [
            observe_coupon(*terms, anchor, stored)
            for terms in dates for anchor in (True, False) for stored in (None, 0.0, 0.06)
        ],
        "calendars": [observe_calendars(volatility) for volatility in (0.0, 0.01)],
    }


if __name__ == "__main__":
    print(json.dumps(market_observations(), sort_keys=True, indent=2, allow_nan=False))
