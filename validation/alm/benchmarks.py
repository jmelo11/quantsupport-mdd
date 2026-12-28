"""Independent arithmetic and public API experiments for the MDD-39 supplement.

The frozen observations can be rechecked without any native dependency.
Rates are decimal, cash and NII are in EUR, and the short fixtures use Actual/365.
"""

from math import ceil, exp, expm1, fsum, sqrt
from statistics import mean, stdev


def loan_observations():
    """Report one known bullet loan, with one prepayment review before maturity."""
    import quantsupport as qs
    from alm_fixtures import APRIL, BASIS, CPR, loan_trade, market, simulation

    def project(annual_cpr, reports):
        portfolio = qs.Portfolio("Retail", [loan_trade()])
        portfolio.set_prepayment_model(CPR(annual_cpr), BASIS, [APRIL])
        return simulation(portfolio, reports=reports)

    with market(sigma=0.0):
        regular = project(0.19, [APRIL])
        rows = regular.simulate(paths=2).earnings.to_frame().query("scenario == 0")
        risk = regular.sensitivities(paths=2)
        extra = project(0.19, ["2026-02-15", APRIL, "2026-06-11"]).simulate(paths=2)
        payoff = project(1.0, [APRIL]).simulate(paths=2).earnings.to_frame().query("scenario == 0")
        no_prepay = project(0.0, []).simulate(paths=2)
    return {
        "A01": float(rows.ordinary_prepayment.sum()),
        "A02": float(rows.loans.iloc[-1]),
        "A03": float(rows.nii.sum()),
        "A04": risk.gradient["Retail.cpr"] * 0.01,
        "A05": extra.earnings.distribution().mean - float(rows.nii.sum()),
        "A06": float(payoff.net_cash.sum()),
        "A07": float(payoff.nii.iloc[-1]),
        "A08": no_prepay.earnings.distribution().mean,
    }


def balance_sheet(tenor, *, fixed_liquidity=False):
    """Customer positions are identical for the deterministic and stochastic reset tests."""
    import quantsupport as qs
    from alm_fixtures import (
        APRIL, BASIS, BENCHMARK, EUR, HORIZON, LIQUIDITY, OPENING,
        deposit_trade, loan_trade, planned_book,
    )

    # The trade overrides the EUR 100,000 maker size. Cash follows the signed amount.
    asset = qs.Trade(loan_trade(0.05).instrument, OPENING, qs.Side.LongReceive, notional=1_000_000)
    borrowing = planned_book(
        "Treasury", qs.RollingFundingOrigination(),
        qs.MakeFixedRateDeposit(tenor=tenor, currency=EUR, day_counter=BASIS), 0.001,
    )
    plan = qs.ALMSimulation(BENCHMARK, HORIZON, reports=[OPENING, APRIL],
                            roll_down=[LIQUIDITY] if fixed_liquidity else [])
    plan.add_portfolio(borrowing)
    plan.add_portfolio(qs.Portfolio("Assets", [asset]))
    plan.add_portfolio(qs.Portfolio("Savings", [deposit_trade(amount=700_000)]))
    return plan


def treasury_observations():
    """Feed all potential borrowing dates with a deterministic conditional term curve."""
    from datetime import date

    import quantsupport as qs
    from alm_fixtures import APRIL, BENCHMARK, LIQUIDITY, market

    def conditional_curves(requests, paths, seed):
        assert paths == 3
        matrix = []
        for reset_rate in (-0.01, 0.025, 0.065):
            values = []
            for start, index, maturity in requests:
                annual_rate = {
                    str(BENCHMARK): 0.02 if start < APRIL else reset_rate,
                    str(LIQUIDITY): 0.005,
                }[index]
                years = (date.fromisoformat(maturity) - date.fromisoformat(start)).days / 365
                values.append(1.0 / (1.0 + annual_rate * years))
            matrix.append(values)
        return matrix

    with market():
        plan = balance_sheet("3M")
        short = plan.simulate(paths=3, market_model=conditional_curves)
        long = balance_sheet("6M").simulate(paths=3, market_model=conditional_curves)
        invalid = []
        for malformed in (float("nan"), 0.0, -0.5):
            try:
                plan.simulate(paths=3, market_model=lambda req, n, seed: [[malformed] * len(req)] * n)
            except qs.QuantSupportValueError as error:
                invalid.append("path 0, request 0" in str(error))
            else:
                invalid.append(False)
        restored = plan.simulate(paths=3, market_model=conditional_curves)
    rows = short.earnings.to_frame()
    income = rows.groupby("scenario").nii.sum()
    hedged = long.earnings.to_frame().groupby("scenario").nii.sum()
    weighted = short.earnings.distribution([0.20, 0.50, 0.30])
    probability, loss = weighted.budget_risk(15_000.0)
    return {
        "B01": float(short.trades.principal.iloc[0]),
        "B02": float(income[0]), "B03": float(income[1]), "B04": float(income[2]),
        "B05": float(rows.query("scenario == 2").after_liquidity_and_hedges.sum()),
        "B06": weighted.mean, "B07": probability, "B08": loss,
        "B09": weighted.quantile(0.05)[0], "B10": float(hedged.mean()),
        "B11": float(hedged.max() - hedged.min()),
        "B12": float((hedged - income).iloc[2]),
        "B13": sum(invalid),
        "B14": restored.earnings.distribution().mean - short.earnings.distribution().mean,
    }


def offer_observations():
    """Read the actual annual French offer without using its principal in the reference."""
    import quantsupport as qs
    from alm_fixtures import BASIS, EUR, market, pricing

    loan = qs.MakeLoan(
        tenor="2Y", currency=EUR, payment_frequency="Annual", day_counter=BASIS,
        repayment=qs.LoanRepaymentStructure.french(),
    )
    with market(sigma=0.0):
        quote = pricing(0.015).quote(loan)
    with market(benchmark=-0.01, sigma=0.0):
        negative = pricing(0.015).quote(loan)
    return {
        "C01": quote.benchmark, "C02": quote.liquidity_premium, "C03": quote.customer_rate,
        "C04": quote.unit_payments[0][1], "C05": sum(amount for _, amount in quote.unit_payments),
        "C06": negative.customer_rate,
    }


def french_reference(zero_rate):
    """Solve the two equal annual instalments by bracketing the price equation."""
    benchmark_rate = expm1(zero_rate)
    first, second = exp(-zero_rate), exp(-2 * zero_rate)

    def liquidity_cost(customer_rate):
        first_share = 1.0 / (2 + customer_rate)
        second_share = 1 - first_share
        annuity = first + second * second_share
        return (first_share * first * expm1(0.005) + second_share * second * expm1(0.01)) / annuity

    lower, upper = -0.25, 0.25
    for _ in range(64):
        midpoint = (lower + upper) / 2
        if midpoint < benchmark_rate + liquidity_cost(midpoint) + 0.015:
            lower = midpoint
        else:
            upper = midpoint
    return (lower + upper) / 2


def reset_observations(path_count, scramble):
    """Run one repricing of the 300,000 gap, with no change in customer positions."""
    from alm_fixtures import market

    def project(reversion, sigma):
        with market(reversion=reversion, sigma=sigma):
            plan = balance_sheet("3M", fixed_liquidity=True)
            return plan.simulate(paths=path_count, seed=scramble).earnings.distribution()

    no_reversion = project(0.0, 0.01)
    baseline = project(0.03, 0.01)
    deterministic = project(0.03, 0.0)
    return {
        "I01": deterministic.mean,
        "I02": deterministic.quantile(0.95)[1] - deterministic.quantile(0.05)[1],
        "I03": no_reversion.mean,
        "I04": no_reversion.quantile(0.05)[1],
        "I05": baseline.mean,
        "I06": baseline.quantile(0.05)[1],
        "I07": baseline.quantile(0.05)[1],
    }


def reset_reference(reversion, sigma, use_euler):
    """Distribution of total NII for a single stochastic refinancing.

    Under the driftless LGM measure the reciprocal conditional discount is
    lognormal. The contract accrues the simple reset quote for the entire
    interval, so income is affine and decreasing in the reciprocal discount.
    """
    from statistics import NormalDist

    reset, final = 90 / 365, 181 / 365
    opening_zero, gap, spread = 0.025, 300_000.0, 0.001

    def loading(time):
        return -expm1(-reversion * time) / reversion if reversion else time

    integrated = sigma**2 * (expm1(2 * reversion * reset) / (2 * reversion) if reversion else reset)
    state_variance = sigma**2 * reset if use_euler else integrated
    log_mean = opening_zero * (final - reset) + 0.5 * (loading(final)**2 - loading(reset)**2) * integrated
    log_sd = (loading(final) - loading(reset)) * sqrt(state_variance)
    fixed_income = 36_000 * final - gap * (expm1(opening_zero * reset) + spread * final)
    average = fixed_income - gap * expm1(log_mean + 0.5 * log_sd**2)
    fifth = fixed_income - gap * expm1(log_mean + log_sd * NormalDist().inv_cdf(0.95))
    return average, fifth


def reference_cases():
    """Yield ID, section, objective, unit, independent reference and absolute limit."""
    initial, annual_cpr = 100_000, 0.19
    before, after = 90 / 365, 91 / 365
    retained = (1 - annual_cpr) ** before
    surviving = initial * retained
    derivative = -initial * 0.04 * after * before * retained / (1 - annual_cpr)
    yield "A01", 23, "Principal prepaid in April", "EUR", initial - surviving, 1e-7
    yield "A02", 23, "July closing principal", "EUR", surviving, 1e-7
    yield "A03", 23, "Interest on surviving principal", "EUR", 0.04 * (initial * before + surviving * after), 1e-7
    yield "A04", 28, "CPR derivative for one percentage point", "EUR/pp", derivative * 0.01, 1e-7
    yield "A05", 23, "Income change on adding two reports", "EUR", 0, 1e-7
    yield "A06", 29, "Cash on complete early payoff", "EUR", initial * (1 + 0.04 * before), 1e-7
    yield "A07", 29, "Interest after complete payoff", "EUR", 0, 1e-7
    yield "A08", 29, "Income with zero CPR", "EUR", initial * 0.04 * (before + after), 1e-7

    gap = 1_000_000 - 700_000
    def interest(april_rate):
        return (50_000 - 14_000) * (before + after) - gap * (0.021 * before + (april_rate + 0.001) * after)

    low, middle, high, locked = map(interest, [-0.01, 0.025, 0.065, 0.02])
    yield "B01", 24, "Opening net borrowing", "EUR", gap, 1e-7
    yield "B02", 25, "NII with April benchmark at minus 1 percent", "EUR", low, 1e-7
    yield "B03", 25, "NII with April benchmark at 2.5 percent", "EUR", middle, 1e-7
    yield "B04", 25, "NII with April benchmark at 6.5 percent", "EUR", high, 1e-7
    yield "B05", 25, "High-rate contribution after LP", "EUR", high - gap * 0.005 * (before + after), 1e-7
    yield "B06", 24, "Expected NII at stress weights", "EUR", 0.20 * low + 0.50 * middle + 0.30 * high, 1e-7
    yield "B07", 24, "Miss probability below EUR 15000", "fraction", 0.8, 1e-12
    yield "B08", 24, "Conditional budget miss", "EUR", 15_000 - (0.5 * middle + 0.3 * high) / 0.8, 1e-7
    yield "B09", 24, "Original scenario at fifth percentile", "path", 2, 0
    yield "B10", 25, "Six-month locked income", "EUR", locked, 1e-7
    yield "B11", 24, "Range of locked income across resets", "EUR", 0, 1e-7
    yield "B12", 30, "Gain from fixing ahead of high reset", "EUR", locked - high, 1e-7
    yield "B13", 29, "Invalid discount grids explicitly rejected", "count", 3, 0
    yield "B14", 29, "Changed NII after three rejected grids", "EUR", 0, 1e-7

    customer = french_reference(0.025)
    yield "C01", 27, "Annual par benchmark", "rate", expm1(0.025), 1e-11
    yield "C02", 27, "Annual liquidity premium", "rate", customer - 0.015 - expm1(0.025), 1e-11
    yield "C03", 27, "Customer coupon", "rate", customer, 1e-11
    yield "C04", 27, "Year-one French principal per unit", "fraction", 1 / (2 + customer), 1e-11
    yield "C05", 27, "Lifetime principal per unit", "fraction", 1, 1e-11
    yield "C06", 27, "Coupon on a negative benchmark curve", "rate", french_reference(-0.01), 1e-11


    deterministic, _ = reset_reference(0.03, 0.0, False)
    exact_mean, exact_fifth = reset_reference(0.0, 0.01, False)
    grid_mean, grid_fifth = reset_reference(0.03, 0.01, True)
    _, continuous_fifth = reset_reference(0.03, 0.01, False)
    yield "I01", 25, "Deterministic refinancing of the gap", "EUR", deterministic, 1e-7
    yield "I02", 25, "Ninety percent interval at zero volatility", "EUR", 0, 1e-7
    yield "I03", 25, "Exact Gaussian case mean", "EUR", exact_mean, 0.02
    yield "I04", 25, "Exact Gaussian case fifth percentile", "EUR", exact_fifth, 2
    yield "I05", 25, "One-step Euler mean", "EUR", grid_mean, 0.02
    yield "I06", 25, "One-step Euler fifth percentile", "EUR", grid_fifth, 2
    yield "I07", 25, "Continuous-time fifth percentile", "EUR", continuous_fifth, 5


def convergence_observations(study):
    """Refine the nested Sobol sample. Compare identical assumptions and seed 73."""
    import quantsupport as qs

    observations = {}
    for count in (128, 4096):
        for terms in (study["base"], study["extended"]):
            result = study["project"](terms, path_count=count)
            observations[f"{terms.funding_tenor}_{count}"] = study["risk_measures"](result)
    observations["standard_error"] = qs.nii_standard_error(study["replications"].change_mean.tolist())
    return observations


def read_table(directory, name):
    """Read the exact serialized example outputs, including path identities."""
    import csv
    with (directory / "study" / f"{name}.csv").open(newline="") as stream:
        return list(csv.DictReader(stream))


SENSITIVITIES = [
    ("benchmark_shift", "EUR/bp"), ("liquidity_shift", "EUR/bp"),
    ("rate_volatility", "EUR/bp"), ("lending_margin", "EUR/bp"),
    ("funding_margin", "EUR/bp"), ("annual_cpr", "EUR/pp"),
    ("savings_retention", "EUR/pp"), ("monthly_lending", "EUR/10000"),
]


def study_cases(directory, convergence):
    """Validate the study from unrounded path totals and independent control arithmetic."""
    sensitivities = read_table(directory, "sensitivities")
    assert [row["parameter"] for row in sensitivities] == [name for name, _ in SENSITIVITIES]
    for number, (row, (parameter, unit)) in enumerate(zip(sensitivities, SENSITIVITIES, strict=True), 1):
        yield (f"D{number:02}", 28, parameter.replace("_", " "), unit,
               float(row["central_EUR"]), 0.01, float(row["AD_EUR"]))

    scenarios = read_table(directory, "scenarios")
    assert [int(row["scenario"]) for row in scenarios] == list(range(512))
    terms = {row[""]: row for row in read_table(directory, "tenors")}
    for offset, tenor in [(0, "3M"), (4, "6M")]:
        values = sorted(float(row[f"nii_{tenor}"]) for row in scenarios)
        losses = [85_000 - amount for amount in values if amount < 85_000]
        checks = [
            ("mean_NII", "mean", mean(values), "EUR", 1e-7),
            ("p05", "fifth percentile", values[ceil(0.05 * len(values)) - 1], "EUR", 1e-7),
            ("miss_pct", "budget miss frequency", 100 * len(losses) / len(values), "percent", 1e-12),
            ("loss_if_miss", "conditional shortfall", mean(losses), "EUR", 1e-7),
        ]
        for number, (column, label, reference, unit, limit) in enumerate(checks, offset + 1):
            yield f"E{number:02}", 26, f"{tenor} {label}", unit, reference, limit, float(terms[tenor][column])
    attribution = read_table(directory, "attribution")
    deterioration = float(terms["3M"]["p05"]) - float(terms["3M"]["mean_NII"])
    yield "E09", 26, "Desk attribution on the adverse path", "EUR", deterioration, 1e-7, fsum(
        float(row["change"]) for row in attribution
    )
    maturities = {row["maturity"]: row for row in read_table(directory, "rollovers")}
    yield "E10", 26, "Wholesale debt moved from April to July", "EUR", 7_000_000, 1e-7, (
        float(maturities["2026-07-15"]["6M"]) - float(maturities["2026-07-15"]["3M"])
    )

    for number, tenor in enumerate(("3M", "6M")):
        fine = convergence[f"{tenor}_4096"]
        for shift, (column, limit) in enumerate([("mean_NII", 20.0), ("p05", 2000.0)], 1):
            yield (f"F{2 * number + shift:02}", 31, f"{tenor} {column} at 512 versus 4096 paths",
                   "EUR", float(fine[column]), limit, float(terms[tenor][column]))
    repeats = read_table(directory, "replications")
    assert [int(row["seed"]) for row in repeats] == [101, 211, 307, 401]
    paired = [float(row["change_mean"]) for row in repeats]
    yield ("F05", 31, "Standard error of the paired change", "EUR",
           stdev(paired) / sqrt(len(paired)), 1e-9, convergence["standard_error"])
    yield "F06", 31, "Paired mean against independent scrambles", "EUR", mean(paired), 20.0, (
        float(terms["6M"]["mean_NII"]) - float(terms["3M"]["mean_NII"])
    )
    for number, tenor in enumerate(("3M", "6M")):
        fine = convergence[f"{tenor}_4096"]
        for shift, (column, unit, limit) in enumerate([("miss_pct", "percent", 2), ("loss_if_miss", "EUR", 500)], 7):
            yield (f"F{2 * number + shift:02}", 31, f"{tenor} {column} at 512 versus 4096 paths",
                   unit, float(fine[column]), limit, float(terms[tenor][column]))
    quotes = {int(row["extra_bp"]): row for row in read_table(directory, "quote_grid")}
    assert set(quotes) == {0, 1, 2, 10}
    # These are economic decision checks. A failed limit on a quote is the expected decision.
    for number, (extra, expected) in enumerate([(0, True), (1, True), (2, False), (10, False)], 1):
        row = quotes[extra]
        computed = (
            float(row["miss_pct"]) <= 30 and float(row["p05"]) >= 75_000
            and float(terms["3M"]["after_LP"]) - float(row["after_LP"]) <= 1_000
        )
        assert row["meets_limits"] in ("True", "False")
        reported = row["meets_limits"] == "True"
        assert computed == reported, f"Decision disagrees with reported limits at {extra} bp"
        yield f"G{number:02}", 30, f"Accept extra {extra} bp on main run", "flag", int(expected), 0, int(reported)
    stress = {(row["stress"], row["tenor"]): row for row in read_table(directory, "stresses")}
    assert len(stress) == 10
    for number, tenor in enumerate(("3M", "6M"), 5):
        row = stress["Rates up + runoff", tenor]
        yield f"G{number:02}", 30, f"{tenor} joint stress misses limit", "flag", 1, 0, int(float(row["miss_pct"]) > 30)
    # Calculate the threshold breach count on fresh paired seeds, without using the decision text.
    yield "G07", 30, "Repeat breaches at original quote", "count", 0, 0, sum(
        float(row["miss_6M_pct"]) > 30 for row in repeats
    )
    yield "G08", 30, "One bp quote breaches on at least one repeat", "flag", 1, 0, int(
        any(float(row["miss_extra_bp_pct"]) > 30 for row in repeats)
    )
