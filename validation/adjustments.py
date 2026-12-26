"""Independent references for native path aggregation, model dynamics and contracts."""

from math import exp, expm1, log, sqrt
from statistics import NormalDist

from native_output import values


def credit(report, code, name, exposure, party):
    def observed(test):
        return values[f"{name}.{test}"]

    def loss(spread=0.02, recovery=0.40, dfs=(1.0, 1.0, 1.0)):
        lgd = 1 - recovery
        annual_survival = exp(-spread / lgd)
        return (
            100_000
            * lgd
            * (1 - annual_survival)
            * sum(discount * annual_survival**k for k, discount in enumerate(dfs))
        )

    report(
        code,
        "Credit loss on a constant exposure",
        f"From 2 Jan 2025, take three 365-day steps. Hold {exposure} USD 100,000, "
        f"40% {party} recovery and 200 bp spread. Compare the path contribution with loss "
        "given default times exposure times the three-year default probability. "
        "Hazard equals spread divided by loss given default.",
        "Changing the exposure sign removes this adjustment. Eight identical paths must each contribute one eighth of the full amount.",
        [
            ("Three-year base", "USD", loss(), observed("base"), 1e-8),
            ("Opposite exposure", "USD", 0, observed("opposite"), 0),
            ("No credit spread", "USD", 0, observed("zero"), 0),
            ("One of eight paths", "USD", loss() / 8, observed("paths"), 1e-8),
        ],
    )
    report(
        code,
        "Spread, recovery and discounting",
        "Change one assumption at a time. Recompute survival after each spread or recovery shock. "
        "In the last case discount each annual loss at 0.97, 0.94 and 0.90, respectively. "
        "The 1 bp result is an absolute valuation change.",
        "These are deterministic exposure tests. A flat spread shock does not establish bucketed CDS hedge accuracy or exposure quality under wrong-way risk.",
        [
            ("Spread 1,200 bp", "USD", loss(0.12), observed("stress"), 1e-8),
            ("Recovery 15%", "USD", loss(0.02, 0.15), observed("recovery"), 1e-8),
            (
                "Spread +1 bp",
                "USD",
                loss(0.0201) - loss(),
                observed("bumped") - observed("base"),
                1e-8,
            ),
            ("Discounted profile", "USD", loss(dfs=(0.97, 0.94, 0.90)), observed("discount"), 1e-8),
        ],
    )


def funding(report):
    def check(key, label, expected):
        return label, "USD", expected, values["fva." + key], 1e-8

    report(
        "36",
        "Signed funding cost",
        "Use USD 100,000 at three 365-day intervals from 2 Jan 2025. With a 50 bp annual funding spread, the integral is amount times spread times three. Reverse the sign, set the spread to zero and raise it to 400 bp separately.",
        "Negative exposure is a funding benefit in the symmetric signed convention. The result is not transferable to a policy which floors benefits at zero.",
        [
            check("base", "Funding requirement", 1500),
            check("opposite", "Funding surplus", -1500),
            check("zero", "Zero spread", 0),
            check("stress", "400 bp spread", 12000),
        ],
    )
    report(
        "36",
        "Funding profile and spread risk",
        "For the last two rows take end-of-year balances of USD 100,000, −50,000 and 25,000. Multiply by spreads of 50, 100 and 120 bp. Apply annual discount factors of 0.97, 0.94 and 0.90 only in the final row.",
        "The offset in years one and two vanishes after discounting. This detects a lost sign or an incorrect spread date.",
        [
            check("paths", "One of eight paths", 187.5),
            ("Flat spread +1 bp", "USD", 30, values["fva.bumped"] - values["fva.base"], 1e-8),
            check("net", "Undiscounted profile", 300),
            check("discount", "Discounted profile", 285),
        ],
    )


def futures(report):
    def check(key, label, expected, unit="USD"):
        return label, unit, expected, values["futures." + key], 0

    report(
        "23",
        "Gross notional reconciliation",
        "Record three SPX contracts at 5,200 index points with USD 50 per point and expiry 180 days after 2 Jan 2025. Reconcile contracts times multiplier times price to the recorded gross amount.",
        "Trade direction does not enter gross notional. In particular, the short amount is positive and cannot be interpreted as signed P&L.",
        [
            check("base", "Long position", 780000),
            check("short", "Short position", 780000),
            check("zero", "Zero contracts", 0),
            check("bumped", "Quote at 5,201", 780150),
        ],
    )
    report(
        "23",
        "Defaults and missing terms",
        "Repeat the long position with no multiplier. In separate negative cases omit the expiry or futures price. A rejection is coded as one. A complete contract with an omitted multiplier must use one.",
        "The builder enforces the presence of basic terms. These results cover record keeping only. Margining, settlement and fair value remain outside the implementation.",
        [
            check("default", "Default multiplier", 15600),
            check("no_expiry", "Missing expiry rejected", 1, "flag"),
            check("no_price", "Missing price rejected", 1, "flag"),
        ],
    )


def dynamics(report):
    def check(key, label, unit, expected, tol=1e-11):
        return label, unit, expected, values["lgm." + key], tol

    variance = (0.01**2 * expm1(0.1) + 0.014**2 * (exp(0.3) - exp(0.1))) / 0.1
    report(
        "14",
        "Bond identities and asset dynamics",
        "Flat domestic and foreign rates are 4% and 2%. Check a five-year bond and a matured bond at state 0.03. Take one quarter-year log-Euler step from zero state. FX starts at 1.10 with 12% volatility and a +1 standard deviation shock. Equity starts at 100 with 20% volatility, 1% yield and a −1 shock.",
        "Compare to the closed-form step with carry less half the variance. Drift correlation terms vanish at time zero. These cases isolate sign, carry and diffusion scaling.",
        [
            check("p0", "Initial five-year discount", "factor", exp(-0.2)),
            check("par", "Bond at maturity", "factor", 1),
            check(
                "fx", "FX up shock", "USD/EUR", 1.1 * exp((0.02 - 0.12**2 / 2) * 0.25 + 0.06), 1e-8
            ),
            check(
                "spot",
                "Equity down shock",
                "USD",
                100 * exp((0.03 - 0.20**2 / 2) * 0.25 - 0.10),
                1e-7,
            ),
        ],
    )
    report(
        "14",
        "Time discretisation of variance",
        "Integrate squared factor loading over three years. Mean reversion is 5% and volatility rises from 1% to 1.4% after one year. Sum squared Euler step responses to unit standard normal shocks. Require relative error below 2%, 0.2% and 0.02% as the grid is refined.",
        "The left-endpoint rule understates increasing variance. Test the zero mean-reversion limit separately with a constant 1% volatility. This does not test sampling uncertainty.",
        [
            check("zero", "Zero reversion", "variance", 0.0003),
            check("variance", "Exact integral", "variance", variance),
            *[
                check("euler" + str(n), f"{n} steps", "variance", variance, variance * limit)
                for n, limit in [(12, 0.02), (120, 0.002), (1200, 0.0002)]
            ],
        ],
    )


def calibration(report):
    # Derive time fractions independently from 15 January 2026 and the three schedules.
    targets = []
    for expiry_days, payment_days, vol in [(181, 273, 0.21), (365, 455, 0.26), (546, 638, 0.25)]:
        expiry, payment = expiry_days / 365, payment_days / 365
        accrual = payment - expiry
        forward = expm1(0.04 * accrual) / accrual
        stdev = vol * sqrt(expiry)
        d1 = log(forward / 0.04) / stdev + 0.5 * stdev
        phi = NormalDist().cdf
        payoff = forward * phi(d1) - 0.04 * phi(d1 - stdev)
        targets.append(1e6 * exp(-0.04 * payment) * accrual * payoff)

    def comparison(field, limit):
        return [
            (label + " caplet", "USD", target, values[f"hw.{field}{i}"] * 1e6, limit)
            for i, (label, target) in enumerate(zip(("6M", "1Y", "18M"), targets))
        ]

    report(
        "26",
        "Fit at each expiry",
        "On 15 Jan 2026 price USD 1 million three-month SOFR caplets at a 4% strike. Use a flat continuous 4% ACT/365 curve and Black volatilities of 21%, 26% and 25%. Compute the discounted Black call separately and compare each constant-volatility Hull–White fit at mean reversion 0.10.",
        "One cent per million is the numerical fit criterion. Each row uses only its own fitted short-rate volatility. The fits alone do not establish that the schedule reprices the basket.",
        comparison("fit", 0.01),
    )
    report(
        "26",
        "Repricing with the final schedule",
        "Keep the same dates, quotes and strike. Revalue each contract with integrated variance from the assembled schedule. Apply a proposed materiality limit of 0.1 bp of notional, or USD 10 per million, to each expiry.",
        "Each interval starts at the preceding reset. The variance carried from that date plus the new interval variance must reproduce the target at the next expiry. Check every residual after assembly.",
        comparison("schedule", 10),
    )


def run(report):
    credit(report, "15", "cva", "positive exposure of", "counterparty")
    credit(report, "35", "dva", "negative exposure of", "own")
    funding(report)
    futures(report)
    dynamics(report)
    calibration(report)
