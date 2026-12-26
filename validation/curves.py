"""Repricing, numerical differentiation and input policy tests using the Python API."""

from datetime import date
from math import exp, expm1

import quantsupport as qs
from native_output import values

REFERENCE = "2025-01-06"
DEPOSITS = ["FixedRateDeposit_USD_SOFR_" + tenor for tenor in ("1D", "3M", "6M")]


def quote_store(today, records):
    return qs.QuoteStore.from_dict(
        {
            "reference_date": today,
            "quotes": [{"identifier": label, "mid": value} for label, value in records],
        }
    )


def calibrated(rate=0.05):
    quotes = quote_store(REFERENCE, zip(DEPOSITS, (0.03, 0.04, rate)))
    return qs.PricingContext(
        quotes,
        [qs.CurveConfiguration("SOFR", DEPOSITS)],
        csa_policy=qs.SingleCurveCSADiscountPolicy("USD", "SOFR"),
    )


def curve_tests(report):
    with calibrated() as context:
        curve = context.curve("SOFR")
        base = curve.discount_factor("2025-07-06")
        quoted = [
            (
                label,
                "bp",
                quote * 1e4,
                (1 / curve.discount_factor(end) - 1) * 360 / days * 1e4,
                1e-6,
            )
            for label, quote, end, days in [
                ("Overnight", 0.03, "2025-01-07", 1),
                ("Three months", 0.04, "2025-04-06", 90),
                ("Six months", 0.05, "2025-07-06", 181),
            ]
        ]
        report(
            "25",
            "Reprice the input deposits",
            "On 6 Jan 2025 calibrate a USD SOFR curve to synthetic deposit rates of 3%, 4% and 5%. Recover the simple deposit rate from each discount factor by dividing its reciprocal less one by ACT/360 accrual. Use 1, 90 and 181 calendar days.",
            "The quoted rates are the independent inputs. This test catches errors in accrual or discount conventions at the pillars. The target is a numerical residual in basis points.",
            [("Anchor discount", "factor", 1, curve.discount_factor(REFERENCE), 0), *quoted],
        )

    def discount(rate):
        return 1 / (1 + rate * 181 / 360)

    rows = []
    for rate in [-0.01, 0, 0.12, 0.0501]:
        with calibrated(rate) as context:
            curve = context.curve("SOFR")
            actual = curve.discount_factor("2025-07-06")
            if rate == 0.0501:
                rows.append(
                    (
                        "Change for +1 bp",
                        "factor",
                        discount(rate) - discount(0.05),
                        actual - base,
                        1e-11,
                    )
                )
                rows.append(
                    (
                        "Unshocked 3M discount",
                        "factor",
                        1 / 1.01,
                        curve.discount_factor("2025-04-06"),
                        1e-11,
                    )
                )
            else:
                rows.append((f"6M rate {rate:.0%}", "factor", discount(rate), actual, 1e-11))
    report(
        "25",
        "Negative rates and pillar isolation",
        "Rebuild the curve at each six-month rate. Check the last node against one divided by one plus rate times 181/360. Increase the original six-month quote by 1 bp and test the three-month pillar for contamination.",
        "A negative deposit rate implies a discount factor above one. The locality test applies to independent deposits. A coupled multi-curve system can transmit shocks across curves.",
        rows,
    )


def differentiation(report):
    trade = qs.Trade(
        qs.FixedRateDeposit(
            "DEP",
            REFERENCE,
            "2025-07-06",
            1e6,
            0.045,
            "USD",
            "SOFR",
            day_counter="Actual360",
            compounding="Simple",
        ),
        REFERENCE,
        qs.Side.LongReceive,
    )

    def value(rate):
        with calibrated(rate) as context:
            return context.evaluate(trade).price

    with calibrated() as context:
        result = context.evaluate(trade, ["Value", "Sensitivities"])
        risk = dict(result.raw_sensitivities)
    derivative = -1e6 * (1 + 0.045 * 181 / 360) * (181 / 360) / (1 + 0.05 * 181 / 360) ** 2
    rows = [
        ("Closed-form PV01", "USD/bp", derivative / 1e4, risk[DEPOSITS[-1]] / 1e4, 1e-7),
        ("Overnight leakage", "USD/bp", 0, risk[DEPOSITS[0]] / 1e4, 1e-9),
    ]
    for bump in [0.0001, 0.00001, 0.000001]:
        numeric = (value(0.05 + bump) - value(0.05 - bump)) / (2 * bump * 1e4)
        rows.append(
            (f"Central ±{bump * 1e4:g} bp", "USD/bp", numeric, risk[DEPOSITS[-1]] / 1e4, 1e-6)
        )
    report(
        "27",
        "Rebuild and reprice the curve",
        "USD 1 million deposit at 4.5% for 181 ACT/360 days from 6 Jan 2025. Calibrate to 3%, 4%, 5% for 1D, 3M and 6M deposits. Compare the 6M quote derivative per bp with the analytic discounted receipt derivative and symmetric revaluations after recalibration.",
        "Three bump sizes probe truncation and cancellation. The overnight quote is unrelated to the terminal cash flow. Its derivative should be zero.",
        rows,
    )
    report(
        "27",
        "Implicit derivatives and singularity",
        "Solve x squared equals q on the positive branch. At q = 4, the observable x cubed plus q times x reduces to twice q to the power 3/2. Compare the implicit Jacobian and Hessian with analytic derivatives. At x = q = 0 require rejection, coded as one.",
        "The second-order check isolates calibration curvature from portfolio effects. A singular local system cannot support these derivatives.",
        [
            (
                label,
                "scalar" if key != "singular" else "flag",
                target,
                values["risk." + key],
                1e-12 if key != "singular" else 0,
            )
            for key, label, target in [
                ("dx", "State gradient", 0.25),
                ("dxx", "State curvature", -0.03125),
                ("dv", "Value gradient", 6),
                ("dvv", "Value curvature", 0.75),
                ("singular", "Singular state rejected", 1),
            ]
        ],
    )


def rejected(action):
    try:
        action()
    except qs.QuantSupportError:
        return 1
    return 0


def horizon(report):
    ids = ["ZeroRate_USD_SOFR_" + t for t in ("0D", "1Y", "3Y", "10Y")]
    today, roll = "2026-01-05", "2026-07-06"

    def source(rate):
        return qs.PricingContext(
            quote_store(today, [(identifier, rate) for identifier in ids]),
            [
                qs.CurveConfiguration(
                    "SOFR",
                    ids,
                    day_counter="Actual365",
                    interpolator="Linear",
                    enable_extrapolation=True,
                )
            ],
        )

    def expected(rate, end):
        return exp(-rate * (date.fromisoformat(end) - date.fromisoformat(roll)).days / 365)

    context = source(0.04)
    config = qs.ForwardMarketConfiguration(roll)
    future = context.advance_to(config)
    with future:
        rows = [
            (label, "factor", expected(0.04, end), future.curve("SOFR").discount_factor(end), 1e-10)
            for label, end in [
                ("Horizon", roll),
                ("One year", "2027-07-06"),
                ("Three years", "2029-07-06"),
                ("Ten years", "2036-07-06"),
            ]
        ]
    report(
        "30",
        "Horizon discount factors",
        "Roll a flat 4% continuously compounded ACT/365 SOFR curve from 5 Jan to 6 Jul 2026. Compare discounts at the horizon and rolled nodes with the exponential of minus rate times remaining calendar days divided by 365.",
        "The horizon factor must be one. Three and ten years include leap days. An incorrect use of the original date changes every maturity.",
        rows,
    )
    with context, qs.Scenario([qs.Shock("SOFR", 0.01, qs.ScenarioType.Absolute)]):
        shocked = context.advance_to(config)
    with shocked:
        df = shocked.curve("SOFR").discount_factor("2029-07-06")
    report(
        "30",
        "Fixing projection and scenario scope",
        "Generate the SOFR fixing for 6 Jan 2026 from the next business day discount ratio using ACT/360. Apply a temporary +100 bp shock before the roll. Require the original quote to be restored and a backward date to be rejected (one).",
        "This checks the date boundary and preservation of the source market. A projected fixing is a scenario value and must remain distinct from an observed publication.",
        [
            (
                "Projected fixing",
                "rate",
                360 * expm1(0.04 / 365),
                future.fixings.fixing("SOFR", "2026-01-06"),
                1e-10,
            ),
            ("Shocked 3Y discount", "factor", expected(0.05, "2029-07-06"), df, 1e-10),
            ("Restored 3Y zero", "rate", 0.04, context.quotes.value(ids[2]), 0),
            (
                "Backward roll rejected",
                "flag",
                1,
                rejected(lambda: context.advance_to(qs.ForwardMarketConfiguration("2026-01-04"))),
                0,
            ),
        ],
    )


def volatility(report, cube):
    code = "37" if cube else "29"

    def grid(policy, shift=0):
        records = []
        for i, expiry in enumerate(("6M", "1Y")):
            for j, term in enumerate(("1Y", "5Y") if cube else ("",)):
                for k, strike in enumerate((0.02, 0.04)):
                    name = (
                        f"Swaption_USD_SOFR_{expiry}_{term}_Absolute_{strike}_Black"
                        if cube
                        else f"CapletFloorlet_USD_SOFR_3M_{expiry}_Absolute_{strike}_Straddle_Black"
                    )
                    records.append(
                        (
                            name,
                            0.20
                            + 0.04 * i
                            + 0.02 * j
                            + 0.06 * k
                            + (shift if i + j + k == 0 else 0),
                        )
                    )
        kind = qs.VolatilityCubeConfiguration if cube else qs.VolatilitySurfaceConfiguration
        configuration = kind.from_dict(
            {
                "market_index": "SOFR",
                "quotes": [r[0] for r in records],
                "extrapolation_policy": policy,
            }
        )
        kwargs = {"volatility_cubes" if cube else "volatility_surfaces": [configuration]}
        return qs.PricingContext(quote_store("2025-01-01", records), [], **kwargs)

    def evaluate(ctx, expiry="9M", term="3Y", strike=0.03):
        if cube:
            return ctx.volatility_cube("SOFR").volatility(expiry, term, strike)
        return ctx.volatility_surface("SOFR").volatility(expiry, strike)

    center, upper = (0.26, 0.32) if cube else (0.25, 0.30)
    axes = " The 1Y and 5Y swap tenors add 0 and 2 vol points." if cube else ""
    with grid("Reject") as ctx:
        base = evaluate(ctx)
        report(
            code,
            "Interpolation and upper boundaries",
            "On 1 Jan 2025 use Black volatility of 20% at six months and 2% strike. Add four volatility points at one year and six points at 4% strike."
            + axes
            + " Check the centre and a 9M point at 2.5% strike (2Y tenor for swaps).",
            "The synthetic grid is affine. Linear interpolation along each coordinate should recover the weighted value exactly up to floating-point rounding.",
            [
                (label, "vol", reference, actual, 1e-12)
                for label, reference, actual in [
                    ("Lower corner", 0.20, evaluate(ctx, "6M", "1Y", 0.02)),
                    ("Upper corner", upper, evaluate(ctx, "1Y", "5Y", 0.04)),
                    ("Cell midpoint", center, base),
                    ("Off-centre point", 0.24 if cube else 0.235, evaluate(ctx, "9M", "2Y", 0.025)),
                ]
            ],
        )
        outside = rejected(lambda: evaluate(ctx, "2Y", "10Y", 0.06))
        below = rejected(lambda: evaluate(ctx, strike=0.01))
    with grid("Flat") as ctx:
        high = evaluate(ctx, "2Y", "10Y", 0.06)
        low = evaluate(ctx, "3M", "6M", 0.01)
    with grid("Reject", 0.01) as ctx:
        weight = (evaluate(ctx) - base) / 0.01
    report(
        code,
        "Extrapolation and local quote risk",
        "Request strikes below the grid and a point beyond all upper bounds. Under Reject, one means the request was refused. Under Flat, compare out-of-range values with the boundary. Raise only the lower corner by one volatility point and recover its midpoint weight.",
        "Flat extension is a boundary policy. Reproducing quoted volatility and interpolation weights does not establish absence of calendar or butterfly arbitrage.",
        [
            ("Upper request rejected", "flag", 1, outside, 0),
            ("Low strike rejected", "flag", 1, below, 0),
            ("Flat upper boundary", "vol", upper, high, 1e-12),
            ("Flat lower boundary", "vol", 0.20, low, 1e-12),
            ("Lower corner weight", "weight", 0.125 if cube else 0.25, weight, 1e-12),
        ],
    )


def run(report):
    curve_tests(report)
    differentiation(report)
    horizon(report)
    volatility(report, False)
    volatility(report, True)
