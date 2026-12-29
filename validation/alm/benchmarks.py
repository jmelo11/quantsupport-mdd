"""Independent arithmetic and public API experiments for the MDD-39 supplement.

The frozen observations can be rechecked without any native dependency.
Rates are decimal, cash and NII are in EUR, and the short fixtures use Actual/365.
"""

import csv
import json
import re
from datetime import date
from itertools import permutations
from math import ceil, exp, expm1, fsum, isfinite, sqrt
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
        "A05": float(extra.earnings.to_frame().groupby("scenario").nii.sum().mean()) - float(rows.nii.sum()),
        "A06": float(payoff.net_cash.sum()),
        "A07": float(payoff.nii.iloc[-1]),
        "A08": float(no_prepay.earnings.to_frame().groupby("scenario").nii.sum().mean()),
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
    # Each weight belongs to the original scenario ID, regardless of its rank.
    weights = (0.20, 0.50, 0.30)
    budget = 15_000.0
    weighted_mean = fsum(weights[path] * value for path, value in income.items())
    missed = [(weights[path], budget - value) for path, value in income.items() if value < budget]
    probability = fsum(weight for weight, _ in missed)
    loss = fsum(weight * gap for weight, gap in missed) / probability
    cumulative = 0.0
    for scenario, value in sorted(income.items(), key=lambda pair: pair[1]):
        cumulative += weights[scenario]
        if cumulative >= 0.05:
            break
    restored_income = restored.earnings.to_frame().groupby("scenario").nii.sum()
    return {
        "B01": float(short.trades.principal.iloc[0]),
        "B02": float(income[0]), "B03": float(income[1]), "B04": float(income[2]),
        "B05": float(rows.query("scenario == 2").after_liquidity_and_hedges.sum()),
        "B06": weighted_mean, "B07": probability, "B08": loss,
        "B09": int(scenario), "B10": float(hedged.mean()),
        "B11": float(hedged.max() - hedged.min()),
        "B12": float((hedged - income).iloc[2]),
        "B13": sum(invalid),
        "B14": float((restored_income - income).abs().max()),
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
            earnings = plan.simulate(paths=path_count, seed=scramble).earnings.to_frame()
        income = sorted(earnings.groupby("scenario").nii.sum().tolist())
        assert len(income) == path_count
        return mean(income), income[ceil(0.05 * path_count) - 1], income[ceil(0.95 * path_count) - 1]

    no_reversion, no_reversion_p05, _ = project(0.0, 0.01)
    baseline, baseline_p05, _ = project(0.03, 0.01)
    deterministic, low, high = project(0.03, 0.0)
    return {
        "I01": deterministic, "I02": high - low,
        "I03": no_reversion, "I04": no_reversion_p05,
        "I05": baseline, "I06": baseline_p05, "I07": baseline_p05,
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


def convergence_observations(samples):
    """Use one estimate per new pair of randomizations to measure sampling uncertainty."""
    independent = samples.loc[samples.rate_seed != 73]
    paired = independent.pivot(index="rate_seed", columns="shift_bp", values="mean_NII")
    return {
        "base_se": float(paired[0].sem()),
        "stress_se": float(paired[10].sem()),
        "change_se": float((paired[10] - paired[0]).sem()),
    }


def read_table(directory, name):
    """Read the exact measurements retained by the validation runner, including path IDs."""
    with (directory / "study" / f"{name}.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for value in row.values():
            if value is None or value.lower() in {"nan", "inf", "-inf", "+inf", "infinity", "-infinity", "+infinity"}:
                raise ValueError(f"{name} contains a missing or nonfinite observation")
    return rows


# Amount of the business shock and the unit used to report the derivative.
# Each perturbation changes one economic input or a stated parallel group.
SENSITIVITIES = [
    ("benchmark_shift", "+10 bp", 0.001), ("liquidity_shift", "+1 bp", 0.0001),
    ("rate_volatility", "+10 bp", 0.001), ("mean_reversion", "+1 pp", 0.01),
    ("monthly_volume", "+€10k", 10_000), ("volume_growth", "+1 pp", 0.01),
    ("volume_volatility", "+1 pp", 0.01), ("funding_margin", "+1 bp", 0.0001),
    ("mortgage_margins", "+1 bp", 0.0001), ("floating_margin", "+1 bp", 0.0001),
    ("fixed_margin", "+1 bp", 0.0001), ("mixed_margin", "+1 bp", 0.0001),
    ("cpr_shift", "+1 pp", 0.01),
    *[(f"cpr_q{quarter}", "+1 pp", 0.01) for quarter in range(1, 5)],
]
CASES = {
    "Base plan": {}, "Monthly volume +10k": {"monthly_volume": 10_000},
    "All CPR points +1 pp": {"cpr_shift": 0.01},
    "Sales volatility +1 pp": {"volume_volatility": 0.01},
    "Rate volatility +10 bp": {"rate_volatility": 0.001},
    "Euribor curve +10 bp": {"benchmark_shift": 0.001},
}
MARGINS = ("floating_margin", "fixed_margin", "mixed_margin")
SEED_PAIRS = ((101, 43), (211, 47), (307, 53), (401, 59))
BUCKETS = ("≤1m", "1–3m", "3–6m", "6–12m", "1–2y", "2–5y", "5–10y", "10–20y", "20–30y")
REPORTS = [date(2026 + month // 12, 1 + month % 12, 15).isoformat() for month in range(13)]
BUDGET = 110_000
FLOOR = 50_000


def study_cases(directory, convergence):
    """Evaluate small shocks, portfolio summaries, sample precision and full revaluations."""
    controls, = read_table(directory, "controls")
    risks = read_table(directory, "sensitivities")
    for number, (row, (key, label, amount)) in enumerate(zip(risks, SENSITIVITIES, strict=True), 1):
        assert row["parameter"] == key and int(row["paths"]) == int(controls["ad_paths"]) == 128
        assert row["shock"] == label, f"Wrong displayed shock for {key}"
        step = 10 if key == "monthly_volume" else 1e-6
        assert float(row["step"]) == step
        central = (float(row["upper_mean"]) - float(row["lower_mean"])) * amount / (2 * step)
        sides = (float(row["up_EUR"]) + float(row["down_EUR"])) / 2
        assert max(abs(central - sides), abs(central - float(row["central_EUR"]))) < 1e-7, (
            f"Inconsistent moves for {key}"
        )
        yield f"D{number:02}", 28, f"{key.replace('_', ' ')} {label}", "EUR", central, 1e-4, float(row["AD_EUR"])

    scenarios = read_table(directory, "scenarios")
    assert [int(row["scenario"]) for row in scenarios] == list(range(1024))
    stresses = read_table(directory, "stresses")
    assert [row["case"] for row in stresses] == list(CASES)
    for row in stresses:
        assert int(row["clears_floor"]) == int(float(row["p05"]) >= FLOOR), "Decision disagrees with P05"
        assert abs(float(row["mean_NII"]) - float(stresses[0]["mean_NII"]) - float(row["change"])) < 1e-8
    for start, label, column, row in [
        (1, "Plan", "nii_plan", stresses[0]), (7, "Rates +10 bp", "nii_stress", stresses[-1])
    ]:
        income = [float(path[column]) for path in scenarios]
        ranked = sorted(enumerate(income), key=lambda pair: pair[1])
        selected, p05 = ranked[ceil(len(ranked) * 0.05) - 1]
        losses = [BUDGET - value for value in income if value < BUDGET]
        for offset, (field, unit, expected) in enumerate([
            ("mean_NII", "EUR", mean(income)), ("p05", "EUR", p05),
            ("miss_pct", "pp", 100 * len(losses) / len(income)), ("loss_if_miss", "EUR", mean(losses) if losses else 0.0),
        ]):
            yield f"E{start+offset:02}", 26, label + " " + field, unit, expected, 1e-8, float(row[field])
        if column == "nii_plan":
            yield "E05", 26, "Adverse path identity", "path", selected, 0, int(controls["downside_path"])
            net = mean(float(item["after_lp"]) for item in scenarios)
            yield "E06", 26, "Mean after liquidity", "EUR", net, 1e-8, float(row["after_LP"])

    samples = read_table(directory, "samples")
    required = [(count, 73, 41) for count in (128, 512, 1024, 2048)]
    required.extend((1024, rates, sales) for rates, sales in SEED_PAIRS)
    keys = [(int(r["paths"]), int(r["rate_seed"]), int(r["volume_seed"]), int(r["shift_bp"]))
            for r in samples]
    assert keys == [(*triple, shift) for triple in required for shift in (0, 10)]
    panel = dict(zip(keys, samples))
    for row in samples:
        assert int(row["clears_floor"]) == int(float(row["p05"]) >= FLOOR), "Decision disagrees with P05"
    numeric = float(panel[128, 73, 41, 0]["mean_NII"])
    yield "F01", 31, "Recorded and numeric mean on 128 paths", "EUR", numeric, 1e-7, float(controls["ad_income"])
    independent = {}
    for shift, start, base in [(0, 2, stresses[0]), (10, 5, stresses[-1])]:
        main, larger = [panel[count, 73, 41, shift] for count in (1024, 2048)]
        for offset, (field, unit, limit) in enumerate([
            ("mean_NII", "EUR", 500), ("p05", "EUR", 5_000), ("miss_pct", "pp", 3)
        ]):
            assert float(main[field]) == float(base[field])
            yield (f"F{start+offset:02}", 31, f"{shift} bp {field} at 1024 versus 2048", unit,
                   float(larger[field]), limit, float(main[field]))
        independent[shift] = [float(panel[1024, rates, sales, shift]["mean_NII"])
                              for rates, sales in SEED_PAIRS]
    change = [high - low for low, high in zip(independent[0], independent[10], strict=True)]
    for number, (label, estimates) in enumerate([
        ("base_se", independent[0]), ("stress_se", independent[10]), ("change_se", change)
    ], 8):
        error = stdev(estimates) / sqrt(len(estimates))
        yield f"F{number:02}", 31, label.replace("_", " "), "EUR", error, 1e-8, convergence[label]

    # Different sample sizes and nonlinearities both contribute to these differences.
    directional = {row["parameter"]: float(row["AD_EUR"]) for row in risks}
    for number, row in enumerate(stresses[1:], 1):
        parameter, = CASES[row["case"]]
        yield (f"G{number:02}", 30, row["case"] + " full change vs local", "EUR",
               directional[parameter], 10.0, float(row["change"]))
    paired_changes = [float(panel[1024, rates, sales, 10]["p05"]) -
                      float(panel[1024, rates, sales, 0]["p05"]) for rates, sales in SEED_PAIRS]
    yield "G06", 30, "Paired declines in P05", "pairs", 4, 0, sum(value < 0 for value in paired_changes)
    for number, shift in enumerate((0, 10), 7):
        classification = int(panel[2048, 73, 41, shift]["clears_floor"])
        yield (f"G{number:02}", 30, f"{shift} bp floor classification", "flag", classification, 0,
               int(panel[1024, 73, 41, shift]["clears_floor"]))
    for number, shift in enumerate((0, 10), 9):
        worst = max(abs(float(panel[2048, 73, 41, shift]["mean_NII"]) - estimate)
                    for estimate in independent[shift])
        yield f"G{number:02}", 30, f"{shift} bp worst independent mean shift", "EUR", 0, 1_000, worst


def registration_cases(directory, filename):
    """Test both customer policies under every permutation against a bullet-loan annuity."""
    with (directory / filename).open(newline="") as stream:
        observations = list(csv.DictReader(stream))
    identities = [(row["rule"], row["first"], row["second"], row["third"]) for row in observations]
    assert len(identities) == 12 and set(identities) == {
        (rule, *order) for rule in ("fixed", "gap_limited")
        for order in permutations(("Regular", "Optional", "Treasury"))
    }
    # Both sides have the same benchmark annuity, so the benchmark cancels.
    # A two-year bullet incurs the LP charge on its only principal repayment.
    dates = [date(2026 + month // 12, 1 + month % 12, 15) for month in range(1, 26)]
    annuity = fsum(
        (end - start).days / 365 * exp(-0.03 * (end - dates[0]).days / 365)
        for start, end in zip(dates, dates[1:])
    )
    premium = exp(-0.03 * 2) * expm1(0.004 * 2) / annuity
    total = 100_000 + 50_000
    income = total * (premium + 0.015 - 0.002) * 7 / 365
    for number, (rule, field, target, limit) in enumerate([
        ("fixed", "lending_eur", total, 1e-8),
        ("gap_limited", "lending_eur", total, 1e-8),
        ("gap_limited", "borrowing_eur", total, 1e-8),
        ("gap_limited", "seven_day_nii_eur", income, 1e-8),
    ], 1):
        outcomes = [float(row[field]) for row in observations if row["rule"] == rule]
        assert all(isfinite(value) for value in outcomes)
        worst = max(outcomes, key=lambda value: abs(value - target))
        yield f"J{number:02}", 33, f"{rule} {field}".replace("_", " "), "EUR", target, limit, worst


def add_months(start, months):
    """The synthetic contracts all pay on the 15th or 16th, without business-day adjustment."""
    years, month = divmod(start.month - 1 + months, 12)
    return date(start.year + years, month + 1, start.day)


def contractual_payments(principal, rate, dates):
    """Independent level-payment recursion using an ACT/360 annuity and actual calendar days."""
    discounts = []
    factor = 1.0
    for start, end in zip(dates, dates[1:]):
        factor /= 1 + rate * (end - start).days / 360
        discounts.append(factor)
    installment = principal / fsum(discounts)
    payments = []
    for start, end in zip(dates, dates[1:]):
        repaid = principal if end == dates[-1] else installment - principal * rate * (end - start).days / 360
        payments.append(repaid)
        principal -= repaid
    return payments


def snapshot_discounts(market, start):
    """Interpolate the annual zero rates independently of the valuation library."""
    quotes = {item["identifier"]: item["mid"] for item in market["quotes"]["quotes"]}

    def pillar(identifier):
        tenor = identifier.split("_")[-1]
        if tenor == "0D":
            return start
        return add_months(start, int(tenor[:-1]) * {"M": 1, "Y": 12}[tenor[-1]])

    def discount_curve(curve):
        assert curve["day_counter"] == "Actual365" and curve["interpolator"] == "Linear"
        nodes = [(pillar(key), quotes[key]) for key in curve["quotes"]]

        def discount(payment):
            for (left, first), (right, second) in zip(nodes, nodes[1:]):
                if left <= payment <= right:
                    fraction = (payment - left).days / (right - left).days
                    rate = first + fraction * (second - first)
                    return exp(-rate * (payment - start).days / 365)
            raise ValueError(f"No independent zero-rate interval for {payment}")

        return discount

    return tuple(map(discount_curve, market["curves"]))


def opening_bullet_rates(market, start):
    """Price a unit annual-pay bullet from the two quoted continuous zero curves."""
    benchmark, premium = snapshot_discounts(market, start)
    rates = {}

    def price(maturity):
        if maturity not in rates:
            dates = [start]
            while dates[-1] < maturity:
                dates.append(min(maturity, add_months(dates[-1], 12)))
            annuity = fsum(benchmark(end) * (end - prior).days / 360
                           for prior, end in zip(dates, dates[1:]))
            redemption = benchmark(maturity)
            rates[maturity] = ((1 - redemption) / annuity,
                               redemption * (1 / premium(maturity) - 1) / annuity)
        return rates[maturity]

    return price


def opening_reference(directory):
    """Rebuild the loan tape's opening exposure without any QuantSupport pricing functions."""
    mortgages = read_table(directory, "mortgages")
    market = json.loads((directory / "study/market.json").read_text())
    start, first = map(date.fromisoformat, REPORTS[:2])
    ends = [add_months(start, n) for n in (1, 3, 6, 12, 24, 60, 120, 240, 360)]
    assets, repricing, funding = {}, [0.0] * len(ends), [0.0] * len(ends)
    discrepancies, first_accruals, one_day = [], [], []
    bullet = opening_bullet_rates(market, start)
    first_benchmark, first_lp, term_benchmark = [], [], []
    already_indexed = 0
    conversions = 0

    def assign(buckets, due, value):
        index = next(i for i, end in enumerate(ends) if due <= end)
        buckets[index] += value

    assert len({loan["ticket"] for loan in mortgages}) == len(mortgages) == 100
    maturities = [date.fromisoformat(row["maturity"]) for row in mortgages]
    assert (min(maturities) - start).days == 1 and max(maturities) == ends[-1]
    for loan, maturity in zip(mortgages, maturities, strict=True):
        origin = date.fromisoformat(loan["origination"])
        term = (maturity.year - origin.year) * 12 + maturity.month - origin.month
        dates = [add_months(origin, offset) for offset in range(term + 1)]
        assert dates[-1] == maturity
        paid = max(i for i, due in enumerate(dates) if due <= start)
        initial = float(loan["initial_rate"])
        payments = contractual_payments(float(loan["notional"]), initial, dates)[paid:]
        balance = fsum(payments)
        discrepancies.append(abs(balance - float(loan["outstanding"])))
        profile = loan["profile"]
        assets.setdefault(profile, []).append(balance)
        rate, reset = initial, maturity
        if profile != "Fixed":
            first_index = add_months(origin, int(loan["fixed_months"]))
            if profile == "Mixed":
                assert loan["switch"] == first_index.isoformat()
                already_indexed += first_index <= start
                conversions += start < first_index <= date.fromisoformat(REPORTS[-1])
            reset = first_index
            if reset <= start:
                while add_months(reset, 12) <= start:
                    reset = add_months(reset, 12)
                rate = market["fixings"][reset.isoformat()] + float(loan["spread"])
                payments = contractual_payments(balance, rate, dates[paid:])
                reset = add_months(reset, 12)
        first_accruals.append(balance * rate * (min(maturity, first) - start).days / 360)
        if (maturity - start).days == 1:
            one_day.append(balance)
        for due, amount in zip(dates[paid + 1:], payments, strict=True):
            assign(funding, due, amount)
            assign(repricing, min(reset, due), amount)
            # The first period has one overnight maturity. All other payments,
            # rate resets, prepayments and new business occur at or after its end.
            capital_years = amount * (min(first, due) - start).days / 360
            first_benchmark.append(capital_years * bullet(min(reset, due))[0])
            first_lp.append(capital_years * bullet(due)[1])
            term_benchmark.append(capital_years * bullet(due)[0])
    for profile, count in (("Floating", 30), ("Fixed", 20), ("Mixed", 50)):
        assert len(assets[profile]) == count
        assert abs(fsum(assets[profile]) - count * 120_000) <= 0.01
    return {
        "repricing": repricing, "funding": funding, "first_interest": fsum(first_accruals),
        "one_day": fsum(one_day), "benchmark": fsum(first_benchmark), "lp": fsum(first_lp),
        "adjustment": fsum(first_benchmark) - fsum(term_benchmark),
        "max_balance_error": max(discrepancies), "already_indexed": already_indexed, "conversions": conversions,
    }


def rates_by_date(directory, sample, one_day):
    """Compute each annualized rate from the prior principal and the next month of interest."""
    books = [row for row in read_table(directory, "monthly_book") if row["sample"] == sample]
    assert [row["date"] for row in books] == REPORTS
    values = []
    for previous, end in zip(books, books[1:]):
        observation = end["date"]
        days = (date.fromisoformat(observation) - date.fromisoformat(previous["date"])).days
        rates = {"date": observation, "client_New offers": float(end["offered_interest"]) /
                 float(end["plan_originations"])}
        for group in ("Existing", "New"):
            if group == "New" and observation == REPORTS[1]:
                continue

            def amount(row, field):
                runoff = float(row["runoff_" + field])
                return runoff if group == "Existing" else float(row["plan_" + field]) - runoff

            asset_days = amount(previous, "loans") * days
            if group == "Existing" and observation == REPORTS[1]:
                asset_days -= one_day * (days - 1)
            debt_days = amount(previous, "debt") * days
            if group == "Existing" and observation == REPORTS[1]:
                debt_days -= one_day * (days - 1)
            all_in = fsum(amount(end, column) for column in ("benchmark", "debt_spread", "lp"))
            rates["client_" + group] = 360 * amount(end, "income") / asset_days
            rates["funding_" + group] = 360 * all_in / debt_days
            rates["lp_" + group] = 360 * amount(end, "lp") / debt_days
        values.append(rates)
    return values


def reporting_cases(directory):
    """Reconstruct the monthly report from accruals, individual contracts and dated balances."""
    scenarios = read_table(directory, "scenarios")
    paths = read_table(directory, "nii_paths")
    cone = read_table(directory, "nii_cone")
    controls, = read_table(directory, "controls")
    selected = int(controls["downside_path"])
    assert [row["date"] for row in cone] == REPORTS and list(paths[0]) == ["scenario", *REPORTS]
    assert [int(r["scenario"]) for r in paths] == list(range(1024))
    end_error = max(abs(float(path[REPORTS[-1]]) - float(scenario["nii_plan"]))
                    for path, scenario in zip(paths, scenarios, strict=True))
    yield "K01", 26, "Terminal path vs annual sum", "EUR", 0, 1e-7, end_error
    errors = []
    for row in cone:
        samples = [float(path[row["date"]]) for path in paths]
        ordered = sorted(samples)
        for pct in (5, 25, 50, 75, 95):
            errors.append(abs(float(row[f"P{pct:02}"]) - ordered[ceil(len(ordered) * pct / 100) - 1]))
        errors.append(abs(float(row["Mean"]) - mean(samples)))
        errors.append(abs(float(row["selected"]) - samples[selected]))
    yield "K02", 26, "Interim percentiles, means and selected path", "EUR", 0, 1e-7, max(errors)
    errors = []
    for row in scenarios:
        income = float(row["income"]) - float(row["benchmark"]) - float(row["debt_spread"])
        errors.extend([abs(income - float(row["nii_plan"])),
                       abs(income - float(row["lp"]) - float(row["after_lp"]))])
    yield "K03", 26, "NII and after-LP on each path", "EUR", 0, 1e-7, max(errors)
    steps = read_table(directory, "waterfall")
    components = ["Borrowers", "Term rate", "Reset effect", "NII", "Liquidity", "After LP"]
    assert [row["component"] for row in steps] == components
    averages = {key: mean(float(row[key]) for row in scenarios)
                for key in ("income", "benchmark", "adjustment", "nii_plan", "lp", "after_lp")}
    expected = [
        averages["income"], -averages["benchmark"] + averages["adjustment"],
        -averages["adjustment"], averages["nii_plan"], -averages["lp"], averages["after_lp"],
    ]
    components_error = max(abs(float(row["EUR"]) - value) for row, value in zip(steps, expected, strict=True))
    spread_error = max(abs(float(item["debt_spread"])) for item in scenarios)
    yield ("K04", 26, "Waterfall amounts, signs and zero Treasury margin", "EUR", 0, 1e-7,
           max(components_error, spread_error))

    production = read_table(directory, "production")
    assert [row["date"] for row in production] == REPORTS[1:]
    assert int(controls["sales_count"]) == 3 * 12 * 1024
    yield ("K05", 26, "Roll-forward and borrowing residual across paths", "EUR", 0, 1e-7,
           max(float(row[key]) for row in production for key in ("stock_error", "funding_error", "sales_error")))
    early, sales, weights = [], [], []
    for month, row in enumerate(production):
        opening = date.fromisoformat(REPORTS[month])
        end = date.fromisoformat(row["date"])
        cpr = [0.03, 0.045, 0.06, 0.085][month // 3]
        assert float(row["annual_cpr"]) == cpr
        retained = (1 - cpr) ** ((end - opening).days / 365)
        early.append(abs(float(row["prepaid"]) - float(row["eligible"]) * (1 - retained)))
        expected = 240_000 * exp(0.08 * (end - date.fromisoformat(REPORTS[0])).days / 365)
        sales.append(abs(float(row["expected_sales"]) - expected))
        for name, share in zip(("floating", "fixed", "mixed"), (0.30, 0.20, 0.50)):
            weights.append(abs(float(row[name]) / float(row["sales"]) - share))
        weights.append(float(row["allocation_error"]))
    yield "K06", 26, "Prepayment on the post-payment balance", "EUR", 0, 1e-7, max(early)
    yield "K07", 26, "Lognormal expectation by month", "EUR", 0, 1e-7, max(sales)
    yield "K08", 26, "Worst issue-level allocation error", "fraction", 0, 1e-12, max(weights)

    buckets = read_table(directory, "buckets")
    snapshot = {(r["date"], r["measure"], r["sample"]): r for r in buckets}
    assert len(buckets) == len(snapshot) == 40
    gaps = {}
    for number, name in enumerate(("repricing", "funding"), 9):
        rows = read_table(directory, name + "_mortgages")
        assert [row["date"] for row in rows] == REPORTS[::3]
        gaps[name] = rows[0]
        errors = [abs(float(row[term]) - float(snapshot[row["date"], name, "mean"][term]))
                  for row in rows for term in BUCKETS]
        yield f"K{number:02}", 26, name + " across five dates and nine buckets", "EUR", 0, 1e-6, max(errors)
    yield ("K11", 26, "Bucket sum vs signed closing stock by path", "EUR", 0, 1e-6,
           max(float(row["max_balance_error"]) for row in buckets))

    opening = opening_reference(directory)
    expected_rates = rates_by_date(directory, "mean", opening["one_day"])
    plotted = read_table(directory, "rates")
    assert [row["date"] for row in plotted] == REPORTS
    for number, prefix in enumerate(("client_", "funding_", "lp_"), 12):
        errors = []
        for row, values in zip(plotted[1:], expected_rates, strict=True):
            for key, value in row.items():
                if key.startswith(prefix):
                    if key not in values:
                        assert value == "" and row["date"] == REPORTS[1] and key.endswith("_New")
                    else:
                        errors.append(abs(float(value) - values[key]))
        yield f"K{number:02}", 26, prefix.rstrip("_") + " annual rates by vintage", "rate", 0, 1e-11, max(errors)
    yield "K15", 26, "All quotes vs benchmark plus LP and margin", "rate", 0, 1e-12, float(controls["max_quote_error"])
    yield ("K16", 26, "Mixed mortgages indexed at opening and converting later", "loans", 0, 0,
           max(abs(int(controls[field]) - opening[field]) for field in ("already_indexed", "conversions")))
    monthly = [r for r in read_table(directory, "monthly_book") if r["sample"] == "mean"]
    run_off = mean(float(row["nii_runoff"]) for row in scenarios)
    increment = mean(float(row["nii_plan"]) - float(row["nii_runoff"]) for row in scenarios)
    extra_lp = fsum(float(row["plan_lp"]) - float(row["runoff_lp"]) for row in monthly)
    extra_debt = float(monthly[-1]["plan_debt"]) - float(monthly[-1]["runoff_debt"])
    yield ("K17", 26, "Run-off, incremental NII, liquidity and debt", "EUR", 0, 1e-7, max(
        abs(float(controls["reported_runoff"]) - run_off), abs(float(controls["extra_nii"]) - increment),
        abs(float(controls["extra_lp"]) - extra_lp), abs(float(controls["extra_debt"]) - extra_debt)))
    yield ("K18", 26, "First-month benchmark, interest adjustment and LP by cash flow", "EUR", 0, 1e-7,
           max(abs(opening[field] - float(monthly[1]["plan_" + field]))
               for field in ("benchmark", "adjustment", "lp")))
    yield "K19", 26, "Rebuild 100 French balances", "EUR", 0, 1e-7, opening["max_balance_error"]
    yield "K20", 26, "First-month mortgage interest", "EUR", opening["first_interest"], 1e-7, float(monthly[1]["plan_income"])
    for number, name in enumerate(("repricing", "funding"), 21):
        errors = [abs(float(gaps[name][term]) - amount) for term, amount in zip(BUCKETS, opening[name], strict=True)]
        yield f"K{number:02}", 26, "Opening " + name + " from contracts", "EUR", 0, 1e-6, max(errors)

    matching = read_table(directory, "matching")
    assert [row["date"] for row in matching] == REPORTS
    for month, row in enumerate(matching):
        dates = 360 - month + int(month == 0)  # Monthly repayments plus the one-day maturity.
        assert int(row["paths"]) == 1024 and int(row["observations"]) == 1024 * dates
        assert float(row["max_funding"]) >= 0 and float(row["max_repricing"]) >= 0
    for number, name in enumerate(("funding", "repricing"), 23):
        worst = max(abs(float(row["max_" + name])) for row in matching)
        yield f"K{number:02}", 26, f"Maximum {name} gap by scenario, report and exact date", "EUR", 0, 1e-7, worst


def language_cases(directory):
    """Compare rendered Rust numbers with unrounded Python values at the same path IDs."""
    report = (directory / "rust-study.txt").read_text()
    controls, = read_table(directory, "controls")
    assert f"{controls['already_indexed']} mixed mortgages already pay Euribor at opening" in report
    assert f"{controls['conversions']} fixed-to-floating switches" in report
    assert f"P05 scenario {controls['downside_path']}" in report
    for number, row in enumerate(read_table(directory, "stresses"), 1):
        pattern = (r"^" + re.escape(row["case"]) + r"\s+mean ([\d.-]+) \| change ([\d.+-]+) "
                   r"\| P05 ([\d.-]+) \| below budget ([\d.]+)% \| after LP ([\d.-]+)$")
        observations, = re.findall(pattern, report, re.M)
        fields = ("mean_NII", "change", "p05", "miss_pct", "after_LP")
        errors = [abs(float(actual) - float(row[field])) for field, actual in zip(fields, observations, strict=True)]
        yield f"L{number:02}", 33, row["case"] + " rounding", "EUR or pp", 0, 0.005, max(errors)
    runoff, extra = re.search(r"Run-off NII ([\d.]+) \| Extra NII from production ([\d.]+)", report).groups()
    baseline = read_table(directory, "stresses")[0]
    shortfalls = re.findall(r"Mean shortfall on a miss EUR ([\d.]+)", report)
    assert len(shortfalls) == int(float(baseline["miss_pct"]) > 0)
    shortfall = float(shortfalls[0]) if shortfalls else 0.0
    yield ("L07", 33, "Run-off, additional NII and conditional loss if applicable", "EUR", 0, 0.005, max(
        abs(float(runoff) - float(controls["reported_runoff"])), abs(float(extra) - float(controls["extra_nii"])),
        abs(shortfall - float(baseline["loss_if_miss"]))))
    one_day = opening_reference(directory)["one_day"]
    entries = rates_by_date(directory, "selected", one_day)
    lines = re.findall(r"^(\d{4}-\d\d-\d\d)\s+(-?[\d.]+%)\s+(-?[\d.]+%)\s+(-?[\d.]+bp)\s+(\S+)\s+(\S+)$",
                       report, re.M)
    errors = []
    for row, fields in zip(entries, lines, strict=True):
        assert fields[0] == row["date"]
        for field, printed in zip(("client_New offers", "funding_Existing", "lp_Existing",
                                   "funding_New", "lp_New"), fields[1:], strict=True):
            if field not in row:
                assert printed == "—" and row["date"] == REPORTS[1]
                continue
            unit = "bp" if field.startswith("lp_") else "%"
            assert printed.endswith(unit)
            scale, half_tick = (10_000, 0.005) if unit == "bp" else (100, 0.0005)
            errors.append(abs(float(printed.removesuffix(unit)) - row[field] * scale) / half_tick)
    yield "L08", 33, "Selected scenario rates and LP", "half ticks", 0, 1, max(errors)
    buckets = read_table(directory, "buckets")
    maps = [("Mortgage IR", "repricing"), ("Mortgage principal", "funding"),
            ("Net IR", "net_repricing"), ("Net funding", "net_funding")]
    for number, (name, measure) in enumerate(maps, 9):
        pattern = r"^(\d{4}-\d\d-\d\d) " + name + r" +([\d. -]+)$"
        lines = re.findall(pattern, report, re.M)
        expected = [r for r in buckets if r["sample"] == "selected" and r["measure"] == measure]
        errors = []
        for (day, values), row in zip(lines, expected, strict=True):
            assert day == row["date"]
            errors.extend(abs(float(row[key]) - float(printed) * 1e6)
                          for key, printed in zip(BUCKETS, values.split(), strict=True))
        yield f"L{number:02}", 33, "Selected path " + name.lower() + " map", "EUR", 0, 500, max(errors)

    resets = re.findall(r"^Euribor 12M on (\d{4}-\d\d-\d\d) \| (-?[\d.]+)%$", report, re.M)
    assert [day for day, rate in resets] == ["2026-01-15", "2026-04-15"]
    published = json.loads((directory / "study/market.json").read_text())["fixings"]["2026-01-15"]
    errors = [abs(float(controls["opening_reset"]) - published)]
    for (_, percentage), name in zip(resets, ("opening_reset", "april_reset"), strict=True):
        errors.append(abs(float(percentage) / 100 - float(controls[name])))
    yield "L13", 33, "Selected path opening and April resets", "rate", 0, 5e-8, max(errors)


def market_cases(directory):
    """Check coupon cash, parallel zero risk and policy calendars without native code."""
    market = json.loads((directory / "study/market.json").read_text())
    observed = json.loads((directory / "market-review.json").read_text())
    opening = date.fromisoformat(market["quotes"]["reference_date"])
    assert opening == date(2026, 1, 15)
    principal, bump = observed["principal"], observed["bump"]
    assert principal == 100_000 and bump == 1e-6
    discount, _ = snapshot_discounts(market, opening)
    cuts = [(date(2026, 1, day), anchor, stored) for day in (13, 15, 16)
            for anchor in (True, False) for stored in (None, 0.0, 0.06)]
    risks = []
    for number, (cut, item) in enumerate(zip(cuts, observed["coupons"], strict=True), 1):
        fixing, anchor, stored = cut
        assert (item["fixing"], item["anchor"], item["stored"]) == (fixing.isoformat(), anchor, stored)
        mode = "anchor" if anchor else "forecast"
        value = "absent" if stored is None else f"{stored:.0%}"
        label = f"{fixing} {mode} {value}"
        if anchor and fixing < opening and stored is None:
            failures = sum(item[source] is None for source in ("pricer", "alm"))
            yield f"M{number:02}", 33, label + " missing-history errors", "count", 2, 0, failures
            continue

        # The two-day publication lag leaves the accrual start on opening.
        start = max(fixing, opening)
        end = add_months(start, 12)
        days = (end - start).days
        known = anchor and fixing <= opening and stored is not None
        growth = discount(start) / discount(end)
        expected = principal * (stored * days / 360 if known else growth - 1)
        amounts = [item[key] for key in ("pricer", "alm", "income")]
        assert all(isfinite(amount) for amount in amounts)
        worst = max(amounts, key=lambda amount: abs(amount - expected))
        yield f"M{number:02}", 33, label + " coupon", "EUR", expected, 1e-8, worst

        # Parallel movement of both zero rates changes log growth by days/365.
        # Check both independent revaluations and the sum of recorded node risks.
        expected_risk = 0 if known else principal * growth * days / 365 * 1e-4
        slopes = [item["gradient"] * 1e-4]
        assert len(item["up"]) == len(item["down"]) == 2
        for higher, lower in zip(item["up"], item["down"], strict=True):
            slopes.append((higher - lower) * 1e-4 / (2 * bump))
        assert all(isfinite(slope) for slope in slopes)
        worst = max(slopes, key=lambda slope: abs(slope - expected_risk))
        risks.append((label, expected_risk, worst))
    for number, (label, slope, worst) in enumerate(risks, 19):
        yield f"M{number:02}", 33, label + " forecast risk", "EUR/bp", slope, 1e-8, worst

    with (directory / "calendar-decisions.csv").open(newline="") as stream:
        decisions = list(csv.DictReader(stream))
    assert len(decisions) == 64
    for start_id, volatility, panel in zip((36, 41), (0.0, 0.01), observed["calendars"], strict=True):
        assert panel["volatility"] == volatility
        # First compare freshly prepared dates. Then add a true fixing request
        # and prepare the common union. Do not compare across those two grids.
        for offset, (left, right, label) in enumerate([
            ("original", "interim", "report alone"), ("common", "observed", "shared fixing grid")
        ]):
            base, extra = panel[left], panel[right]
            for name in (left, right):
                data = panel[name]
                april, july = "2026-04-15", "2026-07-15"
                assert data["paths"] == [path for path in range(16) for _ in range(2)]
                assert data["dates"] == [april, july] * 16
                assert data["reports"] == (["2026-03-16"] if name == right else []) + [april, july]
                assert data["principal"] == [principal] * 32
                assert data["recorded"] == (16 if name == "observed" else 0)
                assert len(data["income"]) == 16
                assert len(data["benchmarks"]) == len(data["customer_rates"]) == 32
                if volatility:
                    assert len(set(data["benchmarks"][::2])) > 1

            def largest_move(field):
                errors = [abs(one - two) for one, two in zip(base[field], extra[field], strict=True)]
                assert all(isfinite(error) for error in errors)
                return max(errors)

            title = f"{volatility:.0%} volatility {label}"
            move = max(largest_move("benchmarks"), largest_move("customer_rates")) * 1e4
            yield f"M{start_id + 2 * offset}", 33, title + " maximum offer change", "bp", 0, 0, move
            yield (f"M{start_id + 2 * offset + 1}", 33, title + " maximum NII change",
                   "EUR", 0, 1e-8, largest_move("income"))

        paths = [row for row in decisions if float(row["volatility"]) == volatility]
        assert [int(row["path"]) for row in paths] == list(range(32))
        errors = 0
        for row in paths:
            discount_90d = float(row["discount"])
            assert isfinite(discount_90d) and discount_90d > 0
            approve = (1 / discount_90d - 1) * 365 / 90 <= 0.031
            errors += any(int(row[key]) != approve for key in ("original", "extra", "base_first", "extra_first"))
        yield (f"M{start_id + 4}", 33, f"{volatility:.0%} volatility threshold decision mismatches",
               "paths", 0, 0, errors)
