"""Numerical checks of fixed income, prepayment, and credit against QuantSupport."""

from math import exp, expm1, log, sqrt
from statistics import NormalDist

import quantsupport as qs

ORIGIN = "2026-02-24"
YEAR_ONE = "2027-02-24"
YEAR_TWO = "2028-02-24"
CREDIT_INDEX = {"Credit": "CLIENT-A"}
CDS_QUOTES = ("Cds_CLIENT-A_USD_1Y", "Cds_CLIENT-A_USD_2Y")
# Equal payments for a two-year loan solve 106,000 - A = A / 1.06.
ANNUAL_PAYMENT = 100_000 * 1.06**2 / 2.06
PREPAYABLE_PRINCIPAL = ANNUAL_PAYMENT / 1.06


def market(rate=0.04, *, euribor=None, pricer=None, cds=None):
    """Flat continuous ACT/365 curves. Two annual credit quotes are optional."""
    currency = "EUR" if euribor is not None else "USD"
    indexes = {"ESTR": rate, "EURIBOR12m": euribor} if euribor is not None else {"SOFR": rate}
    quotes, curves = [], []
    for index, level in indexes.items():
        labels = [f"ZeroRate_{currency}_{index}_{term}" for term in ("1D", "1Y", "2Y", "5Y")]
        quotes.extend({"identifier": label, "mid": level} for label in labels)
        curves.append(
            qs.CurveConfiguration(
                index,
                labels,
                day_counter="Actual365",
                interpolator="Linear",
                enable_extrapolation=True,
            )
        )
    credit_curves = []
    if cds is not None:
        quotes.extend({"identifier": label, "mid": level} for label, level in zip(CDS_QUOTES, cds))
        credit_curves.append(
            qs.CreditCurveConfiguration.from_dict(
                {
                    "market_index": CREDIT_INDEX,
                    "currency": currency,
                    "discount_index": "SOFR",
                    "recovery": 0.4,
                    "quotes": list(CDS_QUOTES),
                    "premium_frequency": "Annual",
                    "day_counter": "Actual360",
                }
            )
        )
    return qs.PricingContext(
        qs.QuoteStore.from_dict({"reference_date": ORIGIN, "quotes": quotes}),
        curves,
        csa_policy=qs.SingleCurveCSADiscountPolicy(currency, next(iter(indexes))),
        pricer_configurations=[pricer] if pricer else [],
        credit_curves=credit_curves,
    )


def fixed(rate=0.04, spread=0, anchor=None):
    bond = qs.FixedRateBond(
        "BOND",
        ORIGIN,
        YEAR_TWO,
        100,
        0.05,
        "USD",
        "SOFR",
        day_counter="Actual365",
        payment_frequency="Annual",
    )
    trade = qs.Trade(bond, ORIGIN, pricing_anchor=anchor or qs.BondPricingAnchor.z_spread(spread))
    with market(rate) as context:
        return context.evaluate(trade, ["Value", "ZSpread", "Sensitivities", "Cashflows"])


def floating(rate=0.03, forward=0.04, margin=0.01):
    note = qs.FloatingRateNote(
        "NOTE", ORIGIN, YEAR_TWO, 100, margin, "EUR", "EURIBOR12m", payment_frequency="Annual"
    )
    with market(rate, euribor=forward) as context:
        trade = qs.Trade(note, ORIGIN)
        return context.evaluate(trade, ["Value", "Cashflows", "Sensitivities"])


def loan(model, forward=0.04, frequency="Annual", repayment="French"):
    coupon = qs.FixedRateCoupon(rate=qs.InterestRate(rate=0.06, day_counter="Actual365"))
    instrument = qs.Loan(
        "LOAN",
        ORIGIN,
        YEAR_TWO,
        100_000,
        [coupon],
        "EUR",
        repayment=repayment,
        prepayment=model,
        payment_frequency=frequency,
        calendar="TARGET",
    )
    pricer = qs.PricerConfiguration.loan(refinancing_benchmark_index="EURIBOR12m")
    with market(0.03, euribor=forward, pricer=pricer) as context:
        return context.evaluate(
            qs.Trade(instrument, ORIGIN), ["Value", "Cashflows", "Sensitivities"]
        )


def cds_value(
    maturity=YEAR_TWO,
    coupon=0.01,
    spreads=(0.01, 0.015),
    side="LongReceive",
    recovery=0.4,
    start=ORIGIN,
    frequency="Annual",
):
    instrument = qs.CreditDefaultSwap(
        "CDS",
        start,
        maturity,
        coupon,
        "USD",
        CREDIT_INDEX,
        "SOFR",
        recovery=recovery,
        premium_frequency=frequency,
        day_counter="Actual360",
    )
    with market(cds=spreads) as context:
        trade = qs.Trade(instrument, ORIGIN, notional=1_000_000, side=side)
        return context.evaluate(trade, ["Value", "FairRate", "Sensitivities"])


def stepped(engine, *, rate=0.04, strike=100.0, sigma=0.01, steps=48, points=256):
    """Two deterministic coupons with one issuer call after the first coupon."""
    terms = {
        "identifier": "STEP",
        "currency": "USD",
        "start_date": ORIGIN,
        "maturity_date": YEAR_TWO,
        "notional": 100.0,
        "payment_frequency": "Annual",
        "coupon_day_counter": "Actual365",
        "coupons": [{"Fixed": {"rate": 0.03}}, {"Fixed": {"rate": 0.05}}],
        "notional_percentages": [1.0],
        "call_schedule": [{"date": YEAR_ONE, "strike": strike}],
    }
    method = {"time_grid": {"steps_per_year": steps, "day_counter": "Actual365"}}
    if engine == "BackwardFourierEvolution":
        method["fourier_grid"] = {"points": points, "standard_deviations": 10.0}
    model = {"alpha": 0.05, "parameter_source": {"Fixed": {"sigma": sigma}}}
    pricer = qs.PricerConfiguration.from_dict(
        {
            "instrument_type": "SteppedCouponBond",
            "pricer": {engine: method},
            "models": [{"market_index": "SOFR", "model": {"HullWhite": model}}],
        }
    )
    bond = qs.SteppedCouponBond.from_dict(terms)
    with market(rate, pricer=pricer) as context:
        trade = qs.Trade(bond, ORIGIN, pricing_anchor=qs.BondPricingAnchor.OAS(0.0))
        return context.evaluate(trade, ["Value"]).price


def step_benchmark(rate=0.04, strike=100.0, sigma=0.01):
    """Subtract a European call on the sole remaining payment from the straight bond."""
    discount = exp(-rate)
    straight = 3 * discount + 105 * discount**2
    forward = 105 * discount
    if sigma == 0:
        return discount * (3 + min(forward, strike))
    alpha = 0.05
    volatility = sigma * (-expm1(-alpha)) / alpha * sqrt(-expm1(-2 * alpha) / (2 * alpha))
    d1 = log(forward / strike) / volatility + volatility / 2
    cdf = NormalDist().cdf
    option = discount * (forward * cdf(d1) - strike * cdf(d1 - volatility))
    return straight - option


def risk_per_bp(result, prefix):
    values = [value for label, value in result.raw_sensitivities if label.startswith(prefix)]
    if not values:
        raise ValueError(f"No sensitivities reported for {prefix}")
    return sum(values) * 1e-4


def check_fixed(report):
    """Cash flows and their closed-form derivative are independent of the bond API."""

    def value(yield_rate):
        return 5 * exp(-yield_rate) + 105 * exp(-2 * yield_rate)

    base = fixed()
    wide_price = value(0.0475)
    solved = fixed(anchor=qs.BondPricingAnchor.dirty_price(wide_price))
    report(
        "09",
        "Cash flows and spread inversion",
        "On 24 Feb 2026 a two-year USD 100 bullet pays 5% annually on ACT/365. "
        "Discount USD 5 and 105 at a flat 4% continuous rate plus the Z-spread. "
        "Invert the analytical dirty price at 75 bp using the engine.",
        "The round trip exercises the spread solver independently of the direct price. "
        "Settlement is on the issue date, so accrued interest is zero.",
        [
            (
                "Coupons over two years",
                "USD",
                10,
                base.cashflows.loc[base.cashflows.type == "FixedRateCoupon", "amount"].sum(),
                1e-9,
            ),
            ("Zero spread PV", "USD", value(0.04), base.price, 1e-8),
            ("75 bp spread PV", "USD", wide_price, fixed(spread=0.0075).price, 1e-8),
            ("Implied spread", "bp", 75, solved.z_spread * 1e4, 1e-6),
        ],
    )
    derivative = (-5 * exp(-0.04) - 210 * exp(-0.08)) * 1e-4
    report(
        "09",
        "Parallel shifts and local risk",
        "Apply flat rates of -1% and 6% at zero spread. Differentiate the two "
        "discounted payments analytically, weighting each by its negative maturity "
        "and scaling by 0.0001. Compare to the sum of rate sensitivities and to spread risk.",
        "Adding a continuous spread is equivalent to a parallel rate shift here. "
        "This equivalence requires the same time basis and no optionality.",
        [
            ("Negative rate PV", "USD", value(-0.01), fixed(rate=-0.01).price, 1e-8),
            ("200 bp upward shock PV", "USD", value(0.06), fixed(rate=0.06).price, 1e-8),
            ("Parallel curve risk", "USD/bp", derivative, risk_per_bp(base, "ZeroRate"), 1e-9),
            ("Spread risk", "USD/bp", derivative, risk_per_bp(base, "BOND.ZSpread"), 1e-9),
        ],
    )


def check_floating(report):
    note = floating()
    coupon = 100 * (expm1(0.04) + 0.01 * 365 / 360)
    first, second = exp(-0.03), exp(-0.06)
    annuity = first + second
    net = coupon * annuity + 100 * second - 100
    payments = note.cashflows.loc[note.cashflows.type == "FloatingRateCoupon"]
    report(
        "11",
        "Coupon projection and funding",
        "EUR 100 issued on 24 Feb 2026 for two years. Annual EURIBOR 12M plus "
        "100 bp, ACT/360. Flat continuous ACT/365 projection and discount rates "
        "are 4% and 3%. Project each coupon from the one-year growth factor. "
        "Deduct the issue-date advance from discounted receipts.",
        "The net value includes the upfront advance. With zero margin and one "
        "shared 3% curve, the coupon and principal receipts exactly fund that advance.",
        [
            (
                "First annual fixing",
                "%",
                100 * expm1(0.04) * 360 / 365,
                payments.fixing.iloc[0] * 100,
                1e-8,
            ),
            ("First coupon", "EUR", coupon, payments.amount.iloc[0], 1e-8),
            ("Net PV at issue", "EUR", net, note.price, 1e-8),
            ("Single curve at par", "EUR", 0, floating(forward=0.03, margin=0).price, 1e-8),
        ],
    )
    report(
        "11",
        "Discount and index exposure",
        "Raise the margin to 200 bp and lower it to -50 bp. Each change adds "
        "the discounted annual accruals times the change in margin and face value. "
        "Compare automatic differentiation to the analytical parallel derivative "
        "of each curve, holding the other curve fixed.",
        "Discount risk acts on the full receipts, including principal. "
        "Index risk is positive because higher fixings increase both coupons.",
        [
            (
                "200 bp margin PV",
                "EUR",
                net + annuity * 365 / 360,
                floating(margin=0.02).price,
                1e-8,
            ),
            (
                "Negative margin PV",
                "EUR",
                net - 1.5 * annuity * 365 / 360,
                floating(margin=-0.005).price,
                1e-8,
            ),
            (
                "Projection risk",
                "EUR/bp",
                0.01 * exp(0.04) * annuity,
                risk_per_bp(note, "ZeroRate_EUR_EURIBOR12m"),
                1e-9,
            ),
            (
                "Discount risk",
                "EUR/bp",
                -1e-4 * (coupon * first + 2 * (100 + coupon) * second),
                risk_per_bp(note, "ZeroRate_EUR_ESTR"),
                1e-9,
            ),
        ],
    )


def check_callable(report, key, engine):
    """A single exercise date gives both numerical methods an exact external target."""
    fourier = engine == "BackwardFourierEvolution"
    grids = [(12, 128), (48, 256), (96, 512)]
    reference = step_benchmark()
    grid_rows = []
    for steps, points in grids:
        label = f"{steps} steps/year" + (f", {points} nodes" if fourier else "")
        measured = stepped(engine, steps=steps, points=points)
        grid_rows.append((label, "USD", reference, measured, 0.005))
    report(
        key,
        "Single exercise and grid refinement",
        "USD 100 issued 24 Feb 2026, annual coupons of 3 then 5, call at par "
        "just after year one. Flat 4% continuous ACT/365, zero OAS. Hull-White "
        "mean reversion 5% per year, volatility 1% per square root year. "
        "Subtract a European call on the final USD 105 from the straight bond.",
        "The target is the closed-form Hull-White bond option. The limit is "
        "half a cent per 100. "
        + (
            "The state grid covers ten standard deviations on each side. Both time and state resolution change."
            if fourier
            else "Exercise creates a kink. Errors can change sign under refinement, so each grid is checked against the exact price."
        ),
        grid_rows,
    )
    cases = [
        ("Zero volatility", {"sigma": 0.0}, 1e-8),
        ("Volatility at 3%", {"sigma": 0.03}, 0.005),
        ("Call price of 98", {"strike": 98.0}, 0.005),
        ("Call price of 104", {"strike": 104.0}, 0.005),
    ]
    report(
        key,
        "Volatility and call price stress",
        "Use 48 steps per year"
        + (" and 256 state nodes" if fourier else "")
        + ". Change one input at a time. At zero volatility discount the first "
        "coupon plus the lower of the call price and the remaining bond value at "
        "exercise. Otherwise use the analytical option benchmark.",
        "Higher volatility increases the issuer option value and reduces "
        "the holder price. This benchmark does not cover repeated exercise, "
        "continuous windows or floating coupons.",
        [
            (label, "USD", step_benchmark(**parameters), stepped(engine, **parameters), tolerance)
            for label, parameters, tolerance in cases
        ],
    )


def loan_value(annual_cpr):
    """Two equal annual payments before prepayment, with no balance after maturity."""
    first_receipt = ANNUAL_PAYMENT + PREPAYABLE_PRINCIPAL * annual_cpr
    second_receipt = ANNUAL_PAYMENT * (1 - annual_cpr)
    return first_receipt * exp(-0.03) + second_receipt * exp(-0.06)


def prepaid_balance(result):
    return result.cashflows.loc[result.cashflows.leg_index == 1, "amount"].sum()


def check_exogenous(report):
    constant = qs.PrepaymentModelConfiguration.constant_annual_cpr
    annual = loan(constant(0.25))
    monthly = loan(constant(0.25), frequency="Monthly", repayment="Bullet")
    prepaid = monthly.cashflows.loc[monthly.cashflows.leg_index == 1, "amount"]
    monthly_rate = 1 - 0.75 ** (1 / 12)
    report(
        "12",
        "Expected principal and survival",
        "EUR 100,000 loan dated 24 Feb 2026, 6% fixed ACT/365, "
        "no defaults, flat 3% continuous discounting. At 25% annual CPR, "
        "apply prepayment after the first of two equal annual instalments. "
        "For a two-year monthly bullet apply one minus the twelfth root of 0.75 to the remaining balance.",
        "The second month's prepayment is calculated after the first balance reduction. "
        "All scheduled and unscheduled redemptions should recover the original principal.",
        [
            ("Annual payment PV", "EUR", loan_value(0.25), annual.price, 0.005),
            ("First monthly prepayment", "EUR", 100_000 * monthly_rate, prepaid.iloc[0], 0.005),
            (
                "Second monthly prepayment",
                "EUR",
                100_000 * (1 - monthly_rate) * monthly_rate,
                prepaid.iloc[1],
                0.005,
            ),
            (
                "Principal recovered",
                "EUR",
                100_000,
                monthly.cashflows.loc[monthly.cashflows.type == "Redemption", "amount"].sum(),
                0.005,
            ),
        ],
    )
    rejected = False
    try:
        loan(constant(1.01))
    except qs.QuantSupportError as error:
        if "CPR" not in str(error):
            raise
        rejected = True
    dated = qs.PrepaymentModelConfiguration.dated_annual_cpr([(ORIGIN, 0.25)])
    report(
        "12",
        "Boundary rates and invalid inputs",
        "Use annual payments. Reprice with no prepayment and with full prepayment "
        "at the first anniversary. Compare a dated 25% annual CPR to a constant "
        "rate. Supply 101% CPR and require a CPR input error (1 means rejected).",
        "A full prepayment extinguishes year-two interest and principal. The "
        "bounds test and principal reconciliation do not validate CPR estimates against servicing records.",
        [
            ("No prepayment PV", "EUR", loan_value(0), loan(constant(0)).price, 0.005),
            ("Full prepayment PV", "EUR", loan_value(1), loan(constant(1)).price, 0.005),
            ("Dated CPR PV", "EUR", loan_value(0.25), loan(dated).price, 0.005),
            ("Invalid CPR rejected", "flag", 1, int(rejected), 0),
        ],
    )


def check_refinancing(report):
    model = qs.PrepaymentModelConfiguration.refinancing_incentive(0.02, 4, 0.40)
    cases = {rate: loan(model, forward=rate) for rate in (-0.05, 0.0, 0.04, 0.08)}
    base_cpr = 0.02 + 4 * (0.06 - expm1(0.04) * 360 / 365)
    report(
        "38",
        "Incentive floor and cap",
        "EUR 100,000 from 24 Feb 2026, 6% ACT/365. "
        "Two equal annual instalments, no defaults. Convert the continuous EURIBOR 12M curve "
        "to a simple ACT/360 rate. Apply 2% CPR plus four times the positive coupon "
        "gap, capped at 40%. Apply after first-year scheduled principal.",
        "A benchmark above the coupon removes the incentive. A sufficiently negative "
        "benchmark activates the cap. Behavioural validation requires observed borrower decisions.",
        [
            (
                f"Benchmark curve {rate * 100:g}%",
                "EUR",
                PREPAYABLE_PRINCIPAL * cpr,
                prepaid_balance(cases[rate]),
                0.005,
            )
            for rate, cpr in [(-0.05, 0.40), (0.0, 0.26), (0.04, base_cpr), (0.08, 0.02)]
        ],
    )

    def sensitivity(rate):
        return risk_per_bp(cases[rate], "ZeroRate_EUR_EURIBOR12m")

    bump = 1e-5
    finite_change = (loan(model, 0.04 + bump).price - loan(model, 0.04 - bump).price) / (2 * bump)
    report(
        "38",
        "Value and benchmark sensitivity",
        "At a flat 3% continuous discount rate, discount the first instalment and "
        "prepayment, then 106% of remaining principal at year two. Compare the "
        "aggregate benchmark derivative at 4% to a central 0.1 bp bump each way. "
        "Repeat the derivative check on both flat portions of the CPR function.",
        "Away from the cap and floor, a higher benchmark delays prepayment and "
        "increases lender value for this above-market loan. Derivatives at the two kinks are not tested.",
        [
            ("PV at 4% benchmark", "EUR", loan_value(base_cpr), cases[0.04].price, 0.005),
            ("Interior derivative", "EUR/bp", finite_change * 1e-4, sensitivity(0.04), 1e-6),
            ("At 40% CPR cap", "EUR/bp", 0, sensitivity(-0.05), 1e-8),
            ("At 2% CPR floor", "EUR/bp", 0, sensitivity(0.08), 1e-8),
        ],
    )


def survival_targets(spread_one=0.01, spread_two=0.015):
    """Solve par equations directly for survival instead of iterating on hazards."""
    fraction = 365 / 360
    loss = 0.6
    half_coupon_one = 0.5 * spread_one * fraction
    half_coupon_two = 0.5 * spread_two * fraction
    first = (loss - half_coupon_one) / (loss + half_coupon_one)
    first_period_balance = loss * (1 - first) - half_coupon_two * (1 + first)
    second = ((loss - half_coupon_two) * first + exp(0.04) * first_period_balance) / (
        loss + half_coupon_two
    )
    return first, second


def check_survival(report):
    """Back out the engine survival curve from prices of single-period protection."""

    def inferred_survival(end, years, start=ORIGIN, initial=1.0, spreads=(0.01, 0.015)):
        protection = cds_value(start=start, maturity=end, coupon=0, spreads=spreads).price
        return initial - protection * exp(0.04 * years) / 600_000

    first, second = survival_targets()
    native_first = inferred_survival(YEAR_ONE, 1)
    native_second = inferred_survival(YEAR_TWO, 2, YEAR_ONE, native_first)
    half_year = 181 / 365
    stress = (0.10, 0.15)
    stress_first = inferred_survival(YEAR_ONE, 1, spreads=stress)
    stress_second = inferred_survival(YEAR_TWO, 2, YEAR_ONE, stress_first, stress)
    report(
        "28",
        "Survival levels and interpolation",
        "From 24 Feb 2026 use annual ACT/360 CDS quotes of 100 and 150 bp at "
        "one and two years. Recovery is 40%, flat continuous ACT/365 discount rate 4%. "
        "Solve the two par equations directly for survival. Infer engine values from "
        "zero-premium protection over each interval, dividing out discount and loss.",
        "The 181-day value uses log-linear survival to 24 Aug 2026. Stress raises "
        "both spreads tenfold. The indirect observation also depends on the protection-leg calculation.",
        [
            (
                "181-day survival",
                "%",
                100 * first**half_year,
                100 * inferred_survival("2026-08-24", half_year),
                1e-7,
            ),
            ("One-year survival", "%", 100 * first, 100 * native_first, 1e-7),
            ("Two-year survival", "%", 100 * second, 100 * native_second, 1e-7),
            (
                "Stressed two-year survival",
                "%",
                100 * survival_targets(*stress)[1],
                100 * stress_second,
                1e-7,
            ),
        ],
    )
    rejected = False
    try:
        cds_value(spreads=(0.05, 0.001))
    except qs.QuantSupportError as error:
        if "Credit strip failed" not in str(error):
            raise
        rejected = True
    zero_quotes = (0, 0)
    first_zero = inferred_survival(YEAR_ONE, 1, spreads=zero_quotes)
    second_zero = inferred_survival(YEAR_TWO, 2, YEAR_ONE, first_zero, zero_quotes)
    report(
        "28",
        "Par fit and infeasible inputs",
        "Read back the par spread at each pillar. With both quotes zero, "
        "require survival of one through year two. Finally submit 500 bp at year "
        "one and 10 bp at year two. Require a credit calibration error (1 means rejected).",
        "The inverted pair requires negative incremental default probability. "
        "A failed bootstrap must stop valuation. These residuals measure the fit to inputs. Predictive accuracy requires separate evidence.",
        [
            ("One-year par spread", "bp", 100, cds_value(maturity=YEAR_ONE).fair_rate * 1e4, 1e-6),
            ("Two-year par spread", "bp", 150, cds_value().fair_rate * 1e4, 1e-6),
            ("Zero spread survival", "%", 100, 100 * second_zero, 1e-7),
            ("Infeasible strip rejected", "flag", 1, int(rejected), 0),
        ],
    )


def check_cds(report):
    first, second = survival_targets()
    discount_one, discount_two = exp(-0.04), exp(-0.08)
    annuity = (365 / 360) * (discount_one * (1 + first) + discount_two * (first + second)) / 2
    loss = 600_000 * (discount_one * (1 - first) + discount_two * (first - second))
    expected = loss - 10_000 * annuity
    base = cds_value()
    protection = cds_value(coupon=0).price
    report(
        "13",
        "Premium and protection legs",
        "USD 1 million CDS from 24 Feb 2026 for two years. Annual ACT/360 "
        "premium 100 bp, recovery 40%, continuous ACT/365 discount 4%. Solve for "
        "survival directly from 100 and 150 bp annual CDS quotes at one and two "
        "years. Discount each loss and charge half a premium on default.",
        "Zero premium isolates the protection leg. The premium leg is the difference "
        "between that contract and the buyer PV. The seller signs both legs in reverse.",
        [
            ("Protection leg", "USD", loss, protection, 0.005),
            ("Premium leg", "USD", 10_000 * annuity, protection - base.price, 0.005),
            ("Protection buyer PV", "USD", expected, base.price, 0.005),
            ("Protection seller PV", "USD", -expected, cds_value(side="PayShort").price, 0.005),
        ],
    )
    rows = []
    for index, label in enumerate(CDS_QUOTES):
        up, down = [0.01, 0.015], [0.01, 0.015]
        up[index] += 1e-4
        down[index] -= 1e-4
        derivative = (cds_value(spreads=up).price - cds_value(spreads=down).price) / 2
        rows.append(
            (f"Year {index + 1} spread risk", "USD/bp", derivative, risk_per_bp(base, label), 1e-4)
        )
    report(
        "13",
        "Spread risk and forward start",
        "Rebuild the credit curve after each individual 1 bp up and down quote "
        "shock. Compare half the PV difference with automatic differentiation per bp. "
        "Start coverage in year two to exclude first-year losses. Raise trade "
        "recovery to 60% while keeping calibration recovery at 40%.",
        "Changing contractual recovery scales the loss leg without changing "
        "survival. The forward CDS uses unconditional survival to inception, "
        "so the first year's default probability is excluded.",
        rows
        + [
            (
                "Forward buyer PV",
                "USD",
                discount_two
                * (600_000 * (first - second) - 5_000 * (365 / 360) * (first + second)),
                cds_value(start=YEAR_ONE).price,
                0.005,
            ),
            (
                "60% trade recovery PV",
                "USD",
                loss * 2 / 3 - 10_000 * annuity,
                cds_value(recovery=0.60).price,
                0.005,
            ),
        ],
    )


def run(report):
    check_fixed(report)
    check_callable(report, "10", "TreeBased")
    check_callable(report, "34", "BackwardFourierEvolution")
    check_floating(report)
    check_exogenous(report)
    check_refinancing(report)
    check_survival(report)
    check_cds(report)
