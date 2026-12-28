"""Reproduce the two market review observations using the public Python API.

Run against the Python checkout next to the MDD repository. For a standalone
replay install that binding and place the supplied market.json beside this file.
The observations below remain open review findings. There is deliberately no
requirement that the two APIs disagree or that changing the grid modifies NII.
"""

import json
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
basis = qs.DayCounter.Actual360


def opening_market(volatility: float, published: float | None = None) -> qs.PricingContext:
    """Hold both curves fixed and select the rate volatility and today's publication."""
    history = qs.FixingStore()
    if published is not None:
        history.add(euribor, opening, published)

    dynamics = qs.SimulationConfiguration.from_dict({
        "market_index": "EURIBOR12m",
        "model": {"Lgm": {"lambda": 0.03, "parameter_source": {"Fixed": {"sigma": volatility}}}},
        "n_paths": 16,
        "horizon": "12M",
        "seed": 73,
    })
    return qs.PricingContext(
        qs.QuoteStore.from_dict(snapshot["quotes"]),
        qs.CurveConfiguration.from_dict_list(snapshot["curves"]),
        fixings=history,
        simulations=[dynamics],
        csa_policy=qs.SingleCurveCSADiscountPolicy(eur, euribor),
    )


def compare_opening_fixings() -> None:
    """Compare the same coupon at the same valuation date on a one-year annual bullet."""
    mortgage = qs.Loan(
        "Same day", opening, "2027-01-15", 100_000, [qs.FloatingRateCoupon(euribor)],
        eur, repayment=qs.LoanRepaymentStructure.bullet(), payment_frequency="Annual",
        fixing_frequency="Annual", index_tenor="12M",
    )
    trade = qs.Trade(mortgage, opening, qs.Side.LongReceive)
    simulation = qs.ALMSimulation(euribor, "2027-01-15")
    simulation.add_portfolio(qs.Portfolio("Mortgage", [trade]))

    print("Publication    Pricer EUR      ALM EUR    Difference EUR")
    for published in (None, 0.0, 0.06):
        with opening_market(0.0, published) as market:
            market.pricer_configurations = [qs.PricerConfiguration.loan()]
            flows = market.evaluate(trade, [qs.Request.Cashflows()]).cashflows
            coupon = flows.loc[flows.type == "FloatingRateCoupon", "amount"].item()
            earned = simulation.simulate(paths=1).earnings.to_frame().income.sum()
        if published is None:
            assert abs(earned - coupon) < 1e-8
        else:
            assert abs(earned - 100_000 * published * 365 / 360) < 1e-8
        label = "Absent" if published is None else f"{published:.0%}"
        print(f"{label:11} {coupon:13.6f} {earned:12.6f} {earned - coupon:+17.6f}")


def compare_reporting_calendars(volatility: float) -> None:
    """Compare a report-only date on two freshly prepared grids at the same seed."""
    loans = qs.Portfolio("Mortgage", currency=eur)
    terms = qs.MakeLoan(
        currency=eur, day_counter=basis, tenor="3Y",
        repayment=qs.LoanRepaymentStructure.bullet(), payment_frequency="Annual",
    )
    production = qs.FixedVolumeOrigination(100_000, frequency="Quarterly")
    production.add_template(1.0, terms, qs.FTPPricing(euribor, liquidity, margin=0.01))
    loans.set_origination(production)

    cases = []
    for reports in (["2026-04-15"], ["2026-03-16", "2026-04-15"]):
        simulation = qs.ALMSimulation(
            euribor, "2026-07-15", reports=reports, roll_down=[liquidity],
        )
        simulation.add_portfolio(loans)
        with opening_market(volatility):
            results = simulation.simulate(paths=16, seed=73)
        income = results.earnings.to_frame().groupby("scenario").nii.sum()
        cases.append((results.trades, income))

    (original, base_nii), (revised, split_nii) = cases
    keys = ["scenario", "date", "principal"]
    assert len(original) == 32 and original[keys].equals(revised[keys])
    if volatility == 0:
        assert (base_nii - split_nii).abs().max() < 1e-8
    print(f"\nRate volatility {volatility:.0%}")
    print(f"Same {len(original)} bookings and amounts    {original[keys].equals(revised[keys])}")
    print(f"First offer benchmark             {original.benchmark.iat[0]:.6%}  {revised.benchmark.iat[0]:.6%}")
    print(f"Mean NII in EUR                  {base_nii.mean():.6f}  {split_nii.mean():.6f}")
    print(f"Largest offer move in bp         {(original.benchmark - revised.benchmark).abs().max() * 10000:.6f}")
    print(f"Largest path NII change in EUR   {(base_nii - split_nii).abs().max():.6f}")


if __name__ == "__main__":
    compare_opening_fixings()
    compare_reporting_calendars(0.0)
    compare_reporting_calendars(0.01)
